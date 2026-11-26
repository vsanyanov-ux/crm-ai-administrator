import os
import re
import uuid
import time
import asyncio
import logging
import threading
import collections
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from metrics import observe, propagate_attributes
from core.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from core.utils import (
    sanitize_user_input,
    is_llm_error_response,
    is_human_handover_requested,
    resolve_date_from_trial_time,
    extract_all_dates_from_text,
    validate_booking_date_range,
    detect_past_or_invalid_date_in_text,
    get_booking_horizon_info,
    get_msk_now,
)
from core.phone_utils import normalize_phone, is_valid_phone, is_dummy_phone, format_display_phone
from database import store, get_store
from agent_manager import agent_manager
import llm
from llm import (
    call_yandex_gpt,
    extract_order_json,
    extract_cancel_json,
    clean_response_text,
    trim_history_by_tokens
)
from rag_search import get_kb_context, search_kb
from services.few_shot_service import get_dynamic_few_shot_prompt
from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import (
    check_and_process_slot_request,
    check_booking_slot_availability,
    update_session_state
)
from services.order_service import (
    validate_order_data,
    normalize_order_keys,
    resolve_real_phone,
    cancel_booking_by_ai,
    extract_delivery_info_from_dialog
)
from services.crm_service import get_crm_connector
from services.telegram_service import send_telegram_message, notify_admins_telegram
from services.journey_service import track_journey_event

logger = logging.getLogger("ai_admin")

class _SessionMutex:
    """Кросс-поточный FIFO-мьютекс без привязки к потоку (совместим с asyncio и разными event loops)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._busy = False
        self._queue: collections.deque[int] = collections.deque()
        self._seq = 0

    def try_lock_nowait(self) -> bool:
        with self._cond:
            if self._busy or self._queue:
                return False
            self._busy = True
            return True

    def reserve(self) -> int:
        with self._cond:
            self._seq += 1
            ticket = self._seq
            self._queue.append(ticket)
            return ticket

    def acquire_ticket(self, ticket: int, cancel_event: threading.Event) -> bool:
        with self._cond:
            acquired = False
            try:
                while self._busy or (self._queue and self._queue[0] != ticket):
                    if cancel_event.is_set():
                        return False
                    self._cond.wait(timeout=0.2)
                if cancel_event.is_set():
                    return False
                if self._queue and self._queue[0] == ticket:
                    self._queue.popleft()
                self._busy = True
                acquired = True
                return True
            finally:
                if not acquired:
                    try:
                        self._queue.remove(ticket)
                    except ValueError:
                        pass
                    self._cond.notify_all()

    def cancel_ticket(self, ticket: int) -> None:
        with self._cond:
            try:
                self._queue.remove(ticket)
            except ValueError:
                pass
            self._cond.notify_all()

    def release(self) -> None:
        with self._cond:
            self._busy = False
            self._cond.notify_all()


_SESSION_LOCKS: "collections.OrderedDict[str, _SessionMutex]" = collections.OrderedDict()
_SESSION_LOCKS_GUARD = threading.Lock()
_MAX_SESSION_LOCKS = 2048


def _get_session_lock(session_id: str) -> _SessionMutex:
    """Возвращает индивидуальную FIFO-блокировку для сессии (защита от гонок при серии сообщений)."""
    key = str(session_id or "default")
    with _SESSION_LOCKS_GUARD:
        lock = _SESSION_LOCKS.get(key)
        if lock is not None:
            _SESSION_LOCKS.move_to_end(key)
            return lock
        lock = _SessionMutex()
        _SESSION_LOCKS[key] = lock
        if len(_SESSION_LOCKS) > _MAX_SESSION_LOCKS:
            for old_key in list(_SESSION_LOCKS.keys()):
                if len(_SESSION_LOCKS) <= _MAX_SESSION_LOCKS:
                    break
                old_lock = _SESSION_LOCKS[old_key]
                if old_lock.try_lock_nowait():
                    try:
                        _SESSION_LOCKS.pop(old_key, None)
                    finally:
                        old_lock.release()
        return lock


@dataclass
class DialogResult:
    reply_text: str = ""
    order_created: bool = False
    order_data: dict = field(default_factory=dict)
    is_paused: bool = False
    is_handover: bool = False
    status: str = "ok"  # "ok", "ignored", "handover", "paused", "error"


def get_unpause_callback_data(channel: str, chat_id: str) -> str:
    """
    Возвращает корректный callback_data для кнопки снятия ИИ с паузы в Telegram.
    """
    ch = (channel or "").lower().strip()
    if ch.startswith("wa") or ch.startswith("wh"):
        return f"unpause_wa_{chat_id}"
    elif ch.startswith("tg") or ch.startswith("te"):
        return f"unpause_tg_{chat_id}"
    elif ch in ("max_personal", "maxp"):
        return f"unpause_maxp_{chat_id}"
    elif ch.startswith("max") or ch.startswith("ma"):
        return f"unpause_max_{chat_id}"
    return f"unpause_{ch}_{chat_id}"


def is_hallucinated_booking_confirmation(reply_text: str) -> bool:
    """
    Проверяет, содержит ли ответ модели утверждения об успешной записи/оформлении заказа или доставки
    (например, 'записал вас', 'ждем вас', 'оформил заказ', 'вы записаны', 'ждите доставку'), чтобы предотвратить
    ложные обещания клиенту без реального создания записи в CRM.
    """
    if not reply_text:
        return False
    lower = reply_text.lower()

    # Если в ответе задается уточняющий вопрос (например: "Какой крем для век вас интересует?"), это не окончательное подтверждение бронирования
    clarifying_keywords = ("какой", "какая", "какие", "какую", "подскажите", "уточните", "выберите", "какой вариант", "какое средство", "какой крем", "какой бренд")
    if "?" in reply_text and any(kw in lower for kw in clarifying_keywords):
        return False

    patterns = [
        r"\bзаписал(а)?\s+вас\b",
        r"\bзаписал(а)?\s+(вас\s+)?на\s+(консультаци|процедур|при[её]м|урок|заняти|стрижк|пилинг)\b",
        r"\bвы\s+записаны\b",
        r"\bзапись\s+(оформлена|создана|подтверждена|зафиксирована)\b",
        r"\b(зафиксировал|зафиксировала|забронировал|забронировала)\s+(вас|запись|время|визит)\b",
        r"\bоформил(а)?\s+(для\s+вас\s+)?(заказ|доставку)\b",
        r"\b(заказ|доставка)\s+(оформлен[ао]?|принят[ао]?|сохранен[ао]?|подтвержден[ао]?)\b",
        r"\b(жд[её]м|будем\s+ждать|буду\s+ждать)\s+вас\b",
        r"\bждите\s+(яндекс\s+)?доставку\b",
        r"\b(крем|сыворотк|шампунь|бальзам|средство|заказ)\s+будет\s+у\s+вас\b",
        r"\b(отправлю|отправим|доставим)\s+(вам\s+)?(яндекс\s+)?доставк",
        r"\bдо\s+встречи\s+(в\s+кабинете|на\s+строителей|в\s+салоне|на\s+уроке)\b",
        r"\bперен[её]с(ла)?\s+(вашу\s+)?запись\b",
        r"\bпереношу\s+(вашу\s+)?запись\b",
        r"\bпереписал(а)?\s+(вас|запись)\b",
        r"\bперезаписал(а)?\s+(вас|запись)\b",
        r"\bперенос\s+(вашей\s+)?записи\b"
    ]
    for p in patterns:
        if re.search(p, lower):
            return True
    return False


def is_business_autoresponder(text: str) -> bool:
    """
    Определяет автоматические приветствия/автоответчики чужих бизнес-аккаунтов WhatsApp
    (например, автоответ магазина со ссылками на соцсети), на которые бот не должен отвечать.
    """
    if not text or not isinstance(text, str):
        return False
    lower = text.lower()
    boilerplate_patterns = (
        r"спасибо\s+за\s+обращение",
        r"благодарим\s+за\s+обращение",
        r"благодарим\s+за\s+сообщение",
        r"постараемся\s+ответить\s+(?:вам\s+)?как\s+можно\s+(?:быстрее|скорее)",
        r"ответим\s+вам\s+в\s+ближайшее\s+время",
        r"свяжемся\s+с\s+вами\s+в\s+ближайшее\s+время",
        r"сейчас\s+(?:нерабочее|внерабочее)\s+время",
        r"бот[- ]?автоответчик",
    )
    has_boilerplate = any(re.search(pat, lower) for pat in boilerplate_patterns)
    if not has_boilerplate:
        return False

    has_business_links_or_channel = any(
        kw in lower for kw in ("http://", "https://", "t.me/", "vk.com", "vk.ru", "instagram.com", "chat.whatsapp.com", "вотсап:", "тг-канал:", "инст:", "сообщество вк")
    )
    has_wait_reply = bool(re.search(r"постараемся\s+ответить|ответим\s+вам\s+в\s+ближайшее\s+время|сейчас\s+(?:нерабочее|внерабочее)\s+время", lower))
    return has_business_links_or_channel or has_wait_reply


_VERBAL_HANDOVER_PATTERNS = (
    r"уточню\s+(?:цену|стоимость|наличие)",
    r"уточнить\s+(?:цену|стоимость|наличие)",
    r"уточню\s+у\s+татьян",
    r"уточнить\s+у\s+татьян",
    r"переда[мю]\s+(?:\w+\s+){0,2}?татьян",
    r"татьян\w*\s+(?:ответит|свяжется|проверит\s+(?:состав|фото|крем)|подбер[её]т\s+(?:подходящ\w*\s+)?крем)",
    r"администратор\s+(?:ответит|свяжется)",
    r"свяжемся\s+для\s+уточнения",
    r"уточню\s+у\s+администратор",
)


def _is_yellow_peel_qualification_active(
    user_message: str = "",
    session_messages: list = None,
    session_state: dict = None,
) -> bool:
    """Проверяет, находится ли диалог в контексте жёлтого (ретиноевого) пилинга без подтверждённой подготовки."""
    chunks = [user_message or ""]
    if session_messages:
        for msg in session_messages[-6:]:
            if isinstance(msg, dict):
                chunks.append(str(msg.get("text", "")))
    if session_state and session_state.get("reactivation_message"):
        chunks.append(str(session_state.get("reactivation_message", "")))
    ctx = " ".join(chunks).lower()
    if not re.search(r"(?:желт\w*|жёлт\w*|ретинол\w*|ретиноев\w*)\s*(?:\([^)]+\)\s*)?пилинг\w*", ctx):
        return False
    if any(m in ctx for m in ("татьяна уже ответила", "можно делать", "одобрил", "перенес", "отмен")):
        return False
    return True


def build_proactive_schedule_context(
    agent,
    business_type: str = "gladkaya",
    store = None,
    user_message: str = "",
    session_messages: list = None,
    session_state: dict = None,
) -> str:
    """Формирует блок актуального расписания свободных и занятых слотов для инжекции в промпт."""
    if "check_slot" not in agent.features:
        return ""
    try:
        from services.slots_service import get_local_crm_slots, get_slots_for_date
        from core.utils import get_msk_now
        today_dt = get_msk_now()
        today_str = today_dt.strftime("%Y-%m-%d")
        tomorrow_str = (today_dt + timedelta(days=1)).strftime("%Y-%m-%d")
        biz = (business_type or "gladkaya").lower().strip()
        is_local_crm = biz not in ("it_school", "school", "cyberschool", "new_generation")

        # Для локальной SQLite CRM всегда даём скользящий горизонт на 7 дней вперёд (вся неделя),
        # чтобы модель видела реальные слоты даже на общие запросы («на этой неделе», «после среды», «в чт или пт»).
        if is_local_crm:
            dates_to_fetch = [(today_dt + timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(7)]
        else:
            dates_to_fetch = [today_str, tomorrow_str]

        # Дополнительно подгружаем любые конкретные даты из текущего сообщения и недавней истории (например, >7 дней вперёд)
        if user_message:
            for req_date in extract_all_dates_from_text(user_message):
                if req_date and req_date >= today_str and req_date not in dates_to_fetch:
                    dates_to_fetch.append(req_date)
        if session_messages:
            reset_idx = int((session_state or {}).get("broadcast_reset_index") or 0)
            recent_msgs = session_messages[reset_idx:] if 0 < reset_idx < len(session_messages) else session_messages
            for msg in reversed(recent_msgs[-6:]):
                if not isinstance(msg, dict):
                    continue
                m_text = str(msg.get("text", ""))
                if not m_text or m_text.strip().startswith("<system_feedback>"):
                    continue
                for hist_date in extract_all_dates_from_text(m_text):
                    if hist_date and hist_date >= today_str and hist_date not in dates_to_fetch:
                        dates_to_fetch.append(hist_date)

        if not is_local_crm and today_dt.weekday() not in (4, 5):
            sat_str = get_upcoming_saturday_str(today_dt)
            if sat_str not in dates_to_fetch:
                dates_to_fetch.append(sat_str)

        dates_to_fetch = sorted(dates_to_fetch)
                
        weekdays_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
        months_ru = ["", "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]

        lines = []
        
        for d_str in dates_to_fetch:
            try:
                dt_obj = datetime.strptime(d_str, "%Y-%m-%d")
                d_label = f"{dt_obj.day} {months_ru[dt_obj.month]} ({weekdays_ru[dt_obj.weekday()]})"
            except Exception:
                d_label = d_str
                
            if biz not in ("it_school", "school", "cyberschool", "new_generation"):
                if biz in ("gladkaya", "salon", "cosmetology") and dt_obj and dt_obj.weekday() == 6:
                    day_line = f"- {d_label}: Индивидуальное согласование (НЕ выходной!). Связаться с Татьяной, возможно, она сможет принять."
                    lines.append(day_line)
                    continue

                free_slots, busy_slots, active_bookings = get_local_crm_slots(store, d_str)
                if not free_slots and d_str == today_str:
                    free_desc = "на сегодня свободных окон больше нет (запись на сегодня завершена)"
                else:
                    free_desc = ", ".join(free_slots) if free_slots else "нет свободных окон"
                
                day_line = f"- {d_label}: Свободные окна: {free_desc}"
                if busy_slots:
                    busy_details = []
                    for ab in active_bookings:
                        busy_details.append(f"{ab['time']} ({ab['client_name']})")
                    busy_desc = ", ".join(busy_details) if busy_details else ", ".join(busy_slots)
                    day_line += f" | ЗАНЯТЫЕ ОКНА: {busy_desc}"
                lines.append(day_line)
            else:
                slots_map = get_multiple_free_slots([d_str], business_type=business_type, store=store)
                slots_d = slots_map.get(d_str, [])
                if not slots_d and d_str == today_str:
                    free_desc = "на сегодня свободных окон больше нет (запись на сегодня завершена)"
                else:
                    free_desc = ", ".join(slots_d) if slots_d else "нет свободных окон"
                lines.append(f"- {d_label}: {free_desc}")

        is_yellow_peel_ctx = (
            biz in ("gladkaya", "salon", "cosmetology")
            and _is_yellow_peel_qualification_active(user_message, session_messages=session_messages, session_state=session_state)
        )
        yellow_guard_note = (
            "\n\n🟡 КРИТИЧЕСКОЕ ПРАВИЛО ДЛЯ ЖЁЛТОГО (РЕТИНОЕВОГО) ПИЛИНГА:\n"
            "- ЗАПРЕЩЕНО предлагать клиенту ближайшие свободные окна (сегодня/завтра) на жёлтый пилинг до проверки подготовки кремом с ретинолом!\n"
            "- Сначала спросите, пользуется ли клиентка сейчас кремом с ретинолом (если есть — попросите фото/состав для Татьяны и передайте [TRANSFER_TO_HUMAN]; если нет — деловым и заботливым тоном объясните необходимость предварительной подготовки кожи (без неё возможны стойкое покраснение и сильное шелушение) и сообщите, что специалист Татьяна свяжется для подбора крема с ретинолом и схемы его применения [TRANSFER_TO_HUMAN]).\n"
            "- Окошки ниже допустимы ТОЛЬКО если клиентка перешла на консультацию или всесезонный пилинг (миндальный/азелаиновый/BioRePeel) либо после личного одобрения Татьяны."
            if is_yellow_peel_ctx else ""
        )

        return (
            "### [АКТУАЛЬНОЕ РАСПИСАНИЕ СВОБОДНЫХ И ЗАНЯТЫХ СЛОТОВ В CRM]"
            + yellow_guard_note
            + "\n"
            + "\n".join(lines) +
            "\n\n⚠️ КРИТИЧЕСКИ ВАЖНЫЕ ПРАВИЛА РАСПИСАНИЯ:\n"
            "1. Категорически ЗАПРЕЩЕНО соглашаться, подтверждать запись или выводить тег [ORDER_JSON] на время, которое УЖЕ ЗАНЯТО в расписании!\n"
            "2. Если клиент просит записать или перенести на занятый слот:\n"
            "   - Вежливо сообщите клиенту, что запрошенное время уже занято.\n"
            "   - Сразу предложите 2–3 альтернативных свободных окна на этот день из списка свободных окон выше.\n"
            "   - Ни в коем случае НЕ выводите тег [ORDER_JSON] на занятое время!\n"
            "3. ЗАПИСЬ НА ВОСКРЕСЕНЬЕ (НОВАЯ БИЗНЕС-ЛОГИКА):\n"
            "   - Если клиент обращается с вопросом о записи на воскресенье: категорически ЗАПРЕЩЕНО говорить ему, что воскресенье выходной!\n"
            "   - Вместо этого ОБЯЗАТЕЛЬНО сказать, что по поводу записи на воскресенье нужно согласовать лично со специалистом — возможно, получится принять.\n"
            "   - Категорически ЗАПРЕЩЕНО самостоятельно подтверждать запись или выводить тег [ORDER_JSON] на воскресенье без личного согласования со специалистом.\n"
            "4. КАТЕГОРИЧЕСКИЙ ЗАПРЕТ ЗАПИСИ НА ПРОШЕДШЕЕ ВРЕМЯ:\n"
            "   - Категорически ЗАПРЕЩЕНО предлагать окошки или подтверждать запись на время, которое УЖЕ ПРОШЛО сегодня (например, если сейчас день или вечер, нельзя предлагать или записывать на утро или прошедшие часы)!\n"
            "   - Если клиент просит записать на время, которое уже прошло сегодня (например, днем/вечером просит на 11:00 утра) — категорически ЗАПРЕЩЕНО выводить [ORDER_JSON]! Вежливо объясните, что это время на сегодня уже прошло, и предложите оставшиеся свободные окна на сегодня (если есть) или на завтра/ближайшие дни.\n"
            "   - Если на сегодня свободных окон больше нет — предлагайте запись на завтра и последующие доступные дни!\n"
            "5. ФОРМАТ ПРЕДЛОЖЕНИЯ СЛОТОВ (ТОЧЕЧНО, БЕЗ ПРОСТЫНИ):\n"
            "   - Предлагайте клиенту 2–3 КОНКРЕТНЫХ свободных часа на выбор (например: «11:00, 14:00 или 17:00»). ЗАПРЕЩЕНО перечислять списком все 10–11 часов дня подряд или писать широкий интервал «с 09:00 до 19:00»!\n"
            "6. СВОБОДНЫЕ ОКНА:\n"
            "   - Если запрошенное клиентом время ПРИСУТСТВУЕТ в строке «Свободные окна» выше для этой даты — оно действительно свободно! Подтверждайте его и запрашивайте имя и контактный телефон."
        )
    except Exception as e:
        logger.error(f"[DialogEngine] Ошибка при вычислении проактивного расписания: {e}")
        return ""


def build_kb_context(query: str, business_type: str, agent) -> str:
    """Выполняет BM25 поиск по базе знаний и формирует контекстный блок."""
    if "kb" not in agent.features or not query:
        return ""
    try:
        kb_ctx = get_kb_context(query, business_type, top_n=3)
        return kb_ctx or ""
    except Exception as kb_err:
        logger.error(f"[DialogEngine] Ошибка при поиске в базе знаний: {kb_err}")
        return ""


def build_services_catalog_context(store, business_type: str = "gladkaya", user_message: str = "") -> str:
    """
    Формирует структурированный контекст официального каталога услуг и процедур
    из базы данных Личного Кабинета (CRM).
    Гарантирует, что ассистент называет точные процедуры и актуальные цены из официального каталога кабинета.
    """
    if not store or not hasattr(store, "services"):
        return ""

    biz = (business_type or "gladkaya").lower().strip()
    try:
        services = store.services.get_services(business_type=biz, only_active=True)
        if not services:
            return ""

        # Группируем услуги по категориям
        categories = {}
        for s in services:
            cat = s.get("category") or "Услуги"
            categories.setdefault(cat, []).append(s)

        lines = [
            "### [АКТУАЛЬНЫЙ ОФИЦИАЛЬНЫЙ ПРАЙС-ЛИСТ И КАТАЛОГ УСЛУГ (ИЗ ЛИЧНОГО КАБИНЕТА CRM)]",
            "Официальный перечень процедур и услуг кабинета:"
        ]

        for cat, items in categories.items():
            lines.append(f"\n{cat}:")
            for item in items:
                name = item.get("name", "").strip()
                price = int(item.get("price", 0))
                price_max = item.get("price_max")
                dur = item.get("duration_min", 60)
                desc = (item.get("description") or "").strip()
                desc_str = f" — {desc}" if desc else ""
                if price_max and int(price_max) > price:
                    price_str = f"{price:,} – {int(price_max):,}".replace(",", " ")
                else:
                    price_str = f"{price:,}".replace(",", " ")
                lines.append(f"- {name} — {price_str} ₽ ({dur} мин){desc_str}")

        lines.extend([
            "\n⚠️ СТРОЖАЙШИЕ ПРАВИЛА ПРЕДОСТАВЛЕНИЯ ПРАЙСА И УСЛУГ:",
            "1. Опирайтесь СТРОГО на официальный каталог выше. Называйте процедуры и цены ТОЛЬКО из этого списка.",
            "2. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО выдумывать несуществующие процедуры (например: ультразвуковая чистка, мезотерапия лица и др., если их нет в списке выше) или искажать цены!",
            "3. Если клиент просит «полный список», «все услуги с ценами», «полный прайс» или перечень процедур — обязательно отправьте ПОЛНЫЙ список всех услуг кабинета по категориям с ценами из этого каталога, не урезая и не пропуская категории!",
            "4. Форматирование категорий: пишите названия категорий чистым текстом без кавычек и без звездочек (например: Аппаратная косметология:, Инъекционная косметология: — строго без звездочек и без кавычек).",
            "5. В конце ответа с прайсом обязательно задайте ровно 1 вовлекающий вопрос (например: «Что вас интересует больше всего?» или «Какая процедура вас больше привлекает?»)."
        ])

        return "\n".join(lines)
    except Exception as e:
        logger.error(f"[DialogEngine] Ошибка при формировании контекста каталога услуг: {e}")
        return ""


def build_cosmetics_catalog_context(store, business_type: str = "gladkaya", user_message: str = "") -> str:
    """
    Формирует структурированный контекст актуального каталога профессиональной косметики
    из базы данных Личного Кабинета (CRM).
    Гарантирует, что ассистент рекомендует средства ТОЛЬКО из реального каталога кабинета
    с точными ценами, объемами и назначением.
    """
    if not store or not hasattr(store, "cosmetics"):
        return ""

    biz = (business_type or "gladkaya").lower().strip()
    if biz not in ("gladkaya", "salon", "cosmetology"):
        return ""

    try:
        catalog = store.cosmetics.get_catalog(business_type=biz, in_stock_only=True)
        if not catalog:
            catalog = store.cosmetics.get_catalog(business_type="gladkaya", in_stock_only=True)
        if not catalog:
            return ""

        lines = []
        for idx, item in enumerate(catalog, 1):
            brand = item.get("brand", "")
            name = item.get("name", "")
            vol = item.get("volume", "")
            price = int(item.get("price", 0))
            skin_types = item.get("skin_types", "")
            desc = item.get("description", "")
            lines.append(f"{idx}. {brand}: {name} ({vol}) — {price} ₽. [Для: {skin_types}] — {desc}")

        catalog_text = "\n".join(lines)
        return (
            "### [АКТУАЛЬНЫЙ ОФИЦИАЛЬНЫЙ КАТАЛОГ КОСМЕТИКИ В НАЛИЧИИ (ИЗ ЛИЧНОГО КАБИНЕТА / CRM)]\n"
            f"{catalog_text}\n\n"
            "⚠️ СТРОЖАЙШИЕ ПРАВИЛА РЕКОМЕНДАЦИЙ И ПРОДАЖИ КОСМЕТИКИ:\n"
            "1. РЕКОМЕНДУЙТЕ И ПРЕДЛАГАЙТЕ К ПОКУПКЕ СРЕДСТВА ТОЛЬКО ИЗ ЭТОГО КАТАЛОГА ВЫШЕ!\n"
            "2. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО выдумывать бренды, средства, объемы или цены (например, шампуни UTE, цены 1 200 ₽ и т.д.)!\n"
            "3. Если клиент спрашивает средство или бренд, которого НЕТ в каталоге кабинета выше (например, бальзамы, кондиционеры, маски для волос, средства других марок):\n"
            "   - Прямо и честно ответьте, что данной позиции сейчас нет в наличии в кабинете.\n"
            "   - Предложите квалифицированную консультацию Татьяны по подбору домашнего ухода («Подбор домашнего ухода», 2 000 ₽) либо предложите уточнить у мастера.\n"
            "   - КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО предлагать оформить доставку/самовывоз или выводить [ORDER_JSON] на товар, которого нет в каталоге кабинета!"
        )
    except Exception as e:
        logger.error(f"[DialogEngine] Ошибка при формировании контекста каталога косметики: {e}")
        return ""


def _format_client_dossier_lines(store, client_obj, client_name: str) -> list:
    """Формирует строки досье клиента 360° и историю купленной косметики."""
    lines = []
    c_name = client_obj.get("name") or client_name or "Клиент"
    skin_prof = (client_obj.get("skin_profile") or "").strip()
    home_care = (client_obj.get("home_care") or "").strip()
    c_notes = (client_obj.get("notes") or "").strip()

    dossier_parts = []
    if skin_prof:
        dossier_parts.append(f"• Профиль кожи / Анамнез: {skin_prof}")
    if home_care:
        dossier_parts.append(f"• Назначенный домашний уход (протокол мастера): {home_care}")
    if c_notes:
        dossier_parts.append(f"• Заметки и особенности мастера: {c_notes}")

    if dossier_parts:
        lines.append(f"👤 ДОСЬЕ КЛИЕНТА В CRM ({c_name}):")
        lines.extend(dossier_parts)

    # История купленной косметики и контроль расхода баночек
    if hasattr(store, "cosmetics") and client_obj.get("id"):
        try:
            purchases = store.cosmetics.get_all_cosmetic_purchases(client_id=client_obj["id"])
            if purchases:
                cosm_lines = []
                for p in purchases:
                    p_name = p.get("product_name", "")
                    days_passed = p.get("days_passed", 0)
                    days_left = p.get("days_left", 0)
                    is_due = p.get("is_due", False)
                    status_text = "ПОРА ПОПОЛНИТЬ!" if is_due else f"осталось ~{days_left} дн."
                    cosm_lines.append(f"- {p_name} (куплен {p.get('purchase_date', '—')}, прошло {days_passed} дн., статус: {status_text})")
                if cosm_lines:
                    lines.append("\n🧴 КУПЛЕННАЯ КОСМЕТИКА И ТРЕКИНГ РАСХОДА:")
                    lines.extend(cosm_lines)
        except Exception as ce:
            logger.debug(f"[DialogEngine] Ошибка загрузки покупок косметики клиента: {ce}")
    return lines


def _format_client_bookings_lines(store, sender_phone: str, client_name: str) -> list:
    """Формирует строки активных и архивных записей клиента для контекста."""
    lines = []
    if not hasattr(store, "get_client_bookings_summary"):
        return lines

    summary = store.get_client_bookings_summary(phone=sender_phone, name=client_name)
    active_list = summary.get("active", [])
    completed_list = summary.get("completed", [])
    cancelled_list = summary.get("cancelled", [])

    if not active_list and not completed_list and not cancelled_list:
        lines.append("\n📅 АКТИВНЫЕ ЗАПИСИ: У клиента в CRM сейчас нет действующих записей (все слоты в расписании выше актуальны).")
        lines.append("⚠️ Если в переписке выше упоминались записи, которых нет в списке АКТИВНЫХ ЗАПИСЕЙ — они были ОТМЕНЕНЫ или УДАЛЕНЫ в CRM! Запрещено писать «ждём вас» на удалённую/отменённую запись или считать это время занятым.")
        return lines

    weekdays_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
    months_ru = ["", "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]

    if active_list:
        lines.append("\n📅 АКТИВНЫЕ (ПРЕДСТОЯЩИЕ) ЗАПИСИ КЛИЕНТА В CRM:")
        for b in active_list:
            b_date = b.get("booking_date", "")
            b_time = b.get("booking_time", "")
            b_srv = b.get("service_name", "")
            b_status = b.get("status", "Подтверждена")
            b_notes = b.get("notes", "")

            date_label = b_date
            if b_date:
                try:
                    dt_obj = datetime.strptime(b_date, "%Y-%m-%d")
                    date_label = f"{dt_obj.day} {months_ru[dt_obj.month]} ({weekdays_ru[dt_obj.weekday()]})"
                except Exception as e:
                    logger.debug(f"[DialogEngine] Ошибка форматирования даты брони '{b_date}': {e}")

            status_label = "ПОДТВЕРЖДЕНА (АКТИВНА)" if b_status in ("confirmed", "подтверждена") else "ОЖИДАЕТ ПОДТВЕРЖДЕНИЯ"
            line = f"- Запись #{b.get('id')}: {date_label} в {b_time} — {b_srv} [Статус: {status_label}]"
            if b_notes:
                line += f" | {b_notes}"
            lines.append(line)
    else:
        lines.append("\n📅 АКТИВНЫЕ ЗАПИСИ: Нет действующих предстоящих записей.")

    if completed_list:
        lines.append("\n📜 АРХИВ ЗАВЕРШЕННЫХ ПРОЦЕДУР (УЖЕ ПРОВЕДЕНЫ / СОСТОЯЛИСЬ):")
        for b in completed_list:
            b_srv = b.get("service_name", "")
            b_date = b.get("booking_date", "")
            date_str = ""
            if b_date:
                try:
                    dt_obj = datetime.strptime(b_date, "%Y-%m-%d")
                    date_str = f" (была запланирована на {dt_obj.day} {months_ru[dt_obj.month]})"
                except Exception as e:
                    logger.debug(f"[DialogEngine] Ошибка форматирования архивной даты '{b_date}': {e}")
            lines.append(f"- Процедура «{b_srv}»{date_str} — УЖЕ ПРОВЕДЕНА (визит завершен, в CRM закрыта).")

    if cancelled_list:
        lines.append("\n🚫 ОТМЕНЁННЫЕ / УДАЛЁННЫЕ ЗАПИСИ (НЕДЕЙСТВИТЕЛЬНЫ, СЛОТЫ СВОБОДНЫ):")
        for b in cancelled_list[:5]:
            b_srv = b.get("service_name", "")
            b_date = b.get("booking_date", "")
            b_time = b.get("booking_time", "")
            date_str = b_date
            if b_date:
                try:
                    dt_obj = datetime.strptime(b_date, "%Y-%m-%d")
                    date_str = f"{dt_obj.day} {months_ru[dt_obj.month]}"
                except Exception:
                    pass
            lines.append(f"- {date_str} в {b_time} — «{b_srv}» [ОТМЕНЕНА В CRM — клиент на это время НЕ записан!]")

    lines.append("\n⚠️ КРИТИЧЕСКИ ВАЖНЫЕ ПРАВИЛА РАБОТЫ С ЗАПИСЯМИ:")
    lines.append("1. Процедуры со статусом «УЖЕ ПРОВЕДЕНА» или «ОТМЕНЕНА В CRM» — НЕДЕЙСТВИТЕЛЬНЫ! На них клиент сейчас НЕ записан, эти даты/слоты свободны (если не заняты другим клиентом в расписании), и их КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО упоминать как действующие записи, писать «ждём вас» или переносить!")
    lines.append("2. Список действующих записей выше содержит ВСЕ актуальные записи клиента. Если какой-то даты/времени в этом списке нет (даже если это время обсуждалось или подтверждалось ранее в переписке!), значит у клиента на это время НЕТ никакой записи — она была удалена или отменена!")
    lines.append("3. Когда клиент просит перенести свою запись на новую дату/время:")
    lines.append("   - Переносите его действующую АКТИВНУЮ запись на запрошенные клиентом новые дату и время.")
    lines.append("   - Подтвердите клиенту успешный перенос его активной записи.")
    lines.append("   - ОБЯЗАТЕЛЬНО выведите в самом конце ответа тег [ORDER_JSON] с новыми согласованными датой и временем!")
    return lines


def build_client_crm_context(store, sender_phone: str = "", client_name: str = "", business_type: str = "gladkaya") -> str:
    """
    Формирует структурированный контекст из базы данных CRM об актуальных записях,
    анамнезе кожи, назначенном домашнем уходе и купленной косметике клиента.
    Все изменения, внесенные мастером в карточку, моментально становятся видны боту при следующем сообщении!
    """
    if not store or (not sender_phone and not client_name):
        return ""

    try:
        lines = []

        # 1 & 2. Досье клиента и история купленной косметики
        client_obj = None
        if hasattr(store, "get_client_by_phone") and sender_phone:
            client_obj = store.get_client_by_phone(sender_phone)
        elif hasattr(store, "clients") and sender_phone:
            client_obj = store.clients.get_client_by_phone(sender_phone)

        if client_obj:
            lines.extend(_format_client_dossier_lines(store, client_obj, client_name))

        # 3. Актуальные записи и архив визитов
        booking_lines = _format_client_bookings_lines(store, sender_phone, client_name)
        if booking_lines:
            lines.extend(booking_lines)

        if not lines:
            return ""

        header = "### [АКТУАЛЬНЫЕ ДАННЫЕ КЛИЕНТА ИЗ БАЗЫ ДАННЫХ CRM]"
        return "<system_feedback>\n" + header + "\n" + "\n".join(lines) + "\n</system_feedback>"
    except Exception as e:
        logger.error(f"[DialogEngine] Ошибка при формировании CRM-контекста клиента: {e}")
        return ""



def _handle_human_handover(
    session_id: str,
    user_message: str,
    business_type: str,
    channel: str,
    chat_id: str,
    sender_phone: str,
    client_name: str,
    active_store,
    session_state: dict
) -> DialogResult:
    """Обрабатывает явный запрос человека: ставит сессию на паузу, шлёт уведомление в Telegram и фиксирует эскалацию."""
    logger.info(f"[DialogEngine] Сессия {session_id}. Запрос человека в тексте: '{user_message}'. Переводим на паузу.")

    session_messages = active_store.get_session_messages(session_id)
    sanitized_text = sanitize_user_input(user_message)
    user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
    if not (user_msgs and user_msgs[-1] == sanitized_text):
        session_messages.append({"role": "user", "text": sanitized_text})

    handover_reply = "Минутку, передаю ваш запрос администратору. Пожалуйста, подождите, наш сотрудник свяжется с вами в ближайшее время! 🌸"
    session_messages.append({"role": "assistant", "text": handover_reply})
    active_store.save_session_messages(session_id, session_messages)
    active_store.log_dialog_message(
        session_id=session_id,
        role="assistant",
        text=handover_reply,
        client_phone=sender_phone or "",
        channel=channel or "unknown",
        business_type=business_type or "general"
    )

    session_state["ai_paused"] = True
    session_state["session_active"] = True
    session_state["last_paused_notify_time"] = time.time()
    active_store.save_session_state(session_id, session_state)

    disp_phone = format_display_phone(sender_phone, chat_id)
    disp_name = client_name or session_state.get("name") or session_state.get("client_name") or "Клиент"
    cb_data = get_unpause_callback_data(channel, chat_id)

    notify_text = (
        f"🔔 <b>ВНИМАНИЕ! Клиент запросил человека ({channel.upper()})!</b>\n\n"
        f"👤 <b>Клиент:</b> {disp_name}\n"
        f"📞 <b>Контакты:</b> {disp_phone}\n"
        f"💬 <b>Сообщение:</b> \"{user_message}\"\n\n"
        f"ℹ️ <i>ИИ приостановил автоответы. Ответьте клиенту вручную.</i>"
    )
    reply_markup = {
        "inline_keyboard": [
            [{"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}]
        ]
    }
    try:
        notify_admins_telegram(
            text=notify_text,
            business_type=business_type,
            reply_markup=reply_markup
        )
    except Exception as tg_err:
        logger.error(f"[DialogEngine] Ошибка отправки уведомления о handover в Telegram: {tg_err}")

    track_journey_event(
        store=active_store,
        session_id=session_id,
        user_message=user_message,
        assistant_reply=handover_reply,
        business_type=business_type,
        client_phone=sender_phone or "",
        is_handover=True,
        is_paused=True
    )

    return DialogResult(
        reply_text=handover_reply,
        is_paused=True,
        is_handover=True,
        status="handover"
    )


def _assemble_turn_context(
    session_id: str,
    user_message: str,
    business_type: str,
    agent,
    active_store,
    session_state: dict,
    sender_phone: str,
    client_name: str
) -> tuple[str, str, str]:
    """
    Извлекает имя и телефон клиента, собирает проактивное расписание, каталог косметики,
    RAG базу знаний, CRM-досье и dynamic few-shot эталоны.
    Возвращает (additional_context, sender_phone, client_name).
    """
    user_name_match = re.search(r'(?:\bменя зовут\b|\bмое имя\b|\bмоё имя\b|\bя\s*[-—:]\s*|\bя\s+)([А-Яа-яЁёA-Za-z]+)', user_message, re.IGNORECASE)
    if user_name_match:
        cand_name = user_name_match.group(1).strip().capitalize()
        stop_name_candidates = (
            "клиент", "здравствуйте", "привет", "хочу", "можно", "заказ", "доставка", "этой", "завтра",
            "появилась", "появились", "думаю", "пигментация", "кожа", "крем", "волосы", "лицо", "тело",
            "вижу", "знаю", "была", "буду", "могу", "хотела", "хотел", "надо", "нужно"
        )
        if cand_name.lower() not in stop_name_candidates and len(cand_name) >= 2:
            if not client_name or client_name.strip().lower() in ("клиент", "пользователь", "оператор"):
                client_name = cand_name
                session_state["client_name"] = cand_name
                session_state["name"] = cand_name
                active_store.save_session_state(session_id, session_state)

    user_phone_match = re.search(
        r'(?:(?:\+?7|8)[\s\(\-]*(\d{3})[\s\)\-]*(\d{3})[\s\-]*(\d{2})[\s\-]*(\d{2})|(?<!\d)(9\d{2})[\s\)\-]*(\d{3})[\s\-]*(\d{2})[\s\-]*(\d{2})(?!\d))',
        user_message
    )
    if user_phone_match:
        detected_p = normalize_phone(user_phone_match.group(0))
        if is_valid_phone(detected_p):
            session_state["phone"] = detected_p
            session_state["client_phone"] = detected_p
            session_state["real_phone"] = detected_p
            active_store.save_session_state(session_id, session_state)
            sender_phone = detected_p

        # Если имя написано рядом с телефоном (например: "Владимир +79001312982")
        if not client_name or client_name.strip().lower() in ("клиент", "пользователь", "оператор"):
            adj_name_match = re.search(
                r'([А-ЯЁ][а-яё]{2,})\s*[,;:\-—]*\s*' + re.escape(user_phone_match.group(0)),
                user_message
            )
            if adj_name_match:
                cand_adj = adj_name_match.group(1).strip()
                if cand_adj.lower() not in (
                    "клиент", "телефон", "номер", "мой", "контакт", "пилинг", "чистка", "завтра", "сегодня"
                ):
                    client_name = cand_adj
                    session_state["client_name"] = cand_adj
                    session_state["name"] = cand_adj
                    active_store.save_session_state(session_id, session_state)

    incomplete_phone_str = None
    if not user_phone_match:
        cand_digits = re.sub(r"\D", "", user_message)
        if (len(cand_digits) in (9, 10) and cand_digits.startswith(("79", "89", "9"))) or (len(cand_digits) == 10 and cand_digits.startswith(("7", "8"))):
            incomplete_phone_str = cand_digits

    session_msgs_ctx = active_store.get_session_messages(session_id) if active_store else []
    retrieval_query = user_message
    if user_message and len(user_message.split()) <= 4:
        prev_bot_text = ""
        for m in reversed(session_msgs_ctx):
            if isinstance(m, dict) and m.get("role") == "assistant" and m.get("text"):
                prev_bot_text = str(m.get("text", ""))
                break
        if not prev_bot_text and session_state:
            prev_bot_text = str(session_state.get("reactivation_message", ""))
        if prev_bot_text:
            retrieval_query = f"{prev_bot_text[:280]} {user_message}".strip()

    context_parts = []
    if incomplete_phone_str:
        context_parts.append(
            f"<system_feedback>Внимание: Клиент указал неполный номер телефона '{incomplete_phone_str}' (не хватает цифр, указано {len(incomplete_phone_str)} вместо 11). "
            f"КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО подтверждать запись, запрещено выводить [ORDER_JSON] и запрещено вызывать инструменты бронирования! "
            f"Вежливо укажите клиенту, что в номере {incomplete_phone_str} не хватает одной цифры, и попросите уточнить полный 11-значный номер телефона.</system_feedback>"
        )
    schedule_ctx = build_proactive_schedule_context(
        agent,
        business_type=business_type,
        store=active_store,
        user_message=user_message,
        session_messages=session_msgs_ctx,
        session_state=session_state,
    )
    if schedule_ctx:
        context_parts.append(schedule_ctx)

    services_ctx = build_services_catalog_context(active_store, business_type=business_type, user_message=retrieval_query)
    if services_ctx:
        context_parts.append(services_ctx)

    cosmetics_ctx = build_cosmetics_catalog_context(active_store, business_type=business_type, user_message=retrieval_query)
    if cosmetics_ctx:
        context_parts.append(cosmetics_ctx)

    kb_ctx = build_kb_context(retrieval_query, business_type, agent)
    if kb_ctx:
        context_parts.append(kb_ctx)

    client_meta_parts = []
    if client_name and client_name.strip().lower() not in ("клиент", "оператор", "администратор"):
        client_meta_parts.append(f"Имя: {client_name}")
        if not sender_phone or not is_valid_phone(sender_phone):
            resolved_p = resolve_real_phone(
                client_name=client_name,
                store=active_store,
                session_id=session_id
            )
            if resolved_p and is_valid_phone(resolved_p):
                sender_phone = resolved_p
                session_state["phone"] = resolved_p
                session_state["client_phone"] = resolved_p
                active_store.save_session_state(session_id, session_state)
    if sender_phone and is_valid_phone(sender_phone):
        client_meta_parts.append(f"Телефон: +7 ({sender_phone[1:4]}) {sender_phone[4:7]}-{sender_phone[7:9]}-{sender_phone[9:11]}" if len(sender_phone) == 11 and sender_phone.startswith("7") else f"Телефон: {sender_phone}")
    if client_meta_parts:
        meta_str = ", ".join(client_meta_parts)
        context_parts.append(f"<system_feedback>Данные клиента из сообщения/канала связи: {meta_str}. Данные подтверждены клиентом, не запрашивайте их повторно!</system_feedback>")

    crm_ctx = build_client_crm_context(
        store=active_store,
        sender_phone=sender_phone,
        client_name=client_name,
        business_type=business_type
    )
    if crm_ctx:
        context_parts.append(crm_ctx)

    few_shot_ctx = get_dynamic_few_shot_prompt(
        user_query=retrieval_query,
        business_type=business_type,
        top_k=2
    )
    if few_shot_ctx:
        context_parts.append(few_shot_ctx)

    additional_context = "\n\n".join(context_parts) if context_parts else None
    return additional_context, sender_phone, client_name


def _normalize_and_enrich_order(order_data: dict, session_messages: list, business_type: str, session_id: str) -> dict:
    """Обогащает адрес доставки, кабинетные координаты и сумму заказа из прайса."""
    if not order_data.get("business_type"):
        order_data["business_type"] = business_type

    from core.utils import is_procedure_or_service, estimate_service_price
    target_service = order_data.get("service") or order_data.get("items") or ""
    if isinstance(target_service, list):
        target_service = ", ".join(str(s) for s in target_service)

    is_proc = is_procedure_or_service(target_service, business_type=business_type)
    if is_proc:
        from core.tenant import get_tenant_cabinet_address
        cab_addr = get_tenant_cabinet_address(business_type)
        try:
            from database import get_store
            t_store = get_store(business_type)
            u = t_store.get_user_by_id(1) or (t_store.get_all_users()[0] if t_store.get_all_users() else None)
            if u and (u.get("salon_address") or "").strip():
                cab_addr = u.get("salon_address").strip()
        except Exception:
            pass
        formatted_cab = f"🏢 Кабинет: {cab_addr}" if cab_addr and cab_addr != "Кабинет" else "🏢 Кабинет"
        order_data["address"] = formatted_cab
        order_data["delivery_type"] = formatted_cab
    elif not order_data.get("address"):
        found_addr = extract_delivery_info_from_dialog(session_messages, business_type=business_type)
        if found_addr:
            order_data["address"] = found_addr
            order_data["delivery_type"] = found_addr

    if not is_proc and order_data.get("address"):
        all_text = " ".join([m.get("text", "") for m in session_messages])
        cur_addr = str(order_data.get("address", "")).strip()
        if "яндекс" in all_text.lower() and "яндекс" not in cur_addr.lower() and "самовывоз" not in cur_addr.lower():
            cur_addr = f"{cur_addr} (Яндекс Доставка)"
            order_data["address"] = cur_addr
            order_data["delivery_type"] = cur_addr
        elif ("сдэк" in all_text.lower() or "cdek" in all_text.lower()) and "сдэк" not in cur_addr.lower() and "самовывоз" not in cur_addr.lower():
            cur_addr = f"{cur_addr} (СДЭК)"
            order_data["address"] = cur_addr
            order_data["delivery_type"] = cur_addr

    # Автоматическое определение суммы из каталога/прайса, если она не передана
    cur_amount = order_data.get("amount") or order_data.get("price") or 0.0
    try:
        cur_amount_val = float(cur_amount or 0.0)
    except (ValueError, TypeError):
        cur_amount_val = 0.0

    if cur_amount_val <= 0.0 and target_service:
        est_price = estimate_service_price(target_service, business_type=business_type)
        if est_price > 0:
            order_data["amount"] = est_price

    update_session_state(session_id, order_data, business_type=business_type)
    return order_data


def _check_slot_with_reflection(
    session_id: str,
    ai_raw_reply: str,
    order_data: dict,
    business_type: str,
    agent,
    session_messages: list,
    active_store,
    trace_id: str,
    additional_context: str
) -> tuple[str, dict]:
    """Проверяет занятость слота и выполняет рефлексию при конфликте расписания."""
    if not (order_data and "check_slot" in agent.features):
        return ai_raw_reply, order_data

    is_free, system_feedback = check_booking_slot_availability(session_id, order_data, business_type)
    if not is_free:
        logger.warning(f"[DialogEngine] Сессия {session_id}. Занятый слот. Повторный запрос к LLM.")
        cleaned_raw = re.sub(
            r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]",
            "",
            ai_raw_reply,
            flags=re.DOTALL | re.IGNORECASE
        ).strip() or "Минутку, сейчас проверю расписание..."

        reflection_messages = [
            m for m in session_messages[:-1]
            if not (isinstance(m, dict) and str(m.get("text", "")).strip().startswith("<system_feedback>"))
        ]
        reflection_messages.append({"role": "assistant", "text": cleaned_raw})
        reflection_messages.append({"role": "user", "text": system_feedback})

        history = trim_history_by_tokens(reflection_messages)
        ai_raw_reply = call_yandex_gpt(
            YANDEX_API_KEY,
            YANDEX_FOLDER_ID,
            history,
            business_type,
            session_id=session_id,
            trace_id=trace_id,
            additional_context=additional_context
        )
        if session_messages and isinstance(session_messages[-1], dict) and session_messages[-1].get("role") == "assistant":
            session_messages[-1] = {"role": "assistant", "text": ai_raw_reply}
        else:
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
        active_store.save_session_messages(session_id, session_messages)
        order_data = extract_order_json(ai_raw_reply)
        order_data = normalize_order_keys(order_data, business_type)
        if order_data:
            update_session_state(session_id, order_data, business_type=business_type)
    return ai_raw_reply, order_data


def _reflect_llm_correction(
    session_messages: list,
    feedback_text: str,
    cleaned_reply: str,
    business_type: str,
    session_id: str,
    trace_id: str,
    additional_context: str,
    active_store
) -> tuple[str, dict, str]:
    """Выполняет цикл рефлексии: добавляет feedback, делает повторный вызов LLM и обновляет стейт."""
    reflection_messages = [
        m for m in session_messages[:-1]
        if not (isinstance(m, dict) and str(m.get("text", "")).strip().startswith("<system_feedback>"))
    ]
    reflection_messages.append({"role": "assistant", "text": cleaned_reply if cleaned_reply.strip() else "..."})
    reflection_messages.append({"role": "user", "text": feedback_text})
    history = trim_history_by_tokens(reflection_messages)
    ai_raw_reply = call_yandex_gpt(
        YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type,
        session_id=session_id, trace_id=trace_id, additional_context=additional_context
    )
    if session_messages and isinstance(session_messages[-1], dict) and session_messages[-1].get("role") == "assistant":
        session_messages[-1] = {"role": "assistant", "text": ai_raw_reply}
    else:
        session_messages.append({"role": "assistant", "text": ai_raw_reply})
    active_store.save_session_messages(session_id, session_messages)
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    if order_data:
        update_session_state(session_id, order_data, business_type=business_type)
    cleaned_reply = clean_response_text(ai_raw_reply)
    return ai_raw_reply, order_data, cleaned_reply


def _guard_hallucinated_booking(
    session_id: str,
    ai_raw_reply: str,
    order_data: dict,
    cleaned_reply: str,
    business_type: str,
    sender_phone: str,
    chat_id: str,
    client_name: str,
    session_messages: list,
    active_store,
    trace_id: str,
    additional_context: str
) -> tuple[str, dict, str]:
    """Проверяет и предотвращает галлюцинации подтверждения записи без реального [ORDER_JSON]."""
    sess_phone = resolve_real_phone(
        sender_phone=sender_phone,
        chat_id=chat_id,
        client_name=client_name,
        store=active_store,
        session_id=session_id
    )
    if not sess_phone or not is_valid_phone(sess_phone):
        logger.warning(f"[DialogEngine] Сессия {session_id}. Обнаружено преждевременное подтверждение без телефона: '{cleaned_reply[:70]}...'. Рефлексия LLM.")
        fb_text = "<system_feedback>Внимание: Вы сообщили клиенту о записи/оформлении заказа ('записал вас'/'ждем вас'/'ждите доставку'), но контактный номер телефона клиента не получен и блок [ORDER_JSON] не сформирован! Запись НЕ создана. Пожалуйста, НЕ подтверждайте запись, а вежливо уточните у клиента его контактный номер телефона для завершения оформления.</system_feedback>"
    else:
        logger.warning(f"[DialogEngine] Сессия {session_id}. Обнаружено подтверждение заказа/доставки без блока [ORDER_JSON] при известном телефоне '{sess_phone}'. Рефлексия LLM.")
        fb_text = f"<system_feedback>Внимание: Вы подтвердили клиенту запись или доставку заказа ('{cleaned_reply[:60]}...'), но забыли прикрепить блок [ORDER_JSON] в конце ответа! Телефон клиента: {sess_phone}. Заказ/запись НЕ создана в CRM. Пожалуйста, подтвердите заказ клиенту и ОБЯЗАТЕЛЬНО прикрепите в конце блок [ORDER_JSON] с полями: client_name, phone (укажите {sess_phone}), service (наименование товара/услуги), booking_time (согласованная дата и время), address (адрес доставки или самовывоз).</system_feedback>"

    return _reflect_llm_correction(
        session_messages=session_messages, feedback_text=fb_text, cleaned_reply=cleaned_reply,
        business_type=business_type, session_id=session_id, trace_id=trace_id,
        additional_context=additional_context, active_store=active_store
    )


def _guard_booking_horizon_and_past(
    session_id: str,
    user_message: str,
    ai_raw_reply: str,
    order_data: dict,
    cleaned_reply: str,
    business_type: str,
    session_messages: list,
    active_store,
    trace_id: str,
    additional_context: str
) -> tuple[str, dict, str]:
    """Проверяет прошедшие даты и горизонт бронирования."""
    max_horizon_days, horizon_desc = get_booking_horizon_info(business_type)
    is_invalid_date, date_reason, matched_date_phrase = detect_past_or_invalid_date_in_text(
        user_message,
        max_days_ahead=max_horizon_days,
        business_type=business_type
    )
    if not (is_invalid_date and matched_date_phrase):
        return ai_raw_reply, order_data, cleaned_reply

    reply_lower = cleaned_reply.lower()
    is_bot_aware = any(kw in reply_lower for kw in ("прошл", "уже", "сегодня", "на год вперед", "ближайш", "горизонт", "не ведет"))
    if is_bot_aware:
        return ai_raw_reply, order_data, cleaned_reply

    logger.warning(f"[DialogEngine] Сессия {session_id}. Клиент запросил невалидную дату '{matched_date_phrase}' ({date_reason}), а ИИ согласился. Рефлексия LLM.")
    today_dt = get_msk_now().date()
    months_ru = {1: "января", 2: "февраля", 3: "марта", 4: "апреля", 5: "мая", 6: "июня", 7: "июля", 8: "августа", 9: "сентября", 10: "октября", 11: "ноября", 12: "декабря"}
    today_str = f"{today_dt.day} {months_ru.get(today_dt.month, '')}"
    if date_reason == "past":
        fb_text = f"<system_feedback>Внимание: Клиент попросил записать его на дату, которая уже прошла ({matched_date_phrase}, сегодня {today_str}). Запись на прошедшие даты и на год вперед не ведется! Категорически запрещено соглашаться на эту дату или подтверждать запись. Пожалуйста, вежливо объясните клиенту, что {matched_date_phrase} уже прошло, и предложите записаться на актуальные ближайшие свободные дни и время.</system_feedback>"
    else:
        fb_text = f"<system_feedback>Внимание: Клиент попросил записать его на дату слишком далеко в будущем ({matched_date_phrase}). Запись на год вперед не ведется (горизонт записи — до {horizon_desc}). Пожалуйста, вежливо объясните это клиенту и предложите выбрать дату в пределах допустимого горизонта.</system_feedback>"

    return _reflect_llm_correction(
        session_messages=session_messages, feedback_text=fb_text, cleaned_reply=cleaned_reply,
        business_type=business_type, session_id=session_id, trace_id=trace_id,
        additional_context=additional_context, active_store=active_store
    )


def _apply_dialog_guardrails(
    session_id: str,
    user_message: str,
    ai_raw_reply: str,
    order_data: dict,
    cleaned_reply: str,
    business_type: str,
    sender_phone: str,
    chat_id: str,
    client_name: str,
    session_messages: list,
    active_store,
    trace_id: str,
    additional_context: str,
    is_unpause_trigger: bool = False,
) -> tuple[str, dict, str]:
    """Применяет гарды: валидацию заказа, защиту от галлюцинаций брони и контроль дат."""
    # Восстановление телефона из метаданных сессии/канала
    if order_data:
        raw_order_phone = order_data.get("phone", "")
        if not is_valid_phone(raw_order_phone) or is_dummy_phone(raw_order_phone):
            found_phone = resolve_real_phone(
                order_phone=raw_order_phone, sender_phone=sender_phone, chat_id=chat_id,
                client_name=client_name or order_data.get("client_name"),
                store=active_store, session_id=session_id
            )
            order_data["phone"] = found_phone if (found_phone and is_valid_phone(found_phone)) else ""
            update_session_state(session_id, order_data, business_type=business_type)

    # Защита воскресенья (для косметологии без предварительного одобрения мастера запись на воскресенье не ставится автономно)
    if order_data and not is_unpause_trigger and (business_type or "gladkaya").lower().strip() in ("gladkaya", "salon", "cosmetology"):
        from services.slots_service import _is_non_blocking_retail_delivery
        is_retail = _is_non_blocking_retail_delivery({
            "service_name": order_data.get("service") or "",
            "notes": f"{order_data.get('address') or ''} {order_data.get('delivery_type') or ''}",
        })
        if not is_retail:
            cur_st = (active_store.get_session_state(session_id) or {}) if active_store else {}
            has_op_approval = bool(cur_st.get("last_operator_message_time"))
            b_time_str = str(order_data.get("booking_time") or order_data.get("appointment_time") or "")
            res_sunday = resolve_date_from_trial_time(b_time_str)
            if res_sunday and not has_op_approval:
                try:
                    if datetime.strptime(res_sunday, "%Y-%m-%d").weekday() == 6:
                        logger.warning(f"[DialogEngine] Сессия {session_id}. Попытка автономной записи на воскресенье ({res_sunday}) без согласования с мастером.")
                        ai_raw_reply, order_data, cleaned_reply = _reflect_llm_correction(
                            session_messages=session_messages,
                            feedback_text=(
                                "<system_feedback>ВНИМАНИЕ! Выбранная дата приходится на ВОСКРЕСЕНЬЕ. "
                                "Воскресенье НЕ выходной, но запись ведётся строго по индивидуальному согласованию со специалистом Татьяной! "
                                "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО самостоятельно выводить тег [ORDER_JSON] на воскресенье! "
                                "Вежливо сообщите клиенту, что уточните у Татьяны возможность приёма в воскресенье, и добавьте [TRANSFER_TO_HUMAN].</system_feedback>"
                            ),
                            cleaned_reply=cleaned_reply, business_type=business_type, session_id=session_id,
                            trace_id=trace_id, additional_context=additional_context, active_store=active_store
                        )
                except Exception:
                    pass

    # Валидация полей заказа
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if not is_valid:
            logger.warning(f"[DialogEngine] Сессия {session_id}. Валидация провалена: {err_msg}. Рефлексия LLM.")
            ai_raw_reply, order_data, cleaned_reply = _reflect_llm_correction(
                session_messages=session_messages,
                feedback_text=f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON] и не пишите 'записал вас'! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>",
                cleaned_reply=cleaned_reply, business_type=business_type, session_id=session_id,
                trace_id=trace_id, additional_context=additional_context, active_store=active_store
            )

    # Ложное подтверждение бронирования (Hallucinated Confirmation Guardrail)
    reply_lower = cleaned_reply.lower()
    user_lower = (user_message or "").lower()
    is_verbal_handover = (not order_data) and any(re.search(p, reply_lower) for p in _VERBAL_HANDOVER_PATTERNS)
    is_llm_handover = bool(re.search(r"\\*\[\\*TRANSFER\\*[-_]\\*TO\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]", ai_raw_reply, re.IGNORECASE))
    should_handover = is_llm_handover or is_verbal_handover
    already_booked = any("[ORDER_JSON]" in m.get("text", "") for m in session_messages[:-1] if isinstance(m, dict))
    is_reschedule_or_new_request = (
        any(kw in reply_lower for kw in ("перенес", "перенёс", "переношу", "переписал", "перезаписал"))
        or any(kw in user_lower for kw in ("запиш", "записат", "перенес", "перезапи", "поменя", "другое время", "оформ", "достав", "заказат", "купит"))
    )

    if (not order_data) and is_hallucinated_booking_confirmation(cleaned_reply) and not should_handover and (not already_booked or is_reschedule_or_new_request):
        ai_raw_reply, order_data, cleaned_reply = _guard_hallucinated_booking(
            session_id, ai_raw_reply, order_data, cleaned_reply, business_type,
            sender_phone, chat_id, client_name, session_messages, active_store, trace_id, additional_context
        )
        # КРИТИЧЕСКИ ВАЖНО: если рефлексия дописала новый [ORDER_JSON], обязательно проверяем свободен ли слот!
        if order_data:
            order_data = _normalize_and_enrich_order(order_data, session_messages, business_type, session_id)
            agent_obj = agent_manager.get_agent(business_type)
            ai_raw_reply, order_data = _check_slot_with_reflection(
                session_id, ai_raw_reply, order_data, business_type, agent_obj,
                session_messages, active_store, trace_id, additional_context
            )
            cleaned_reply = clean_response_text(ai_raw_reply)

    # Помечаем явный перенос записи, чтобы _sync_order_to_booking гарантированно обновил существующую бронь
    if order_data and (
        any(kw in user_lower for kw in ("перенес", "перенос", "перезапи", "поменять время", "сместить запись"))
        or any(kw in reply_lower for kw in ("перенес", "перенёс", "переношу", "переписал", "перезаписал"))
    ):
        order_data["is_reschedule"] = True

    # Проверка прошедших дат и горизонта бронирования
    ai_raw_reply, order_data, cleaned_reply = _guard_booking_horizon_and_past(
        session_id, user_message, ai_raw_reply, order_data, cleaned_reply, business_type,
        session_messages, active_store, trace_id, additional_context
    )

    # Финальная проверка косметологических протоколов (барьер, беременность, подготовка к жёлтому пилингу)
    if not is_unpause_trigger and not str(user_message).startswith("<system_feedback>"):
        from core.adk_callbacks import evaluate_cosmetology_safety
        passed, _, critique, safe_override = evaluate_cosmetology_safety(
            response_text=ai_raw_reply,
            history=session_messages,
            user_query=user_message,
            business_type=business_type,
        )
        if not passed and safe_override:
            logger.warning(f"[DialogEngine] Сессия {session_id}. Финальный гард перехватил ответ ({critique}).")
            ai_raw_reply = safe_override
            order_data = {}
            cleaned_reply = clean_response_text(safe_override)
            if session_messages and isinstance(session_messages[-1], dict) and session_messages[-1].get("role") == "assistant":
                session_messages[-1]["text"] = cleaned_reply
                active_store.save_session_messages(session_id, session_messages)

    return ai_raw_reply, order_data, cleaned_reply


def _handle_verbal_handover_notifications(
    session_id: str,
    user_message: str,
    ai_raw_reply: str,
    cleaned_reply: str,
    business_type: str,
    channel: str,
    chat_id: str,
    sender_phone: str,
    client_name: str,
    session_state: dict,
    active_store
) -> bool:
    """Определяет эскалацию на человека из ответа LLM и шлёт алерт в Telegram."""
    is_llm_handover = bool(re.search(r"\\*\[\\*TRANSFER\\*[-_]\\*TO\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]", ai_raw_reply, re.IGNORECASE))
    reply_lower = cleaned_reply.lower()
    has_order_tag = "[ORDER_JSON]" in ai_raw_reply.upper()
    is_verbal_handover = (not has_order_tag) and any(re.search(p, reply_lower) for p in _VERBAL_HANDOVER_PATTERNS)
    is_price_clarification = is_verbal_handover and any(kw in reply_lower for kw in ("цен", "стоимост", "налич", "крем", "товар", "средств", "состав"))
    should_handover = is_llm_handover or is_verbal_handover

    if should_handover:
        logger.info(f"[DialogEngine] Сессия {session_id}. Обнаружена передача человеку. Переводим сессию на паузу.")
        session_state["ai_paused"] = True
        session_state["session_active"] = True
        session_state["last_paused_notify_time"] = time.time()
        active_store.save_session_state(session_id, session_state)

        disp_phone = format_display_phone(sender_phone, chat_id)
        disp_name = client_name or session_state.get("name") or session_state.get("client_name") or "Клиент"
        cb_data = get_unpause_callback_data(channel, chat_id)

        # Генерация умной AI-выжимки сути диалога через DeepSeek
        summary_text = ""
        recent_context = ""
        try:
            from services.dialog_summary_service import generate_handover_summary_deepseek
            hist_msgs = active_store.get_session_messages(session_id) or []
            summary_text, recent_context = generate_handover_summary_deepseek(
                history=hist_msgs,
                user_message=user_message,
                ai_reply=cleaned_reply,
                client_name=disp_name,
                business_type=business_type,
            )
        except Exception as e_sum:
            logger.warning(f"[DialogEngine] Не удалось сгенерировать выжимку DeepSeek: {e_sum}")

        summary_block = f"📋 <b>Суть обращения (DeepSeek):</b>\n{summary_text}\n\n" if summary_text else ""
        context_block = f"📜 <b>Контекст диалога:</b>\n{recent_context}\n\n" if recent_context else ""

        from llm import clean_response_text
        clean_user_req = clean_response_text(user_message).strip()

        if is_price_clarification:
            notify_text = (
                f"🔔 <b>ВНИМАНИЕ! Требуется связаться с клиентом для уточнения цены / наличия товара ({channel.upper()})!</b>\n\n"
                f"👤 <b>Клиент:</b> {disp_name}\n"
                f"📞 <b>Контакты:</b> {disp_phone}\n\n"
                f"{summary_block}"
                f"{context_block}"
                f"💬 <b>Запрос клиента:</b> \"{clean_user_req}\"\n"
                f"📝 <b>Задача мастеру:</b> Связаться с клиентом для уточнения точной цены/наличия товара к визиту.\n\n"
                f"ℹ️ <i>ИИ приостановил автоответы. Подключитесь к диалогу вручную.</i>"
            )
        else:
            notify_text = (
                f"🔔 <b>ВНИМАНИЕ! ИИ передал диалог администратору ({channel.upper()})!</b>\n\n"
                f"👤 <b>Клиент:</b> {disp_name}\n"
                f"📞 <b>Контакты:</b> {disp_phone}\n\n"
                f"{summary_block}"
                f"{context_block}"
                f"💬 <b>Запрос клиента:</b> \"{clean_user_req}\"\n\n"
                f"ℹ️ <i>ИИ приостановил автоответы. Подключитесь к диалогу вручную.</i>"
            )

        reply_markup = {"inline_keyboard": [[{"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}]]}
        try:
            notify_admins_telegram(text=notify_text, business_type=business_type, reply_markup=reply_markup)
        except Exception as tg_err:
            logger.error(f"[DialogEngine] Ошибка отправки уведомления о handover в Telegram: {tg_err}")
    return should_handover


def _apply_order_and_cancel_tools(
    session_id: str,
    ai_raw_reply: str,
    order_data: dict,
    cleaned_reply: str,
    business_type: str,
    sender_phone: str,
    chat_id: str,
    client_name: str,
    session_state: dict,
    active_store
) -> tuple[bool, str]:
    """Выполняет отмену записи или создание лида/заказа в CRM через ADK Tool Dispatcher."""
    cancel_data = extract_cancel_json(ai_raw_reply)
    if cancel_data:
        logger.info(f"[DialogEngine] Сессия {session_id}. Отмена записи от ИИ: {cancel_data}")
        resolved_cancel_phone = (
            cancel_data.get("phone") or
            sender_phone or
            (order_data.get("phone") if order_data else None) or
            session_state.get("real_phone") or
            session_state.get("phone") or
            resolve_real_phone(
                order_phone=cancel_data.get("phone"),
                sender_phone=sender_phone,
                chat_id=chat_id,
                client_name=client_name or cancel_data.get("client_name"),
                store=active_store,
                session_id=session_id
            )
        )
        resolved_client_name = (
            cancel_data.get("client_name") or
            client_name or
            session_state.get("client_name") or
            session_state.get("name") or
            "Клиент"
        )
        from core.tools import execute_tool_call
        execute_tool_call("cancel_appointment", {
            "phone": resolved_cancel_phone or "",
            "client_name": resolved_client_name,
            "booking_time": cancel_data.get("booking_time", ""),
            "business_type": business_type,
            "reason": cancel_data.get("reason", "Отмена по запросу клиента"),
            "confirmed": True
        }, session_id=session_id, business_type=business_type)
        # Если сама структура [ORDER_JSON] имела action=cancel / status=cancelled — НЕ создаем заказ заново!
        if order_data and isinstance(order_data, dict):
            act_low = str(order_data.get("action", "")).lower()
            st_low = str(order_data.get("status", "")).lower()
            if act_low in ("cancel", "cancelled", "отмена", "отменить") or st_low in ("cancelled", "отменен", "отменено"):
                order_data = {}

    order_created = False
    if order_data:
        is_valid, _ = validate_order_data(order_data, business_type)
        if is_valid:
            logger.info(f"[DialogEngine] Сессия {session_id}. Валидный заказ: {order_data}. Отправка в CRM через ADK...")
            from core.tools import execute_tool_call
            srv_name_lower = str(order_data.get("service", "")).lower()
            is_proc = any(kw in srv_name_lower for kw in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "разбор", "урок", "стрижк", "массаж", "прием"))
            biz_check = (business_type or "gladkaya").lower().strip()
            is_cosmetic = (
                not is_proc and
                biz_check not in ("it_school", "school", "cyberschool", "new_generation") and (
                    "items" in order_data and any(kw in srv_name_lower for kw in ("крем", "сыворотк", "бальзам", "шампунь", "маск", "тоник", "лосьон", "флюид", "ute", "myrica", "virgin", "aiva", "celimax", "sesderma", "angio", "bioderma", "доставка", "покупк", "товар")) or
                    any(kw in srv_name_lower for kw in ("крем", "сыворотк", "бальзам", "шампунь", "маск", "тоник", "лосьон", "флюид", "ute", "myrica", "virgin", "aiva", "celimax", "sesderma", "angio", "bioderma", "доставка", "покупк", "товар"))
                )
            )
            tool_name = "create_cosmetic_order" if is_cosmetic else "book_cabinet_appointment"
            crm_result = execute_tool_call(tool_name, order_data, session_id=session_id, business_type=business_type)

            if crm_result.get("result") == "success" or crm_result.get("status") == "success":
                order_created = True
                logger.info(f"[DialogEngine] Сессия {session_id}. Запись успешно создана в CRM через ADK Tool '{tool_name}'!")
                if session_state.pop("checked_date", None) is not None or session_state.pop("checked_time", None) is not None:
                    active_store.save_session_state(session_id, session_state)

                from core.tenant import resolve_business_type
                biz_slug = resolve_business_type(business_type=business_type)
                if biz_slug not in ("it_school", "school") and not is_cosmetic:
                    srv_str = str(order_data.get("service", "")).lower()
                    rep_low = cleaned_reply.lower()

                    # Динамически определяем физический адрес кабинета из БД активного тенанта
                    from core.tenant import get_tenant_cabinet_address
                    cabinet_address = get_tenant_cabinet_address(biz_slug)
                    try:
                        u = active_store.get_user_by_id(1)
                        if not u:
                            all_u = active_store.get_all_users()
                            if all_u:
                                u = all_u[0]
                        if u and (u.get("salon_address") or "").strip():
                            cabinet_address = u.get("salon_address").strip()
                    except Exception as e:
                        logger.debug(f"[DialogEngine] Ошибка получения salon_address: {e}")

                    addr_keyword = cabinet_address.lower().split(",")[0].strip() if cabinet_address and cabinet_address != "Кабинет" else ""
                    keywords_to_check = ["памятк", "рекомендац", "макияж", "скраб", "кислот"]
                    if addr_keyword and len(addr_keyword) > 3:
                        keywords_to_check.append(addr_keyword)

                    if not any(kw in rep_low for kw in keywords_to_check):
                        if any(kw in srv_str for kw in ("чистк", "комбинированн")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: в день процедуры не наносите плотный макияж, за 2–3 дня воздержитесь от скрабов и кислот. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("желт", "жёлт", "ретино")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: за 4–5 дней до процедуры отмените средства с ретинолом и кислотами. После пилинга обязательна защита SPF 50. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("пилинг", "карбокси", "biorepeel", "prx")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: за 2–3 дня исключите кислоты, скрабы и активы. После процедуры потребуется SPF-защита. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("консультац", "диагностик", "разбор")):
                            cleaned_reply += f"\n\n💡 Памятка: можете взять с собой фото баночек вашего текущего домашнего ухода. Ждём вас в кабинете: {cabinet_address}! ✨"
                        else:
                            cleaned_reply += f"\n\nЖдём вас по адресу: {cabinet_address}! ✨"

                # 152-ФЗ: Гарантированная правовая сноска на согласие на обработку персональных данных
                legal_url = f"https://aidaplatform.ru/legal/{biz_slug}" if biz_slug and biz_slug != "gladkaya" else "https://aidaplatform.ru/legal"
                rep_low = cleaned_reply.lower()
                has_pdn_notice = any(kw in rep_low for kw in ("согласие на обработку", "обработку персональных данных", "персональных данных", "152-фз"))
                if not has_pdn_notice:
                    if "условия записи:" in rep_low:
                        cleaned_reply = re.sub(
                            r"📄?\s*Условия записи:\s*https?://\S+",
                            f"📄 Записываясь, вы даёте согласие на обработку персональных данных: {legal_url}",
                            cleaned_reply,
                            flags=re.IGNORECASE
                        )
                    else:
                        consent_action = "Оформляя заказ" if is_cosmetic else "Записываясь"
                        cleaned_reply += f"\n\n📄 {consent_action}, вы даёте согласие на обработку персональных данных: {legal_url}"
            else:
                # Если инструмент CRM заблокировал создание записи (например, конфликт слота или телефона),
                # ни в коем случае не отправляем клиенту ложное утверждение об успешной записи!
                err_detail = clean_response_text(str(crm_result.get("message") or ""))
                logger.warning(f"[DialogEngine] Сессия {session_id}. Запись отклонена ADK Tool '{tool_name}': {err_detail}")
                if is_hallucinated_booking_confirmation(cleaned_reply):
                    cleaned_reply = (
                        err_detail
                        if err_detail and "system_feedback" not in err_detail.lower()
                        else "К сожалению, выбранное время только что оказалось занято или требует уточнения контактных данных. Подскажите, какое другое время вам подойдёт?"
                    )

    return order_created, cleaned_reply


def _init_turn_phone_and_logging(
    session_id: str,
    user_message: str,
    business_type: str,
    channel: str,
    chat_id: str,
    sender_phone: str,
    client_name: str,
    session_state: dict,
    active_store
) -> str:
    """Определяет валидный телефон и логирует входящее сообщение пользователя."""
    disp_name = client_name or session_state.get("name") or session_state.get("client_name") or ""
    clean_chat_phone = chat_id.split("@")[0] if (chat_id and "@" in str(chat_id) and str(chat_id).endswith("@c.us")) else ""
    authoritative_chat_phone = (
        normalize_phone(clean_chat_phone)
        if clean_chat_phone and is_valid_phone(clean_chat_phone) and not is_dummy_phone(clean_chat_phone)
        else ""
    )

    if authoritative_chat_phone and (not sender_phone or normalize_phone(sender_phone) != authoritative_chat_phone):
        sender_phone = authoritative_chat_phone

    if not sender_phone or not is_valid_phone(sender_phone):
        resolved_phone = resolve_real_phone(
            order_phone=None if str(chat_id).endswith("@lid") else (session_state.get("phone") or session_state.get("client_phone") or session_state.get("real_phone")),
            sender_phone=sender_phone,
            chat_id=chat_id,
            client_name=disp_name or client_name,
            store=active_store,
            session_id=session_id
        )
        if resolved_phone and is_valid_phone(resolved_phone):
            sender_phone = resolved_phone

    if sender_phone and is_valid_phone(sender_phone):
        norm_sp = normalize_phone(sender_phone)
        if (
            session_state.get("real_phone") != norm_sp
            or session_state.get("phone") != norm_sp
            or session_state.get("client_phone") != norm_sp
        ):
            session_state["phone"] = norm_sp
            session_state["client_phone"] = norm_sp
            session_state["real_phone"] = norm_sp
            active_store.save_session_state(session_id, session_state)

    if user_message and not user_message.startswith("<system_feedback>"):
        active_store.log_dialog_message(
            session_id=session_id,
            role="user",
            text=user_message,
            client_phone=sender_phone or "",
            channel=channel or "unknown",
            business_type=business_type or "general"
        )
    return sender_phone


def _finalize_turn_and_journey(
    session_id: str,
    user_message: str,
    cleaned_reply: str,
    business_type: str,
    channel: str,
    sender_phone: str,
    order_data: dict,
    order_created: bool,
    should_handover: bool,
    session_messages: list,
    active_store
) -> DialogResult:
    """Сохраняет финальное сообщение ассистента в историю и логирует событие Customer Journey."""
    if cleaned_reply and (not session_messages or session_messages[-1].get("text") != cleaned_reply):
        session_messages.append({"role": "assistant", "text": cleaned_reply})
        active_store.save_session_messages(session_id, session_messages)

    if cleaned_reply and cleaned_reply.strip():
        active_store.log_dialog_message(
            session_id=session_id,
            role="assistant",
            text=cleaned_reply,
            client_phone=sender_phone or "",
            channel=channel or "unknown",
            business_type=business_type or "general"
        )

    track_journey_event(
        store=active_store,
        session_id=session_id,
        user_message=user_message,
        assistant_reply=cleaned_reply,
        business_type=business_type,
        client_phone=sender_phone or (order_data.get("phone") if order_data else ""),
        order_data=order_data,
        order_created=order_created,
        is_handover=should_handover,
        is_paused=should_handover
    )

    return DialogResult(
        reply_text=cleaned_reply,
        order_created=order_created,
        order_data=order_data or {},
        is_paused=should_handover,
        is_handover=should_handover,
        status="handover" if should_handover else "ok"
    )


def _invoke_llm_and_slots(
    session_id: str,
    user_message: str,
    business_type: str,
    channel: str,
    trace_id: str,
    additional_context: str,
    active_store
) -> tuple[str, list, bool]:
    """Подготавливает историю, вызывает LLM и обрабатывает запрос слотов. Возвращает (ai_raw_reply, session_messages, is_error)."""
    session_messages = active_store.get_session_messages(session_id)
    if user_message:
        if not user_message.strip().startswith("<system_feedback>"):
            session_messages.append({"role": "user", "text": sanitize_user_input(user_message)})
            active_store.save_session_messages(session_id, session_messages)

    session_state = active_store.get_session_state(session_id) or {}
    reset_idx = int(session_state.get("broadcast_reset_index") or 0)
    visible_messages = session_messages[reset_idx:] if 0 < reset_idx < len(session_messages) else session_messages

    clean_history_messages = []
    for m in visible_messages:
        if not isinstance(m, dict):
            continue
        raw_t = str(m.get("text", ""))
        if raw_t.strip().startswith("<system_feedback>"):
            continue
        if m.get("role") == "assistant" and ("ORDER_JSON" in raw_t.upper() or "CANCEL_JSON" in raw_t.upper()):
            raw_t = re.sub(r"\[/?(?:ORDER|CANCEL)[-_]JSON\].*?\[/(?:ORDER|CANCEL)[-_]JSON\]", "", raw_t, flags=re.DOTALL | re.IGNORECASE).strip()
        clean_history_messages.append({**m, "text": raw_t})

    # Если текущий ход вызван служебной инструкцией (<system_feedback>), передаем ее в LLM как user message
    if user_message and user_message.strip().startswith("<system_feedback>"):
        fb_content = user_message.strip()
        clean_fb = re.sub(r"<\/?system_feedback>", "", fb_content).strip()
        clean_history_messages.append({"role": "user", "text": f"[Инструкция управления]: {clean_fb}"})

    history = trim_history_by_tokens(clean_history_messages)
    logger.info(f"[DialogEngine] ({business_type}/{channel}) Сессия {session_id}. Запрос к LLM: {user_message}")

    ai_raw_reply = call_yandex_gpt(
        YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type,
        session_id=session_id, trace_id=trace_id, additional_context=additional_context
    )
    logger.info(f"[DialogEngine] ({business_type}/{channel}) Сессия {session_id}. Ответ LLM: {ai_raw_reply}")

    if is_llm_error_response(ai_raw_reply):
        if session_messages:
            session_messages.pop()
            active_store.save_session_messages(session_id, session_messages)
        return "", session_messages, True

    ai_raw_reply = check_and_process_slot_request(
        session_id, ai_raw_reply, business_type,
        trace_id=trace_id, additional_context=additional_context
    )
    session_messages = active_store.get_session_messages(session_id)
    return ai_raw_reply, session_messages, False


@observe(name="process-dialog-turn")
async def process_dialog_turn(
    session_id: str,
    user_message: str,
    business_type: str,
    channel: str = "web",
    chat_id: str = "",
    sender_phone: str = "",
    client_name: str = "",
    is_unpause_trigger: bool = False,
    trace_id: str = None
) -> DialogResult:
    """
    Единый диалоговый движок (Unified Dialog Engine) с по-сессионной сериализацией:
    защищает историю и расписание от гонок, когда клиент присылает 2–3 сообщения подряд.
    """
    sess_lock = _get_session_lock(session_id)
    cancel_ev = threading.Event()
    ticket = None
    acquired = sess_lock.try_lock_nowait()
    try:
        if not acquired:
            ticket = sess_lock.reserve()
            acquired = await asyncio.to_thread(sess_lock.acquire_ticket, ticket, cancel_ev)
        if not acquired:
            return DialogResult(status="ignored")
        return await _process_dialog_turn_locked(
            session_id=session_id,
            user_message=user_message,
            business_type=business_type,
            channel=channel,
            chat_id=chat_id,
            sender_phone=sender_phone,
            client_name=client_name,
            is_unpause_trigger=is_unpause_trigger,
            trace_id=trace_id,
        )
    except BaseException:
        cancel_ev.set()
        if not acquired and ticket is not None:
            sess_lock.cancel_ticket(ticket)
        raise
    finally:
        cancel_ev.set()
        if acquired:
            sess_lock.release()


async def _process_dialog_turn_locked(
    session_id: str,
    user_message: str,
    business_type: str,
    channel: str = "web",
    chat_id: str = "",
    sender_phone: str = "",
    client_name: str = "",
    is_unpause_trigger: bool = False,
    trace_id: str = None
) -> DialogResult:
    """Внутренняя реализация хода диалога под блокировкой сессии."""
    if not trace_id:
        trace_id = uuid.uuid4().hex

    with propagate_attributes(session_id=session_id, metadata={"business_type": business_type, "channel": channel}):
        agent = agent_manager.get_agent(business_type)
        active_store = get_store(business_type)
        session_state = active_store.get_session_state(session_id)

        # Определение валидного телефона и логирование входящего запроса
        sender_phone = _init_turn_phone_and_logging(
            session_id, user_message, business_type, channel, chat_id,
            sender_phone, client_name, session_state, active_store
        )

        # 0. Проверка запроса на отписку («стоп»)
        if not is_unpause_trigger and not user_message.startswith("<system_feedback>"):
            from services.campaign_manager import is_opt_out_message, mark_client_opted_out
            if is_opt_out_message(user_message):
                was_paused = bool(session_state.get("ai_paused"))
                mark_client_opted_out(active_store, phone=sender_phone, session_id=session_id, reason="стоп")
                logger.info(f"[DialogEngine] Клиент {sender_phone or session_id} отписан по ключевому слову «стоп».")
                session_messages = active_store.get_session_messages(session_id)
                sanitized_text = sanitize_user_input(user_message)
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if not (user_msgs and user_msgs[-1] == sanitized_text):
                    session_messages.append({"role": "user", "text": sanitized_text})
                if was_paused:
                    active_store.save_session_messages(session_id, session_messages)
                    return DialogResult(is_paused=True, status="paused")
                opt_out_reply = "Понял вас, отписал от рассылок и больше не буду беспокоить. Хорошего дня!"
                session_messages.append({"role": "assistant", "text": opt_out_reply})
                active_store.save_session_messages(session_id, session_messages)
                return DialogResult(reply_text=opt_out_reply, status="opted_out")

        # 1. Проверка паузы ИИ
        if session_state.get("ai_paused") and not is_unpause_trigger:
            logger.info(f"[DialogEngine] Сессия {session_id} на паузе (ИИ отключен).")
            session_messages = active_store.get_session_messages(session_id)
            sanitized_text = sanitize_user_input(user_message)
            user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
            is_new_paused_msg = bool(sanitized_text) and not (user_msgs and user_msgs[-1] == sanitized_text)
            if is_new_paused_msg:
                session_messages.append({"role": "user", "text": sanitized_text})
                active_store.save_session_messages(session_id, session_messages)
                if not sanitized_text.startswith("<system_feedback>"):
                    disp_name = client_name or session_state.get("name") or session_state.get("client_name") or "Клиент"
                    disp_phone = format_display_phone(sender_phone, chat_id)
                    cb_data = get_unpause_callback_data(channel, chat_id)
                    try:
                        notify_admins_telegram(
                            text=(
                                f"💬 <b>Новое сообщение от клиента (ИИ на паузе, {channel.upper()}):</b>\n\n"
                                f"👤 <b>Клиент:</b> {disp_name}\n"
                                f"📞 <b>Контакты:</b> {disp_phone}\n"
                                f"✉️ <b>Сообщение:</b> \"{sanitized_text}\""
                            ),
                            business_type=business_type,
                            reply_markup={"inline_keyboard": [[{"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}]]},
                        )
                    except Exception as tg_err:
                        logger.error(f"[DialogEngine] Ошибка пересылки сообщения в паузе в Telegram: {tg_err}")

                    eta_re = re.search(
                        r"(?:в\s+течени\w+\s+(?:какого|скольк\w+)\s+времени|когда\s+(?:ждать|ответит|будет)|долго\s+ли\s+ждать|сколько\s+ждать)",
                        sanitized_text,
                        re.IGNORECASE,
                    )
                    if eta_re and not session_state.get("pause_eta_replied") and not session_state.get("unsubscribed"):
                        session_state["pause_eta_replied"] = True
                        active_store.save_session_state(session_id, session_state)
                        master_dat = "Татьяне" if business_type == "gladkaya" else ("Ольге" if business_type == "forma" else "мастеру")
                        eta_reply = f"Ваш запрос уже передан {master_dat} — специалист ответит вам лично, как только освободится в рабочие часы. ✨"
                        session_messages.append({"role": "assistant", "text": eta_reply})
                        active_store.save_session_messages(session_id, session_messages)
                        return DialogResult(reply_text=eta_reply, is_paused=True, status="paused_ack")
            return DialogResult(is_paused=True, status="paused")

        # 1.5 Фильтр автоматических бизнес-приветствий / автоответчиков
        if not is_unpause_trigger and not user_message.startswith("<system_feedback>") and is_business_autoresponder(user_message):
            logger.info(f"[DialogEngine] Сессия {session_id}. Обнаружен бизнес-автоответчик — игнорируем без ответа.")
            session_state["last_autoresponder_ignored_at"] = time.time()
            active_store.save_session_state(session_id, session_state)
            return DialogResult(reply_text="", status="ignored")

        # 2. Проверка запроса человека (Human Handover)
        if not is_unpause_trigger and not user_message.startswith("<system_feedback>") and is_human_handover_requested(user_message):
            return _handle_human_handover(
                session_id=session_id, user_message=user_message, business_type=business_type,
                channel=channel, chat_id=chat_id, sender_phone=sender_phone,
                client_name=client_name, active_store=active_store, session_state=session_state
            )

        # 3. Формирование контекста
        additional_context, sender_phone, client_name = _assemble_turn_context(
            session_id=session_id, user_message=user_message, business_type=business_type,
            agent=agent, active_store=active_store, session_state=session_state,
            sender_phone=sender_phone, client_name=client_name
        )

        # 4. Вызов LLM и обработка слотов (Non-blocking Async I/O в пуле потоков)
        ai_raw_reply, session_messages, is_err = await asyncio.to_thread(
            _invoke_llm_and_slots,
            session_id=session_id, user_message=user_message, business_type=business_type,
            channel=channel, trace_id=trace_id, additional_context=additional_context,
            active_store=active_store
        )
        if is_err:
            return DialogResult(
                reply_text="Извините, сервис ассистента временно недоступен. Пожалуйста, попробуйте написать позже.",
                status="error"
            )

        # 5. Извлечение данных заказа
        order_data = extract_order_json(ai_raw_reply)
        order_data = normalize_order_keys(order_data, business_type)
        if order_data:
            order_data = _normalize_and_enrich_order(order_data, session_messages, business_type, session_id)

        # 6. Проверка доступности слота (с неблокирующей рефлексией при коллизиях)
        ai_raw_reply, order_data = await asyncio.to_thread(
            _check_slot_with_reflection,
            session_id, ai_raw_reply, order_data, business_type, agent,
            session_messages, active_store, trace_id, additional_context
        )

        # 7. Валидация заказа и гарды (с неблокирующей рефлексией при нарушении правил)
        cleaned_reply = clean_response_text(ai_raw_reply)
        if is_unpause_trigger:
            cleaned_reply = re.sub(
                r"^\s*(?:Здравствуйте|Добрый\s+(?:день|вечер|утр[оа])|Приветствую|Доброго\s+времени\s+суток)[\s!.,🌸✨]*",
                "",
                cleaned_reply,
                flags=re.IGNORECASE,
            ).strip()
            if cleaned_reply and cleaned_reply[0].islower():
                cleaned_reply = cleaned_reply[0].upper() + cleaned_reply[1:]
        ai_raw_reply, order_data, cleaned_reply = await asyncio.to_thread(
            _apply_dialog_guardrails,
            session_id=session_id, user_message=user_message, ai_raw_reply=ai_raw_reply,
            order_data=order_data, cleaned_reply=cleaned_reply, business_type=business_type,
            sender_phone=sender_phone, chat_id=chat_id, client_name=client_name,
            session_messages=session_messages, active_store=active_store,
            trace_id=trace_id, additional_context=additional_context,
            is_unpause_trigger=is_unpause_trigger,
        )

        # 8. Проверка эскалации на человека от LLM (никогда не переводим в паузу на ходу unpause)
        should_handover = False
        if not is_unpause_trigger:
            should_handover = _handle_verbal_handover_notifications(
                session_id=session_id, user_message=user_message, ai_raw_reply=ai_raw_reply,
                cleaned_reply=cleaned_reply, business_type=business_type, channel=channel,
                chat_id=chat_id, sender_phone=sender_phone, client_name=client_name,
                session_state=session_state, active_store=active_store
            )

        # 9. Инструменты CRM (отмена или оформление записи/заказа)
        order_created, cleaned_reply = _apply_order_and_cancel_tools(
            session_id=session_id, ai_raw_reply=ai_raw_reply, order_data=order_data,
            cleaned_reply=cleaned_reply, business_type=business_type, sender_phone=sender_phone,
            chat_id=chat_id, client_name=client_name, session_state=session_state,
            active_store=active_store
        )

        # 10. Финальное сохранение истории и Customer Journey
        return _finalize_turn_and_journey(
            session_id=session_id, user_message=user_message, cleaned_reply=cleaned_reply,
            business_type=business_type, channel=channel, sender_phone=sender_phone,
            order_data=order_data, order_created=order_created, should_handover=should_handover,
            session_messages=session_messages, active_store=active_store
        )



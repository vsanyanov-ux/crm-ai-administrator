# -*- coding: utf-8 -*-
"""
services/reactivation_service.py — Сервисный слой для кампаний реактивации и чата оператора.

Инкапсулирует всю бизнес-логику:
- Загрузка клиентов и вычисление их статусов (sleeping / active / paused / reactivated)
- Генерация персонализированных сообщений рассылки с тегами и шаблонами
- Поиск и сопоставление сессий (WhatsApp / Telegram / MAX Bot)
- Управление ИИ (пауза, возобновление, отправка сообщений от имени оператора)
- Расчет ROI и статистики retention
- AI-копирайтинг для промо-рассылок
"""

import os
import re
import time
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple, Set, Any

from database import store, get_store
from core.phone_utils import normalize_phone, is_valid_phone
from core.fio_utils import extract_first_name

logger = logging.getLogger("ai_admin")

DEFAULT_RETENTION_DAYS = 45
DEFAULT_ACTIVE_WINDOW_DAYS = 30


# --------------------------------------------------------------------------
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ БИЗНЕС-ЛОГИКИ РЕАКТИВАЦИИ
# --------------------------------------------------------------------------

def load_salon_clients(business_type: str = "gladkaya") -> List[Dict[str, Any]]:
    """Парсит файлы клиентов из папок 'database/<business_type>/' или загружает из изолированной БД."""
    from services.campaign_manager import load_salon_clients as _load_clients
    return _load_clients(business_type=business_type)


def has_deposit(balance_str: str) -> bool:
    """Проверяет, есть ли у клиента реальный депозит (больше 0 рублей)."""
    s = balance_str.replace("р.", "").strip()
    cleaned = ""
    for char in s:
        if char.isdigit():
            cleaned += char
        elif char in (",", "."):
            cleaned += "."
    try:
        val = float(cleaned)
        return val > 0.0
    except ValueError:
        return False


def get_client_cosmetic_data(client: dict) -> Tuple[str, str, str]:
    """
    Возвращает данные о последнем креме, рекомендуемом креме и последней процедуре клиента.
    Если данных в записи нет, детерминированно подбирает релевантные значения.
    """
    name = client.get("name", "")
    phone = client.get("phone", "")
    seed_str = f"{name}_{phone}"
    
    creams = [
        "Увлажняющий крем с гиалуроновой кислотой",
        "Восстанавливающий ночной крем Lipikar",
        "Защитный крем с пептидами и ниацинамидом",
        "Омолаживающий крем с ретинолом",
        "Успокаивающий флюид для чувствительной кожи"
    ]
    next_creams = [
        "Солнцезащитный крем SPF 50+ с эффектом сияния",
        "Увлажняющая сыворотка с витамином C",
        "Интенсивная маска-крем с церамидами",
        "Антиоксидантный крем для кожи вокруг глаз",
        "Питательный эликсир с липидным комплексом"
    ]
    procedures = [
        "Ультразвуковая чистка лица",
        "Комбинированная чистка и всесезонный пилинг BioRePeel",
        "Биоревитализация лица",
        "РФ-лифтинг и омоложение",
        "Комплексный уход за кожей лица",
        "Микротоковая терапия"
    ]
    
    idx = sum(ord(c) for c in seed_str) if seed_str else 0
    
    last_cream = client.get("last_cream") or creams[idx % len(creams)]
    suggested_cream = client.get("suggested_cream") or next_creams[(idx + 1) % len(next_creams)]
    
    prev = client.get("last_procedure") or client.get("previous_service") or ""
    if not prev or prev in ("Косметология / Уход за кожей", "Маникюр / Стрижка", "Маникюр"):
        last_procedure = procedures[idx % len(procedures)]
    else:
        last_procedure = prev
        
    return last_cream, suggested_cream, last_procedure


def generate_personalized_message_salon(
    client: dict,
    prompt: str = "",
    business_type: str = "gladkaya",
    raw_mode: bool = False,
    include_footer: bool = True,
    include_name: bool = True
) -> str:
    """
    Генерирует персональное сообщение для рассылки на основе тенанта (Гладкая / Форма / IT-школа).
    - Если prompt содержит собственный текст пользователя, он используется как шаблон рассылки.
    - Поддерживает переменные: {имя}, {name}, {баланс}, {balance}, {процедура}, {procedure}, {крем}, {cream}.
    - Если include_name=True, интеллектуально извлекает имя клиента и адаптирует приветствие.
    - Если include_name=False, убирает обращение по имени и оставляет нейтральное приветствие.
    - Если include_footer=True и raw_mode=False, добавляет контакты салона и подпись со словом СТОП.
    """
    b_type = (business_type or "gladkaya").lower()
    raw_extracted_name = extract_first_name(client.get("name", ""))
    if isinstance(client, dict):
        client["first_name"] = raw_extracted_name
    name = raw_extracted_name if include_name else ""
    balance = client.get("balance", "Депозит: 0,00 р.")
    last_cream, suggested_cream, last_procedure = get_client_cosmetic_data(client)
    prev_service = client.get("previous_service") or last_procedure

    contact_footer = _get_tenant_contact_footer(b_type)
    effective_footer = contact_footer if (include_footer and not raw_mode) else ""
    user_text = (prompt or "").strip()

    if not user_text:
        return _generate_default_salon_message(b_type, name, balance, effective_footer, client.get("message"))

    prompt_lower = user_text.lower()
    if prompt_lower in ("promo", "cream", "procedure", "july", "deposit", "discount"):
        return _generate_legacy_code_salon_message(prompt_lower, name, balance, last_cream, suggested_cream, last_procedure, effective_footer)

    text = _substitute_salon_template_vars(user_text, client, name, balance, last_cream, suggested_cream, last_procedure, prev_service)

    if raw_mode:
        return text.strip()

    return _apply_salon_greeting_and_extras(text, user_text, name, balance, include_footer, contact_footer, b_type=b_type)


STOP_OPT_OUT_FOOTER = "___\nЕсли вы отказываетесь получать сообщения, напишите СТОП"
_OPT_OUT_FOOTER_RE = re.compile(
    r"(?:отказываетесь\s+получать"
    r"|(?:напишите|отправьте|ответьте|пришлите|введите|слово|команд[ауы])\s*[«\"'—–:-]?\s*стоп(?:\b|[»\"'.,!])"
    r"|отпис(?:аться|ки|ка)\b.*\bстоп\b"
    r"|\bстоп\b.*отпис(?:аться|ки|ка))",
    re.IGNORECASE,
)


def _has_opt_out_footer(text: str) -> bool:
    """Проверяет, содержит ли текст уже инструкцию отписки со словом СТОП (не путая со 'здоровье стоп' / 'СТОП-ЦЕНА')."""
    return bool(text and _OPT_OUT_FOOTER_RE.search(text))


def _get_tenant_footer_parts(b_type: str) -> Tuple[str, str, str]:
    if b_type in ("forma", "salon", "potapova", "forma_potapova"):
        return (
            "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼",
            "📍 Центр красоты и подологии «Форма» | г. Волгодонск, ул. Молодёжная, 7 и Ленина, 111",
            STOP_OPT_OUT_FOOTER,
        )
    elif b_type in ("it_school", "school", "new_generation", "cyberschool"):
        return (
            "📩 Записаться на бесплатный пробный урок можно прямо в ответном сообщении! 💻",
            "📍 Международная КиберШкола KIBERone",
            STOP_OPT_OUT_FOOTER,
        )
    elif b_type in ("test", "test_max", "alexandra_rehearsal"):
        return (
            "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼",
            "📍 Кабинет эстетической косметологии (тестовый контур)",
            STOP_OPT_OUT_FOOTER,
        )
    return (
        "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼",
        "📍 ИП Гладкая | Косметология & Уход за кожей",
        STOP_OPT_OUT_FOOTER,
    )


def _get_tenant_contact_footer(b_type: str) -> str:
    cta_line, contact_line, stop_line = _get_tenant_footer_parts(b_type)
    return f"{cta_line}\n\n{contact_line}\n{stop_line}"


def _append_missing_footer_parts(text: str, b_type: str) -> str:
    """Дописывает недостающие части подвала (призыв к записи, контакты, СТОП), не дублируя уже имеющиеся."""
    cta_line, contact_line, stop_line = _get_tenant_footer_parts(b_type)
    lower_res = text.lower()
    has_cta = ("записаться" in lower_res) or ("ответном сообщении" in lower_res)
    has_contact = "📍" in text
    has_stop = _has_opt_out_footer(text)

    footer_blocks = []
    if not has_cta:
        footer_blocks.append(cta_line)

    bottom_lines = []
    if not has_contact:
        bottom_lines.append(contact_line)
    if not has_stop:
        bottom_lines.append(stop_line)

    if bottom_lines:
        footer_blocks.append("\n".join(bottom_lines))

    if footer_blocks:
        return text.rstrip() + "\n\n" + "\n\n".join(footer_blocks)
    return text


def _generate_default_salon_message(b_type: str, name: str, balance: str, contact_footer: str, client_message: str = None) -> str:
    if client_message:
        if contact_footer:
            return _append_missing_footer_parts(client_message, b_type).strip()
        return client_message.strip()

    base_greeting = f"Здравствуйте, {name}! 🌸\n\n" if name else "Здравствуйте! 🌸\n\n"
    deposit_reminder = ""
    if has_deposit(balance):
        deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"

    if b_type in ("forma", "salon", "potapova", "forma_potapova"):
        body = (
            "Сентябрьский сезон обновления в «Форме»! ❤️✨\n\n"
            "🍀 Холодное восстановление волос — 3 400 ₽ + в ПОДАРОК ровный срез и кондиционер 250 мл! 💇‍♀️🎁\n"
            "🍀 Осеннее комбо: Маникюр «все включено» + брови — 1 999 ₽! 💅👁️\n"
            "🍀 Курс из 10 посещений трона Кегеля — 13 000 ₽ (ул. Молодёжная, 7)! 🪑⚡️\n"
            "🍀 Здоровье стоп к осени: комплексный подологический педикюр! 🦶\n\n"
            "☝🏻 Количество свободных окошек ограничено!\n\n"
        )
    elif b_type in ("it_school", "school", "new_generation", "cyberschool"):
        body = (
            "Приглашаем вашего ребенка на практический мастер-класс по программированию и цифровому творчеству! 🚀\n\n"
            "🍀 Создание первой 3D-игры в Roblox / Minecraft 🎮\n"
            "🍀 Основы искусственного интеллекта и кибербезопасности 🤖\n"
            "🍀 Бесплатный пробный урок для новых учеников! 🎁\n\n"
        )
    elif b_type in ("test", "test_max", "alexandra_rehearsal"):
        body = (
            "Специальное предложение для заботы о вашей коже! ✨\n\n"
            "🍀 Атравматичная чистка или всесезонный биоревитализирующий уход в комфортном протоколе 🌸\n"
            "🍀 Подбор домашнего ухода с разбором ваших средств 🎁\n\n"
        )
    else:
        body = (
            "Специальное предложение от ИП Гладкая! 🔥\n\n"
            "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
            "🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n"
            "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
        )
    return (base_greeting + body + deposit_reminder + contact_footer).strip()


def _generate_legacy_code_salon_message(prompt_lower: str, name: str, balance: str, last_cream: str, suggested_cream: str, last_procedure: str, contact_footer: str) -> str:
    base_greeting = f"Здравствуйте, {name}! 🌸\n\n" if name else "Здравствуйте! 🌸\n\n"
    deposit_reminder = ""
    if has_deposit(balance):
        deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"

    if prompt_lower in ("cream", "deposit"):
        body = (
            f"Подскажите, пожалуйста, как ваш крем ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
            f"Кстати, сейчас для домашнего ухода отлично подойдет наше новое средство — {suggested_cream}. "
            f"Оно идеально дополняет ваш уход и помогает сохранять результат гладкой и свежей кожи! ✨\n\n"
        )
    elif prompt_lower in ("procedure", "discount"):
        body = (
            f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
            f"Чтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\n"
            f"У нас есть свободные окошки на этой неделе. Подберем для вас удобное время?\n\n"
        )
    else:
        body = (
            "Специальное предложение! 🔥\n\n"
            "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
            "🍀 Подбор домашнего ухода и консультация в ПОДАРОК! 🎁\n"
            "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
        )
    return (base_greeting + body + deposit_reminder + contact_footer).strip()


def _substitute_salon_template_vars(user_text: str, client: dict, name: str, balance: str, last_cream: str, suggested_cream: str, last_procedure: str, prev_service: str) -> str:
    client_name_val = name if name else ""
    vars_map = {
        "{имя}": client_name_val,
        "{Имя}": client_name_val,
        "{name}": client_name_val,
        "{Name}": client_name_val,
        "{NAME}": client_name_val,
        "{{имя}}": client_name_val,
        "{{name}}": client_name_val,
        "{клиент}": client_name_val or "дорогой клиент",
        "{client}": client_name_val or "клиент",
        "{баланс}": balance,
        "{Баланс}": balance,
        "{balance}": balance,
        "{процедура}": last_procedure or prev_service or "процедура",
        "{procedure}": last_procedure or prev_service or "процедура",
        "{услуга}": last_procedure or prev_service or "процедура",
        "{service}": last_procedure or prev_service or "процедура",
        "{крем}": suggested_cream or last_cream or "домашний уход",
        "{cream}": suggested_cream or last_cream or "домашний уход",
        "{рекомендованный_крем}": suggested_cream or "крем для домашнего ухода",
        "{прошлый_крем}": last_cream or "домашний уход",
        "{last_cream}": last_cream or "домашний уход",
        "{телефон}": client.get("phone", ""),
        "{phone}": client.get("phone", "")
    }

    text = user_text
    for tag, val in vars_map.items():
        if tag in text:
            if tag in ("{имя}", "{Имя}", "{name}", "{Name}", "{NAME}", "{{имя}}", "{{name}}") and not val:
                text = text.replace(f", {tag}", "").replace(f",{tag}", "").replace(f" {tag}", "").replace(tag, "")
            else:
                text = text.replace(tag, str(val))
    return text


def _apply_salon_greeting_and_extras(
    text: str,
    user_text: str,
    name: str,
    balance: str,
    include_footer: bool,
    contact_footer: str,
    b_type: str = "gladkaya",
) -> str:
    has_explicit_name = any(tag in user_text for tag in ("{имя}", "{Имя}", "{name}", "{Name}", "{NAME}", "{{имя}}", "{{name}}"))
    if not has_explicit_name:
        greeting_pattern = r'^(здравствуйте|добрый день|добрый вечер|доброе утро|привет|доброго времени суток)[!.,\s]*'
        match = re.match(greeting_pattern, text, flags=re.IGNORECASE)
        if match:
            orig_greet = match.group(1)
            punct = "!" if "!" in match.group(0) else "."
            if name:
                text = re.sub(greeting_pattern, f"{orig_greet}, {name}{punct} ", text, count=1, flags=re.IGNORECASE)
            else:
                text = re.sub(greeting_pattern, f"{orig_greet}{punct} ", text, count=1, flags=re.IGNORECASE)
        elif not text.lower().startswith(("уважаем", "дорог", "здравствуй", "привет", "добр")):
            text = (f"Здравствуйте, {name}! 🌸\n\n" if name else "Здравствуйте! 🌸\n\n") + text

    if has_deposit(balance) and "{баланс}" not in user_text and "{balance}" not in user_text:
        if "баланс" not in text.lower() and "депозит" not in text.lower():
            text += f"\n\n💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰"

    if include_footer:
        text = _append_missing_footer_parts(text, b_type)

    return text.strip()


def find_matching_sessions(
    phone: str,
    normalized_phone: str = "",
    all_sessions: dict = None,
    target_store = None,
    states_cache: dict = None
) -> List[str]:
    """Находит все идентификаторы сессий (WhatsApp, Telegram и др.), принадлежащие данному клиенту."""
    if not phone and not normalized_phone:
        return []
        
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    if all_sessions is None:
        try:
            all_sessions = target_store.get_all_sessions()
        except Exception:
            all_sessions = {}

    if states_cache is None:
        try:
            states_cache = target_store.get_all_session_states()
        except Exception:
            states_cache = {}

    phone_str = str(phone).strip() if phone else ""
    norm_phone = normalized_phone or normalize_phone(phone_str)
    core_digits = norm_phone[1:] if norm_phone and len(norm_phone) == 11 else (norm_phone if norm_phone else phone_str)
    raw_digits = re.sub(r"\D", "", phone_str) if phone_str else ""

    matching = []
    for s_id in all_sessions:
        is_match = False

        if phone_str and (s_id == phone_str or phone_str in s_id):
            is_match = True
        elif norm_phone and len(norm_phone) >= 7 and norm_phone in s_id:
            is_match = True
        elif core_digits and len(core_digits) >= 7 and core_digits in s_id:
            is_match = True
        elif raw_digits and len(raw_digits) >= 7 and raw_digits in s_id:
            is_match = True

        if not is_match:
            try:
                state = states_cache.get(s_id) if states_cache is not None else target_store.get_session_state(s_id)
                if state:
                    st_phones = set()
                    for k in ("phone", "client_phone", "real_phone", "sender_phone", "order_phone"):
                        val = state.get(k)
                        if val:
                            val_str = str(val).strip()
                            st_phones.add(val_str)
                            norm_val = normalize_phone(val_str)
                            if norm_val:
                                st_phones.add(norm_val)
                    st_chat = str(state.get("chat_id") or "")
                    st_max_chat = str(state.get("max_chat_id") or "")
                    if norm_phone and (norm_phone in st_phones or any(norm_phone in p for p in st_phones)):
                        is_match = True
                    elif phone_str and (phone_str in st_phones or phone_str == st_chat or phone_str == st_max_chat):
                        is_match = True
                    elif raw_digits and len(raw_digits) >= 7 and (
                        any(raw_digits in p for p in st_phones) or raw_digits in st_chat or raw_digits in st_max_chat
                    ):
                        is_match = True
            except Exception as e:
                logger.debug(f"[Reactivation] Ошибка матчинга сессии {s_id}: {e}")

        if is_match and s_id not in matching:
            matching.append(s_id)

    return matching


def find_target_session(
    phone: str,
    normalized_phone: str = "",
    all_sessions: dict = None,
    target_store = None,
    states_cache: dict = None,
    prefer_whatsapp: bool = True,
    prefer_channel: str = "whatsapp",
) -> Optional[str]:
    """Находит наиболее приоритетную сессию для общения с клиентом."""
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    if all_sessions is None:
        try:
            all_sessions = target_store.get_all_sessions()
        except Exception:
            all_sessions = {}

    if states_cache is None:
        try:
            states_cache = target_store.get_all_session_states()
        except Exception:
            states_cache = {}
            
    matching = find_matching_sessions(phone, normalized_phone, all_sessions, target_store=target_store, states_cache=states_cache)
    if not matching:
        return None
        
    norm_phone = normalized_phone or normalize_phone(phone)
    is_max_pref = prefer_channel == "max_personal"
    is_maxbot_pref = prefer_channel == "maxbot"
    if is_max_pref:
        exact_norm_sid = f"max_personal_{norm_phone}" if norm_phone else ""
    elif is_maxbot_pref:
        exact_norm_sid = f"maxbot_{norm_phone}" if norm_phone else ""
    else:
        exact_norm_sid = f"whatsapp_{norm_phone}@c.us" if norm_phone else ""
    phone_str = str(phone) if phone else ""
    
    def sort_key(s_id):
        msgs = all_sessions.get(s_id, [])
        msg_count = len(msgs) if isinstance(msgs, list) else 0
        has_msgs = 1 if msg_count > 0 else 0
        exact_match = 1 if (s_id == exact_norm_sid or (phone_str and phone_str in s_id)) else 0
        if is_max_pref:
            is_pref_channel = 1 if s_id.startswith("max_personal_") else 0
        elif is_maxbot_pref:
            is_pref_channel = 1 if s_id.startswith("maxbot_") else 0
        else:
            is_pref_channel = 1 if (prefer_whatsapp and s_id.startswith("whatsapp_")) else 0

        st = states_cache.get(s_id, {})
        recency = float(st.get("last_active_time") or st.get("last_campaign_send") or 0.0)
        if recency == 0.0 and st.get("updated_at"):
            try:
                recency = datetime.fromisoformat(str(st["updated_at"]).replace("Z", "")[:19]).timestamp()
            except Exception:
                recency = 0.0

        return (recency, is_pref_channel, has_msgs, exact_match, msg_count)

    matching.sort(key=sort_key, reverse=True)
    return matching[0]


def get_reactivated_phones(target_store, retention_days: int = DEFAULT_RETENTION_DAYS) -> Set[str]:
    """
    Возвращает множество нормализованных номеров телефонов клиентов с актуальными записями.
    Клиент считается 'Записан' (reactivated), если:
    1) Есть будущая запись на прием (booking_date >= сегодня)
    2) Или недавний визит/заказ состоялся не более retention_days назад.
    Если прошло больше retention_days дней (и нет новых записей) — запись считается завершенной,
    а клиент автоматически возвращается в статус 'sleeping' (Спит).
    """
    now_date = datetime.now().date()
    active_phones = set()

    # 1. Проверяем бронирования (bookings)
    try:
        bookings = target_store.get_all_bookings()
    except Exception as e:
        logger.error(f"Error fetching bookings for reactivated phones: {e}")
        bookings = []

    for b in bookings:
        status = str(b.get("status") or "").lower().strip()
        if status in ("cancelled", "canceled", "отменен", "отмена"):
            continue
        phone = normalize_phone(b.get("client_phone") or "")
        if not phone:
            continue

        b_date_str = str(b.get("booking_date") or "").strip()
        is_active = False
        if b_date_str:
            try:
                b_date = datetime.strptime(b_date_str[:10], "%Y-%m-%d").date()
                if b_date >= now_date:
                    is_active = True
                elif (now_date - b_date).days <= retention_days:
                    is_active = True
            except Exception:
                is_active = True
        else:
            created_str = str(b.get("created_at") or "").strip()
            if created_str:
                try:
                    c_date = datetime.strptime(created_str[:10], "%Y-%m-%d").date()
                    if (now_date - c_date).days <= retention_days:
                        is_active = True
                except Exception:
                    is_active = True
            else:
                is_active = True

        if is_active:
            active_phones.add(phone)

    # 2. Проверяем заказы (orders)
    try:
        orders = target_store.get_all_orders()
    except Exception as e:
        logger.error(f"Error fetching orders for reactivated phones: {e}")
        orders = []

    for o in orders:
        status = str(o.get("status") or "").lower().strip()
        if status in ("cancelled", "canceled", "отменен", "отмена"):
            continue
        phone = normalize_phone(o.get("phone") or "")
        if not phone:
            continue

        if phone in active_phones:
            continue

        created_str = str(o.get("created_at") or "").strip()
        is_active = False
        if created_str:
            try:
                c_date = datetime.strptime(created_str[:10], "%Y-%m-%d").date()
                if (now_date - c_date).days <= retention_days:
                    is_active = True
            except Exception:
                is_active = True
        else:
            is_active = True

        if is_active:
            active_phones.add(phone)

    return active_phones


def determine_client_status(
    phone: str,
    normalized_phone: str,
    reactivated_phones: set,
    all_sessions: dict,
    target_store = None,
    states_cache: dict = None,
    active_window_days: int = DEFAULT_ACTIVE_WINDOW_DAYS,
    business_type: str = "gladkaya",
    prefer_channel: str = None,
) -> str:
    """
    Вычисляет статус клиента:
    - 'paused': ИИ на паузе
    - 'reactivated': Записан / оформлен заказ
    - 'active': Есть активный диалог
    - 'sleeping': Спит
    """
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    if not prefer_channel:
        try:
            from core.tenant import get_tenant_primary_channel
            prefer_channel = get_tenant_primary_channel(business_type)
        except Exception:
            prefer_channel = "whatsapp"

    norm_phone = normalized_phone or normalize_phone(phone)
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache)
    target_session = find_target_session(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache, prefer_channel=prefer_channel)

    # Приоритет отдаем целевой (активной) сессии клиента, чтобы старая сессия другого канала не ставила ложную паузу
    if target_session:
        target_state = states_cache.get(target_session) if states_cache is not None else target_store.get_session_state(target_session)
        if target_state and target_state.get("ai_paused") is False and target_state.get("last_campaign_send"):
            pass  # Сессия только что запущена рассылкой и активна
        elif target_state and target_state.get("ai_paused"):
            return "paused"
        else:
            for s_id in matching_sessions:
                state = states_cache.get(s_id) if states_cache is not None else target_store.get_session_state(s_id)
                if state and state.get("ai_paused"):
                    return "paused"
    else:
        for s_id in matching_sessions:
            state = states_cache.get(s_id) if states_cache is not None else target_store.get_session_state(s_id)
            if state and state.get("ai_paused"):
                return "paused"

    if norm_phone and norm_phone in reactivated_phones:
        return "reactivated"

    if not matching_sessions:
        return "sleeping"
            
    target_session = find_target_session(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache)
    if target_session:
        state = states_cache.get(target_session) if states_cache is not None else target_store.get_session_state(target_session)
        msgs = all_sessions.get(target_session) if all_sessions else None
        messages = msgs if msgs is not None else target_store.get_session_messages(target_session)
        if len(messages) > 0 or (state and "ai_paused" in state):
            # Проверяем давность активности диалога
            last_act = (state.get("last_campaign_send") or state.get("updated_at")) if state else None
            if last_act:
                try:
                    if isinstance(last_act, (int, float)):
                        act_dt = datetime.fromtimestamp(last_act).date()
                    else:
                        act_dt = datetime.fromisoformat(str(last_act).replace("Z", "")[:19]).date()
                    if (datetime.now().date() - act_dt).days > active_window_days:
                        return "sleeping"
                except Exception as e:
                    logger.debug(f"[Reactivation] Ошибка парсинга даты активности {last_act}: {e}")
            return "active"
            
    return "sleeping"


def get_normalized_session(phone_str: str, channel: str = "whatsapp") -> Tuple[str, str, str]:
    """Возвращает чистый номер, chat_id и session_id для канала ('whatsapp', 'max_personal' или 'maxbot')."""
    norm = normalize_phone(phone_str)
    raw = str(phone_str or "").replace("@c.us", "").strip()
    digits = re.sub(r"\D", "", raw)
    clean = norm if norm else (digits if digits else raw)
    if channel == "max_personal":
        chat_id = clean
        session_id = f"max_personal_{clean}"
        return clean, chat_id, session_id
    if channel == "maxbot":
        chat_id = clean
        session_id = f"maxbot_{clean}"
        return clean, chat_id, session_id
    chat_id = f"{clean}@c.us"
    session_id = f"whatsapp_{chat_id}"
    return clean, chat_id, session_id


def get_primary_notify_info(
    matching_sessions: list,
    target_session: str,
    phone: str,
    target_store = None,
    default_business_type: str = "gladkaya",
) -> Tuple[str, str, str, str]:
    """Формирует данные для отправки уведомления в Telegram (тип бизнеса, callback, контакты, имя)."""
    from services.order_service import format_display_phone, resolve_real_phone
    if target_store is None:
        from database import store as default_store
        target_store = default_store
    
    primary_sid = target_session
    for s in matching_sessions:
        if "@c.us" in s or s.startswith("tg_") or s.startswith("maxbot_") or s.startswith("max_personal_"):
            primary_sid = s
            break
            
    state = target_store.get_session_state(primary_sid) if primary_sid else {}
    client_name = state.get("client_name") or state.get("name") or "Клиент"
    
    if primary_sid and primary_sid.startswith("tg_"):
        parts = primary_sid.split("_", 2)
        b_type = parts[1] if len(parts) > 2 else default_business_type
        tg_chat = parts[2] if len(parts) > 2 else primary_sid.replace("tg_", "")
        cb_data = f"unpause_tg_{tg_chat}"
        disp_id = f"Telegram ID: {tg_chat}"
    elif primary_sid and primary_sid.startswith("max_personal_"):
        max_target = primary_sid.replace("max_personal_", "")
        b_type = default_business_type
        real_phone = resolve_real_phone(
            order_phone=state.get("phone") or state.get("real_phone") or state.get("client_phone"),
            chat_id=max_target,
            store=target_store
        ) or phone
        cb_target = real_phone or max_target
        cb_data = f"unpause_maxp_{cb_target}"
        disp_id = f"MAX: {format_display_phone(real_phone, max_target)}"
    elif primary_sid and primary_sid.startswith("maxbot_"):
        parts = primary_sid.split("_", 2)
        b_type = parts[1] if len(parts) > 2 else default_business_type
        max_chat = parts[2] if len(parts) > 2 else primary_sid.replace("maxbot_", "")
        cb_data = f"unpause_max_{max_chat}"
        disp_id = f"MAX Bot ID: {max_chat}"
    else:
        wa_chat = primary_sid.replace("whatsapp_", "") if primary_sid else phone
        cb_data = f"unpause_wa_{wa_chat}"
        b_type = default_business_type
        
        real_phone = resolve_real_phone(
            order_phone=state.get("phone") or state.get("real_phone") or state.get("client_phone"),
            chat_id=wa_chat,
            store=target_store
        ) or phone
        disp_id = format_display_phone(real_phone, wa_chat)
        
    return b_type, cb_data, disp_id, client_name


# --------------------------------------------------------------------------
# ВЫСОКОУРОВНЕВЫЕ СЕРВИСНЫЕ ФУНКЦИИ
# --------------------------------------------------------------------------

def get_reactivation_clients_list(b_type: str, retention_days: int = DEFAULT_RETENTION_DAYS) -> List[Dict[str, Any]]:
    """Возвращает список клиентов с рассчитанными статусами для тенанта."""
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    reactivated_phones = get_reactivated_phones(target_store, retention_days=retention_days)
            
    try:
        all_sessions = target_store.get_all_sessions()
        states_cache = target_store.get_all_session_states()
    except Exception as e:
        logger.error(f"Error fetching sessions for {b_type}: {e}")
        all_sessions = {}
        states_cache = {}
        
    for client in clients:
        phone = (client.get("phone") or "").strip()
        if not phone:
            continue
        normalized_phone = normalize_phone(phone)
        if not client.get("first_name"):
            client["first_name"] = extract_first_name(client.get("name", ""))
        client["status"] = determine_client_status(
            phone, normalized_phone, reactivated_phones, all_sessions, target_store=target_store, states_cache=states_cache, business_type=b_type
        )
            
    return clients


def calculate_reactivation_stats(b_type: str, retention_days: int = DEFAULT_RETENTION_DAYS) -> Dict[str, Any]:
    """Рассчитывает статистику реактивации, балансов и прогнозируемый ROI."""
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    total_clients = len(clients)
    
    clients_with_deposit = 0
    for c in clients:
        balance = c.get("balance", "")
        if has_deposit(balance):
            clients_with_deposit += 1
            
    reactivated_phones = get_reactivated_phones(target_store, retention_days=retention_days)
        
    try:
        all_sessions = target_store.get_all_sessions()
        states_cache = target_store.get_all_session_states()
    except Exception:
        all_sessions = {}
        states_cache = {}
        
    sleeping_count = 0
    active_count = 0
    paused_count = 0
    reactivated_count = 0
    
    for c in clients:
        phone = (c.get("phone") or "").strip()
        normalized_phone = normalize_phone(phone)
        status = determine_client_status(
            phone, normalized_phone, reactivated_phones, all_sessions, target_store=target_store, states_cache=states_cache
        )
        if status == "reactivated":
            reactivated_count += 1
        elif status == "paused":
            paused_count += 1
        elif status == "active":
            active_count += 1
        else:
            sleeping_count += 1
            
    roi = reactivated_count * 2500
    
    return {
        "total_clients": total_clients,
        "clients_with_deposit": clients_with_deposit,
        "clients_without_deposit": total_clients - clients_with_deposit,
        "sleeping": sleeping_count,
        "active": active_count,
        "paused": paused_count,
        "reactivated": reactivated_count,
        "roi": roi,
        "retention_days": retention_days
    }


def start_reactivation_drafts(
    b_type: str,
    prompt: str = "",
    segment: str = "all",
    target_phones: Optional[List[str]] = None,
    raw_mode: bool = False,
    include_footer: bool = True,
    include_name: bool = True
) -> Dict[str, Any]:
    """Генерирует черновики сообщений для клиентов и сохраняет их в базе данных."""
    target_store = get_store(b_type)
    logger.info(f"Запуск генерации сообщений для бизнеса '{b_type}' ('{segment}'), промпт: '{prompt}', include_name={include_name}")
    clients = load_salon_clients(business_type=b_type)
    if target_phones:
        target_norm = set(normalize_phone(p) for p in target_phones if p)
        clients = [c for c in clients if normalize_phone(c.get("phone", "")) in target_norm]
    
    processed_count = 0
    reactivated_clients = []
    
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)

    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
            
        message = generate_personalized_message_salon(
            client,
            prompt,
            business_type=b_type,
            raw_mode=raw_mode,
            include_footer=include_footer,
            include_name=include_name
        )
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
        try:
            state = target_store.get_session_state(session_id)
            state["reactivation_message"] = message
            state["business_type"] = b_type
            target_store.save_session_state(session_id, state)
            processed_count += 1
        except Exception as e:
            logger.error(f"Error saving draft message for {phone} ({b_type}): {e}")
            
        prev_serv = client.get("previous_service") or ("Салон «Форма»" if b_type == "forma" else "Консультация косметолога")
        reactivated_clients.append({
            "name": client.get("name", ""),
            "first_name": client.get("first_name") or extract_first_name(client.get("name", "")),
            "phone": phone,
            "balance": client.get("balance", ""),
            "previous_service": prev_serv,
            "status": "sleeping",
            "generated_message": message
        })
        
    return {
        "status": "success",
        "clients_processed": processed_count,
        "clients": reactivated_clients
    }


def compose_ai_message(task: str, b_type: str) -> str:
    """Генерирует текст рассылки с помощью нейросети."""
    biz_names = {
        "forma": "салона красоты и центра подологии «Форма»",
        "it_school": "детской IT-школы программирования KIBERone",
        "gladkaya": "кабинета косметологии Татьяны Гладкой",
        "test": "кабинета эстетической косметологии",
    }
    biz_title = biz_names.get(b_type, "бьюти-салона")

    sys_prompt = (
        f"Ты опытный копирайтер и маркетолог для {biz_title}.\n"
        "Твоя задача — написать короткое, теплое, вовлекающее сообщение для WhatsApp рассылки клиентам по запросу пользователя.\n\n"
        "Правила:\n"
        "1. Обязательно начни с приветствия: 'Здравствуйте, {имя}! 🌸'\n"
        "2. Текст должен быть компактным (3-6 предложений), живым, с уместными эмодзи (2-4 штуки).\n"
        "3. Четко раскрой суть предложения или напоминания из задачи пользователя.\n"
        "4. В конце добавь мягкий призыв к действию (например: 'Подберем для вас удобное время? Записаться можно прямо в ответном сообщении! ☝🏼').\n"
        "5. НЕ придумывай вводных слов вроде 'Вот ваше сообщение:'. Верни ТОЛЬКО готовый текст сообщения."
    )

    try:
        from llm import call_llm
        history = [{"role": "user", "text": f"Составь текст рассылки по задаче: {task}"}]
        llm_resp = call_llm(history, system_prompt=sys_prompt, business_type=b_type)
        composed_text = llm_resp.text.strip()
        if composed_text.startswith('"') and composed_text.endswith('"'):
            composed_text = composed_text[1:-1].strip()
        return composed_text
    except Exception as e:
        logger.error(f"Error in ai_compose: {e}")
        return (
            f"Здравствуйте, {{имя}}! 🌸\n\n"
            f"У нас отличная новость: {task}!\n\n"
            f"📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼"
        )


def get_client_chat_details(phone: str, b_type: str) -> Dict[str, Any]:
    """Возвращает сообщения, статус и контекст диалога клиента."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    states_cache = target_store.get_all_session_states()
    target_session = find_target_session(
        phone,
        norm_phone,
        all_sessions,
        target_store=target_store,
        states_cache=states_cache,
        prefer_channel=primary_channel,
    )
    
    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
    elif target_session.startswith("max_personal_"):
        chat_id = target_session.replace("max_personal_", "")
        st = states_cache.get(target_session, {})
        real = st.get("real_phone") or st.get("phone") or st.get("client_phone")
        clean_phone = normalize_phone(str(real)) if real else (norm_phone or chat_id)
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = norm_phone or phone
        if "@c.us" in chat_id:
            clean_phone = chat_id.replace("@c.us", "")
        else:
            st = states_cache.get(target_session, {})
            real = st.get("real_phone") or st.get("phone") or st.get("client_phone")
            if real:
                clean_phone = normalize_phone(str(real)) or clean_phone

    try:
        reactivated_phones = get_reactivated_phones(target_store, retention_days=DEFAULT_RETENTION_DAYS)
        status = determine_client_status(phone, norm_phone, reactivated_phones, all_sessions, target_store=target_store)
        is_sleeping = (status == "sleeping")
        
        if not target_session:
            return {
                "phone": clean_phone,
                "session_id": session_id,
                "business_type": b_type,
                "messages": [],
                "ai_paused": False,
                "is_sleeping": True,
                "status": "sleeping",
                "reactivation_message": ""
            }
            
        messages = target_store.get_session_messages(target_session)
        state = target_store.get_session_state(target_session)
        ai_paused = (status == "paused") or state.get("ai_paused", False)
        
        return {
            "phone": clean_phone,
            "session_id": target_session,
            "business_type": b_type,
            "messages": messages,
            "ai_paused": ai_paused,
            "is_sleeping": is_sleeping,
            "status": status,
            "reactivation_message": state.get("reactivation_message", "")
        }
    except Exception as e:
        logger.error(f"Error reading chat for {phone} ({b_type}): {e}")
        return {
            "phone": clean_phone,
            "session_id": target_session or f"whatsapp_{clean_phone}@c.us",
            "business_type": b_type,
            "messages": [],
            "ai_paused": False,
            "is_sleeping": True,
            "status": "sleeping",
            "reactivation_message": ""
        }


def toggle_client_ai(phone: str, ai_paused: bool, b_type: str) -> None:
    """Переключает статус паузы ИИ для клиента и отправляет уведомление в Telegram."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
        matching_sessions = [session_id]

    for target_session in matching_sessions:
        state = target_store.get_session_state(target_session)
        state["ai_paused"] = ai_paused
        if not ai_paused:
            state["last_paused_notify_time"] = 0.0
        else:
            state["last_paused_notify_time"] = time.time()
        target_store.save_session_state(target_session, state)
        
        chat_id = target_session.replace("whatsapp_", "").replace("max_personal_", "")
        clean_phone = chat_id.replace("@c.us", "")
        logger.info(f"AI state for {clean_phone} ({target_session}, {b_type}) set to paused={ai_paused}")

    from services.telegram_service import notify_admins_telegram
    b_notif_type, cb_data, disp_id, client_name = get_primary_notify_info(
        matching_sessions, matching_sessions[0], phone, target_store=target_store, default_business_type=b_type
    )

    try:
        if ai_paused:
            notify_text = (
                f"⚠️ <b>ИИ переведен на паузу из Кабинета мастера ({b_type})!</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"📞 <b>Контакты:</b> {disp_id}\n\n"
                f"ℹ️ <i>ИИ-ассистент приостановил автоответы по команде из Кабинета мастера.</i>"
            )
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
                    ]
                ]
            }
            notify_admins_telegram(
                text=notify_text,
                business_type=b_type,
                reply_markup=reply_markup
            )
        else:
            notify_text = (
                f"🟢 <b>ИИ успешно включен обратно из Кабинета мастера ({b_type})!</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"📞 <b>Контакты:</b> {disp_id}\n\n"
                f"ℹ️ <i>ИИ-ассистент возобновил работу с клиентом.</i>"
            )
            notify_admins_telegram(
                text=notify_text,
                business_type=b_type
            )
    except Exception as tg_err:
        logger.error(f"Не удалось отправить уведомление о статусе ИИ в Telegram: {tg_err}")


def send_operator_message(phone: str, text: str, b_type: str) -> List[Dict[str, Any]]:
    """Отправляет ручное сообщение оператора клиенту через соответствующий шлюз и ставит ИИ на паузу."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    states_cache = target_store.get_all_session_states()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache)
    target_session = find_target_session(
        phone,
        norm_phone,
        all_sessions,
        target_store=target_store,
        states_cache=states_cache,
        prefer_channel=primary_channel,
    )

    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
        target_session = session_id
        matching_sessions = [session_id]
    else:
        chat_id = target_session.replace("whatsapp_", "").replace("max_personal_", "")
        clean_phone = chat_id.replace("@c.us", "")

    if target_session.startswith("tg_"):
        from api.telegram import send_telegram_message
        parts = target_session.split("_", 2)
        tg_biz = parts[1] if len(parts) > 2 else b_type
        tg_chat = parts[2] if len(parts) > 2 else target_session.replace("tg_", "")
        send_telegram_message(tg_chat, text, business_type=tg_biz)
    elif target_session.startswith("max_personal_") or primary_channel == "max_personal":
        from services.max_personal_service import send_max_personal_message
        st = states_cache.get(target_session, {}) if states_cache else target_store.get_session_state(target_session)
        max_target = str(st.get("max_chat_id") or target_session.replace("max_personal_", ""))
        send_max_personal_message(max_target, text, phone=norm_phone or clean_phone, business_type=b_type)
    elif target_session.startswith("maxbot_") or primary_channel == "maxbot":
        from services.maxbot_service import send_maxbot_message
        st = states_cache.get(target_session, {}) if states_cache else target_store.get_session_state(target_session)
        parts = target_session.split("_", 2)
        max_biz = parts[1] if len(parts) > 2 else b_type
        raw_max_chat = parts[2] if len(parts) > 2 else target_session.replace("maxbot_", "")
        max_chat = str(st.get("maxbot_chat_id") or st.get("chat_id") or raw_max_chat)
        send_maxbot_message(max_chat, text, business_type=max_biz)
    else:
        from services.whatsapp_service import send_whatsapp_message
        send_whatsapp_message(chat_id, text, business_type=b_type)

    messages = target_store.get_session_messages(target_session)
    messages.append({"role": "assistant", "text": text})
    target_store.save_session_messages(target_session, messages)

    now_ts = time.time()
    for s_id in matching_sessions:
        state = target_store.get_session_state(s_id)
        state["ai_paused"] = True
        state["session_active"] = True
        state["last_operator_message_time"] = now_ts
        if "reactivation_message" in state:
            state["reactivation_message"] = ""
        target_store.save_session_state(s_id, state)

    from services.telegram_service import notify_admins_telegram
    b_notif_type, cb_data, disp_id, client_name = get_primary_notify_info(
        matching_sessions, target_session, phone, target_store=target_store, default_business_type=b_type
    )

    notify_text = (
        f"⚠️ <b>ИИ переведен на паузу (оператор {b_type} ответил из Кабинета мастера)</b>\n\n"
        f"👤 <b>Клиент:</b> {client_name}\n"
        f"📞 <b>Контакты:</b> {disp_id}\n"
        f"💬 <b>Отправлено сообщение:</b> \"{text}\"\n\n"
        f"ℹ️ <i>ИИ-ассистент приостановил автоответы.</i>"
    )
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
            ]
        ]
    }
    try:
        notify_admins_telegram(
            text=notify_text,
            business_type=b_type,
            reply_markup=reply_markup
        )
    except Exception as tg_err:
        logger.error(f"Не удалось отправить уведомление о ручном сообщении в Telegram: {tg_err}")

    return messages


def export_client_messages(b_type: str, format_type: str = "whatsapp") -> Dict[str, Any]:
    """Экспортирует сгенерированные сообщения для текущего тенанта."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    
    export_data = []
    for client in clients:
        phone = client.get("phone", "").strip()
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
        
        try:
            state = target_store.get_session_state(session_id)
            message = state.get("reactivation_message", "")
        except Exception:
            message = ""
            
        if not message:
            message = generate_personalized_message_salon(client, "", business_type=b_type)
            
        export_data.append({
            "client_name": client.get("name", ""),
            "phone": phone,
            "message": message,
            "balance": client.get("balance", "")
        })
        
    return {
        "format": format_type,
        "messages": export_data,
        "count": len(export_data)
    }


def record_client_order(
    b_type: str,
    name: str,
    phone: str,
    address: str = "",
    descr: str = "",
    products: Optional[List[Any]] = None
) -> int:
    """Регистрирует успешный заказ/запись в CRM тенанта."""
    target_store = get_store(b_type)
    normalized_phone = normalize_phone(phone)
    mock_order = {
        "business_type": b_type,
        "name": name,
        "phone": normalized_phone,
        "address": address,
        "products": products or [],
        "descr": descr,
        "status": "Реактивирован (Запись)"
    }
    return target_store.add_order(mock_order)


def reset_client_status_and_chat_history(phone: str, b_type: str) -> None:
    """Сбрасывает статус 'записан' (заказы и брони) и историю переписки клиента."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
    norm_phone = normalize_phone(phone)
    
    for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
        if p:
            target_store.delete_orders_by_phone(p)
            if hasattr(target_store, "delete_bookings_by_phone"):
                target_store.delete_bookings_by_phone(p)
    
    if hasattr(target_store, "clear_session_by_phone"):
        target_store.clear_session_by_phone(clean_phone)
        if norm_phone and norm_phone != clean_phone:
            target_store.clear_session_by_phone(norm_phone)
        if phone and phone not in (clean_phone, norm_phone):
            target_store.clear_session_by_phone(phone)
            
    session_ids_to_clear = set([
        session_id,
        f"whatsapp_{phone}@c.us",
        f"whatsapp_{norm_phone}@c.us",
        f"whatsapp_+{norm_phone}@c.us",
        f"max_personal_{clean_phone}",
        f"max_personal_{norm_phone}",
        f"max_personal_{phone}",
    ])
    for s_id in session_ids_to_clear:
        if s_id:
            target_store.clear_session(s_id)
    
    logger.info(f"Сброшен статус и история для клиента с телефоном {clean_phone} ({session_id}, {b_type})")


def reset_client_status_only_service(phone: str, b_type: str) -> None:
    """Сбрасывает статус 'записан' (удаляет заказы и брони) и снимает паузу ИИ, сохраняя историю сообщений."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        matching_sessions = [session_id]

    # 1. Удаляем заказы и бронирования, снимая статус 'Записан'
    for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
        if p:
            target_store.delete_orders_by_phone(p)
            if hasattr(target_store, "delete_bookings_by_phone"):
                target_store.delete_bookings_by_phone(p)

    # 2. Снимаем паузу ИИ во всех сессиях клиента
    for s_id in matching_sessions:
        state = target_store.get_session_state(s_id)
        if state and state.get("ai_paused"):
            state["ai_paused"] = False
            state["last_paused_notify_time"] = 0.0
            target_store.save_session_state(s_id, state)

    logger.info(f"Сброшен статус клиента {clean_phone} ({b_type}) без удаления сообщений")


def set_client_status_service(phone: str, status: str, b_type: str) -> str:
    """Устанавливает статус клиента вручную: 'active', 'paused', 'reactivated', 'sleeping'."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        matching_sessions = [session_id]

    target_status = (status or "").lower().strip()

    if target_status == "reactivated":
        # Снимаем паузу и создаем запись о реактивации
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            state["ai_paused"] = False
            target_store.save_session_state(s_id, state)

        client_name = "Клиент"
        clients = load_salon_clients(business_type=b_type)
        for c in clients:
            if normalize_phone(c.get("phone", "")) == norm_phone:
                client_name = c.get("name", "Клиент")
                break

        mock_order = {
            "business_type": b_type,
            "name": client_name,
            "phone": norm_phone,
            "address": "",
            "products": [],
            "descr": "Ручная отметка статуса 'Записан'",
            "status": "Реактивирован (Запись)"
        }
        target_store.add_order(mock_order)

    elif target_status == "paused":
        # Удаляем бронирования и ставим ИИ на паузу
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
                if hasattr(target_store, "delete_bookings_by_phone"):
                    target_store.delete_bookings_by_phone(p)
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            state["ai_paused"] = True
            state["last_paused_notify_time"] = time.time()
            target_store.save_session_state(s_id, state)

    elif target_status == "active":
        # Удаляем бронирования и снимаем паузу
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
                if hasattr(target_store, "delete_bookings_by_phone"):
                    target_store.delete_bookings_by_phone(p)
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            state["ai_paused"] = False
            state["last_paused_notify_time"] = 0.0
            state["updated_at"] = datetime.now().isoformat()
            target_store.save_session_state(s_id, state)

    elif target_status == "sleeping":
        # Удаляем заказы/брони, снимаем паузу и переводим в спящий
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
                if hasattr(target_store, "delete_bookings_by_phone"):
                    target_store.delete_bookings_by_phone(p)
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            state["ai_paused"] = False
            state["last_campaign_send"] = 0
            state["updated_at"] = (datetime.now() - timedelta(days=60)).isoformat()
            target_store.save_session_state(s_id, state)

    logger.info(f"Статус клиента {clean_phone} ({b_type}) вручную изменен на '{target_status}'")
    return target_status


def clear_client_draft_service(phone: str, b_type: str) -> None:
    """Очищает сохраненный черновик рассылки для конкретного клиента."""
    from core.tenant import get_tenant_primary_channel
    primary_channel = get_tenant_primary_channel(b_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone, channel=primary_channel)
        matching_sessions = [session_id]

    for s_id in matching_sessions:
        state = target_store.get_session_state(s_id)
        if "reactivation_message" in state:
            state["reactivation_message"] = ""
            target_store.save_session_state(s_id, state)


def clear_all_drafts_service(b_type: str) -> int:
    """Очищает все сохраненные черновики рассылки для текущего тенанта."""
    target_store = get_store(b_type)
    states = target_store.get_all_session_states()
    cleared_count = 0
    for s_id, state in states.items():
        if state.get("reactivation_message"):
            state["reactivation_message"] = ""
            target_store.save_session_state(s_id, state)
            cleared_count += 1
    return cleared_count

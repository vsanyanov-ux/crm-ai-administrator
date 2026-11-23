import logging
import socket
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

logger = logging.getLogger("ai_admin")
MSK_TZ = ZoneInfo("Europe/Moscow")

def get_msk_now() -> datetime:
    """
    Возвращает текущее местное время салона в часовом поясе Москвы (UTC+3, Europe/Moscow)
    в виде наивного datetime (для полной совместимости с SQLite и строковыми датами).
    """
    return datetime.now(MSK_TZ).replace(tzinfo=None)

def sanitize_user_input(text: str) -> str:
    """
    Экранирует XML-теги во входящих сообщениях пользователя для предотвращения Prompt Injection.
    """
    if not text:
        return text
    if text.startswith("<system_feedback>") and text.endswith("</system_feedback>"):
        return text
    return text.replace("<", "&lt;").replace(">", "&gt;")

def resolve_date_from_trial_time(trial_time: str, checked_date: str = None) -> str | None:
    import re
    
    if not trial_time:
        return checked_date

    trial_lower = str(trial_time).lower().strip()
    
    # 1. YYYY-MM-DD
    m_iso = re.search(r"(\d{4}-\d{2}-\d{2})", trial_lower)
    if m_iso:
        return m_iso.group(1)

    now = get_msk_now()

    # 2. DD.MM.YYYY or DD.MM / DD/MM
    m_dot = re.search(r"(\d{1,2})[\.\/](\d{1,2})(?:[\.\/](\d{4}))?", trial_lower)
    if m_dot:
        day = int(m_dot.group(1))
        month = int(m_dot.group(2))
        year = int(m_dot.group(3)) if m_dot.group(3) else now.year
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 3. Относительные даты ("сегодня", "завтра", "послезавтра")
    if "завтра" in trial_lower:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    elif "послезавтра" in trial_lower:
        return (now + timedelta(days=2)).strftime("%Y-%m-%d")
    elif "сегодня" in trial_lower:
        return now.strftime("%Y-%m-%d")

    # 4. Названия месяцев на русском ("11 августа", "11 авг", "11августа")
    months_map = {
        "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5,
        "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12
    }
    m_month = re.search(r"(\d{1,2})\s*([а-яяА-Я]+)", trial_lower)
    if m_month:
        day = int(m_month.group(1))
        month_raw = m_month.group(2)
        month_prefix = month_raw[:3]
        if month_prefix in months_map:
            month = months_map[month_prefix]
            year = now.year
            try:
                return datetime(year, month, day).strftime("%Y-%m-%d")
            except ValueError:
                pass

    # 5. Дни недели ("понедельник", "вторник" и т.д.) во всех падежных формах
    weekday_map = {
        # Понедельник
        "понедельник": 0, "понедельника": 0, "понедельнику": 0, "понедельником": 0, "понедельнике": 0,
        # Вторник
        "вторник": 1, "вторника": 1, "вторнику": 1, "вторником": 1, "вторнике": 1,
        # Среда
        "среда": 2, "среды": 2, "среду": 2, "средой": 2, "среде": 2,
        # Четверг
        "четверг": 3, "четверга": 3, "четвергу": 3, "четвергом": 3, "четверге": 3,
        # Пятница
        "пятница": 4, "пятницы": 4, "пятницу": 4, "пятницей": 4, "пятнице": 4,
        # Суббота
        "суббота": 5, "субботы": 5, "субботу": 5, "субботой": 5, "субботе": 5, "суббоы": 5,
        # Воскресенье
        "воскресенье": 6, "воскресенья": 6, "воскресенью": 6, "воскресеньем": 6, "воскресении": 6,
        "воскресение": 6, "воскресения": 6,
    }
    
    target_weekday = None
    # Сортируем по убыванию длины, чтобы длинные формы совпадали первыми
    for word in sorted(weekday_map.keys(), key=len, reverse=True):
        if word in trial_lower:
            target_weekday = weekday_map[word]
            break

    # Короткие обозначения дней недели (с границами слов)
    if target_weekday is None:
        short_wd = re.search(r"\b(пн|вт|ср|чт|пт|сб|вс)\b", trial_lower)
        if short_wd:
            short_map = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6}
            target_weekday = short_map.get(short_wd.group(1))
    
    if target_weekday is None:
        return checked_date
    
    if checked_date:
        try:
            cd = datetime.strptime(checked_date, "%Y-%m-%d")
            if cd.weekday() == target_weekday:
                logger.info(f"resolve_date: checked_date {checked_date} соответствует дню недели '{trial_time}' — OK")
                return checked_date
            else:
                days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
                logger.warning(
                    f"resolve_date: checked_date {checked_date} ({days_ru[cd.weekday()]}) "
                    f"НЕ соответствует дню из trial_time '{trial_time}' (ожидался {days_ru[target_weekday]}). "
                    f"Пересчитываем дату."
                )
        except Exception as e:
            logger.debug(f"resolve_date: не удалось проверить соответствие checked_date '{checked_date}': {e}")
    
    days_ahead = (target_weekday - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    target_date = now + timedelta(days=days_ahead)
    result = target_date.strftime("%Y-%m-%d")
    days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
    logger.info(f"resolve_date: пересчитана дата {result} ({days_ru[target_weekday]}) для trial_time='{trial_time}'")
    return result


def get_booking_horizon_info(business_type: str = "gladkaya") -> tuple[int, str]:
    """
    Извлекает горизонт записи из активных регламентов в CRM.
    Возвращает (max_days_ahead, human_description).
    Например: (180, "6 месяцев") или (28, "2–4 недели").
    Фолбек: (180, "6 месяцев").
    """
    import re
    try:
        from core.db import get_store
        store = get_store(business_type)
        rules = store.regulations.list_regulations(business_type, active_only=True)
        for r in rules:
            text = f"{r.get('title', '')} {r.get('rule_text', '')}".lower()
            if "горизонт" in text or "запис" in text:
                m_months = re.search(r"(\d+)\s*(?:месяц|мес)", text)
                if m_months:
                    months = int(m_months.group(1))
                    return months * 30, f"{months} мес."
                m_weeks = re.search(r"(?:(\d+)\s*[–\-]\s*)?(\d+)\s*(?:недел)", text)
                if m_weeks:
                    weeks = int(m_weeks.group(2))
                    return weeks * 7, f"{m_weeks.group(0)}"
                m_days = re.search(r"(\d+)\s*(?:дней|дня|день)", text)
                if m_days:
                    days = int(m_days.group(1))
                    return days, f"{days} дн."
    except Exception as e:
        logger.debug(f"[Utils] Error reading booking horizon: {e}")
    return 180, "6 месяцев"


def validate_booking_date_range(trial_time: str, max_days_ahead: int | None = None, business_type: str = "gladkaya") -> tuple[bool, str, str | None]:
    """
    Проверяет, является ли дата записи актуальной:
    - Дата не должна быть в прошлом относительно текущей даты (datetime.now()).
    - Дата не должна превышать горизонт записи max_days_ahead (запись на год вперед не ведется).
    Возвращает (is_valid, error_msg, resolved_iso_date).
    """
    from datetime import datetime, timedelta
    
    if not trial_time:
        return True, "OK", None
        
    resolved_date = resolve_date_from_trial_time(trial_time)
    if not resolved_date:
        return True, "OK", None
        
    try:
        dt = datetime.strptime(resolved_date, "%Y-%m-%d").date()
        today = get_msk_now().date()
        
        if max_days_ahead is None:
            max_days_ahead, horizon_desc = get_booking_horizon_info(business_type)
        else:
            horizon_desc = f"{max_days_ahead} дней"
        
        months_ru = {
            1: "января", 2: "февраля", 3: "марта", 4: "апреля", 5: "мая", 6: "июня",
            7: "июля", 8: "августа", 9: "сентября", 10: "октября", 11: "ноября", 12: "декабря"
        }

        if dt < today:
            passed_str = f"{dt.day} {months_ru.get(dt.month, '')}"
            today_str = f"{today.day} {months_ru.get(today.month, '')}"
            return False, f"Указанная дата ({passed_str}) уже прошла (сегодня {today_str}). Запись на прошедшие даты невозможна.", resolved_date

        if dt == today:
            now_msk = get_msk_now()
            time_match = re.search(r"(\d{1,2})[:\.](\d{2})", str(trial_time))
            if time_match:
                req_h = int(time_match.group(1))
                req_m = int(time_match.group(2))
                req_time = f"{req_h:02d}:{req_m:02d}"
                now_time = now_msk.strftime("%H:%M")
                if req_time <= now_time:
                    today_str = f"{today.day} {months_ru.get(today.month, '')}"
                    return False, f"Указанное время ({req_time}) на сегодня ({today_str}) уже прошло (сейчас {now_time} МСК). Запись на прошедшее время невозможна.", resolved_date
            
        if dt > today + timedelta(days=max_days_ahead):
            return False, f"Указанная дата ({resolved_date}) находится слишком далеко в будущем (горизонт записи — {horizon_desc}). Запись на год вперед не ведется, запись открыта только на ближайшие даты.", resolved_date
            
        return True, "OK", resolved_date
    except Exception as e:
        logger.error(f"validate_booking_date_range error: {e}")
        return True, "OK", resolved_date


def detect_past_or_invalid_date_in_text(text: str, max_days_ahead: int | None = None, business_type: str = "gladkaya") -> tuple[bool, str | None, str | None]:
    """
    Сканирует текст пользователя или ассистента на наличие указания прошедших дат 
    (например, '12 августа' при текущей дате 28 августа) или дат слишком далеко в будущем.
    Возвращает (is_invalid, reason, matched_phrase), где reason: 'past' | 'far_future'.
    Игнорирует проценты, дозировки (например, '3.8%', '0.1%'), десятичные дроби и блоки [Клиент прислал фото...].
    """
    import re
    
    if not text:
        return False, None, None
        
    text_lower = text.lower()
    
    # Исключаем технический блок описания фото от Vision, чтобы не триггериться на состав/проценты с этикеток
    clean_text = re.sub(r"\[клиент прислал фото.*?\]", "", text_lower, flags=re.DOTALL).strip()
    if not clean_text:
        clean_text = text_lower

    now = get_msk_now()
    today = now.date()
    
    if max_days_ahead is None:
        max_days_ahead, _ = get_booking_horizon_info(business_type)
    
    months_map = {
        "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5,
        "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12
    }
    
    # 1. Поиск словесных дат '12 августа', '12 авг'
    m_month = re.search(r"\b(\d{1,2})\s+([а-яё]+)\b", clean_text)
    if m_month:
        day = int(m_month.group(1))
        month_word = m_month.group(2)[:3]
        if month_word in months_map and 1 <= day <= 31:
            month = months_map[month_word]
            try:
                dt = datetime(now.year, month, day).date()
                if dt < today:
                    return True, "past", m_month.group(0)
                if dt > today + timedelta(days=max_days_ahead):
                    return True, "far_future", m_month.group(0)
            except ValueError:
                pass
                
    # 2. Поиск строго цифровых дат '12.08', '12.08.2026', '12/08'
    # Исключаем проценты (3.8%), дозировки (мл, мг, г, %), и десятичные дроби
    m_dot = re.search(r"(?<![\d\w])(0?[1-9]|[12]\d|3[01])[\.\/](0?[1-9]|1[0-2])(?:\.((?:20)?\d{2}))?(?![\d%млгрктыс])\b", clean_text)
    if m_dot:
        day = int(m_dot.group(1))
        month = int(m_dot.group(2))
        raw_year = m_dot.group(3)
        if raw_year:
            year = int(raw_year) if len(raw_year) == 4 else int(f"20{raw_year}")
        else:
            year = now.year
        try:
            dt = datetime(year, month, day).date()
            if dt < today:
                return True, "past", m_dot.group(0)
            if dt > today + timedelta(days=max_days_ahead):
                return True, "far_future", m_dot.group(0)
        except ValueError:
            pass
            
    # 3. Поиск времени на сегодня (например: 'сегодня на 11', 'сегодня в 11:00', 'на 11:00 сегодня')
    m_today_time = re.search(r"\bсегодня\b.*?\b(?:на|в)?\s*(\d{1,2})(?:[:\.](\d{2}))?\b", clean_text)
    if not m_today_time:
        m_today_time = re.search(r"\b(?:на|в)?\s*(\d{1,2})(?:[:\.](\d{2}))?\b.*?\bсегодня\b", clean_text)
    if m_today_time:
        hour = int(m_today_time.group(1))
        minute = int(m_today_time.group(2)) if m_today_time.group(2) else 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            req_time = f"{hour:02d}:{minute:02d}"
            now_time = now.strftime("%H:%M")
            if req_time <= now_time:
                return True, "past", f"сегодня на {req_time}"

    return False, None, None


def setup_ipv4_only():
    original_getaddrinfo = socket.getaddrinfo

    def ipv4_only_getaddrinfo(*args, **kwargs):
        args = list(args)
        if len(args) > 2:
            if args[2] == socket.AF_UNSPEC or args[2] == 0:
                args[2] = socket.AF_INET
        elif 'family' in kwargs:
            if kwargs['family'] == socket.AF_UNSPEC or kwargs['family'] == 0:
                kwargs['family'] = socket.AF_INET
        else:
            kwargs['family'] = socket.AF_INET
        return original_getaddrinfo(*args, **kwargs)

    socket.getaddrinfo = ipv4_only_getaddrinfo


import re

HUMAN_REQUEST_REGEX = re.compile(
    r"\b(позови|позовите|соедини|соедините|передай|передайте|переключи|переключите|вызови|вызовите|пригласи|пригласите|поговорить|пообщаться|общаться|связаться|свяжитесь)\b"
    r".*\b(администратор\w*|человек\w*|оператор\w*|менеджер\w*|сотрудник\w*|руководитель\w*|админ\w*)\b"
    r"|\b(связаться с (человеком|оператором|менеджером|администратором|руководством|живым сотрудником))\b"
    r"|\b(живой оператор|настоящий человек|не робот|не бот|позови(те)? человека|позови(те)? админа)\b"
    r"|\b(нужен|хочу|можно|дайте|зови|дай)\b.*\b(человек\w*|оператор\w*|админ\w*|менеджер\w*|сотрудник\w*)\b"
    r"|\b(человек\w*|оператор\w*|админ\w*|менеджер\w*|сотрудник\w*)\b.*\b(нужен|можно|хочу|дайте)\b"
    r"|\b(человека|оператора|администратора|менеджера)\b",
    re.IGNORECASE
)

def is_human_handover_requested(text: str) -> bool:
    """
    Проверяет, содержит ли входящий текст запрос на переключение на человека/администратора/оператора.
    """
    if not text:
        return False
    return bool(HUMAN_REQUEST_REGEX.search(text))


HANDOVER_PHRASES = [
    "передаю ваш запрос",
    "передаю ваш вопрос",
    "передаю запрос",
    "передаю татьяне",
    "передаю администратору",
    "передаю оператору",
    "передаю управление",
    "наш сотрудник свяжется",
    "оператор передал управление",
    "минутку, передаю",
    "перевожу диалог",
    "переведу на",
    "[transfer_to_human]"
]

def is_handover_msg(msg: dict) -> bool:
    if not isinstance(msg, dict):
        return False
    if msg.get("role") != "assistant":
        return False
    txt = (msg.get("text") or "").lower()
    return any(phrase in txt for phrase in HANDOVER_PHRASES)

def extract_unanswered_user_messages(session_messages: list) -> tuple[str | None, list]:
    """
    Анализирует историю сообщений при снятии ИИ с паузы:
    1. Отсекает автоматические служебные сообщения (о передаче оператору) с конца истории.
    2. Извлекает все неотвеченные сообщения пользователя, идущие подряд в конце истории.
    Возвращает (unanswered_text, cleaned_session_messages).
    """
    if not session_messages:
        return None, []
        
    messages = [dict(m) for m in session_messages]
    
    # Отсекаем автоматические handover-сообщения с конца истории
    while messages and is_handover_msg(messages[-1]):
        messages.pop()
        
    # Собираем все сообщения от пользователя ('user'), идущие подряд в конце
    user_msgs = []
    while messages and messages[-1].get("role") == "user":
        user_msgs.insert(0, messages.pop().get("text", "").strip())
        
    if user_msgs:
        unanswered_text = "\n".join([m for m in user_msgs if m])
        return unanswered_text, messages
        
    return None, messages

def extract_last_operator_message(session_messages: list) -> str | None:
    """
    Извлекает последнее осмысленное сообщение оператора/мастера из конца истории (не являющееся handover заглушкой).
    """
    if not session_messages:
        return None
    for msg in reversed(session_messages):
        if msg.get("role") == "assistant":
            if not is_handover_msg(msg):
                txt = (msg.get("text") or "").strip()
                if txt and not txt.startswith("<system_feedback>"):
                    return txt
        elif msg.get("role") == "user":
            # Если дошли до сообщения пользователя, дальше вглубь не ищем
            break
    return None

def estimate_service_price(service_name: str, business_type: str = "gladkaya", default_price: float = 0.0) -> float:
    """
    Автоматически определяет базовую стоимость услуги/процедуры по названию из базы знаний/прайс-листа.
    Если передан явный default_price > 0, возвращает его.
    """
    if default_price and float(default_price) > 0:
        return float(default_price)
    
    if not service_name:
        return 0.0
    
    s_lower = str(service_name).lower().strip()

    # 0. Приоритет — актуальная цена из таблицы services в БД (источник истины ЛК)
    try:
        from core.db.store import get_store
        target_store = get_store(business_type)
        if target_store and hasattr(target_store, "get_services"):
            services = target_store.get_services() or []
            best_price = None
            best_score = 0
            s_norm = s_lower.replace("ё", "е")
            s_tokens = {t for t in re.findall(r"[a-zа-я0-9]+", s_norm) if len(t) >= 4}
            for srv in services:
                srv_price = float(srv.get("price") or 0.0)
                if srv_price <= 0:
                    continue
                srv_name = str(srv.get("name") or "").lower().strip().replace("ё", "е")
                if not srv_name:
                    continue
                if srv_name == s_norm or s_norm in srv_name or srv_name in s_norm:
                    return srv_price
                srv_tokens = {t for t in re.findall(r"[a-zа-я0-9]+", srv_name) if len(t) >= 4}
                overlap = len(s_tokens & srv_tokens)
                if overlap > best_score and overlap >= 2:
                    best_score = overlap
                    best_price = srv_price
            if best_price is not None:
                return best_price
    except Exception:
        pass

    # 1. Консультации и диагностика (Татьяна Гладкая / Салон)
    if any(k in s_lower for k in ("консультаци", "подбор уход", "диагностик", "разбор уход", "разбор косметич", "трихоскопи")):
        return 2000.0

    # 2. Ретиноевый (Желтый) пилинг и прочие пилинги / карбокситерапия
    if any(k in s_lower for k in ("желт", "жёлт", "ретино", "retinol")):
        return 4500.0
    if any(k in s_lower for k in ("пилинг", "карбокси", "biorepeel", "уходовые процедур")):
        return 3500.0
        
    # 3. Чистка лица
    if "чистк" in s_lower:
        return 3000.0
        
    # 4. Салон Форма процедуры
    if any(k in s_lower for k in ("кератин", "нанопластик")):
        return 20000.0
    if "ботокс" in s_lower and "волос" in s_lower:
        return 15000.0
    if any(k in s_lower for k in ("окрашиван", "сложное окрашиван", "airtouch", "шатуш", "балаяж")):
        return 5000.0
    if any(k in s_lower for k in ("стрижк", "укладк")):
        return 1800.0
    if "маникюр" in s_lower or "педикюр" in s_lower:
        return 1800.0
    if "макияж" in s_lower or "прическ" in s_lower:
        return 3000.0
    if "ресниц" in s_lower:
        return 2200.0
        
    # 5. IT-Школа (курсы)
    if any(k in s_lower for k in ("пробный", "пробное", "открытый урок", "знакомство")):
        return 0.0
    if any(k in s_lower for k in ("scratch", "minecraft", "робототехник", "python", "веб", "web", "unity")):
        return 4500.0

    # 6. Косметические средства (по умолчанию)
    if any(k in s_lower for k in ("ute", "myrica", "virgin hair", "aiva", "celimax", "angiopharm", "sesderma", "bioderma", "крем", "сыворотк", "бальзам", "шампунь")):
        return 2500.0
        
    return 0.0

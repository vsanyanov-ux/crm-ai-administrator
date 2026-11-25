import logging
import re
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
    cleaned = text.replace("<", "&lt;").replace(">", "&gt;")
    # Защита от подделки служебных тегов [ORDER_JSON], [CANCEL_JSON], [CHECK_SLOT], [TRANSFER_TO_HUMAN] клиентом
    cleaned = re.sub(
        r"\[\s*(/?\s*(?:ORDER|CANCEL|CHECK|TRANSFER)[-_A-Z]*)\s*\]",
        r"(\1)",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def is_llm_error_response(text: str) -> bool:
    """
    Строго проверяет, является ли строка техническим сообщением об ошибке провайдера LLM,
    не срабатывая ложно на обычные ответы ИИ со словом «Ошибка» в тексте диалога.
    """
    if not text or not str(text).strip():
        return True
    s = str(text).strip().lower()
    error_prefixes = (
        "ошибка:",
        "ошибка при подключении",
        "ошибка yandexgpt",
        "ошибка deepseek",
        "ошибка openai",
        "ошибка gigachat",
        "ошибка llm",
        "ошибка модели",
        "ошибка api",
        "error:",
    )
    return s.startswith(error_prefixes)


def safe_format_welcome(template: str, first_name: str = "Клиент") -> str:
    """Безопасное форматирование приветственного сообщения (/start) без падений на кастомных скобках."""
    safe_name = (first_name or "Клиент").strip() or "Клиент"
    if not template:
        return f"Здравствуйте, {safe_name}! Чем могу вам помочь?"
    try:
        return template.format(first_name=safe_name, name=safe_name, client_name=safe_name)
    except Exception:
        res = str(template)
        for placeholder in ("{first_name}", "{name}", "{client_name}"):
            res = res.replace(placeholder, safe_name)
        return res

_MONTHS_PREFIX_MAP = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "мае": 5,
    "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}

_WEEKDAY_MAP = {
    # Понедельник
    "понедельник": 0, "понедельника": 0, "понедельнику": 0, "понедельником": 0, "понедельнике": 0,
    # Вторник
    "вторник": 1, "вторника": 1, "вторнику": 1, "вторником": 1, "вторнике": 1,
    # Среда
    "среда": 2, "среды": 2, "среду": 2, "средой": 2, "средою": 2, "среде": 2,
    # Четверг
    "четверг": 3, "четверга": 3, "четвергу": 3, "четвергом": 3, "четверге": 3,
    # Пятница
    "пятница": 4, "пятницы": 4, "пятницу": 4, "пятницей": 4, "пятницею": 4, "пятнице": 4,
    # Суббота
    "суббота": 5, "субботы": 5, "субботу": 5, "субботой": 5, "субботою": 5, "субботе": 5, "суббоы": 5,
    # Воскресенье
    "воскресенье": 6, "воскресенья": 6, "воскресенью": 6, "воскресеньем": 6, "воскресении": 6,
    "воскресение": 6, "воскресения": 6, "воскресению": 6,
}

_SHORT_WEEKDAY_MAP = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6}


def _infer_date_with_year_rollover(month: int, day: int, today):
    """
    Определяет календарную дату для (month, day) без явно указанного года:
    - Если дата в текущем году уже прошла более чем на 180 дней (например, в ноябре/декабре
      клиент записывается на январь/февраль), переносит год на следующий (today.year + 1).
    - Недавно прошедшие даты (<= 180 дней назад, например '12 августа' при 28 августа)
      остаются в текущем году, чтобы валидатор корректно отклонил запись в прошлое.
    """
    try:
        dt_curr = datetime(today.year, month, day).date()
    except ValueError:
        try:
            return datetime(today.year + 1, month, day).date()
        except ValueError:
            return None

    if dt_curr < today and (today - dt_curr).days > 180:
        try:
            return datetime(today.year + 1, month, day).date()
        except ValueError:
            return dt_curr
    return dt_curr


def extract_normalized_time(text: str) -> str | None:
    """
    Надёжно извлекает время визита и нормализует его в формат HH:MM.
    Поддерживает форматы: '18:00', '9:00' -> '09:00', '18.00', '18-30',
    'на 18 00', 'в 14 часов', 'в 12', 'на 10'.
    Не путает даты ('12.11.2026', '25.11'), проценты ('3.8%'), возраст ('35 лет') и количество ('2 человека').
    """
    import re
    if not text:
        return None

    s = re.sub(r"\[клиент прислал фото.*?\]", " ", str(text), flags=re.DOTALL | re.IGNORECASE)
    # Вырезаем явные даты, чтобы '12.11.2026' или '25.11' не распознавались как 12:11
    s = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", s)
    s = re.sub(r"\b\d{1,2}[\.\/]\d{1,2}[\.\/](?:20)?\d{2}\b", " ", s)
    s = re.sub(r"\b(0?[1-9]|[12]\d|3[01])\/(0?[1-9]|1[0-2])\b", " ", s)
    s = re.sub(
        r"\b\d{1,2}\s*(?:янв|фев|мар|апр|май|мая|мае|июн|июл|авг|сен|окт|ноя|дек)[а-яё]*\b",
        " ",
        s,
        flags=re.IGNORECASE,
    )

    # 1. Классический формат с двоеточием HH:MM (однозначно время)
    m_colon = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)", s)
    if m_colon:
        return f"{int(m_colon.group(1)):02d}:{int(m_colon.group(2)):02d}"

    # 2. Точка или дефис HH.MM / HH-MM (защита от дат DD.MM и диапазонов '10-15 минут')
    unit_tail = r"(?!\s*(?:мин\w*|сек\w*|дн\w*|ден\w*|лет\b|год\w*|недел\w*|мес\w*|тыс\w*|руб\w*|₽|мл\b|мг\b|гр\b|г\b|кг\b|шт\w*|%))"
    for m_sep in re.finditer(r"(?<![\d\.])([01]?\d|2[0-3])([\.\-])([0-5]\d)(?![\d\.%a-zа-яё])" + unit_tail, s, flags=re.IGNORECASE):
        h = int(m_sep.group(1))
        sep = m_sep.group(2)
        mins = int(m_sep.group(3))
        prefix = s[:m_sep.start()].lower()
        has_time_prep = bool(re.search(r"(?:^|\s)(?:в|во|на|к|ко|около|после|до|время)\s*$", prefix))
        if sep == "-":
            if mins in (0, 15, 20, 30, 40, 45) or has_time_prep:
                return f"{h:02d}:{mins:02d}"
        else:
            # Для точки ('14.00', '18.30'): минуты 01..12 без двоеточия — это месяц ДД.ММ ('на 12.11'), а не 12:11!
            if mins == 0 or mins > 12:
                return f"{h:02d}:{mins:02d}"

    # 3. Пробельный формат '18 00', 'на 14 30' (как в реальном кейсе 'на 18 00')
    m_space = re.search(
        r"(?:(?:\b(?:в|во|на|к|ко|около)\s+)([01]?\d|2[0-3])\s+(00|15|20|30|40|45)\b|\b([01]?\d|2[0-3])\s+(00)\b)",
        s,
        flags=re.IGNORECASE,
    )
    if m_space:
        h = int(m_space.group(1) or m_space.group(3))
        mins = int(m_space.group(2) or m_space.group(4))
        return f"{h:02d}:{mins:02d}"

    # 4. Час без минут с предлогом или словом 'часов' ('в 12', 'на 10', 'в 14 часов')
    non_time_noun = (
        r"(?![\.\d/:])"
        r"(?!\s*(?:числ\w*|человек\w*|день|дня|дней|недел\w*|месяц\w*|раз\w*|процедур\w*|"
        r"минут\w*|мин\b|сек\w*|лет\b|год\w*|шт\w*|мл\b|мг\b|гр\b|г\b|кг\b|руб\w*|₽|%|"
        r"зон\w*|част\w*|этап\w*|сеанс\w*|курс\w*|урок\w*|занят\w*|"
        r"янв|фев|мар|апр|ма[йяе]|июн|июл|авг|сен|окт|ноя|дек))"
    )
    for m_hour in re.finditer(
        r"\b(в|во|на|к|ко)\s+([01]?\d|2[0-3])(\s*(?:час\w*|ч\.?|утра|дня|вечера))?\b" + non_time_noun,
        s,
        flags=re.IGNORECASE,
    ):
        prep = m_hour.group(1).lower()
        h = int(m_hour.group(2))
        has_explicit_unit = bool(m_hour.group(3))
        # Для 'на N' без слова 'часов' ограничиваем рабочим диапазоном 8..22, чтобы не ловить 'на 2'
        if has_explicit_unit or prep in ("в", "во", "к", "ко") and 7 <= h <= 23 or (8 <= h <= 22):
            return f"{h:02d}:00"

    return None


def _weekday_to_iso(target_weekday: int, now: datetime, checked_date: str = None, raw_label: str = "") -> str:
    if checked_date:
        try:
            cd = datetime.strptime(checked_date, "%Y-%m-%d")
            if cd.weekday() == target_weekday:
                logger.info(f"resolve_date: checked_date {checked_date} соответствует дню недели '{raw_label}' — OK")
                return checked_date
            else:
                days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
                logger.warning(
                    f"resolve_date: checked_date {checked_date} ({days_ru[cd.weekday()]}) "
                    f"НЕ соответствует дню из trial_time '{raw_label}' (ожидался {days_ru[target_weekday]}). "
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
    logger.info(f"resolve_date: пересчитана дата {result} ({days_ru[target_weekday]}) для trial_time='{raw_label}'")
    return result


def resolve_date_from_trial_time(trial_time: str, checked_date: str = None) -> str | None:
    import re

    if not trial_time:
        return checked_date

    trial_lower = str(trial_time).lower().strip()
    trial_lower = re.sub(r"\[клиент прислал фото.*?\]", " ", trial_lower, flags=re.DOTALL).strip()
    if not trial_lower:
        return checked_date

    # 1. YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", trial_lower)
    if m_iso:
        return m_iso.group(1)

    now = get_msk_now()
    today = now.date()

    # 2. DD.MM.YYYY or DD.MM / DD/MM (исключаем время '14.00'/'18.30' и проценты '3.8%')
    for m_dot in re.finditer(
        r"(?<![\d\w])(0?[1-9]|[12]\d|3[01])([\.\/])(0?[1-9]|1[0-2])(?:[\.\/]((?:20)?\d{2}))?(?![\d%млгрктыс])\b",
        trial_lower,
    ):
        day = int(m_dot.group(1))
        sep = m_dot.group(2)
        month = int(m_dot.group(3))
        raw_year = m_dot.group(4)
        prefix = trial_lower[:m_dot.start()]
        # Если написано 'в 10.10' без года после другого указателя даты — не путаем со временем
        if sep == "." and not raw_year and re.search(r"(?:^|\s)(?:в|во|к|ко)\s*$", prefix):
            continue
        if raw_year:
            year = int(raw_year) if len(raw_year) == 4 else int(f"20{raw_year}")
            try:
                return datetime(year, month, day).strftime("%Y-%m-%d")
            except ValueError:
                continue
        else:
            inferred = _infer_date_with_year_rollover(month, day, today)
            if inferred:
                return inferred.strftime("%Y-%m-%d")

    # 3. Названия месяцев на русском ("11 августа", "25 ноября", "5 января" с переходом года)
    for m_month in re.finditer(
        r"(?<!\d)(\d{1,2})\s*(янв[а-яё]*|фев[а-яё]*|мар[а-яё]*|апр[а-яё]*|ма[йяе][а-яё]*|"
        r"июн[а-яё]*|июл[а-яё]*|авг[а-яё]*|сен[а-яё]*|окт[а-яё]*|ноя[а-яё]*|дек[а-яё]*)\b"
        r"(?:\s*(20\d{2}))?",
        trial_lower,
    ):
        day = int(m_month.group(1))
        month_prefix = m_month.group(2)[:3]
        explicit_year = m_month.group(3)
        month = _MONTHS_PREFIX_MAP.get(month_prefix)
        if month and 1 <= day <= 31:
            if explicit_year:
                try:
                    return datetime(int(explicit_year), month, day).strftime("%Y-%m-%d")
                except ValueError:
                    continue
            inferred = _infer_date_with_year_rollover(month, day, today)
            if inferred:
                return inferred.strftime("%Y-%m-%d")

    # 4. Число месяца без названия месяца ("на 25 число", "25 числа", "на 26-е", "27-го")
    m_dom = re.search(
        r"\b(?:на\s+)?(0?[1-9]|[12]\d|3[01])\s*(?:-\s*(?:е|ое|го)\b(?:\s*числ\w*)?|го\s+числ\w*|\s+числ[аоуе]\b)",
        trial_lower,
    )
    if m_dom:
        day = int(m_dom.group(1))
        if day >= today.day:
            try:
                return datetime(today.year, today.month, day).strftime("%Y-%m-%d")
            except ValueError:
                pass
        next_m = 1 if today.month == 12 else today.month + 1
        next_y = today.year + 1 if today.month == 12 else today.year
        try:
            return datetime(next_y, next_m, day).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 5. Относительные даты ("послезавтра" СТРОГО перед "завтра"!, "через N дней", "через неделю")
    if re.search(r"\bпослезавтра\b", trial_lower) and not re.search(r"\bне\s+послезавтра\b", trial_lower):
        return (now + timedelta(days=2)).strftime("%Y-%m-%d")

    if re.search(r"\bчерез\s+недел[юи]\b", trial_lower):
        return (now + timedelta(days=7)).strftime("%Y-%m-%d")

    m_in_days = re.search(r"\bчерез\s+(\d{1,2}|пару|два|две|три|четыре|пять)\s*(?:день|дня|дней|сут\w*)\b", trial_lower)
    if m_in_days:
        raw_num = m_in_days.group(1)
        word_nums = {"пару": 2, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5}
        offset = word_nums.get(raw_num) if raw_num in word_nums else int(raw_num)
        return (now + timedelta(days=offset)).strftime("%Y-%m-%d")

    has_tomorrow = bool(re.search(r"\bзавтра\b", trial_lower))
    negated_tomorrow = bool(re.search(r"(?:\bне\s+завтра\b|\bзавтра\s+не\b|\bвместо\s+завтра\b|\bс\s+завтра\b)", trial_lower))
    has_today = bool(re.search(r"\bсегодня\b", trial_lower))
    negated_today = bool(re.search(r"(?:\bне\s+сегодня\b|\bсегодня\s+не\b|\bвместо\s+сегодня\b)", trial_lower))

    if has_tomorrow and not negated_tomorrow:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    if has_today and not negated_today:
        return now.strftime("%Y-%m-%d")

    # 6. Дни недели во всех падежах + краткие формы, с защитой от 'с понедельника на вторник' / 'записан на понедельник... на вторник'
    wd_words_pattern = "|".join(sorted(_WEEKDAY_MAP.keys(), key=len, reverse=True))
    wd_matches = []
    for m_wd in re.finditer(rf"\b({wd_words_pattern})\b", trial_lower):
        wd_val = _WEEKDAY_MAP[m_wd.group(1)]
        before = trial_lower[max(0, m_wd.start() - 35):m_wd.start()]
        is_source_or_neg = bool(
            re.search(
                r"(?:\bс|\bсо|\bвместо|\bкроме|\bне|\bне\s+в|\bне\s+во|\bне\s+на|"
                r"записан\w*\s+(?:в\s+|во\s+|на\s+)?|была?\s+запись\s+на)\s*$",
                before,
            )
        )
        wd_matches.append((wd_val, is_source_or_neg))

    for m_swd in re.finditer(r"\b(пн|вт|ср|чт|пт|сб|вс)\b", trial_lower):
        wd_val = _SHORT_WEEKDAY_MAP[m_swd.group(1)]
        before = trial_lower[max(0, m_swd.start() - 25):m_swd.start()]
        is_source_or_neg = bool(re.search(r"(?:\bс|\bсо|\bвместо|\bкроме|\bне|\bне\s+в|\bне\s+на)\s*$", before))
        wd_matches.append((wd_val, is_source_or_neg))

    target_weekday = None
    if wd_matches:
        non_source = [wd for wd, is_src in wd_matches if not is_src]
        target_weekday = non_source[-1] if non_source else wd_matches[-1][0]
    elif re.search(r"\bвыходн(?:ые|ых|ой|ом)\b", trial_lower):
        target_weekday = 5  # ближайшая суббота

    if target_weekday is not None:
        return _weekday_to_iso(target_weekday, now, checked_date=checked_date, raw_label=trial_time)

    # Фолбек: если было 'не завтра' / 'сегодня не могу' без другого дня, не возвращаем отвергнутую дату
    return checked_date


def extract_all_dates_from_text(text: str) -> list[str]:
    """
    Извлекает ВСЕ упомянутые даты и дни недели из сообщения (например:
    'в среду или в пятницу', '28 ноября или 3 декабря'), чтобы проактивное расписание
    подгружало слоты по каждому упомянутому дню без слепых зон.
    """
    import re
    if not text:
        return []

    text_lower = re.sub(r"\[клиент прислал фото.*?\]", " ", str(text).lower(), flags=re.DOTALL)
    now = get_msk_now()
    today = now.date()
    found: list[str] = []

    def _add(d_str: str | None):
        if d_str and d_str not in found:
            found.append(d_str)

    for m_iso in re.finditer(r"\b(\d{4}-\d{2}-\d{2})\b", text_lower):
        _add(m_iso.group(1))

    for m_dot in re.finditer(
        r"(?<![\d\w])(0?[1-9]|[12]\d|3[01])[\.\/](0?[1-9]|1[0-2])(?:[\.\/]((?:20)?\d{2}))?(?![\d%млгрктыс])\b",
        text_lower,
    ):
        day, month, raw_year = int(m_dot.group(1)), int(m_dot.group(2)), m_dot.group(3)
        if raw_year:
            year = int(raw_year) if len(raw_year) == 4 else int(f"20{raw_year}")
            try:
                _add(datetime(year, month, day).strftime("%Y-%m-%d"))
            except ValueError:
                pass
        else:
            inferred = _infer_date_with_year_rollover(month, day, today)
            if inferred:
                _add(inferred.strftime("%Y-%m-%d"))

    for m_month in re.finditer(
        r"(?<!\d)(\d{1,2})\s*(янв[а-яё]*|фев[а-яё]*|мар[а-яё]*|апр[а-яё]*|ма[йяе][а-яё]*|"
        r"июн[а-яё]*|июл[а-яё]*|авг[а-яё]*|сен[а-яё]*|окт[а-яё]*|ноя[а-яё]*|дек[а-яё]*)\b",
        text_lower,
    ):
        day = int(m_month.group(1))
        month = _MONTHS_PREFIX_MAP.get(m_month.group(2)[:3])
        if month and 1 <= day <= 31:
            inferred = _infer_date_with_year_rollover(month, day, today)
            if inferred:
                _add(inferred.strftime("%Y-%m-%d"))

    primary = resolve_date_from_trial_time(text)
    _add(primary)

    wd_words_pattern = "|".join(sorted(_WEEKDAY_MAP.keys(), key=len, reverse=True))
    for m_wd in re.finditer(rf"\b({wd_words_pattern})\b", text_lower):
        _add(_weekday_to_iso(_WEEKDAY_MAP[m_wd.group(1)], now, raw_label=m_wd.group(1)))
    for m_swd in re.finditer(r"\b(пн|вт|ср|чт|пт|сб|вс)\b", text_lower):
        _add(_weekday_to_iso(_SHORT_WEEKDAY_MAP[m_swd.group(1)], now, raw_label=m_swd.group(1)))

    return found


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
            req_time = extract_normalized_time(str(trial_time))
            if req_time:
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
    
    # 1. Поиск ВСЕХ словесных дат '12 августа', '12 авг', '5 января' (не останавливаемся на '35 лет')
    for m_month in re.finditer(
        r"\b(\d{1,2})\s*(янв[а-яё]*|фев[а-яё]*|мар[а-яё]*|апр[а-яё]*|ма[йяе][а-яё]*|"
        r"июн[а-яё]*|июл[а-яё]*|авг[а-яё]*|сен[а-яё]*|окт[а-яё]*|ноя[а-яё]*|дек[а-яё]*)\b"
        r"(?:\s*(20\d{2}))?",
        clean_text,
    ):
        day = int(m_month.group(1))
        month = _MONTHS_PREFIX_MAP.get(m_month.group(2)[:3])
        explicit_year = m_month.group(3)
        if month and 1 <= day <= 31:
            if explicit_year:
                try:
                    dt = datetime(int(explicit_year), month, day).date()
                except ValueError:
                    continue
            else:
                dt = _infer_date_with_year_rollover(month, day, today)
                if not dt:
                    continue
            if dt < today:
                return True, "past", m_month.group(0)
            if dt > today + timedelta(days=max_days_ahead):
                return True, "far_future", m_month.group(0)
                
    # 2. Поиск строго цифровых дат '12.08', '12.08.2026', '12/08'
    # Исключаем проценты (3.8%), дозировки (мл, мг, г, %), десятичные дроби и время ('в 10.10')
    for m_dot in re.finditer(
        r"(?<![\d\w])(0?[1-9]|[12]\d|3[01])([\.\/])(0?[1-9]|1[0-2])(?:[\.\/]((?:20)?\d{2}))?(?![\d%млгрктыс])\b",
        clean_text,
    ):
        day = int(m_dot.group(1))
        sep = m_dot.group(2)
        month = int(m_dot.group(3))
        raw_year = m_dot.group(4)
        prefix = clean_text[:m_dot.start()]
        if sep == "." and not raw_year and re.search(r"(?:^|\s)(?:в|во|к|ко)\s*$", prefix):
            continue
        if raw_year:
            year = int(raw_year) if len(raw_year) == 4 else int(f"20{raw_year}")
            try:
                dt = datetime(year, month, day).date()
            except ValueError:
                continue
        else:
            dt = _infer_date_with_year_rollover(month, day, today)
            if not dt:
                continue
        if dt < today:
            return True, "past", m_dot.group(0)
        if dt > today + timedelta(days=max_days_ahead):
            return True, "far_future", m_dot.group(0)
            
    # 3. Поиск времени на сегодня (например: 'сегодня на 11', 'сегодня в 11:00', 'сегодня на 11 00', 'на 11:00 сегодня')
    if re.search(r"\bсегодня\b", clean_text) and not re.search(r"\bне\s+сегодня\b|\bсегодня\s+не\b", clean_text):
        req_time = extract_normalized_time(clean_text)
        if req_time:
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


HUMAN_REQUEST_REGEX = re.compile(
    r"\b(позови|позовите|соедини|соедините|передай|передайте|переключи|переключите|вызови|вызовите|пригласи|пригласите|поговорить\s+с|пообщаться\s+с|общаться\s+с|связаться\s+с|свяжите\s+меня\s+с)\b"
    r"[^.!?\n]{0,35}?\b(администратор\w*|человек\w*|оператор\w*|менеджер\w*|сотрудник\w*|руководитель\w*|руководств\w*|админ\w*|мастер\w*|татьян\w*)\b"
    r"|\b(связаться\s+с\s+(человеком|оператором|менеджером|администратором|руководством|живым\s+сотрудником|мастером))\b"
    r"|\b(живой\s+оператор|живого\s+оператора|живой\s+человек|живого\s+человека|настоящий\s+человек|не\s+робот\w*|не\s+бот\w*|ты\s+бот|вы\s+бот|позови(те)?\s+человека|позови(те)?\s+админа)\b"
    r"|\b(нужен|нужна|хочу|дайте|зови|дай)\b[^.!?\n]{0,25}?\b(жив\w+\s+)?(оператор\w*|админ\w*|администратор\w*|менеджер\w*|сотрудник\w*)\b"
    r"|\b(нужен|дайте|зови|дай)\b[^.!?\n]{0,20}?\b(жив\w+\s+)?человек\w*\b"
    r"|\b(оператор\w*|администратор\w*|жив\w+\s+человек\w*)\s+(нужен|нужна|позовите|ответьте)\b",
    re.IGNORECASE
)

_HUMAN_REQUEST_FALSE_POSITIVE_RE = re.compile(
    r"(?:"
    r"\b(?:\d+|два|две|двух|двое|три|трех|трёх|четыре|пять|несколько|пара|пару|много|сколько)\s+человек\w*\b"
    r"|\b(?:близк\w+|родн\w+|любим\w+|друг\w+|молод\w+|пожил\w+|взросл\w+)\s+человек\w*\b"
    r"|\b(?:я\s+)?работа\w+\s+(?:менеджер\w*|администратор\w*|оператор\w*)\b"
    r"|\bя\s+(?:менеджер|администратор|оператор)\b"
    r"|\bоператор\w*\s+(?:связи|сотов\w+|мтс|билайн|мегафон|теле2|t2|йота)\b"
    r")",
    re.IGNORECASE,
)

def is_human_handover_requested(text: str) -> bool:
    """
    Проверяет, содержит ли входящий текст явный запрос на переключение на живого человека/администратора/оператора.
    Исключает бытовые фразы ('нас 2 человека', 'близкому человеку', 'работаю менеджером').
    """
    if not text:
        return False
    cleaned = _HUMAN_REQUEST_FALSE_POSITIVE_RE.sub(" ", str(text))
    return bool(HUMAN_REQUEST_REGEX.search(cleaned))


HANDOVER_PHRASES = [
    "передаю ваш запрос",
    "передаю ваш вопрос",
    "передаю ваш диалог",
    "передаю диалог",
    "передаю вас",
    "передаю запрос",
    "передала ваш запрос",
    "передала ваш диалог",
    "передал ваш запрос",
    "передал ваш диалог",
    "передал диалог",
    "передала диалог",
    "передаю татьяне",
    "передаю александре",
    "передаю администратору",
    "передаю оператору",
    "передаю мастеру",
    "передаю управление",
    "наш сотрудник свяжется",
    "свяжется с вами в ближайшее время",
    "оператор передал управление",
    "минутку, передаю",
    "перевожу диалог",
    "переведу на",
    "перевожу на",
    "[transfer_to_human]"
]

HANDOVER_REGEX = re.compile(
    r"(?:переда(?:ю|ла|л|дим|дут)|перевод(?:жу|ит|им)|перевед(?:у|ем))\s+(?:ваш\s+)?(?:диалог|запрос|вопрос|контакт|детал|сообщен|управлен|номер|обращен)"
    r"|свяж(?:ется|усь|емся)\s+с\s+вами\s+в\s+ближайш"
    r"|\[transfer_to_human\]",
    re.IGNORECASE
)

def is_handover_msg(msg: dict) -> bool:
    if not isinstance(msg, dict):
        return False
    if msg.get("role") != "assistant":
        return False
    txt = (msg.get("text") or "").lower()
    if HANDOVER_REGEX.search(txt):
        return True
    return any(phrase in txt for phrase in HANDOVER_PHRASES)

def extract_unanswered_user_messages(session_messages: list) -> tuple[str | None, list]:
    """
    Анализирует историю сообщений при снятии ИИ с паузы:
    1. Если последнее сообщение от ассистента (включая handover-сообщения) — значит клиент уже получил ответ.
       Неотвеченных сообщений нет, сессия готова ждать нового сообщения от клиента.
    2. Если в конце истории есть сообщения от пользователя ('user'), отправленные во время паузы,
       извлекает их для генерации ответа.
    Возвращает (unanswered_text, cleaned_session_messages).
    """
    if not session_messages:
        return None, []

    # Если последнее сообщение от ассистента — клиент УЖЕ получил ответ, нет неотвеченных сообщений!
    if session_messages[-1].get("role") == "assistant":
        return None, session_messages

    messages = [dict(m) for m in session_messages]
    user_msgs = []
    while messages and messages[-1].get("role") == "user":
        user_msgs.insert(0, messages.pop().get("text", "").strip())

    if user_msgs:
        unanswered_text = "\n".join([m for m in user_msgs if m])
        return unanswered_text, messages

    return None, session_messages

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
        if target_store:
            services = []
            if hasattr(target_store, "services") and hasattr(target_store.services, "get_services"):
                services = target_store.services.get_services(business_type=business_type) or []
            elif hasattr(target_store, "get_services"):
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

            # Проверка по каталогу косметики (если доступен)
            if hasattr(target_store, "cosmetics") and hasattr(target_store.cosmetics, "get_catalog"):
                try:
                    catalog = target_store.cosmetics.get_catalog(business_type=business_type, in_stock_only=False) or []
                    for item in catalog:
                        c_price = float(item.get("price") or 0.0)
                        if c_price <= 0:
                            continue
                        c_name = f"{item.get('brand', '')} {item.get('name', '')}".lower().strip().replace("ё", "е")
                        if s_norm in c_name or c_name in s_norm:
                            return c_price
                except Exception:
                    pass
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


def is_procedure_or_service(service_name: str, business_type: str = "") -> bool:
    """
    Определяет, является ли позиция очной салонной/кабинетной процедурой/услугой
    (в отличие от доставки товаров или косметических средств).
    """
    if not service_name:
        return False
    srv_lower = str(service_name).lower().strip()

    # 1. Проверка по реальному каталогу услуг в БД
    try:
        from core.db.store import get_store
        target_store = get_store(business_type)
        if target_store:
            services = []
            if hasattr(target_store, "services") and hasattr(target_store.services, "get_services"):
                services = target_store.services.get_services(business_type=business_type) or []
            elif hasattr(target_store, "get_services"):
                services = target_store.get_services() or []
            for s in services:
                s_name = str(s.get("name") or "").lower().strip()
                if s_name and (s_name == srv_lower or s_name in srv_lower or srv_lower in s_name):
                    return True
    except Exception:
        pass

    # 2. Обширный список маркеров процедур во всех отраслях (косметология, салон, парикмахерская, школа)
    proc_keywords = (
        "чистк", "пилинг", "карбокси", "консультац", "диагностик", "урок", "стрижк", "массаж", "прием", "приём",
        "prx", "биоре", "уход", "лифтинг", "rf", "аппарат", "губ", "инъекц", "ботокс", "мезо", "контурн",
        "коллаген", "плазм", "эпиляц", "депиляц", "макияж", "брови", "ресниц", "маникюр", "педикюр",
        "полировк", "окрашиван", "срез", "мыть", "укладк", "спа", "spa", "процедур", "scratch", "minecraft",
        "робототехник", "python", "веб", "web", "unity"
    )
    return any(kw in srv_lower for kw in proc_keywords)


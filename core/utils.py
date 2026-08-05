import logging
import socket

logger = logging.getLogger("ai_admin")

def sanitize_user_input(text: str) -> str:
    """
    Экранирует XML-теги во входящих сообщениях пользователя для предотвращения Prompt Injection.
    """
    if not text:
        return text
    return text.replace("<", "&lt;").replace(">", "&gt;")

def resolve_date_from_trial_time(trial_time: str, checked_date: str = None) -> str | None:
    import re
    from datetime import datetime, timedelta
    
    m = re.search(r"(\d{4}-\d{2}-\d{2})", trial_time)
    if m:
        return m.group(1)
    
    weekday_map = {
        "понедельник": 0, "вторник": 1, "среда": 2, "среды": 2,
        "четверг": 3, "четверга": 3, "пятница": 4, "пятницу": 4,
        "суббота": 5, "субботу": 5, "суббоы": 5,
        "воскресенье": 6, "воскресенья": 6,
    }
    
    trial_lower = trial_time.lower()
    target_weekday = None
    for word, wd in weekday_map.items():
        if word in trial_lower:
            target_weekday = wd
            break
    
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
        except Exception:
            pass
    
    now = datetime.now()
    days_ahead = (target_weekday - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    target_date = now + timedelta(days=days_ahead)
    result = target_date.strftime("%Y-%m-%d")
    days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
    logger.info(f"resolve_date: пересчитана дата {result} ({days_ru[target_weekday]}) для trial_time='{trial_time}'")
    return result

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
    "передаю управление",
    "наш сотрудник свяжется",
    "оператор передал управление",
    "минутку, передаю"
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



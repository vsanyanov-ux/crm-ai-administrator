import re

def normalize_phone(phone: str) -> str:
    """
    Нормализует телефон в единый формат 7XXXXXXXXXX (11 цифр, начинается с 7).
    Корректно обрабатывает пустые строки, пробелы, скобки, дефисы, +7, 8 и т.д.
    """
    if not phone:
        return ""
    
    digits = re.sub(r"\D", "", str(phone).strip())
    
    if len(digits) == 11:
        if digits.startswith("8"):
            return "7" + digits[1:]
        if digits.startswith("7"):
            return digits
    elif len(digits) == 10:
        return "7" + digits
    elif len(digits) > 11 and digits.startswith("7"):
        return digits
    
    return digits


def is_valid_phone(phone: str) -> bool:
    """
    Проверяет, является ли строка валидным телефонным номером пользователя РФ/СНГ (11 цифр).
    Отсекает WhatsApp LID-идентификаторы (14+ цифр, начинающиеся на 75179... или содержащие @lid).
    """
    if not phone:
        return False
        
    s = str(phone).strip()
    if "@lid" in s or s.endswith("@lid"):
        return False
        
    digits = re.sub(r"\D", "", s)
    
    # WhatsApp LID обычно длиннее 11 цифр (14-16 цифр)
    if len(digits) != 11:
        return False
        
    # Проверяем российские и СНГ телефонные префиксы (+7 9xx, +7 8xx, +7 3xx, +7 4xx, +7 7xx)
    if not (digits.startswith("79") or digits.startswith("78") or digits.startswith("73") or digits.startswith("74") or digits.startswith("77")):
        return False
        
    if digits.startswith("75179"):
        return False
        
    return True


def format_display_phone(real_phone: str = "", raw_chat_id: str = "") -> str:
    """
    Форматирует телефонный номер для красивого отображения в CRM и Telegram.
    Пример: 79001312982 -> +7 (900) 131-29-82.
    Если реального номера нет, форматирует chat_id (WhatsApp LID / Telegram ID).
    """
    if real_phone and is_valid_phone(real_phone):
        p = normalize_phone(real_phone)
        if len(p) == 11 and p.startswith("7"):
            return f"+7 ({p[1:4]}) {p[4:7]}-{p[7:9]}-{p[9:11]}"
        return f"+{p}"
    
    if raw_chat_id:
        chat_str = str(raw_chat_id)
        if "@lid" in chat_str:
            lid_num = chat_str.split("@")[0]
            return f"WhatsApp LID ({lid_num})"
        elif "@c.us" in chat_str:
            num = chat_str.split("@")[0]
            if is_valid_phone(num):
                p = normalize_phone(num)
                return f"+7 ({p[1:4]}) {p[4:7]}-{p[7:9]}-{p[9:11]}"
            return f"WhatsApp (+{num})"
        elif str(raw_chat_id).isdigit() and len(str(raw_chat_id)) < 11:
            return f"Telegram ID ({raw_chat_id})"
            
    return "Не указан"


def get_phone_variants(phone: str) -> set[str]:
    """
    Генерирует множество всех возможных представлений телефонного номера
    для сопоставления записей в БД и CRM (79..., +79..., 89..., 9...).
    """
    if not phone:
        return set()
        
    raw = str(phone).strip()
    norm = normalize_phone(raw)
    variants = {raw}
    
    if norm:
        variants.add(norm)
        variants.add(f"+{norm}")
        if len(norm) == 11 and norm.startswith("7"):
            variants.add(f"8{norm[1:]}")
            variants.add(norm[1:])
            
    return variants


def clean_phones_from_text(text: str) -> list[str]:
    """
    Извлекает список нормализованных телефонных номеров (10-11 цифр) из сырого текста/ячейки.
    """
    if not text:
        return []
    found = re.findall(r'\b\d{10,11}\b', str(text))
    cleaned_list = []
    for rp in found:
        cleaned = normalize_phone(rp)
        if is_valid_phone(cleaned):
            cleaned_list.append(cleaned)
    return cleaned_list

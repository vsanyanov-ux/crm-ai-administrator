import logging
import re
from agent_manager import agent_manager

logger = logging.getLogger("ai_admin")


def normalize_phone(phone: str) -> str:
    """
    Нормализует телефон в формат 7XXXXXXXXXX (11 цифр, начинается с 7).
    Обрабатывает форматы: 8XXXXXXXXXX, +7XXXXXXXXXX, 7XXXXXXXXXX, XXXXXXXXXX (10 цифр).
    """
    if not phone:
        return ""
    
    # Извлекаем только цифры
    digits = re.sub(r"\D", "", str(phone).strip())
    
    if len(digits) == 11:
        # Если 11 цифр и начинается с 8 - заменяем на 7
        if digits.startswith("8"):
            return "7" + digits[1:]
        # Если 11 цифр и начинается с 7 - оставляем как есть
        if digits.startswith("7"):
            return digits
    elif len(digits) == 10:
        # Если 10 цифр - добавляем префикс 7
        return "7" + digits
    
    return digits


def is_valid_phone(phone: str) -> bool:
    """
    Проверяет, является ли строка настоящим номером телефона, 
    а не WhatsApp LID (напр. 75179241779207), Telegram ID или служебным идентификатором.
    """
    if not phone:
        return False
    phone_str = str(phone).strip()
    if phone_str.endswith("@lid") or "@" in phone_str:
        phone_str = phone_str.split("@")[0]
    
    # 75179 — диапазон системных WhatsApp LID-идентификаторов (13-14+ цифр)
    if phone_str.startswith("75179"):
        return False
        
    digits = re.sub(r"\D", "", phone_str)
    if len(digits) < 10 or len(digits) > 12:
        return False
        
    if digits.startswith("75179"):
        return False
        
    return True


def resolve_real_phone(
    order_phone: str = None,
    sender_phone: str = None,
    chat_id: str = None,
    client_name: str = None,
    store = None
) -> str:
    """
    Определяет настоящий номер телефона клиента из доступных источников:
    1. Номер, собранный ИИ в order_phone
    2. senderPhoneNumber из метаданных WhatsApp (Green API)
    3. Поиск по имени в базе клиентов (если известно Имя)
    4. chat_id (если chat_id является обычным номером 10-11 цифр, а не LID)
    """
    if order_phone and is_valid_phone(order_phone):
        return normalize_phone(order_phone)
        
    if sender_phone and is_valid_phone(sender_phone):
        return normalize_phone(sender_phone)
        
    if store and client_name:
        try:
            clients = store.get_all_clients()
            clean_name = client_name.strip().lower()
            for c in clients:
                c_name = c.get("name", "").strip().lower()
                if c_name and (clean_name in c_name or c_name in clean_name):
                    c_phone = c.get("phone", "")
                    if is_valid_phone(c_phone):
                        return normalize_phone(c_phone)
        except Exception as e:
            logger.error(f"Ошибка сопоставления телефона по имени клиента '{client_name}': {e}")
            
    if chat_id and is_valid_phone(chat_id):
        return normalize_phone(chat_id)
        
    return ""



def validate_order_data(order_data: dict, business_type: str) -> tuple[bool, str]:
    """
    Универсальная проверка корректности собранных данных заказа/записи на базе конфигурации агента.
    """
    if not order_data:
        return False, "Данные отсутствуют."
        
    agent = agent_manager.get_agent(business_type)
    
    for rule in agent.validation:
        field = rule.get("field")
        val = str(order_data.get(field, "")).strip()
        
        min_len = rule.get("min_length", 0)
        if min_len > 0 and len(val) < min_len:
            if field == "phone":
                digits = "".join([c for c in val if c.isdigit()])
                if len(digits) < min_len:
                    return False, rule.get("error_msg", f"Поле {field} слишком короткое.")
            else:
                return False, rule.get("error_msg", f"Поле {field} слишком короткое.")
                
        expected_type = rule.get("type", "string")
        if expected_type == "integer" and val:
            try:
                int_val = int(val)
                if "min" in rule and int_val < rule["min"]:
                    return False, rule.get("error_msg", f"Значение {field} слишком мало.")
                if "max" in rule and int_val > rule["max"]:
                    return False, rule.get("error_msg", f"Значение {field} слишком велико.")
            except ValueError:
                return False, rule.get("error_msg", f"Поле {field} должно быть числом.")
                
    return True, "OK"


def normalize_order_keys(order_data: dict, business_type: str) -> dict:
    """
    Автоматически переводит старые/альтернативные ключи JSON в новые семантические
    для обеспечения отказоустойчивости в случае неточностей модели ИИ.
    """
    if not order_data:
        return order_data
    
    # НОРМАЛИЗУЕМ ТЕЛЕФОН ПРИ СОХРАНЕНИИ
    if "phone" in order_data:
        order_data["phone"] = normalize_phone(order_data["phone"])
    
    if business_type in ("cyberschool", "new_generation"):
        if "name" in order_data and "parent_name" not in order_data:
            order_data["parent_name"] = order_data["name"]
        if "street" in order_data and "trial_time" not in order_data:
            order_data["trial_time"] = order_data["street"]
        if "home" in order_data and "child_age" not in order_data:
            order_data["child_age"] = order_data["home"]
        if "apart" in order_data and "child_name" not in order_data:
            order_data["child_name"] = order_data["apart"]
            
    elif business_type in ("salon", "forma", "gladkaya"):
        if "name" in order_data and "client_name" not in order_data:
            order_data["client_name"] = order_data["name"]
        if "street" in order_data and "booking_time" not in order_data:
            order_data["booking_time"] = order_data["street"]
        if "home" in order_data and "service" not in order_data:
            order_data["service"] = order_data["home"]
            
    return order_data
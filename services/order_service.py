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


def lat_to_cyr_name(name: str) -> str:
    """Транслитерация латиницы в кириллицу для сопоставления имен (например Vladimir -> владимир)."""
    if not name:
        return ""
    trans_map = {
        "shch": "щ", "sh": "ш", "ch": "ч", "zh": "ж", "kh": "х", "ts": "ц", "ya": "я", "yu": "ю", "yo": "ё", "ye": "е",
        "a": "а", "b": "б", "v": "в", "g": "г", "d": "д", "e": "е", "z": "з", "i": "и", "j": "й", "k": "к", "l": "л",
        "m": "м", "n": "н", "o": "о", "p": "п", "r": "р", "s": "с", "t": "т", "u": "у", "f": "ф", "h": "х", "c": "ц",
        "y": "ы", "'": "", "w": "в", "x": "кс", "q": "к"
    }
    res = str(name).lower()
    for lat, cyr in trans_map.items():
        res = res.replace(lat, cyr)
    return res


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
    2. sender_phone из метаданных WhatsApp (Green API / Bridge)
    3. Номер из session_state в базе данных (проверка по всем полям сессии)
    4. Поиск по LID / сессиям / имени в базе клиентов
    5. chat_id (если chat_id является обычным номером 10-11 цифр, а не LID)
    """
    if order_phone and is_valid_phone(order_phone):
        return normalize_phone(order_phone)
        
    if sender_phone and is_valid_phone(sender_phone):
        return normalize_phone(sender_phone)

    if store and chat_id:
        try:
            clean_chat = chat_id.split("@")[0] if "@" in str(chat_id) else str(chat_id)
            candidate_sids = [
                f"whatsapp_{clean_chat}@c.us",
                f"whatsapp_{clean_chat}@lid",
                f"whatsapp_{clean_chat}"
            ]
            for sid in candidate_sids:
                state = store.get_session_state(sid)
                if state:
                    p = (
                        state.get("phone") or 
                        state.get("real_phone") or 
                        state.get("sender_phone") or 
                        state.get("sender_phone_number") or 
                        state.get("client_phone") or 
                        state.get("order_phone")
                    )
                    if p and is_valid_phone(p):
                        return normalize_phone(p)

            # Поиск во всех сессиях совпадения по lid или chat_id
            all_sessions = store.get_all_sessions()
            for sid in all_sessions.keys():
                if sid.startswith("whatsapp_"):
                    st = store.get_session_state(sid)
                    if st:
                        st_lid = st.get("lid") or st.get("lid_id")
                        st_chat = st.get("chat_id", "").split("@")[0] if st.get("chat_id") else ""
                        if clean_chat and (st_lid == clean_chat or st_chat == clean_chat):
                            p = (
                                st.get("phone") or 
                                st.get("real_phone") or 
                                st.get("sender_phone") or 
                                st.get("client_phone") or 
                                st.get("order_phone")
                            )
                            if p and is_valid_phone(p):
                                return normalize_phone(p)
        except Exception as e:
            logger.error(f"Ошибка проверки session_state в resolve_real_phone: {e}")

    if store and client_name:
        try:
            clean_name = client_name.strip().lower()
            if clean_name not in ["клиент", "оператор", "администратор", "пользователь"]:
                cyr_var = lat_to_cyr_name(clean_name)
                name_vars = [clean_name]
                if cyr_var and cyr_var != clean_name:
                    name_vars.append(cyr_var)
                
                clients = store.get_all_clients()
                for c in clients:
                    c_name = c.get("name", "").strip().lower()
                    if c_name:
                        for n_var in name_vars:
                            if len(n_var) >= 3 and (n_var in c_name or c_name in n_var):
                                c_phone = c.get("phone", "")
                                if is_valid_phone(c_phone):
                                    return normalize_phone(c_phone)

                # Поиск имени в сохраненных сессиях
                all_sessions = store.get_all_sessions()
                for sid in all_sessions.keys():
                    st = store.get_session_state(sid)
                    if st:
                        st_name = (st.get("client_name") or st.get("name") or "").strip().lower()
                        if st_name and st_name not in ["клиент", "оператор", "администратор"]:
                            for n_var in name_vars:
                                if len(n_var) >= 3 and (n_var in st_name or st_name in n_var):
                                    st_p = (
                                        st.get("phone") or 
                                        st.get("real_phone") or 
                                        st.get("sender_phone") or 
                                        st.get("client_phone")
                                    )
                                    if st_p and is_valid_phone(st_p):
                                        return normalize_phone(st_p)
        except Exception as e:
            logger.error(f"Ошибка сопоставления телефона по имени клиента '{client_name}': {e}")
            
    if chat_id and is_valid_phone(chat_id):
        return normalize_phone(chat_id)
        
    return ""


def format_display_phone(real_phone: str = "", raw_chat_id: str = "") -> str:
    """
    Форматирует телефон для отображения в Telegram / UI.
    Если есть валидный номер, возвращает '+79001312982'.
    Если номер не валидный и chat_id — LID, возвращает 'LID: 75179241779207'.
    """
    if real_phone and is_valid_phone(real_phone):
        return f"+{normalize_phone(real_phone)}"
        
    clean_raw = str(raw_chat_id).split("@")[0] if "@" in str(raw_chat_id) else str(raw_chat_id)
    if is_valid_phone(clean_raw):
        return f"+{normalize_phone(clean_raw)}"
        
    if clean_raw:
        return f"LID: {clean_raw}"
        
    return "Не определен"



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
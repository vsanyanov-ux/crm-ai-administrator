import logging
import requests

logger = logging.getLogger(__name__)

def send_to_alfacrm(hostname: str, email: str, api_key: str, branch_id: int, lead_source_id: int | None, phone: str, name: str, note: str) -> dict:
    """
    Отправляет лида в API AlfaCRM.
    Если hostname, email или api_key не настроены, работает в режиме эмуляции (MOCK).
    """
    # Нормализуем hostname (убираем http/https и слеши, если пользователь ввел URL целиком)
    if hostname:
        hostname = hostname.replace("https://", "").replace("http://", "").strip("/")
        
    is_mock = (
        not hostname or 
        not email or 
        not api_key or 
        "your_" in hostname or 
        "your_" in email or 
        "your_" in api_key
    )

    if is_mock:
        logger.info(
            f"[MOCK] API-параметры AlfaCRM отсутствуют или не заполнены.\n"
            f"Имитируем создание лида. Параметры, которые были бы отправлены в API:\n"
            f"  - Имя клиента/родителя: {name}\n"
            f"  - Телефон: {phone}\n"
            f"  - ID филиала (branch_ids): [{branch_id}]\n"
            f"  - Источник (lead_source_id): {lead_source_id}\n"
            f"  - Примечание (note):\n"
            f"    ==================================================\n"
            f"    {note.replace('\n', '\n    ')}\n"
            f"    =================================================="
        )
        return {
            "result": "success",
            "mock": True,
            "message": "Лид успешно сэмулирован для AlfaCRM (режим MOCK)",
            "customer_id": 9999
        }

    # 1. Авторизация в AlfaCRM для получения токена
    login_url = f"https://{hostname}/v2api/auth/login"
    login_payload = {
        "email": email,
        "api_key": api_key
    }

    try:
        logger.info(f"Авторизация в AlfaCRM API: {login_url}")
        login_response = requests.post(login_url, json=login_payload, timeout=10)
        
        if login_response.status_code != 200:
            logger.error(f"Ошибка авторизации AlfaCRM: Код {login_response.status_code}, Ответ: {login_response.text}")
            return {
                "result": "error",
                "error": "auth_failed",
                "details": f"Status code: {login_response.status_code}. Response: {login_response.text}"
            }
            
        login_data = login_response.json()
        token = login_data.get("token")
        if not token:
            logger.error(f"Токен не найден в ответе авторизации: {login_data}")
            return {
                "result": "error",
                "error": "token_missing",
                "details": str(login_data)
            }
            
        logger.info("Успешно получен авторизационный токен AlfaCRM.")
        
    except Exception as e:
        logger.exception("Исключение при авторизации в AlfaCRM")
        return {
            "result": "error",
            "error": "auth_request_failed",
            "details": str(e)
        }

    # 2. Создание лида (клиента) в AlfaCRM
    create_url = f"https://{hostname}/v2api/{branch_id}/customer/create"
    headers = {
        "X-ALFACRM-TOKEN": token,
        "Content-Type": "application/json"
    }
    
    # Формируем тело запроса
    # legal_type = 1 (физлицо), is_study = 0 (лид / не обучается)
    customer_payload = {
        "name": name,
        "phone": phone,
        "legal_type": 1,
        "is_study": 0,
        "branch_ids": [branch_id],
        "note": note
    }
    
    if lead_source_id is not None:
        customer_payload["lead_source_id"] = lead_source_id

    try:
        logger.info(f"Создание клиента в AlfaCRM API: {create_url} с параметрами: {customer_payload}")
        response = requests.post(create_url, json=customer_payload, headers=headers, timeout=10)
        
        if response.status_code == 200:
            result = response.json()
            logger.info(f"Ответ от AlfaCRM API при создании лида: {result}")
            # Возвращаем стандартизованный ответ
            return {
                "result": "success",
                "mock": False,
                "data": result
            }
        else:
            logger.error(f"Ошибка создания лида AlfaCRM: Код {response.status_code}, Ответ: {response.text}")
            return {
                "result": "error",
                "error": f"http_status_{response.status_code}",
                "details": response.text
            }
            
    except Exception as e:
        logger.exception("Исключение при создании клиента в AlfaCRM")
        return {
            "result": "error",
            "error": "create_failed",
            "details": str(e)
        }

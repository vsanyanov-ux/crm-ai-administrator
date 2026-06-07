import logging
import requests

logger = logging.getLogger(__name__)

def send_to_frontpad(secret: str, phone: str, name: str, street: str, home: str, apart: str, pod: str, et: str, descr: str, products: list) -> dict:
    """
    Отправляет заказ в API Frontpad.
    Если secret не передан, работает в режиме эмуляции (MOCK).
    """
    if not secret or secret == "your_frontpad_api_secret_here":
        logger.info("[MOCK] API-ключ Frontpad отсутствует. Работаем в режиме эмуляции.")
        return {
            "result": "success",
            "mock": True,
            "message": "Заказ успешно сэмулирован для Frontpad (режим MOCK)"
        }

    url = "https://app.frontpad.ru/api/index.php?new_order"
    
    # Формируем плоский словарь параметров для form-data/urlencoded
    payload = {
        "secret": secret,
        "phone": phone,
        "name": name,
        "street": street,
        "home": home,
        "apart": apart,
        "pod": pod,
        "et": et,
        "descr": descr
    }
    
    # Добавляем массивы товаров в формате product[0]=101, product_kol[0]=1
    for idx, item in enumerate(products):
        payload[f"product[{idx}]"] = item["sku"]
        payload[f"product_kol[{idx}]"] = item["kol"]

    try:
        safe_payload = {k: v for k, v in payload.items() if k != "secret"}
        logger.info(f"Отправка запроса в Frontpad API: {url} с параметрами: {safe_payload}")
        response = requests.post(url, data=payload, timeout=10)
        
        if response.status_code == 200:
            result = response.json()
            logger.info(f"Ответ от Frontpad API: {result}")
            return result
        else:
            logger.error(f"Ошибка Frontpad API: Код {response.status_code}, Ответ: {response.text}")
            return {
                "result": "error",
                "error": f"http_status_{response.status_code}",
                "details": response.text
            }
    except Exception as e:
        logger.exception("Исключение при отправке запроса в Frontpad")
        return {
            "result": "error",
            "error": "request_failed",
            "details": str(e)
        }

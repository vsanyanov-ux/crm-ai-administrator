import logging
import requests
import time
import re

from core.config import get_maxbot_token

logger = logging.getLogger("ai_admin")

def send_maxbot_message(chat_id: str, text: str, max_retries: int = 3, business_type: str = "cyberschool"):
    """
    Отправляет текстовое сообщение в Yandex Messenger (MAX) через Bot API с повторными попытками.
    """
    token = get_maxbot_token(business_type)
    if not token or "your_maxbot" in token:
        logger.warning(f"[MOCK] MaxBot Token для {business_type} отсутствует. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return
        
    url = f"https://platform-api.max.ru/messages?chat_id={chat_id}"
    headers = {
        "Authorization": token,
        "Content-Type": "application/json; charset=utf-8"
    }
    
    # Пытаемся отправить как HTML
    payload = {
        "text": text,
        "format": "html"
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Отправка сообщения в MaxBot chat_id {chat_id} (попытка {attempt}/{max_retries}): {text[:100]}...")
            res = requests.post(url, json=payload, headers=headers, timeout=5)
            if res.status_code != 200:
                logger.error(f"Ошибка отправки в MaxBot (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                
                # Если ошибка вызвана разметкой, пробуем очистить от тегов и отправить как обычный текст
                if res.status_code == 400 and ("parse" in res.text.lower() or "format" in res.text.lower()):
                    logger.warning("Обнаружена ошибка форматирования. Повторяю отправку без HTML разметки...")
                    plain_payload = {
                        "text": re.sub(r"<[^>]*>", "", text)
                    }
                    res_plain = requests.post(url, json=plain_payload, headers=headers, timeout=5)
                    if res_plain.status_code == 200:
                        logger.info("Сообщение успешно отправлено в MaxBot в текстовом режиме без HTML.")
                        return
                
                if attempt == max_retries:
                    break
                time.sleep(0.2)
            else:
                logger.info(f"Сообщение успешно отправлено в MaxBot chat_id {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в MaxBot (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в MaxBot исчерпаны")
                break
            time.sleep(0.2)

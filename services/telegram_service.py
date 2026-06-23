import logging
import requests
import time

from core.config import get_telegram_token

logger = logging.getLogger("ai_admin")

def send_telegram_message(chat_id: int, text: str, max_retries: int = 3, business_type: str = "cyberschool"):
    """
    Отправляет текстовое сообщение в Telegram через Bot API с повторными попытками.
    """
    token = get_telegram_token(business_type)
    if not token or "your_telegram" in token:
        logger.warning(f"[MOCK] Telegram Token для {business_type} отсутствует. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return
        
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Отправка сообщения в Telegram chat_id {chat_id} (попытка {attempt}/{max_retries}): {text[:100]}...")
            res = requests.post(url, json=payload, timeout=2)
            if res.status_code != 200:
                logger.error(f"Ошибка отправки в Telegram (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                
                # Если ошибка вызвана некорректными HTML-тегами (например, сгенерированными ИИ), пробуем отправить как простой текст
                if res.status_code == 400 and ("can't parse entities" in res.text or "parse" in res.text.lower()):
                    logger.warning("Обнаружена ошибка разметки. Повторяю отправку сообщения в Telegram без HTML-форматирования...")
                    plain_payload = payload.copy()
                    plain_payload.pop("parse_mode", None)
                    # Дополнительно очищаем текст от любых XML-подобных тегов для надежности
                    import re
                    plain_payload["text"] = re.sub(r"<[^>]*>", "", text)
                    res_plain = requests.post(url, json=plain_payload, timeout=2)
                    if res_plain.status_code == 200:
                        logger.info("Сообщение успешно отправлено в Telegram в текстовом режиме без HTML.")
                        return
                
                if attempt == max_retries:
                    break
                time.sleep(0.2)
            else:
                logger.info(f"Сообщение успешно отправлено в Telegram chat_id {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в Telegram (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в Telegram исчерпаны")
                break
            time.sleep(0.2)


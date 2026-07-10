import os
import logging
import requests
import time
import re

logger = logging.getLogger("ai_admin")

def convert_markdown_to_whatsapp(text: str) -> str:
    """
    Конвертирует markdown-разметку в формат WhatsApp API (Green-API).
    В WhatsApp для жирного текста используется *текст* (одна звездочка с каждой стороны),
    а не **текст** как в обычном markdown.
    """
    # Жирный: **текст** -> *текст*
    text = re.sub(r'\*\*(?=\S)([^\n*]+?)(?<=\S)\*\*', r'*\1*', text)
    # Курсив: *текст* -> уже правильный формат для WhatsApp (оставляем как есть)
    # Зачеркивание: ~~текст~~ -> ~текст~ (WhatsApp поддерживает)
    text = re.sub(r'~~(?=\S)([^\n~]+?)(?<=\S)~~', r'~\1~', text)
    return text

def send_whatsapp_message(chat_id: str, text: str, max_retries: int = 3):
    """
    Отправляет текстовое сообщение в WhatsApp через Green-API.
    """
    id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
    token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()
    
    # Конвертируем markdown в формат WhatsApp
    text = convert_markdown_to_whatsapp(text)
    
    if not id_instance or not token_instance:
        logger.warning(f"[MOCK] Green-API Credentials отсутствуют. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return
        
    url = f"https://api.green-api.com/waInstance{id_instance}/sendMessage/{token_instance}"
    payload = {
        "chatId": chat_id,
        "message": text
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Отправка сообщения в WhatsApp {chat_id} (попытка {attempt}/{max_retries}): {text[:100]}...")
            res = requests.post(url, json=payload, timeout=5)
            if res.status_code != 200:
                logger.error(f"Ошибка отправки в WhatsApp (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                if attempt == max_retries:
                    break
                time.sleep(0.5)
            else:
                logger.info(f"Сообщение успешно отправлено в WhatsApp {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в WhatsApp (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в WhatsApp исчерпаны")
                break
            time.sleep(0.5)
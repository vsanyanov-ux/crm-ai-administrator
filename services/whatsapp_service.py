import os
import logging
import requests
import time
import re
import threading

logger = logging.getLogger("ai_admin")

_recent_bot_messages = {}
_recent_bot_lock = threading.Lock()

def _normalize_text_for_comparison(text: str) -> str:
    if not text:
        return ""
    # Normalizes newlines, removes markdown formatting symbols, and trims extra whitespace
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r'[*_~`]', '', t)
    t = re.sub(r'\s+', ' ', t).strip().lower()
    return t

def register_recent_bot_message(chat_id: str, text: str, id_message: str = None):
    """
    Регистрирует сообщение, отправленное ботом, чтобы вебхук исходящих сообщений
    не путал его с ответом живого оператора.
    """
    now = time.time()
    clean = text.strip()
    norm = _normalize_text_for_comparison(clean)
    with _recent_bot_lock:
        if chat_id not in _recent_bot_messages:
            _recent_bot_messages[chat_id] = []
        _recent_bot_messages[chat_id].append({
            "text": clean, 
            "norm": norm, 
            "idMessage": id_message, 
            "ts": now
        })
        # Очистка устаревших записей (> 300 сек)
        _recent_bot_messages[chat_id] = [m for m in _recent_bot_messages[chat_id] if now - m["ts"] < 300.0]

def is_recent_bot_message(chat_id: str, text: str = "", id_message: str = None) -> bool:
    """
    Проверяет, являлось ли исходящее сообщение ответом самого бота за последние 5 минут.
    """
    now = time.time()
    clean = text.strip() if text else ""
    norm = _normalize_text_for_comparison(clean) if clean else ""
    
    with _recent_bot_lock:
        msgs = _recent_bot_messages.get(chat_id, [])
        for m in msgs:
            if now - m["ts"] >= 300.0:
                continue
            # 1. Точное совпадение по idMessage (если передано)
            if id_message and m.get("idMessage") and m["idMessage"] == id_message:
                return True
            # 2. Совпадение по нормализованному тексту (точный поверхностный текст)
            if norm and m.get("norm") and norm == m["norm"]:
                return True
            # 3. Точное совпадение по исходному тексту
            if clean and m.get("text") and m["text"] == clean:
                return True
    return False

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
    
    # Регистрируем отправляемое ботом сообщение в реестре
    register_recent_bot_message(chat_id, text)
    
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
                try:
                    res_data = res.json()
                    sent_id = res_data.get("idMessage")
                    if sent_id:
                        register_recent_bot_message(chat_id, text, id_message=sent_id)
                except Exception as json_err:
                    logger.debug(f"Не удалось извлечь idMessage из ответа Green-API: {json_err}")
                logger.info(f"Сообщение успешно отправлено в WhatsApp {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в WhatsApp (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в WhatsApp исчерпаны")
                break
            time.sleep(0.5)
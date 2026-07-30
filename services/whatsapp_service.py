import os
import logging
import requests
import time
import re
import threading

logger = logging.getLogger("ai_admin")

_recent_bot_messages = {}
_recent_bot_lock = threading.Lock()

BRIDGE_URL = os.getenv("WHATSAPP_BRIDGE_URL", "http://localhost:3001").rstrip("/")

def _normalize_text_for_comparison(text: str) -> str:
    if not text:
        return ""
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
        _recent_bot_messages[chat_id] = [m for m in _recent_bot_messages[chat_id] if now - m["ts"] < 300.0]

def is_recent_bot_message(chat_id: str, text: str = "", id_message: str = None) -> bool:
    """
    Проверяет, являлось ли исходящее сообщение ответом самого бота за последние 5 минут.
    Сравнивает со всеми недавно зарегистрированными сообщениями бота (учитывая возможные различия в LID/phone mapping).
    """
    now = time.time()
    clean = text.strip() if text else ""
    norm = _normalize_text_for_comparison(clean) if clean else ""
    
    with _recent_bot_lock:
        all_candidate_msgs = []
        if chat_id in _recent_bot_messages:
            all_candidate_msgs.extend(_recent_bot_messages[chat_id])
        for cid, msgs in _recent_bot_messages.items():
            if cid != chat_id:
                all_candidate_msgs.extend(msgs)
                
        for m in all_candidate_msgs:
            if now - m["ts"] >= 300.0:
                continue
            if id_message and m.get("idMessage") and m["idMessage"] == id_message:
                return True
            if norm and m.get("norm") and norm == m["norm"]:
                return True
            if clean and m.get("text") and m["text"] == clean:
                return True
    return False

def convert_markdown_to_whatsapp(text: str) -> str:
    """
    Конвертирует markdown-разметку в формат WhatsApp API.
    """
    text = re.sub(r'\*\*(?=\S)([^\n*]+?)(?<=\S)\*\*', r'*\1*', text)
    text = re.sub(r'~~(?=\S)([^\n~]+?)(?<=\S)~~', r'~\1~', text)
    return text

def get_whatsapp_provider() -> str:
    """
    Возвращает текущий активный провайдер отправки WhatsApp сообщений.
    По умолчанию: whatsapp-web (если доступен), затем greenapi (если ключи в .env), иначе mock.
    """
    env_provider = os.getenv("WHATSAPP_PROVIDER", "").strip().lower()
    if env_provider:
        return env_provider

    # Проверяем доступность локального моста whatsapp-web
    try:
        res = requests.get(f"{BRIDGE_URL}/status", timeout=1)
        if res.status_code == 200:
            return "whatsapp-web"
    except Exception:
        pass

    # Проверяем ключи Green-API
    id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
    token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()
    if id_instance and token_instance:
        return "greenapi"

    return "mock"

def get_whatsapp_bridge_status() -> dict:
    """
    Возвращает состояние локального WhatsApp Web моста (включая QR код для сканирования).
    """
    provider = get_whatsapp_provider()
    
    if provider == "greenapi":
        return {
            "provider": "greenapi",
            "status": "READY",
            "authenticated": True,
            "qr": None,
            "message": "Используется Green-API Инстанс"
        }
        
    try:
        res = requests.get(f"{BRIDGE_URL}/status", timeout=2)
        if res.status_code == 200:
            data = res.json()
            data["provider"] = "whatsapp-web"
            return data
    except Exception as e:
        logger.debug(f"Не удалось связаться с WhatsApp Bridge по адресу {BRIDGE_URL}: {e}")
        
    return {
        "provider": "mock" if provider == "mock" else "whatsapp-web",
        "status": "DISCONNECTED",
        "authenticated": False,
        "qr": None,
        "message": "Мост WhatsApp Web не запущен. Для запуска выполните `npm start` в папке `whatsapp_bridge`."
    }

def send_whatsapp_message(chat_id: str, text: str, max_retries: int = 3):
    """
    Отправляет текстовое сообщение в WhatsApp через активный провайдер (WhatsApp Web Bridge / GreenAPI / Mock).
    """
    provider = get_whatsapp_provider()
    text = convert_markdown_to_whatsapp(text)
    register_recent_bot_message(chat_id, text)
    
    # 1. ПРОВАЙДЕР WHATSAPP-WEB (Node.js Sidecar)
    if provider == "whatsapp-web":
        url = f"{BRIDGE_URL}/send-message"
        payload = {"chatId": chat_id, "message": text}
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"[WhatsApp Web] Отправка в {chat_id} (попытка {attempt}/{max_retries}): {text[:60]}...")
                res = requests.post(url, json=payload, timeout=8)
                if res.status_code == 200:
                    res_data = res.json()
                    sent_id = res_data.get("idMessage")
                    if sent_id:
                        register_recent_bot_message(chat_id, text, id_message=sent_id)
                    logger.info(f"[WhatsApp Web] Сообщение успешно отправлено в {chat_id}")
                    return res_data
                else:
                    logger.error(f"[WhatsApp Web] Ошибка отправки ({res.status_code}): {res.text}")
                    if attempt < max_retries:
                        time.sleep(1)
            except Exception as e:
                logger.warning(f"[WhatsApp Web] Исключение при отправке (попытка {attempt}): {e}")
                if attempt == max_retries:
                    logger.error("Все попытки отправки через WhatsApp Web исчерпаны. Переключаемся в Mock.")
                    break
                time.sleep(1)
        # Fallback на mock при ошибке
        provider = "mock"

    # 2. ПРОВАЙДЕР GREENAPI
    if provider == "greenapi":
        id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
        token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()
        if id_instance and token_instance:
            url = f"https://api.green-api.com/waInstance{id_instance}/sendMessage/{token_instance}"
            payload = {"chatId": chat_id, "message": text}
            for attempt in range(1, max_retries + 1):
                try:
                    logger.info(f"[GreenAPI] Отправка в {chat_id} (попытка {attempt}/{max_retries}): {text[:60]}...")
                    res = requests.post(url, json=payload, timeout=5)
                    if res.status_code == 200:
                        try:
                            res_data = res.json()
                            sent_id = res_data.get("idMessage")
                            if sent_id:
                                register_recent_bot_message(chat_id, text, id_message=sent_id)
                        except Exception:
                            pass
                        logger.info(f"[GreenAPI] Сообщение успешно отправлено в {chat_id}")
                        return
                    else:
                        logger.error(f"[GreenAPI] Ошибка ({res.status_code}): {res.text}")
                        time.sleep(0.5)
                except Exception as e:
                    logger.warning(f"[GreenAPI] Исключение: {e}")
                    time.sleep(0.5)

    # 3. MOCK ПРОВАЙДЕР (Симуляция для тестов без ключей/моста)
    logger.info(f"[MOCK WhatsApp] Имитация отправки в chat_id {chat_id}: {text}")
    return {"status": "mock", "chatId": chat_id}
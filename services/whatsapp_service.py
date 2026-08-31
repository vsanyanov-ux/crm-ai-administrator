import os
import logging
import requests
import time
import re
import threading
import asyncio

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

_last_bridge_status = None
_last_bridge_check_ts = 0.0

def get_whatsapp_provider() -> str:
    """
    Возвращает текущий активный провайдер отправки WhatsApp сообщений.
    По умолчанию: whatsapp-web (если доступен мост whatsapp_bridge), иначе mock.
    """
    env_provider = os.getenv("WHATSAPP_PROVIDER", "").strip().lower()
    if env_provider:
        return env_provider

    status = get_whatsapp_bridge_status()
    if status.get("status") == "CONNECTED" or status.get("provider") == "whatsapp-web":
        return "whatsapp-web"

    return "mock"

def get_whatsapp_bridge_status() -> dict:
    """
    Возвращает состояние локального WhatsApp Web моста (включая QR код для сканирования).
    Кэширует ответ на 3 секунды для предотвращения блокировок event loop.
    """
    global _last_bridge_status, _last_bridge_check_ts
    now = time.time()
    if _last_bridge_status and (now - _last_bridge_check_ts < 3.0):
        return _last_bridge_status

    try:
        res = requests.get(f"{BRIDGE_URL}/status", timeout=0.3)
        if res.status_code == 200:
            data = res.json()
            data["provider"] = "whatsapp-web"
            _last_bridge_status = data
            _last_bridge_check_ts = now
            return data
    except Exception as e:
        logger.debug(f"Не удалось связаться с WhatsApp Bridge по адресу {BRIDGE_URL}: {e}")

    result = {
        "provider": "mock",
        "status": "DISCONNECTED",
        "authenticated": False,
        "qr": None,
        "message": "Мост WhatsApp Web не запущен. Для запуска выполните `npm start` в папке `whatsapp_bridge`."
    }
    _last_bridge_status = result
    _last_bridge_check_ts = now
    return result

async def async_send_whatsapp_message(chat_id: str, text: str, max_retries: int = 3) -> dict:
    """
    Асинхронно отправляет текстовое сообщение в WhatsApp через httpx.AsyncClient.
    """
    provider = get_whatsapp_provider()
    text = convert_markdown_to_whatsapp(text)
    register_recent_bot_message(chat_id, text)

    if provider == "whatsapp-web":
        url = f"{BRIDGE_URL}/send-message"
        payload = {"chatId": chat_id, "message": text}
        import httpx
        async with httpx.AsyncClient(timeout=6.0) as client:
            for attempt in range(1, max_retries + 1):
                try:
                    logger.info(f"[WhatsApp Web] Асинхронная отправка в {chat_id} (попытка {attempt}/{max_retries}): {text[:60]}...")
                    res = await client.post(url, json=payload)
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
                            await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                except httpx.ConnectError as e:
                    logger.warning(f"[WhatsApp Web] Мост WhatsApp недоступен ({BRIDGE_URL}): {e}. Переключаемся в Mock.")
                    break
                except Exception as e:
                    logger.warning(f"[WhatsApp Web] Исключение при отправке (попытка {attempt}): {e}")
                    if attempt == max_retries:
                        logger.error("Все попытки отправки через WhatsApp Web исчерпаны. Переключаемся в Mock.")
                        break
                    await asyncio.sleep(0.5 * (2 ** (attempt - 1)))

    logger.info(f"[MOCK WhatsApp] Имитация отправки в chat_id {chat_id}: {text}")
    return {"status": "mock", "chatId": chat_id}


def send_whatsapp_message(chat_id: str, text: str, max_retries: int = 3):
    """
    Отправляет текстовое сообщение в WhatsApp через активный провайдер (WhatsApp Web Bridge / Mock).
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
                res = requests.post(url, json=payload, timeout=4)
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
            except requests.exceptions.ConnectionError as e:
                logger.warning(f"[WhatsApp Web] Мост WhatsApp недоступен ({BRIDGE_URL}): {e}. Переключаемся в Mock.")
                break
            except Exception as e:
                logger.warning(f"[WhatsApp Web] Исключение при отправке (попытка {attempt}): {e}")
                if attempt == max_retries:
                    logger.error("Все попытки отправки через WhatsApp Web исчерпаны. Переключаемся в Mock.")
                    break
                time.sleep(1)
        # Fallback на mock при ошибке
        provider = "mock"

    # 3. MOCK ПРОВАЙДЕР (Симуляция для тестов без ключей/моста)
    logger.info(f"[MOCK WhatsApp] Имитация отправки в chat_id {chat_id}: {text}")
    return {"status": "mock", "chatId": chat_id}
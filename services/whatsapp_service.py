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

# Переменные состояния детектора сессии WhatsApp
_current_session_status = "INITIALIZING"
_last_disconnect_alert_ts = 0.0
_last_alert_status = None
_was_authenticated = False
_alert_lock = threading.Lock()
_COOLDOWN_ALERT_SECONDS = 3600.0  # Повторный алерт не чаще 1 раза в час при продолжающемся отключении

def get_qr_scan_url() -> str:
    """
    Возвращает URL страницы сканирования QR-кода WhatsApp.
    """
    from core.config import APP_PUBLIC_URL
    return f"{APP_PUBLIC_URL}/whatsapp/qr"

def send_whatsapp_session_disconnect_alert(status: str = "QR_READY", details: str = "", qr_data_url: str = None) -> list:
    """
    Мгновенно рассылает алерт администратору и разработчику в Telegram:
    «Внимание, WhatsApp отключен, перейдите по ссылке для повторного сканирования QR»
    """
    from services.telegram_service import broadcast_telegram_alert
    qr_url = get_qr_scan_url()
    
    status_label = {
        "QR_READY": "Сброшена авторизация (требуется сканирование QR-кода)",
        "DISCONNECTED": "Сессия отключена",
        "AUTH_FAILURE": "Сбой аутентификации WhatsApp Web",
        "FROZEN": "Браузер WhatsApp завис и перезапускается"
    }.get(status, status)
    
    notify_text = (
        f"🚨 <b>Внимание, WhatsApp отключен!</b>\n\n"
        f"Статус: <b>{status_label}</b>\n"
        f"Сессия WhatsApp Web разлогинена или сбросилась.\n\n"
        f"📱 <b>Перейдите по ссылке для повторного сканирования QR:</b>\n"
        f"{qr_url}\n\n"
        f"⚠️ <i>Бот временно не может принимать и отправлять сообщения клиентам в WhatsApp до авторизации. "
        f"Откройте WhatsApp на телефоне ➔ Связанные устройства ➔ Привязать устройство.</i>"
    )
    
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "📲 Отсканировать QR-код", "url": qr_url}
            ],
            [
                {"text": "🔄 Проверить статус WhatsApp", "callback_data": "wa_check_status"}
            ]
        ]
    }
    
    logger.warning(f"[WhatsApp Session Detector] 🚨 Отправка экстренного алерта об отвале сессии WhatsApp: {status}")
    return broadcast_telegram_alert(text=notify_text, reply_markup=reply_markup, business_type="salon")


def send_whatsapp_session_recovered_alert(phone: str = None) -> list:
    """
    Рассылает уведомление об успешном подключении WhatsApp и готовности к работе.
    """
    from services.telegram_service import broadcast_telegram_alert
    from core.config import APP_PUBLIC_URL
    
    phone_str = f"+{phone}" if phone and not phone.startswith("+") else (phone or "Авторизован")
    notify_text = (
        f"✅ <b>WhatsApp успешно подключен и готов к работе!</b>\n\n"
        f"📱 <b>Номер аккаунта:</b> {phone_str}\n"
        f"🟢 <i>Сессия активна. ИИ-ассистент принимает и отправляет сообщения клиентам в штатном режиме.</i>\n\n"
        f"🔗 <a href=\"{APP_PUBLIC_URL}/crm\">Перейти в панель CRM</a>"
    )
    
    logger.info("[WhatsApp Session Detector] 🟢 Отправка уведомления о восстановлении подключения WhatsApp")
    return broadcast_telegram_alert(text=notify_text, business_type="salon")


def handle_whatsapp_session_status_change(status: str, raw_payload: dict = None) -> bool:
    """
    Обрабатывает изменение статуса WhatsApp Bridge (из вебхука или watchdog-опроса).
    При сбросе сессии мгновенно отправляет алерт администратору.
    """
    global _current_session_status, _last_disconnect_alert_ts, _last_alert_status, _was_authenticated
    now = time.time()
    raw_payload = raw_payload or {}
    
    status_upper = (status or "").upper()
    with _alert_lock:
        prev_status = _current_session_status
        _current_session_status = status_upper
        
        # 1. СТАТУС: ГОТОВ / АВТОРИЗОВАН
        if status_upper in ("READY", "AUTHENTICATED"):
            if _last_alert_status is not None or (prev_status in ("QR_READY", "DISCONNECTED", "AUTH_FAILURE", "FROZEN") and _was_authenticated):
                phone = raw_payload.get("phone")
                send_whatsapp_session_recovered_alert(phone=phone)
            _was_authenticated = True
            _last_alert_status = None
            _last_disconnect_alert_ts = 0.0
            return True
            
        # 2. СТАТУС: ТРЕБУЕТСЯ QR / ОТВАЛ СЕССИИ / ОШИБКА АВТОРИЗАЦИИ
        if status_upper in ("QR_READY", "DISCONNECTED", "AUTH_FAILURE", "FROZEN"):
            should_alert = False
            if _last_alert_status is None:
                should_alert = True
            elif prev_status != status_upper:
                should_alert = True
            elif (now - _last_disconnect_alert_ts) >= _COOLDOWN_ALERT_SECONDS:
                should_alert = True
                
            if should_alert:
                _last_disconnect_alert_ts = now
                _last_alert_status = status_upper
                details = raw_payload.get("message") or raw_payload.get("reason") or ""
                qr_data_url = raw_payload.get("qr")
                send_whatsapp_session_disconnect_alert(status=status_upper, details=details, qr_data_url=qr_data_url)
                return True
                
    return False


async def whatsapp_session_monitor_loop(interval_seconds: int = 30):
    """
    Фоновый watchdog-сервис для периодической проверки состояния сессии WhatsApp.
    Служит вторым рубежом защиты при отвале сессии или зависании моста.
    """
    logger.info(f"[WhatsApp Watchdog] Фоновый цикл проверки сессии WhatsApp запущен (интервал {interval_seconds}с).")
    await asyncio.sleep(5)
    
    while True:
        try:
            status_data = get_whatsapp_bridge_status()
            current_status = status_data.get("status", "UNKNOWN")
            handle_whatsapp_session_status_change(current_status, status_data)
        except Exception as e:
            logger.debug(f"[WhatsApp Watchdog] Ошибка при проверке состояния сессии: {e}")
            
        await asyncio.sleep(interval_seconds)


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
        res = requests.get(f"{BRIDGE_URL}/status", timeout=0.5)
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


async def async_get_whatsapp_bridge_status() -> dict:
    """
    Асинхронно возвращает состояние WhatsApp Web моста через httpx.AsyncClient (не блокируя Event Loop).
    Кэширует ответ на 3 секунды.
    """
    global _last_bridge_status, _last_bridge_check_ts
    now = time.time()
    if _last_bridge_status and (now - _last_bridge_check_ts < 3.0):
        return _last_bridge_status

    import httpx
    try:
        async with httpx.AsyncClient(timeout=1.0) as client:
            res = await client.get(f"{BRIDGE_URL}/status")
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


def reset_whatsapp_bridge_session() -> dict:
    """
    Отправляет команду на сброс авторизации (logout) в WhatsApp Web bridge
    для привязки нового аккаунта или переподключения.
    """
    global _last_bridge_status, _last_bridge_check_ts, _current_session_status, _was_authenticated
    _last_bridge_status = None
    _last_bridge_check_ts = 0.0
    _current_session_status = "INITIALIZING"
    try:
        res = requests.post(f"{BRIDGE_URL}/logout", json={"reason": "Manual web reconnect"}, timeout=5.0)
        if res.status_code == 200:
            return {"status": "ok", "message": "Сессия сброшена. Генерация нового QR-кода..."}
    except Exception as e:
        logger.warning(f"Не удалось отправить команду сброса сессии в мост {BRIDGE_URL}: {e}")
    return {"status": "error", "message": f"Мост WhatsApp недоступен по адресу {BRIDGE_URL}"}


async def async_reset_whatsapp_bridge_session() -> dict:
    """
    Асинхронно отправляет команду на сброс авторизации (logout) в WhatsApp Web bridge через httpx.AsyncClient.
    """
    global _last_bridge_status, _last_bridge_check_ts, _current_session_status, _was_authenticated
    _last_bridge_status = None
    _last_bridge_check_ts = 0.0
    _current_session_status = "INITIALIZING"
    import httpx
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.post(f"{BRIDGE_URL}/logout", json={"reason": "Manual web reconnect"})
            if res.status_code == 200:
                return {"status": "ok", "message": "Сессия сброшена. Генерация нового QR-кода..."}
    except Exception as e:
        logger.warning(f"Не удалось асинхронно отправить команду сброса сессии в мост {BRIDGE_URL}: {e}")
    return {"status": "error", "message": f"Мост WhatsApp недоступен по адресу {BRIDGE_URL}"}


async def async_restart_whatsapp_bridge() -> dict:
    """
    Асинхронно отправляет команду на перезапуск процесса моста WhatsApp через httpx.AsyncClient.
    """
    import httpx
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            res = await client.post(f"{BRIDGE_URL}/restart", json={"reason": "Manual web restart"})
            if res.status_code == 200:
                return {"status": "ok", "message": "Перезапуск моста инициирован"}
    except Exception as e:
        logger.warning(f"Не удалось асинхронно отправить команду перезапуска в мост: {e}")
    return {"status": "error", "message": "Мост WhatsApp недоступен"}


async def async_download_whatsapp_media(download_url: str, timeout: float = 15.0) -> bytes | None:
    """
    Асинхронно скачивает медиафайл (аудиосообщение, фото) по URL через httpx.AsyncClient.
    """
    if not download_url:
        return None
    import httpx
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.get(download_url)
            if res.status_code == 200:
                return res.content
    except Exception as e:
        logger.error(f"[WhatsApp Media] Ошибка асинхронного скачивания медиа {download_url}: {e}")
    return None


def notify_undelivered_whatsapp_message(chat_id: str, text: str, reason: str = ""):
    """
    Оповещает администратора в Telegram, если сообщение клиенту не удалось доставить из-за отвала WhatsApp.
    """
    from services.telegram_service import broadcast_telegram_alert
    qr_url = get_qr_scan_url()
    clean_phone = str(chat_id).split("@")[0]
    
    alert_text = (
        f"⚠️ <b>Не удалось отправить сообщение клиенту в WhatsApp!</b>\n\n"
        f"👤 <b>Клиент / Номер:</b> <code>+{clean_phone}</code>\n"
        f"💬 <b>Текст сообщения:</b>\n<i>\"{text}\"</i>\n\n"
        f"🚨 <b>Причина:</b> Сессия WhatsApp отключена или не отвечает шлюз ({reason or 'мост не готов'}).\n\n"
        f"📱 <a href=\"{qr_url}\">Отсканируйте QR-код для возобновления работы WhatsApp</a>"
    )
    try:
        broadcast_telegram_alert(alert_text, business_type="salon")
    except Exception as tg_err:
        logger.error(f"Ошибка отправки оповещения о недоставленном WhatsApp сообщении: {tg_err}")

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
                        if attempt == max_retries:
                            notify_undelivered_whatsapp_message(chat_id, text, reason=f"Код {res.status_code}: {res.text[:100]}")
                        if attempt < max_retries:
                            await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                except httpx.ConnectError as e:
                    logger.warning(f"[WhatsApp Web] Мост WhatsApp недоступен ({BRIDGE_URL}): {e}. Переключаемся в Mock.")
                    notify_undelivered_whatsapp_message(chat_id, text, reason=f"Мост недоступен ({e})")
                    break
                except Exception as e:
                    logger.warning(f"[WhatsApp Web] Исключение при отправке (попытка {attempt}): {e}")
                    if attempt == max_retries:
                        logger.error("Все попытки отправки через WhatsApp Web исчерпаны. Переключаемся в Mock.")
                        notify_undelivered_whatsapp_message(chat_id, text, reason=str(e))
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
                    if attempt == max_retries:
                        notify_undelivered_whatsapp_message(chat_id, text, reason=f"Код {res.status_code}: {res.text[:100]}")
                    if attempt < max_retries:
                        time.sleep(1)
            except requests.exceptions.ConnectionError as e:
                logger.warning(f"[WhatsApp Web] Мост WhatsApp недоступен ({BRIDGE_URL}): {e}. Переключаемся в Mock.")
                notify_undelivered_whatsapp_message(chat_id, text, reason=f"Мост недоступен ({e})")
                break
            except Exception as e:
                logger.warning(f"[WhatsApp Web] Исключение при отправке (попытка {attempt}): {e}")
                if attempt == max_retries:
                    logger.error("Все попытки отправки через WhatsApp Web исчерпаны. Переключаемся в Mock.")
                    notify_undelivered_whatsapp_message(chat_id, text, reason=str(e))
                    break
                time.sleep(1)
        # Fallback на mock при ошибке
        provider = "mock"

    # 3. MOCK ПРОВАЙДЕР (Симуляция для тестов без ключей/моста)
    logger.info(f"[MOCK WhatsApp] Имитация отправки в chat_id {chat_id}: {text}")
    return {"status": "mock", "chatId": chat_id}

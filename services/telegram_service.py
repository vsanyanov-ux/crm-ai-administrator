import os
import sys
import logging
import re
import requests
import time
import asyncio

from core.config import get_telegram_token

logger = logging.getLogger("ai_admin")

def is_test_environment() -> bool:
    """Проверяет, запущен ли код в режиме автотестов / сьютов / CI/CD."""
    return bool(
        os.environ.get("ENV") == "test"
        or os.environ.get("TESTING") == "1"
        or os.environ.get("PYTEST_CURRENT_TEST")
        or "pytest" in sys.modules
    )

def get_telegram_proxies() -> dict | None:
    """Возвращает прокси для Telegram API, если задан TELEGRAM_PROXY."""
    proxy = os.getenv("TELEGRAM_PROXY")
    if proxy:
        return {"http": proxy, "https": proxy}
    return None

def get_telegram_proxy_url() -> str | None:
    """Возвращает URL прокси для httpx клиентов Telegram."""
    return os.getenv("TELEGRAM_PROXY")

def markdown_to_html(text: str) -> str:
    """
    Преобразует базовые теги Markdown в HTML, которые поддерживаются Telegram.
    При этом сохраняет уже существующие валидные HTML-теги (например, <i>),
    и экранирует прочие символы <, > и & во избежание ошибок парсинга Telegram API.
    """
    tag_pattern = re.compile(
        r"<\/?(?:b|strong|i|em|u|ins|s|strike|del|span|tg-spoiler|a|code|pre|blockquote)(?:\s+[^>]+)?/?>",
        re.IGNORECASE
    )
    
    placeholders = []
    def tag_replacer(match):
        placeholders.append(match.group(0))
        return f"HTMLTAGPLACEHOLDER{len(placeholders) - 1}XYZ"
        
    # Заменяем валидные HTML-теги на плейсхолдеры
    text_with_placeholders = tag_pattern.sub(tag_replacer, text)
    
    # Экранируем спецсимволы в оставшемся тексте
    escaped_text = text_with_placeholders.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    
    # Преобразуем Markdown разметку в HTML
    # Блоки кода (```)
    escaped_text = re.compile(r"```(?:[a-zA-Z]*\n)?(.*?)```", re.DOTALL).sub(r"<pre>\1</pre>", escaped_text)
    # Инлайн-код (`code`)
    escaped_text = re.compile(r"`([^`\n]+)`").sub(r"<code>\1</code>", escaped_text)
    # Жирный (**text**)
    escaped_text = re.compile(r"\*\*(?=\S)([^\n*]+?)(?<=\S)\*\*").sub(r"<b>\1</b>", escaped_text)
    # Курсив (*text*)
    escaped_text = re.compile(r"\*(?=\S)([^\n*]+?)(?<=\S)\*").sub(r"<i>\1</i>", escaped_text)
    # Подчеркивание (__text__)
    escaped_text = re.compile(r"__(?=\S)([^\n_]+?)(?<=\S)__").sub(r"<u>\1</u>", escaped_text)
    # Зачеркивание (~~text~~)
    escaped_text = re.compile(r"~~(?=\S)([^\n~]+?)(?<=\S)~~").sub(r"<s>\1</s>", escaped_text)
    # Ссылки ([text](url))
    escaped_text = re.compile(r"\[([^\]\n]+)\]\(([^)\n]+)\)").sub(r'<a href="\2">\1</a>', escaped_text)
    
    # Восстанавливаем оригинальные HTML-теги из плейсхолдеров
    for i, original_tag in enumerate(placeholders):
        escaped_text = escaped_text.replace(f"HTMLTAGPLACEHOLDER{i}XYZ", original_tag)
        
    return escaped_text

async def async_send_telegram_message(
    chat_id: int,
    text: str,
    max_retries: int = 3,
    business_type: str = "salon",
    reply_markup: dict = None
) -> bool:
    """
    Асинхронно отправляет текстовое сообщение в Telegram через httpx.AsyncClient.
    """
    if is_test_environment():
        logger.debug(f"[TEST MODE] Пропуск отправки Telegram в chat_id {chat_id}: {text[:80]}...")
        return True

    token = get_telegram_token(business_type)
    if not token or "your_telegram" in token:
        from core.tenant import is_strictly_isolated_tenant
        if is_strictly_isolated_tenant(business_type):
            logger.warning(f"[Telegram Isolated] Токен отдельного бота для '{business_type}' не настроен — сообщение в chat_id {chat_id} НЕ отправлено в общий бот.")
            return False
        logger.warning(f"[MOCK] Telegram Token для {business_type} отсутствует. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return True

    formatted_text = markdown_to_html(text)
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": formatted_text,
        "parse_mode": "HTML"
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    import httpx
    async with httpx.AsyncClient(timeout=5.0, proxy=get_telegram_proxy_url()) as client:
        for attempt in range(1, max_retries + 1):
            try:
                res = await client.post(url, json=payload, timeout=5.0)
                if res.status_code == 200:
                    logger.info(f"Сообщение успешно отправлено в Telegram chat_id {chat_id}")
                    return True

                logger.error(f"Ошибка отправки в Telegram (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                if res.status_code == 400 and ("can't parse entities" in res.text or "parse" in res.text.lower()):
                    plain_payload = payload.copy()
                    plain_payload.pop("parse_mode", None)
                    plain_payload["text"] = re.sub(r"<[^>]*>", "", text)
                    res_plain = await client.post(url, json=plain_payload, timeout=5.0)
                    if res_plain.status_code == 200:
                        logger.info("Сообщение успешно отправлено в Telegram в текстовом режиме без HTML.")
                        return True

                if attempt < max_retries:
                    await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
            except Exception as e:
                logger.warning(f"Исключение при асинхронной отправке в Telegram (попытка {attempt}): {e}")
                if attempt < max_retries:
                    await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
    return False


def send_telegram_message(chat_id: int, text: str, max_retries: int = 3, business_type: str = "salon", reply_markup: dict = None):
    """
    Отправляет текстовое сообщение в Telegram через Bot API с повторными попытками.
    """
    if is_test_environment():
        logger.debug(f"[TEST MODE] Пропуск отправки Telegram в chat_id {chat_id}: {text[:80]}...")
        return

    token = get_telegram_token(business_type)
    if not token or "your_telegram" in token:
        from core.tenant import is_strictly_isolated_tenant
        if is_strictly_isolated_tenant(business_type):
            logger.warning(f"[Telegram Isolated] Токен отдельного бота для '{business_type}' не настроен — сообщение в chat_id {chat_id} НЕ отправлено в общий бот.")
            return
        logger.warning(f"[MOCK] Telegram Token для {business_type} отсутствует. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return
        
    formatted_text = markdown_to_html(text)
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": formatted_text,
        "parse_mode": "HTML"
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Отправка сообщения в Telegram chat_id {chat_id} (попытка {attempt}/{max_retries}): {text[:100]}...")
            res = requests.post(url, json=payload, timeout=5, proxies=get_telegram_proxies())
            if res.status_code != 200:
                logger.error(f"Ошибка отправки в Telegram (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                
                # Если ошибка вызвана некорректными HTML-тегами (например, сгенерированными ИИ), пробуем отправить как простой текст
                if res.status_code == 400 and ("can't parse entities" in res.text or "parse" in res.text.lower()):
                    logger.warning("Обнаружена ошибка разметки. Повторяю отправку сообщения в Telegram без HTML-форматирования...")
                    plain_payload = payload.copy()
                    plain_payload.pop("parse_mode", None)
                    plain_payload["text"] = re.sub(r"<[^>]*>", "", text)
                    res_plain = requests.post(url, json=plain_payload, timeout=5, proxies=get_telegram_proxies())
                    if res_plain.status_code == 200:
                        logger.info("Сообщение успешно отправлено в Telegram в текстовом режиме без HTML.")
                        return
                
                if attempt == max_retries:
                    break
                time.sleep(0.2 * (2 ** (attempt - 1)))
            else:
                logger.info(f"Сообщение успешно отправлено в Telegram chat_id {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в Telegram (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в Telegram исчерпаны")
                break
            time.sleep(0.2 * (2 ** (attempt - 1)))


def broadcast_telegram_alert(text: str, reply_markup: dict = None, business_type: str = "salon") -> list:
    """
    Рассылает экстренное системное уведомление / алерт всем администраторам и разработчикам
    (из get_alert_telegram_chat_ids(business_type=...)).
    """
    from core.config import get_alert_telegram_chat_ids
    from core.tenant import is_strictly_isolated_tenant
    if is_strictly_isolated_tenant(business_type):
        token = get_telegram_token(business_type)
        if not token or "your_telegram" in token:
            logger.warning(f"[Alert Isolated] Пропуск рассылки алерта для '{business_type}': отдельный бот еще не настроен.")
            return []
        chat_ids = get_alert_telegram_chat_ids(business_type=business_type)
    else:
        chat_ids = get_alert_telegram_chat_ids()
    if not chat_ids:
        logger.warning(f"[Alert] Нет заданных TELEGRAM_ADMIN_CHAT_ID / TELEGRAM_DEV_CHAT_ID для рассылки алерта: {text[:80]}")
        return []

    sent = []
    for cid in chat_ids:
        try:
            send_telegram_message(
                chat_id=cid,
                text=text,
                business_type=business_type,
                reply_markup=reply_markup
            )
            sent.append(cid)
        except Exception as e:
            logger.error(f"[Alert] Ошибка отправки алерта в Telegram chat_id {cid}: {e}")
    return sent


async def async_broadcast_telegram_alert(text: str, reply_markup: dict = None, business_type: str = "salon") -> list:
    """
    Асинхронно рассылает экстренное системное уведомление / алерт всем администраторам и разработчикам.
    """
    from core.config import get_alert_telegram_chat_ids
    from core.tenant import is_strictly_isolated_tenant
    if is_strictly_isolated_tenant(business_type):
        token = get_telegram_token(business_type)
        if not token or "your_telegram" in token:
            logger.warning(f"[Alert Isolated] Пропуск асинхронного алерта для '{business_type}': отдельный бот еще не настроен.")
            return []
        chat_ids = get_alert_telegram_chat_ids(business_type=business_type)
    else:
        chat_ids = get_alert_telegram_chat_ids()
    if not chat_ids:
        logger.warning(f"[Alert] Нет заданных TELEGRAM_ADMIN_CHAT_ID / TELEGRAM_DEV_CHAT_ID для рассылки алерта: {text[:80]}")
        return []

    sent = []
    for cid in chat_ids:
        try:
            success = await async_send_telegram_message(
                chat_id=cid,
                text=text,
                business_type=business_type,
                reply_markup=reply_markup
            )
            if success:
                sent.append(cid)
        except Exception as e:
            logger.error(f"[Alert] Ошибка асинхронной отправки алерта в Telegram chat_id {cid}: {e}")
    return sent


def notify_admins_telegram(text: str, reply_markup: dict = None, business_type: str = "salon") -> list:
    """
    Рассылает операционное уведомление (новый заказ, запись, запрос человека [TRANSFER_TO_HUMAN], отмена, пауза ИИ)
    всем настроенным администраторам и мастерам (из get_admin_telegram_chat_ids() или get_alert_telegram_chat_ids()).
    """
    from core.config import get_admin_telegram_chat_ids, get_alert_telegram_chat_ids
    from core.tenant import is_strictly_isolated_tenant
    if is_strictly_isolated_tenant(business_type):
        token = get_telegram_token(business_type)
        if not token or "your_telegram" in token:
            logger.warning(f"[NotifyAdmins Isolated] Пропуск уведомления для '{business_type}': отдельный бот еще не настроен.")
            return []
        chat_ids = get_admin_telegram_chat_ids(business_type=business_type) or get_alert_telegram_chat_ids(business_type=business_type)
    else:
        chat_ids = get_admin_telegram_chat_ids() or get_alert_telegram_chat_ids()
    if not chat_ids:
        logger.warning(f"[NotifyAdmins] Нет заданных TELEGRAM_ADMIN_CHAT_ID для рассылки уведомления: {text[:80]}")
        return []

    sent = []
    for cid in chat_ids:
        try:
            send_telegram_message(
                chat_id=cid,
                text=text,
                business_type=business_type,
                reply_markup=reply_markup
            )
            sent.append(cid)
        except Exception as e:
            logger.error(f"[NotifyAdmins] Ошибка отправки уведомления в Telegram chat_id {cid}: {e}")
    return sent


async def async_notify_admins_telegram(text: str, reply_markup: dict = None, business_type: str = "salon") -> list:
    """
    Асинхронно рассылает операционное уведомление всем администраторам и мастерам.
    """
    from core.config import get_admin_telegram_chat_ids, get_alert_telegram_chat_ids
    from core.tenant import is_strictly_isolated_tenant
    if is_strictly_isolated_tenant(business_type):
        token = get_telegram_token(business_type)
        if not token or "your_telegram" in token:
            logger.warning(f"[NotifyAdmins Isolated] Пропуск асинхронного уведомления для '{business_type}': отдельный бот еще не настроен.")
            return []
        chat_ids = get_admin_telegram_chat_ids(business_type=business_type) or get_alert_telegram_chat_ids(business_type=business_type)
    else:
        chat_ids = get_admin_telegram_chat_ids() or get_alert_telegram_chat_ids()
    if not chat_ids:
        logger.warning(f"[NotifyAdmins] Нет заданных TELEGRAM_ADMIN_CHAT_ID для асинхронной рассылки: {text[:80]}")
        return []

    sent = []
    for cid in chat_ids:
        try:
            success = await async_send_telegram_message(
                chat_id=cid,
                text=text,
                business_type=business_type,
                reply_markup=reply_markup
            )
            if success:
                sent.append(cid)
        except Exception as e:
            logger.error(f"[NotifyAdmins] Ошибка асинхронной отправки уведомления в Telegram chat_id {cid}: {e}")
    return sent


async def async_download_telegram_file(token: str, file_id: str) -> bytes | None:
    """
    Асинхронно скачивает файл из Telegram API по file_id через httpx.AsyncClient (не блокируя Event Loop).
    """
    if not token or not file_id:
        return None
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0, proxy=get_telegram_proxy_url()) as client:
            file_info_url = f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}"
            res = await client.get(file_info_url, timeout=15.0)
            if res.status_code == 200:
                file_path = res.json().get("result", {}).get("file_path")
                if file_path:
                    download_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
                    dl_res = await client.get(download_url, timeout=15.0)
                    if dl_res.status_code == 200:
                        return dl_res.content
    except Exception as e:
        logger.error(f"[Telegram Media] Ошибка асинхронного скачивания файла {file_id}: {e}")
    return None


async def async_answer_callback_query(
    token: str,
    query_id: str,
    text: str = None,
    show_alert: bool = False
) -> bool:
    """
    Асинхронно отвечает на callback_query через httpx.AsyncClient.
    """
    if not token or not query_id:
        return False
    import httpx
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload = {"callback_query_id": query_id}
    if text:
        payload["text"] = text
    if show_alert:
        payload["show_alert"] = True

    try:
        async with httpx.AsyncClient(timeout=5.0, proxy=get_telegram_proxy_url()) as client:
            res = await client.post(url, json=payload, timeout=5.0)
            return res.status_code == 200
    except Exception as e:
        logger.error(f"[Telegram Callback] Ошибка асинхронного ответа на callback_query: {e}")
        return False


def answer_callback_query(
    token: str,
    query_id: str,
    text: str = None,
    show_alert: bool = False
) -> bool:
    """
    Синхронно отвечает на callback_query через httpx.
    """
    if not token or not query_id:
        return False
    import httpx
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload = {"callback_query_id": query_id}
    if text:
        payload["text"] = text
    if show_alert:
        payload["show_alert"] = True

    try:
        res = httpx.post(url, json=payload, timeout=5.0, proxy=get_telegram_proxy_url())
        return res.status_code == 200
    except Exception as e:
        logger.error(f"[Telegram Callback] Ошибка ответа на callback_query: {e}")
        return False


async def async_edit_telegram_message_text(
    token: str,
    chat_id: int | str,
    message_id: int,
    text: str,
    parse_mode: str = "HTML",
    reply_markup: dict = None
) -> bool:
    """
    Асинхронно редактирует текст сообщения в Telegram через httpx.AsyncClient.
    """
    if not token or not chat_id or not message_id:
        return False
    import httpx
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": parse_mode
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        async with httpx.AsyncClient(timeout=5.0, proxy=get_telegram_proxy_url()) as client:
            res = await client.post(url, json=payload, timeout=5.0)
            return res.status_code == 200
    except Exception as e:
        logger.error(f"[Telegram Edit] Ошибка асинхронного редактирования сообщения: {e}")
        return False


def edit_telegram_message_text(
    token: str,
    chat_id: int | str,
    message_id: int,
    text: str,
    parse_mode: str = "HTML",
    reply_markup: dict = None
) -> bool:
    """
    Синхронно редактирует текст сообщения в Telegram через httpx.
    """
    if not token or not chat_id or not message_id:
        return False
    import httpx
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": parse_mode
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        res = httpx.post(url, json=payload, timeout=5.0, proxy=get_telegram_proxy_url())
        return res.status_code == 200
    except Exception as e:
        logger.error(f"[Telegram Edit] Ошибка редактирования сообщения: {e}")
        return False

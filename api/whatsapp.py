import os
import uuid
from metrics import get_tracer, observe, propagate_attributes
from opentelemetry import trace as otel_trace
import logging
import time
import threading
import requests

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import HTMLResponse
from core.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from core.utils import sanitize_user_input, is_human_handover_requested, extract_unanswered_user_messages, extract_last_operator_message
from database import store
from agent_manager import agent_manager
from llm import call_yandex_gpt, extract_order_json, extract_cancel_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.whatsapp_service import send_whatsapp_message, is_recent_bot_message
from services.telegram_service import send_telegram_message
from services.dialog_engine import process_dialog_turn
from services.crm_service import get_crm_connector
from services.order_service import validate_order_data, normalize_order_keys, is_valid_phone, resolve_real_phone, normalize_phone, format_display_phone, cancel_booking_by_ai
from services.chat_service import update_session_state

from services.campaign_manager import is_client_in_database

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_messages = set()
_processed_messages = set()
_messages_lock = threading.Lock()

@observe(name="whatsapp-webhook")
async def whatsapp_webhook_inner(update: dict, background_tasks: BackgroundTasks = None):
    """
    Внутренний обработчик вебхука для WhatsApp (WhatsApp Web Bridge).
    """
    logger.info(f"Получен вебхук от WhatsApp (внутренний): {update}")
    
    type_webhook = update.get("typeWebhook")
    if type_webhook != "incomingMessageReceived":
        return {"status": "ignored", "reason": f"unsupported webhook type: {type_webhook}"}
        
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId") or update.get("chatId")
    sender_id = str(sender_data.get("sender") or "")
    message_data = update.get("messageData", {}) or {}
    type_message = message_data.get("typeMessage") or ""
    
    # ── БЛОКИРОВКА СТОРИСОВ / СТАТУСОВ WHATSAPP ────────────────────────────
    raw_chat_str = str(chat_id or "")
    is_status_event = (
        "status@broadcast" in raw_chat_str or
        "status@broadcast" in sender_id or
        raw_chat_str.endswith("@broadcast") or
        type_message in ("statusMessage", "status_v3") or
        update.get("isStatus") is True or
        message_data.get("isStatus") is True or
        message_data.get("isStatusV3") is True
    )
    
    quoted_msg = message_data.get("quotedMessage") or {}
    is_quoted_status = (
        quoted_msg.get("isStatus") is True or
        quoted_msg.get("isStatusV3") is True or
        "status@broadcast" in str(quoted_msg.get("chatId", "")) or
        "status@broadcast" in str(quoted_msg.get("sender", ""))
    )
    
    if is_status_event or is_quoted_status:
        logger.info(f"WhatsApp webhook: Игнорируем сторис/статус WhatsApp (chatId={raw_chat_str}, type={type_message}).")
        return {"status": "ignored", "reason": "status_or_story_ignored"}

    sender_phone_number = sender_data.get("senderPhoneNumber", "")
    if chat_id:
        chat_id_str = str(chat_id).strip()
        if chat_id_str.endswith("@lid") or chat_id_str.startswith("75179") or len(chat_id_str.split("@")[0]) > 13:
            chat_id = chat_id_str.split("@")[0] + "@lid"
        else:
            chat_id = chat_id_str.split("@")[0] + "@c.us"
    sender_name = sender_data.get("senderName") or sender_data.get("senderContactName") or "Клиент"
    
    message_data = update.get("messageData", {})
    type_message = message_data.get("typeMessage")
    
    is_audio_msg = (
        type_message in ("audioMessage", "voiceMessage", "ptt", "audio") or
        bool(message_data.get("audioMessageData")) or
        (type_message == "fileMessage" and "audio" in str(message_data.get("fileMessageData", {}).get("mimeType", "")).lower())
    )
    is_image_msg = (
        type_message in ("imageMessage", "image", "photo") or
        bool(message_data.get("imageMessageData")) or
        (type_message == "fileMessage" and "image" in str(message_data.get("fileMessageData", {}).get("mimeType", "")).lower())
    )

    business_type = os.getenv("WHATSAPP_BUSINESS_TYPE", "gladkaya")
    session_id = f"whatsapp_{chat_id}"
    trace_id = uuid.uuid4().hex
    
    text = ""
    if type_message == "textMessage":
        text = message_data.get("textMessageData", {}).get("textMessage", "").strip()
    elif type_message == "extendedTextMessage":
        text = message_data.get("extendedTextMessageData", {}).get("text", "").strip()
    elif is_audio_msg:
        # Извлекаем аудиофайл (base64 или downloadUrl)
        audio_container = message_data.get("audioMessageData") or message_data.get("fileMessageData") or {}
        base64_data = audio_container.get("base64Data") or message_data.get("base64Data")
        download_url = audio_container.get("downloadUrl") or message_data.get("downloadUrl")
        mime_type = audio_container.get("mimeType") or audio_container.get("mimetype") or "audio/ogg; codecs=opus"
        
        audio_bytes = None
        if base64_data:
            try:
                import base64
                audio_bytes = base64.b64decode(base64_data)
            except Exception as b64_err:
                logger.error(f"[WhatsApp STT] Ошибка декодирования base64 аудио: {b64_err}")
        elif download_url:
            try:
                r = requests.get(download_url, timeout=15)
                if r.status_code == 200:
                    audio_bytes = r.content
            except Exception as dl_err:
                logger.error(f"[WhatsApp STT] Ошибка скачивания аудио по URL {download_url}: {dl_err}")
                
        if audio_bytes:
            from services.stt_service import transcribe_audio
            logger.info(f"[WhatsApp STT] Распознавание голосового сообщения для {chat_id} (размер: {len(audio_bytes)} байт)...")
            transcribed = transcribe_audio(audio_bytes, mime_type=mime_type)
            if transcribed and transcribed.strip():
                text = transcribed.strip()
                logger.info(f"🎤 [WhatsApp STT] Успешно распознано голосовое от {chat_id}: '{text}'")
            else:
                logger.warning(f"[WhatsApp STT] Не удалось распознать голосовое от {chat_id} (тишина или ошибка STT).")
                fallback_reply = "🎤 К сожалению, не удалось разобрать голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом, и я с радостью помогу вам!"
                send_whatsapp_message(chat_id, fallback_reply)
                session_messages = store.get_session_messages(session_id)
                session_messages.append({"role": "user", "text": "[Неразборчивое голосовое сообщение]"})
                session_messages.append({"role": "assistant", "text": fallback_reply})
                store.save_session_messages(session_id, session_messages)
                return {"status": "ok", "reason": "unrecognized_voice_notified"}
        else:
            logger.warning(f"[WhatsApp STT] Аудиоданные отсутствуют в сообщении от {chat_id}.")
            fallback_reply = "🎤 К сожалению, не удалось загрузить голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом!"
            send_whatsapp_message(chat_id, fallback_reply)
            return {"status": "ok", "reason": "audio_download_failed"}

    elif is_image_msg:
        # Извлекаем изображение (base64 или downloadUrl) и подпись (caption)
        image_container = message_data.get("imageMessageData") or message_data.get("fileMessageData") or {}
        base64_data = image_container.get("base64Data") or message_data.get("base64Data")
        download_url = image_container.get("downloadUrl") or message_data.get("downloadUrl")
        mime_type = image_container.get("mimeType") or image_container.get("mimetype") or "image/jpeg"
        caption = image_container.get("caption", "").strip() or message_data.get("caption", "").strip() or message_data.get("textMessageData", {}).get("textMessage", "").strip()

        image_bytes = None
        if base64_data:
            try:
                import base64
                image_bytes = base64.b64decode(base64_data)
            except Exception as b64_err:
                logger.error(f"[WhatsApp Vision] Ошибка декодирования base64 изображения: {b64_err}")
        elif download_url:
            try:
                r = requests.get(download_url, timeout=15)
                if r.status_code == 200:
                    image_bytes = r.content
            except Exception as dl_err:
                logger.error(f"[WhatsApp Vision] Ошибка скачивания фото по URL {download_url}: {dl_err}")

        if image_bytes:
            from services.vision_service import describe_cosmetics_image
            logger.info(f"[WhatsApp Vision] Распознавание фото для {chat_id} (размер: {len(image_bytes)} байт)...")
            cosmetics_info = describe_cosmetics_image(image_bytes, mime_type=mime_type)
            if cosmetics_info and cosmetics_info.strip():
                if caption:
                    text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nВопрос клиента: {caption}"
                else:
                    text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nКлиент интересуется: «Подскажите, пожалуйста, подойдет ли мне это средство и как его правильно применять в моем уходе?»"
                logger.info(f"📸 [WhatsApp Vision] Успешно распознано средство от {chat_id}")
            else:
                logger.warning(f"[WhatsApp Vision] Не удалось распознать косметику на фото от {chat_id}")
                if caption:
                    text = f"[Клиент прикрепил фото косметического средства, но этикетку разобрать не удалось]\nВопрос клиента: {caption}"
                else:
                    fallback_reply = "📸 К сожалению, не удалось четко рассмотреть этикетку на фото. Пожалуйста, пришлите более четкий снимок флакона с названием или напишите название средства текстом, и я с радостью подскажу!"
                    send_whatsapp_message(chat_id, fallback_reply)
                    session_messages = store.get_session_messages(session_id)
                    session_messages.append({"role": "user", "text": "[Неразборчивое фото средства]"})
                    session_messages.append({"role": "assistant", "text": fallback_reply})
                    store.save_session_messages(session_id, session_messages)
                    return {"status": "ok", "reason": "unrecognized_photo_notified"}
        else:
            if caption:
                text = caption
            else:
                logger.warning(f"[WhatsApp Vision] Изображение отсутствует или не загрузилось от {chat_id}.")
                fallback_reply = "📸 К сожалению, не удалось загрузить фотографию. Пожалуйста, напишите ваш вопрос или название средства текстом!"
                send_whatsapp_message(chat_id, fallback_reply)
                return {"status": "ok", "reason": "photo_download_failed"}
        
    if not text:
        logger.info(f"Сообщение от WhatsApp {chat_id} не содержит текста (тип: {type_message}). Игнорируем.")
        return {"status": "ignored", "reason": "empty text"}

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
            # Сброс сессии при команде /start или аналогичной (включая снятие паузы)
            if text.strip().lower() == "/start":
                store.clear_session(session_id)
                session_state = store.get_session_state(session_id)
                session_state["ai_paused"] = False
                session_state["session_active"] = True
                store.save_session_state(session_id, session_state)
                agent = agent_manager.get_agent(business_type)
                welcome_text = agent.welcome_message.format(first_name=sender_name)
                send_whatsapp_message(chat_id, welcome_text)
                return {"status": "ok"}

            # Проверка состояния паузы (если ИИ отключен, сохраняем сообщение и НЕ отвечаем клиенту)
            session_state = store.get_session_state(session_id)
            real_phone = resolve_real_phone(
                order_phone=session_state.get("phone") or session_state.get("client_phone") or session_state.get("real_phone"),
                sender_phone=sender_phone_number,
                chat_id=chat_id,
                client_name=sender_name,
                store=store
            )
            if real_phone and is_valid_phone(real_phone):
                session_state["real_phone"] = real_phone
                session_state["phone"] = real_phone
                if str(chat_id).endswith("@lid") or str(chat_id).startswith("75179"):
                    session_state["lid"] = str(chat_id).split("@")[0]
                    alt_sid = f"whatsapp_{real_phone}@c.us"
                    alt_state = store.get_session_state(alt_sid) or {}
                    alt_state.update(session_state)
                    store.save_session_state(alt_sid, alt_state)
            if sender_name and sender_name.strip().lower() not in ["оператор", "администратор", "клиент"]:
                session_state["client_name"] = sender_name
            store.save_session_state(session_id, session_state)

            is_unpause_trigger = update.get("is_unpause_trigger", False)

            dialog_res = await process_dialog_turn(
                session_id=session_id,
                user_message=text,
                business_type=business_type,
                channel="whatsapp",
                chat_id=str(chat_id),
                sender_phone=real_phone or sender_phone_number,
                client_name=sender_name,
                is_unpause_trigger=is_unpause_trigger,
                trace_id=trace_id
            )

            # Проверяем состояние паузы перед финальной отправкой
            latest_state = store.get_session_state(session_id)
            if latest_state.get("ai_paused") and not is_unpause_trigger and not dialog_res.is_handover:
                logger.info(f"Сессия WhatsApp {session_id} на паузе. Отмена отправки автоответа.")
                return {"status": "ignored", "reason": "ai_paused"}

            latest_state["last_ai_response_time"] = time.time()
            store.save_session_state(session_id, latest_state)

            if dialog_res.reply_text and dialog_res.status not in ("ignored", "paused"):
                send_whatsapp_message(chat_id, dialog_res.reply_text)

            return {"status": "ok"}
    except Exception as e:
        logger.error(f"[WhatsApp] Error processing webhook for {chat_id}: {e}")
        return {"status": "error", "error": str(e)}


async def trigger_whatsapp_reply(chat_id: str, sender_name: str = None, background_tasks: BackgroundTasks = None):
    """
    Генерирует и отправляет ответ ИИ на последнее сообщение пользователя или после передачи управления от оператора.
    """
    session_id = f"whatsapp_{chat_id}"
    session_messages = store.get_session_messages(session_id)
    session_state = store.get_session_state(session_id)
    
    clean_phone = chat_id.split("@")[0]
    if not sender_name or sender_name == "Клиент":
        client_info = store.get_client_by_phone(clean_phone)
        if client_info and client_info.get("name"):
            sender_name = client_info.get("name")
            session_state["client_name"] = sender_name
            store.save_session_state(session_id, session_state)
    sender_name = sender_name or session_state.get("client_name") or "Клиент"

    if not session_messages:
        reactivation_msg = session_state.get("reactivation_message")
        if reactivation_msg:
            # Отправляем первое сообщение из рассылки клиенту и записываем его
            send_whatsapp_message(chat_id, reactivation_msg)
            session_messages.append({"role": "assistant", "text": reactivation_msg})
            store.save_session_messages(session_id, session_messages)
            session_state["reactivation_message"] = ""
            session_state["session_active"] = True
            store.save_session_state(session_id, session_state)
            logger.info(f"Сессия {session_id}. Отправлено первоначальное сообщение рассылки при включении ИИ.")
            last_msg_text = "<system_feedback>ИИ активирован для нового клиента. Пожалуйста, поприветствуйте клиента и вежливо предложите помочь с выбором или записью.</system_feedback>"
        else:
            last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту для клиента {sender_name}. Пожалуйста, вежливо поприветствуйте клиента по имени и спросите, чем можете помочь.</system_feedback>"
    else:
        unanswered_user_text, cleaned_messages = extract_unanswered_user_messages(session_messages)
        if unanswered_user_text:
            store.save_session_messages(session_id, cleaned_messages)
            logger.info(f"Сессия {session_id}. Найдено неотвеченное сообщение клиента при снятии с паузы: '{unanswered_user_text}'. Передаем в ИИ.")
            if is_human_handover_requested(unanswered_user_text):
                last_msg_text = f"<system_feedback>Оператор снял паузу и передал управление ИИ-ассистенту для клиента {sender_name}. Ранее клиент писал: '{unanswered_user_text}'. Пожалуйста, вежливо ответь клиенту по теме обращения и предложи помощь, НЕ запрашивая администратора снова.</system_feedback>"
            else:
                last_msg_text = unanswered_user_text
        else:
            # Если последнее сообщение от оператора/мастера (assistant), инжектируем четкую системную подсказку для подхвата диалога ИИ
            last_op_msg = extract_last_operator_message(session_messages)
            if last_op_msg:
                last_msg_text = (
                    f"<system_feedback>Татьяна (эксперт/мастер) только что лично ответила клиенту {sender_name}: \"{last_op_msg}\". "
                    f"Управление диалогом передано вам. "
                    f"СТРОГИЕ ПРАВИЛА: "
                    f"1. Категорически ЗАПРЕЩЕНО здороваться заново ('Здравствуйте', 'Добрый день')! "
                    f"2. Категорически ЗАПРЕЩЕНО писать, что 'Татьяна скоро ответит' или 'передаю вопрос Татьяне' — Татьяна УЖЕ ответила клиенту! "
                    f"3. Опираясь на ответ Татьяны (\"{last_op_msg}\"), сразу продолжите диалог с клиентом и предложите целевое действие: "
                    f"предложите свободные дни/время для записи на процедуру либо оформление заказа косметики/доставки.</system_feedback>"
                )
                logger.info(f"Сессия {session_id}. Последнее сообщение от оператора: '{last_op_msg}'. Инжектируем специализированный prompt подхвата.")
            else:
                last_msg_text = (
                    f"<system_feedback>Оператор передал управление ИИ-ассистенту для клиента {sender_name}. "
                    f"Пожалуйста, вежливо продолжите диалог с клиентом с учетом предыдущих сообщений и предложите помощь (запись на процедуру или оформление заказа косметики/доставки).</system_feedback>"
                )
                logger.info(f"Сессия {session_id}. Последнее сообщение от оператора. Инжектируем системный prompt для передачи диалога ИИ.")
    
    mock_update = {
        "is_unpause_trigger": True,
        "typeWebhook": "incomingMessageReceived",
        "idMessage": f"MOCK_UNPAUSE_{uuid.uuid4().hex}",
        "senderData": {
            "chatId": chat_id,
            "senderName": sender_name
        },
        "messageData": {
            "typeMessage": "textMessage",
            "textMessageData": {
                "textMessage": last_msg_text
            }
        }
    }
    
    logger.info(f"Сессия {session_id}. Запуск фонового автоответа ИИ после снятия с паузы.")
    await whatsapp_webhook_inner(mock_update, background_tasks)


def process_whatsapp_outgoing_bg(update: dict):
    """
    Фоновый обработчик исходящего сообщения от оператора (Сценарий А).
    Выполняет запись в БД и отправку уведомления в Telegram.
    """
    logger.info(f"Запущена фоновая обработка исходящего сообщения WhatsApp: {update}")
    sender_data = update.get("senderData", {})
    chat_id = update.get("chatId") or sender_data.get("chatId")
    # УНИФИЦИКАЦИЯ chatId: приводим к формату 79001234567@c.us
    if chat_id:
        chat_id_str = str(chat_id).strip()
        if chat_id_str.endswith("@lid") or chat_id_str.startswith("75179") or len(chat_id_str.split("@")[0]) > 13:
            chat_id = chat_id_str.split("@")[0] + "@lid"
        else:
            chat_id = chat_id_str.split("@")[0] + "@c.us"
    if not chat_id:
        logger.warning(f"process_whatsapp_outgoing_bg: chat_id не найден в webhook. Игнорируем.")
        return
        
    session_id = f"whatsapp_{chat_id}"
    
    raw_digits = chat_id.split("@")[0]
    # Уникальный ID чата сохраняется без принудительного маппинга на чужую сессию из базы
    
    # ВАЖНО: Фоновая обработка сообщения оператора работает ВСЕГДА, независимо от того, в базе клиент или нет.
    # Это позволяет оператору взять диалог на себя в любой момент.
    # Флаги уже должны быть установлены в синхронном webhook (whatsapp_webhook), но гарантируем их наличие.
    
    # Гарантируем, что флаги установлены (они уже должны быть установлены в синхронном webhook)
    session_state = store.get_session_state(session_id)
    if not session_state:
        logger.info(f"process_whatsapp_outgoing_bg: Сессия {session_id} не найдена. Создаем новую.")
        session_state = {}
    session_state["ai_paused"] = True
    session_state["session_active"] = True
    session_state["last_operator_message_time"] = time.time()
    store.save_session_state(session_id, session_state)
    logger.info(f"Сессия WhatsApp {session_id} подтверждена в режиме паузы (ИИ отключен).")
        
    message_data = update.get("messageData", {})
    type_message = message_data.get("typeMessage")
    out_text = ""
    if type_message == "textMessage":
        out_text = message_data.get("textMessageData", {}).get("textMessage", "").strip()
    elif type_message == "extendedTextMessage":
        out_text = message_data.get("extendedTextMessageData", {}).get("text", "").strip()
            
    if out_text:
        try:
            session_messages = store.get_session_messages(session_id)
            if not (session_messages and session_messages[-1].get("role") == "assistant" and session_messages[-1].get("text") == out_text):
                session_messages.append({"role": "assistant", "text": out_text})
                store.save_session_messages(session_id, session_messages)
                logger.info(f"Сессия {session_id}. Ручной ответ оператора сохранен в историю в фоновом режиме.")
            else:
                logger.info(f"Сессия {session_id}. Сообщение оператора уже присутствует в конце истории.")
        except Exception as e:
            logger.error(f"Ошибка сохранения истории в фоновом outgoing WhatsApp: {e}")
        
    # Отвечаем в Telegram (ОТПРАВЛЯЕМ 1 РАЗ при переходе в паузу, с защитой от дублей)
    admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    now_ts = time.time()
    last_notify_time = session_state.get("last_paused_notify_time", 0.0)
    
    sender_phone_number = sender_data.get("senderPhoneNumber", "")
    client_name = session_state.get("client_name") or session_state.get("name") or sender_data.get("chatName")
    if not client_name or client_name.strip().lower() in ["оператор", "администратор"]:
        client_name = "Клиент"
        
    real_phone = resolve_real_phone(
        order_phone=session_state.get("phone") or session_state.get("client_phone") or session_state.get("real_phone"),
        sender_phone=sender_phone_number,
        chat_id=chat_id,
        client_name=client_name,
        store=store
    )
    if real_phone and is_valid_phone(real_phone):
        session_state["real_phone"] = real_phone
        session_state["phone"] = real_phone
        if str(chat_id).endswith("@lid") or str(chat_id).startswith("75179"):
            session_state["lid"] = str(chat_id).split("@")[0]
            alt_sid = f"whatsapp_{real_phone}@c.us"
            alt_state = store.get_session_state(alt_sid) or {}
            alt_state.update(session_state)
            store.save_session_state(alt_sid, alt_state)
        store.save_session_state(session_id, session_state)

    if now_ts - last_notify_time > 60.0:
        display_phone = format_display_phone(real_phone, chat_id)
        
        notify_text = (
            f"⚠️ <b>ИИ отключен для клиента!</b>\n\n"
            f"👤 <b>Клиент:</b> {client_name}\n"
            f"📞 <b>Телефон:</b> {display_phone}\n\n"
            f"ℹ️ <i>ИИ-ассистент приостановил автоответы, так как оператор ответил вручную.</i>"
        )
        
        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_wa_{chat_id}"}
                ]
            ]
        }
        
        try:
            from services.telegram_service import notify_admins_telegram
            sent = notify_admins_telegram(
                text=notify_text,
                business_type="salon",
                reply_markup=reply_markup
            )
            if sent:
                session_state["last_paused_notify_time"] = now_ts
                store.save_session_state(session_id, session_state)
                logger.info(f"Сессия {session_id}. Отправлено Telegram-уведомление о паузе ИИ оператором.")
        except Exception as tg_err:
            logger.error(f"Не удалось отправить уведомление о паузе в Telegram: {tg_err}")
    else:
        logger.info(f"Сессия {session_id}. Уведомление о паузе ИИ уже отправлялось недавно ({now_ts - last_notify_time:.1f}s назад). Пропускаем повтор в Telegram.")


def process_whatsapp_incoming_bg(update: dict):
    """
    Фоновый обработчик входящего сообщения от клиента.
    Проверяет статус обработки в YDB/SQLite и запускает генерацию ответа.
    ВАЖНО: Бот отвечает только на сообщения в рамках инициированной сессии
    (сообщение, на которое бот сам написал первым) КЛИЕНТАМ ИЗ БАЗЫ.
    """
    id_message = update.get("idMessage")
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId") or update.get("chatId")
    if chat_id:
        chat_id_str = str(chat_id).strip()
        if chat_id_str.endswith("@lid") or chat_id_str.startswith("75179") or len(chat_id_str.split("@")[0]) > 13:
            chat_id = chat_id_str.split("@")[0] + "@lid"
        else:
            chat_id = chat_id_str.split("@")[0] + "@c.us"
    session_id = f"whatsapp_{chat_id}"
    
    if not id_message or not chat_id:
        return
        
    session_state = store.get_session_state(session_id)
    if session_state.get("ai_paused"):
        logger.info(f"Сессия WhatsApp {session_id} на паузе. Сообщение сохраняется в истории без автоответа.")

    # ПРОВЕРКА ИНИЦИАЦИИ И АКТИВНОЙ СЕССИИ
    allow_unknown = os.getenv("WHATSAPP_ALLOW_UNKNOWN_SENDERS", "false").strip().lower() in ("true", "1", "yes")
    client_phone = chat_id.split("@")[0] if chat_id else ""
    
    msg_data = update.get("messageData", {})
    type_msg = msg_data.get("typeMessage", "")
    is_audio = (
        type_msg in ("audioMessage", "voiceMessage", "ptt", "audio") or
        bool(msg_data.get("audioMessageData")) or
        (type_msg == "fileMessage" and "audio" in str(msg_data.get("fileMessageData", {}).get("mimeType", "")).lower())
    )
    in_text = (msg_data.get("textMessageData", {}).get("textMessage") or msg_data.get("extendedTextMessageData", {}).get("text") or "").strip()
    is_start_cmd = (in_text.lower() == "/start")

    session_messages = store.get_session_messages(session_id)
    is_session_active = bool(session_messages) or session_state.get("session_active") or session_state.get("reactivation_message")

    if not allow_unknown and not is_start_cmd and not is_session_active and not is_audio and not is_client_in_database(client_phone):
        logger.info(f"WhatsApp {chat_id} ({client_phone}) не из клиентской базы и не инициирован. Игнорируем входящее сообщение.")
        return
        
    has_initiation = (
        allow_unknown or
        is_start_cmd or
        is_session_active or
        is_audio or
        is_client_in_database(client_phone)
    )
    
    if not has_initiation:
        logger.info(f"Сессия WhatsApp {session_id} не инициирована. Игнорируем входящее сообщение.")
        return
        
    try:
        session_state_check = store.get_session_state(session_id)
        now_ts = time.time()
        processing_start = session_state_check.get("whatsapp_processing_start_time", 0.0)
        is_stale_processing = (now_ts - processing_start > 60.0)
        
        processed_list = session_state_check.get("whatsapp_processed_ids", [])
        is_processing = session_state_check.get("whatsapp_processing_id") == id_message
        is_processed = (id_message in processed_list) or (session_state_check.get("whatsapp_last_processed_id") == id_message)
        
        if is_processed or (is_processing and not is_stale_processing):
            logger.info(f"WhatsApp background task: idMessage {id_message} already processed or processing in YDB. Skipping.")
            return
            
        session_state_check["whatsapp_processing_id"] = id_message
        session_state_check["whatsapp_processing_start_time"] = now_ts
        store.save_session_state(session_id, session_state_check)
    except Exception as state_err:
        logger.error(f"Error checking/saving update state in background: {state_err}")
        
    try:
        import asyncio
        asyncio.run(whatsapp_webhook_inner(update, None))
    except Exception as e:
        logger.error(f"Error processing WhatsApp webhook in background: {e}")
    finally:
        with _messages_lock:
            if id_message in _processing_messages:
                _processing_messages.remove(id_message)
            _processed_messages.add(id_message)
            if len(_processed_messages) > 1000:
                try:
                    _processed_messages.clear()
                except Exception:
                    pass
        try:
            state = store.get_session_state(session_id)
            processed_list = state.get("whatsapp_processed_ids", [])
            if id_message not in processed_list:
                processed_list.append(id_message)
                processed_list = processed_list[-100:]
            state["whatsapp_processed_ids"] = processed_list
            state["whatsapp_last_processed_id"] = id_message
            if state.get("whatsapp_processing_id") == id_message:
                state["whatsapp_processing_id"] = None
            store.save_session_state(session_id, state)
        except Exception as e:
            logger.error(f"Error saving final update state in background: {e}")


@router.post("/whatsapp/process_incoming_bg")
def whatsapp_process_incoming_bg_endpoint(update: dict):
    """
    Эндпоинт для self-invocation обработки входящего сообщения WhatsApp.
    """
    logger.info(f"Self-invocation WhatsApp process_incoming_bg: {update}")
    process_whatsapp_incoming_bg(update)
    return {"status": "ok"}


@router.post("/whatsapp/process_outgoing_bg")
def whatsapp_process_outgoing_bg_endpoint(update: dict):
    """
    Эндпоинт для self-invocation обработки исходящего сообщения WhatsApp.
    """
    logger.info(f"Self-invocation WhatsApp process_outgoing_bg: {update}")
    process_whatsapp_outgoing_bg(update)
    return {"status": "ok"}


@router.post("/whatsapp/pause/{phone}")
def pause_ai_for_client(phone: str):
    """
    Ручной эндпоинт для перевода ИИ в режим паузы для клиента.
    Используется когда webhook от оператора не приходит (например, оператор отвечает с того же аккаунта).
    """
    from fastapi import Path
    normalized_phone = phone.replace("@c.us", "").replace("+", "").strip()
    chat_id = f"{normalized_phone}@c.us"
    session_id = f"whatsapp_{chat_id}"
    
    try:
        now_ts = time.time()
        session_state = store.get_session_state(session_id)
        last_notify_time = session_state.get("last_paused_notify_time", 0.0)
        session_state["ai_paused"] = True
        session_state["session_active"] = True
        session_state["last_operator_message_time"] = now_ts
        store.save_session_state(session_id, session_state)
        logger.info(f"Сессия WhatsApp {session_id} ручное перевод в паузу (pause endpoint).")
        
        # Отправляем уведомление в Telegram только если не отправляли за последние 60 секунд
        if now_ts - last_notify_time > 60.0:
            from services.telegram_service import notify_admins_telegram
            real_phone = resolve_real_phone(
                order_phone=session_state.get("phone") or session_state.get("client_phone"),
                chat_id=chat_id,
                store=store
            )
            display_phone = format_display_phone(real_phone, normalized_phone)
            notify_text = (
                f"⚠️ <b>ИИ отключен для клиента (ручное управление)!</b>\n\n"
                f"📞 <b>Телефон:</b> {display_phone}\n\n"
                f"ℹ️ <i>Оператор ответил вручную. ИИ на паузе.</i>"
            )
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_wa_{chat_id}"}
                    ]
                ]
            }
            try:
                sent = notify_admins_telegram(
                    text=notify_text,
                    business_type="salon",
                    reply_markup=reply_markup
                )
                if sent:
                    session_state["last_paused_notify_time"] = now_ts
                    store.save_session_state(session_id, session_state)
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о паузе в Telegram: {tg_err}")
        return {"status": "ok", "message": f"ИИ отключен для {chat_id}"}
    except Exception as e:
        logger.error(f"Ошибка при ручном переводе в паузу: {e}")
        return {"status": "error", "error": str(e)}


@router.post("/whatsapp/unpause/{phone}")
def unpause_ai_for_client(phone: str):
    """
    Ручной эндпоинт для снятия ИИ с паузы для клиента.
    """
    normalized_phone = phone.replace("@c.us", "").replace("+", "").strip()
    chat_id = f"{normalized_phone}@c.us"
    session_id = f"whatsapp_{chat_id}"
    
    try:
        session_state = store.get_session_state(session_id)
        session_state["ai_paused"] = False
        session_state["last_paused_notify_time"] = 0.0
        store.save_session_state(session_id, session_state)
        logger.info(f"Сессия WhatsApp {session_id} ручное снятие с паузы (unpause endpoint).")
        
        from services.telegram_service import notify_admins_telegram
        from services.order_service import format_display_phone, resolve_real_phone
        real_phone = resolve_real_phone(
            order_phone=session_state.get("phone") or session_state.get("client_phone"),
            chat_id=chat_id,
            store=store
        )
        display_phone = format_display_phone(real_phone, normalized_phone)
        client_name = session_state.get("client_name") or session_state.get("name") or "Клиент"
        notify_text = (
            f"🟢 <b>ИИ включен обратно для клиента!</b>\n\n"
            f"👤 <b>Клиент:</b> {client_name}\n"
            f"📞 <b>Телефон:</b> {display_phone}\n\n"
            f"ℹ️ <i>ИИ-ассистент возобновил автоответы в WhatsApp.</i>"
        )
        try:
            notify_admins_telegram(
                text=notify_text,
                business_type="salon"
            )
        except Exception as tg_err:
            logger.error(f"Не удалось отправить уведомление о возобновлении в Telegram: {tg_err}")

        return {"status": "ok", "message": f"ИИ включен для {chat_id}"}
    except Exception as e:
        logger.error(f"Ошибка при ручном снятии с паузы: {e}")
        return {"status": "error", "error": str(e)}


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(update: dict, request: Request):
    """
    Основной вебхук для WhatsApp Web Bridge с мгновенным ответом и фоновой обработкой.
    При ответе оператора ИИ отключается МГНОВЕННО и СИНХРОННО.
    """
    logger.info(f"Получен внешний вебхук от WhatsApp: {update}")
    
    type_webhook = update.get("typeWebhook")
    id_message = update.get("idMessage")
    
    # ── ОБРАБОТКА СТАТУСА СЕССИИ И АВТОМАТИЧЕСКИХ АЛЕРТОВ ──────────────────
    if type_webhook in ("sessionStatusChanged", "bridgeStatus"):
        status = update.get("status")
        from services.whatsapp_service import handle_whatsapp_session_status_change
        handle_whatsapp_session_status_change(status, update)
        logger.info(f"WhatsApp webhook: Обработано событие статуса сессии: {status}")
        return {"status": "ok", "session_status": status}
    
    # ── БЛОКИРОВКА СТОРИСОВ / СТАТУСОВ WHATSAPP ────────────────────────────
    sender_data = update.get("senderData", {}) or {}
    raw_chat_id = str(sender_data.get("chatId") or update.get("chatId") or "")
    sender_id = str(sender_data.get("sender") or "")
    message_data = update.get("messageData", {}) or {}
    type_message = message_data.get("typeMessage") or ""
    
    is_status_event = (
        "status@broadcast" in raw_chat_id or
        "status@broadcast" in sender_id or
        raw_chat_id.endswith("@broadcast") or
        type_message in ("statusMessage", "status_v3") or
        update.get("isStatus") is True or
        message_data.get("isStatus") is True or
        message_data.get("isStatusV3") is True
    )
    
    quoted_msg = message_data.get("quotedMessage") or {}
    is_quoted_status = (
        quoted_msg.get("isStatus") is True or
        quoted_msg.get("isStatusV3") is True or
        "status@broadcast" in str(quoted_msg.get("chatId", "")) or
        "status@broadcast" in str(quoted_msg.get("sender", ""))
    )
    
    if is_status_event or is_quoted_status:
        logger.info(f"Внешний вебхук WhatsApp: Игнорируем сторис/статус (chatId={raw_chat_id}, type={type_message}).")
        return {"status": "ignored", "reason": "status_or_story_ignored"}
    
    # Обработка ручного ответа оператора (телефон, CRM, веб-интерфейс или статус со свойствами sendByApi=False)
    is_outgoing_type = type_webhook in ("outgoingMessageReceived", "outgoingAPIMessageReceived")
    is_operator_status = (type_webhook == "outgoingMessageStatus" and update.get("sendByApi") is False)
    
    if is_outgoing_type or is_operator_status:
        sender_data = update.get("senderData", {})
        chat_id = sender_data.get("chatId") or update.get("chatId")
        if chat_id:
            chat_id_str = str(chat_id).strip()
            if chat_id_str.endswith("@lid") or chat_id_str.startswith("75179") or len(chat_id_str.split("@")[0]) > 13:
                chat_id = chat_id_str.split("@")[0] + "@lid"
            else:
                chat_id = chat_id_str.split("@")[0] + "@c.us"
        if not chat_id:
            return {"status": "ignored", "reason": "no chatId in webhook"}
            
        message_data = update.get("messageData", {})
        type_message = message_data.get("typeMessage")
        out_text = ""
        if type_message == "textMessage":
            out_text = message_data.get("textMessageData", {}).get("textMessage", "").strip()
        elif type_message == "extendedTextMessage":
            out_text = message_data.get("extendedTextMessageData", {}).get("text", "").strip()
            
        # Проверяем, является ли исходящее сообщение автоответом самого бота
        if is_recent_bot_message(chat_id, out_text, id_message):
            logger.info(f"Исходящий вебхук {type_webhook} (idMessage={id_message}) для {chat_id} является автоответом бота. Игнорируем.")
            return {"status": "ok", "reason": "bot_own_message"}
        
        # ВАЖНО: Webhook от оператора работает ВСЕГДА, независимо от того, в базе клиент или нет.
        # Это позволяет оператору взять диалог на себя в любой момент.
        session_id = f"whatsapp_{chat_id}"
        try:
            # МГНОВЕННЫЙ И СИНХРОННЫЙ СБРОС ИИ В ПАУЗУ В БАЗЕ ДАННЫХ
            session_state = store.get_session_state(session_id)
            session_state["ai_paused"] = True
            session_state["session_active"] = True
            session_state["last_operator_message_time"] = time.time()
            store.save_session_state(session_id, session_state)
            logger.info(f"Сессия WhatsApp {session_id} МГНОВЕННО и СИНХРОННО переведена на паузу (ответ оператора).")
        except Exception as state_err:
            logger.error(f"Ошибка мгновенного сброса ai_paused в вебхуке: {state_err}")
            
        # Запускаем фоновую обработку (Telegram уведомление + запись в историю) через прямой поток
        threading.Thread(target=process_whatsapp_outgoing_bg, args=(update,)).start()
        return {"status": "ok"}
        
    if type_webhook != "incomingMessageReceived":
        return {"status": "ignored", "reason": f"unsupported webhook type: {type_webhook}"}
        
    if not id_message:
        threading.Thread(target=process_whatsapp_incoming_bg, args=(update,)).start()
        return {"status": "ok"}
        
    with _messages_lock:
        if id_message in _processed_messages or id_message in _processing_messages:
            logger.info(f"WhatsApp webhook: idMessage {id_message} already processing or processed (in-memory). Ignoring.")
            return {"status": "ok"}
        _processing_messages.add(id_message)
        
    threading.Thread(target=process_whatsapp_incoming_bg, args=(update,)).start()
    return {"status": "ok"}

# ── СТРАНИЦА СКАНИРОВАНИЯ QR-КОДА WHATSAPP ──────────────────────────────────
@router.get("/whatsapp/qr", response_class=HTMLResponse)
@router.get("/api/whatsapp/qr-view", response_class=HTMLResponse)
async def whatsapp_qr_page():
    """
    Мобильная веб-страница сканирования QR-кода WhatsApp с автообновлением в реальном времени.
    """
    from services.whatsapp_service import get_whatsapp_bridge_status
    status_data = get_whatsapp_bridge_status()
    
    html = """<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>WhatsApp Подключение | AI Administrator</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        :root {
            --bg-color: #0d1117;
            --card-bg: #161b22;
            --border-color: #30363d;
            --accent-green: #2ea043;
            --accent-green-hover: #3fb950;
            --accent-amber: #d29922;
            --accent-red: #f85149;
            --text-primary: #f0f6fc;
            --text-secondary: #8b949e;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .container {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 28px;
            max-width: 440px;
            width: 100%;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.4);
            text-align: center;
        }
        .header {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 12px;
            margin-bottom: 20px;
        }
        .header i.fa-whatsapp {
            font-size: 32px;
            color: #25D366;
        }
        h1 {
            font-size: 20px;
            font-weight: 700;
        }
        .status-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 14px;
            border-radius: 20px;
            font-size: 13px;
            font-weight: 600;
            margin-bottom: 20px;
            background: rgba(210, 153, 34, 0.15);
            color: var(--accent-amber);
            border: 1px solid rgba(210, 153, 34, 0.3);
        }
        .status-badge.connected {
            background: rgba(46, 160, 67, 0.15);
            color: var(--accent-green);
            border-color: rgba(46, 160, 67, 0.3);
        }
        .status-badge.disconnected {
            background: rgba(248, 81, 73, 0.15);
            color: var(--accent-red);
            border-color: rgba(248, 81, 73, 0.3);
        }
        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: currentColor;
            display: inline-block;
        }
        .qr-wrapper {
            background: #ffffff;
            border-radius: 12px;
            padding: 16px;
            display: inline-flex;
            justify-content: center;
            align-items: center;
            min-width: 240px;
            min-height: 240px;
            margin-bottom: 20px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            position: relative;
        }
        .qr-wrapper img {
            width: 220px;
            height: 220px;
            display: block;
            border-radius: 6px;
        }
        .instructions {
            text-align: left;
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 14px 16px;
            font-size: 13px;
            line-height: 1.5;
            color: var(--text-secondary);
            margin-bottom: 20px;
        }
        .instructions ol {
            padding-left: 18px;
        }
        .instructions li {
            margin-bottom: 6px;
        }
        .instructions li:last-child {
            margin-bottom: 0;
        }
        .instructions strong {
            color: var(--text-primary);
        }
        .actions {
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .btn {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            padding: 10px 16px;
            border-radius: 8px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            border: none;
            text-decoration: none;
            transition: background 0.2s, transform 0.1s;
        }
        .btn-primary {
            background-color: var(--accent-green);
            color: white;
        }
        .btn-primary:hover {
            background-color: var(--accent-green-hover);
        }
        .btn-secondary {
            background-color: rgba(255,255,255,0.08);
            color: var(--text-primary);
            border: 1px solid var(--border-color);
        }
        .btn-secondary:hover {
            background-color: rgba(255,255,255,0.12);
        }
        .btn:active {
            transform: scale(0.98);
        }
        .footer-link {
            margin-top: 16px;
            font-size: 12px;
            color: var(--text-secondary);
        }
        .footer-link a {
            color: #58a6ff;
            text-decoration: none;
        }
        .footer-link a:hover {
            text-decoration: underline;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <i class="fab fa-whatsapp"></i>
            <h1>WhatsApp Bridge</h1>
        </div>

        <div id="statusBadge" class="status-badge">
            <span class="status-dot"></span>
            <span id="statusText">Загрузка статуса...</span>
        </div>

        <div class="qr-wrapper" id="qrWrapper">
            <div id="qrLoading" style="color: #666; font-size: 14px;">
                <i class="fas fa-spinner fa-spin" style="font-size: 28px; margin-bottom: 10px; display: block;"></i>
                Получение QR-кода...
            </div>
            <img id="qrImage" src="" alt="WhatsApp QR" style="display: none;" />
        </div>

        <div class="instructions" id="instructionsBox">
            <ol>
                <li>Откройте <strong>WhatsApp</strong> на телефоне</li>
                <li>Нажмите <strong>Меню (⋮)</strong> или <strong>Настройки</strong></li>
                <li>Выберите <strong>Связанные устройства</strong></li>
                <li>Нажмите <strong>Привязать устройство</strong> и наведите камеру на QR-код</li>
            </ol>
        </div>

        <div class="actions">
            <button class="btn btn-secondary" onclick="resetSession()" id="resetBtn" style="color: #d29922; border-color: rgba(210, 153, 34, 0.4);">
                <i class="fas fa-unlink"></i> Переподключить (Новый QR)
            </button>
            <button class="btn btn-secondary" onclick="restartBridge()" id="restartBtn">
                <i class="fas fa-redo"></i> Перезапустить мост
            </button>
            <a href="/crm" class="btn btn-secondary">
                <i class="fas fa-columns"></i> Панель CRM
            </a>
        </div>

        <div class="footer-link">
            Автоматическое обновление статуса каждые 2 сек.
        </div>
    </div>

    <script>
        let isChecking = false;

        async function updateStatus() {
            if (isChecking) return;
            isChecking = true;
            try {
                const res = await fetch('/api/whatsapp/status');
                if (!res.ok) throw new Error('Status fetch failed');
                const data = await res.json();
                
                const badge = document.getElementById('statusBadge');
                const statusText = document.getElementById('statusText');
                const qrWrapper = document.getElementById('qrWrapper');
                const qrImage = document.getElementById('qrImage');
                const qrLoading = document.getElementById('qrLoading');
                const instructions = document.getElementById('instructionsBox');

                if (data.status === 'READY' || data.status === 'AUTHENTICATED' || data.authenticated) {
                    badge.className = 'status-badge connected';
                    statusText.textContent = data.phone ? `Подключен (+${data.phone})` : 'Подключен (Сессия активна)';
                    qrLoading.style.display = 'block';
                    qrLoading.innerHTML = '<i class="fas fa-check-circle" style="font-size: 48px; color: #2ea043; margin-bottom: 12px; display: block;"></i><span style="color: #24292f; font-weight: 600;">Сессия авторизована!</span>';
                    qrImage.style.display = 'none';
                    instructions.innerHTML = '<p style="color: var(--accent-green); text-align: center; font-weight: 600;"><i class="fas fa-shield-alt"></i> WhatsApp готов к приему и отправке сообщений клиентам.</p>';
                } else if (data.status === 'QR_READY' && data.qr) {
                    badge.className = 'status-badge';
                    statusText.textContent = 'Ожидание сканирования QR';
                    qrImage.src = data.qr;
                    qrImage.style.display = 'block';
                    qrLoading.style.display = 'none';
                } else if (data.status === 'INITIALIZING') {
                    badge.className = 'status-badge';
                    statusText.textContent = 'Инициализация WhatsApp...';
                    qrLoading.style.display = 'block';
                    qrLoading.innerHTML = '<i class="fas fa-circle-notch fa-spin" style="font-size: 32px; color: #d29922; margin-bottom: 10px; display: block;"></i>Запуск Chromium...';
                    qrImage.style.display = 'none';
                } else {
                    badge.className = 'status-badge disconnected';
                    statusText.textContent = data.status || 'Отключен';
                    qrLoading.style.display = 'block';
                    qrLoading.innerHTML = '<i class="fas fa-exclamation-triangle" style="font-size: 32px; color: #f85149; margin-bottom: 10px; display: block;"></i>' + (data.message || 'Мост отключен');
                    qrImage.style.display = 'none';
                }
            } catch (err) {
                console.error(err);
            } finally {
                isChecking = false;
            }
        }

        async function resetSession() {
            if (!confirm('Сбросить привязку WhatsApp и сгенерировать новый QR-код?')) return;
            const btn = document.getElementById('resetBtn');
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Сброс...';
            try {
                await fetch('/api/whatsapp/reset-session', { method: 'POST' });
                setTimeout(updateStatus, 1500);
            } catch (e) {
                console.error(e);
            } finally {
                setTimeout(() => {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="fas fa-unlink"></i> Переподключить (Новый QR)';
                }, 4000);
            }
        }

        async function restartBridge() {
            const btn = document.getElementById('restartBtn');
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Перезапуск...';
            try {
                await fetch('/api/whatsapp/restart-bridge', { method: 'POST' });
                setTimeout(updateStatus, 2000);
            } catch (e) {
                console.error(e);
            } finally {
                setTimeout(() => {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="fas fa-redo"></i> Перезапустить мост';
                }, 4000);
            }
        }

        updateStatus();
        setInterval(updateStatus, 2500);
    </script>
</body>
</html>"""
    return HTMLResponse(content=html)


@router.get("/whatsapp/status")
@router.get("/api/whatsapp/status")
async def get_whatsapp_status_route():
    """
    Возвращает статус подключения WhatsApp и активный QR-код.
    """
    from services.whatsapp_service import get_whatsapp_bridge_status
    return get_whatsapp_bridge_status()


@router.post("/whatsapp/restart-bridge")
@router.post("/api/whatsapp/restart-bridge")
async def restart_whatsapp_bridge_route():
    """
    Запрашивает перезапуск сессии WhatsApp Bridge.
    """
    from services.whatsapp_service import BRIDGE_URL
    try:
        res = requests.post(f"{BRIDGE_URL}/restart", json={"reason": "Manual web restart"}, timeout=2.0)
        if res.status_code == 200:
            return {"status": "ok", "message": "Перезапуск моста инициирован"}
    except Exception as e:
        logger.warning(f"Не удалось отправить команду перезапуска в мост: {e}")
    return {"status": "error", "message": "Мост WhatsApp недоступен"}


@router.post("/whatsapp/reset-session")
@router.post("/api/whatsapp/reset-session")
@router.post("/whatsapp/logout")
@router.post("/api/whatsapp/logout")
async def reset_whatsapp_session_route():
    """
    Сбрасывает сессию WhatsApp Web, удаляет привязку и форсирует генерацию нового QR-кода.
    """
    from services.whatsapp_service import reset_whatsapp_bridge_session
    return reset_whatsapp_bridge_session()


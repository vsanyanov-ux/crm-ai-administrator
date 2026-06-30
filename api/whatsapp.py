import os
import uuid
import logging
import time
import threading

from fastapi import APIRouter, BackgroundTasks
from core.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from core.utils import sanitize_user_input
from database import store
from agent_manager import agent_manager
from yandex_gpt import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.whatsapp_service import send_whatsapp_message
from services.telegram_service import send_telegram_message
from services.crm_service import get_crm_connector
from services.order_service import validate_order_data, normalize_order_keys
from services.chat_service import update_session_state

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_messages = set()
_processed_messages = set()
_messages_lock = threading.Lock()

async def whatsapp_webhook_inner(update: dict, background_tasks: BackgroundTasks):
    """
    Внутренний обработчик вебхука для WhatsApp (Green-API).
    """
    logger.info(f"Получен вебхук от WhatsApp (внутренний): {update}")
    
    type_webhook = update.get("typeWebhook")
    if type_webhook != "incomingMessageReceived":
        return {"status": "ignored", "reason": f"unsupported webhook type: {type_webhook}"}
        
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId")  # e.g., 79001234567@c.us
    sender_name = sender_data.get("senderName") or sender_data.get("senderContactName") or "Клиент"
    
    message_data = update.get("messageData", {})
    type_message = message_data.get("typeMessage")
    
    text = ""
    if type_message == "textMessage":
        text = message_data.get("textMessageData", {}).get("textMessage", "").strip()
    elif type_message == "extendedTextMessage":
        text = message_data.get("extendedTextMessageData", {}).get("text", "").strip()
        
    if not text:
        logger.info(f"Сообщение от WhatsApp {chat_id} не содержит текста (тип: {type_message}). Игнорируем.")
        return {"status": "ignored", "reason": "empty text"}
        
    business_type = "salon"
    session_id = f"whatsapp_{chat_id}"
    trace_id = uuid.uuid4().hex
    
    agent = agent_manager.get_agent(business_type)
    
    # 1. Поиск по базе знаний
    kb_context = None
    try:
        kb_context = get_kb_context(text, business_type)
        logger.info(f"Сессия WhatsApp {session_id}. Добавлен контекст базы знаний.")
    except Exception as kb_err:
        logger.error(f"Ошибка при поиске в базе знаний: {kb_err}")
        
    # 2. Получение и обновление истории
    session_messages = store.get_session_messages(session_id)
    
    # Сброс сессии при команде /start или аналогичной
    if text.lower() == "/start":
        store.clear_session(session_id)
        welcome_text = agent.welcome_message.format(first_name=sender_name)
        send_whatsapp_message(chat_id, welcome_text)
        return {"status": "ok"}
        
    session_messages.append({"role": "user", "text": sanitize_user_input(text)})
    store.save_session_messages(session_id, session_messages)
    
    # 3. Вызов модели
    history = trim_history_by_tokens(session_messages)
    logger.info(f"Сессия WhatsApp {session_id}. Запрос к ИИ: {text}")
    ai_raw_reply = call_yandex_gpt(
        YANDEX_API_KEY, 
        YANDEX_FOLDER_ID, 
        history, 
        business_type, 
        session_id=session_id, 
        trace_id=trace_id, 
        additional_context=kb_context
    )
    logger.info(f"Сессия WhatsApp {session_id}. Ответ ИИ: {ai_raw_reply}")
    
    if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
        if session_messages:
            session_messages.pop()
            store.save_session_messages(session_id, session_messages)
        send_whatsapp_message(chat_id, "Извините, сервис ассистента временно недоступен. Пожалуйста, попробуйте написать позже.")
        return {"status": "error"}
        
    # Сохраняем первый ответ ассистента
    session_messages = store.get_session_messages(session_id)
    session_messages.append({"role": "assistant", "text": ai_raw_reply})
    store.save_session_messages(session_id, session_messages)
    
    # 4. Проверка на лид
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    
    if order_data:
        update_session_state(session_id, order_data)
        is_valid, err_msg = validate_order_data(order_data, business_type)
        
        # Если данные не валидны, запрашиваем уточнение у ИИ
        if not is_valid:
            logger.warning(f"Сессия WhatsApp {session_id}. Валидация провалена: {err_msg}")
            session_messages = store.get_session_messages(session_id)
            # Зачищаем последний невалидный ответ (или оставляем, но корректируем)
            cleaned_reply_err = clean_response_text(ai_raw_reply)
            if session_messages:
                session_messages[-1]["text"] = cleaned_reply_err if cleaned_reply_err.strip() else "..."
            
            session_messages.append({
                "role": "user", 
                "text": f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>"
            })
            
            history = trim_history_by_tokens(session_messages)
            ai_raw_reply = call_yandex_gpt(
                YANDEX_API_KEY, 
                YANDEX_FOLDER_ID, 
                history, 
                business_type, 
                session_id=session_id, 
                trace_id=trace_id, 
                additional_context=kb_context
            )
            logger.info(f"Сессия WhatsApp {session_id}. Повторный ответ ИИ после ошибки валидации: {ai_raw_reply}")
            
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)
                is_valid, err_msg = validate_order_data(order_data, business_type)
                
    cleaned_reply = clean_response_text(ai_raw_reply)
    
    # 5. Обработка успешного лида
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if is_valid:
            # 5.1 Отправка в CRM
            connector = get_crm_connector(business_type)
            crm_result = connector.send_lead(
                order_data,
                business_type,
                session_id,
                extra_info={"whatsapp": True, "first_name": sender_name}
            )
            
            # 5.2 Сохранение локально
            formatted_address_parts = []
            key_map = {
                "booking_time": "Время записи",
                "service": "Услуга",
                "master": "Мастер",
            }
            for k, v in order_data.items():
                if k not in ("phone", "products", "descr", "master", "name", "client_name", "parent_name"):
                    display_key = key_map.get(k, k)
                    formatted_address_parts.append(f"{display_key}: {v}")
            formatted_address = " | ".join(formatted_address_parts)
            
            fp_descr = order_data.get("descr", "")
            if "master" in order_data:
                fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()
                
            status_text = "Новая запись (салон WhatsApp)"
            if crm_result.get("result") == "success":
                status_text += " (Отправлено в CRM)"
                
            mock_order = {
                "business_type": business_type,
                "name": order_data.get("client_name", sender_name),
                "phone": order_data.get("phone", ""),
                "address": formatted_address,
                "products": [],
                "descr": fp_descr,
                "status": status_text
            }
            store.add_order(mock_order)
            
            # 5.3 Отправка в Telegram
            admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
            if admin_chat_id:
                lead_card = (
                    f"🚨 <b>Новый лид из WhatsApp!</b>\n\n"
                    f"👤 <b>Имя клиента:</b> {order_data.get('client_name', sender_name)}\n"
                    f"📞 <b>Телефон:</b> {order_data.get('phone', '')}\n"
                    f"💅 <b>Услуга:</b> {order_data.get('service', 'Не указана')}\n"
                    f"⏰ <b>Время:</b> {order_data.get('booking_time', 'Не указано')}\n"
                    f"👩‍🎨 <b>Мастер:</b> {order_data.get('master', 'Не выбран')}\n"
                    f"📝 <b>Описание:</b> {fp_descr}\n\n"
                    f"📱 <i>Перешли этот лид администратору салона.</i>"
                )
                try:
                    send_telegram_message(
                        chat_id=int(admin_chat_id) if admin_chat_id.isdigit() or admin_chat_id.startswith("-") else admin_chat_id,
                        text=lead_card,
                        business_type="salon"
                    )
                except Exception as tg_err:
                    logger.error(f"Не удалось отправить уведомление в Telegram: {tg_err}")
                    
    # 6. Отправка ответа пользователю в WhatsApp
    send_whatsapp_message(chat_id, cleaned_reply)
    return {"status": "ok"}


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(update: dict, background_tasks: BackgroundTasks):
    """
    Основной вебхук с дедупликацией для Green-API.
    """
    logger.info(f"Получен внешний вебхук от WhatsApp: {update}")
    
    type_webhook = update.get("typeWebhook")
    if type_webhook != "incomingMessageReceived":
        return {"status": "ignored", "reason": f"unsupported webhook type: {type_webhook}"}
        
    id_message = update.get("idMessage")
    if not id_message:
        # Если нет idMessage, обрабатываем без дедупликации
        return await whatsapp_webhook_inner(update, background_tasks)
        
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId")
    session_id = f"whatsapp_{chat_id}"
    
    with _messages_lock:
        if id_message in _processed_messages or id_message in _processing_messages:
            logger.info(f"WhatsApp webhook: idMessage {id_message} already processing or processed (in-memory). Ignoring.")
            return {"status": "ok"}
        _processing_messages.add(id_message)
        
    try:
        session_state = store.get_session_state(session_id)
        now_ts = time.time()
        processing_start = session_state.get("whatsapp_processing_start_time", 0.0)
        is_stale_processing = (now_ts - processing_start > 15.0)
        
        is_processing = session_state.get("whatsapp_processing_id") == id_message
        is_processed = session_state.get("whatsapp_last_processed_id") == id_message
        
        if is_processed or (is_processing and not is_stale_processing):
            logger.info(f"WhatsApp webhook: idMessage {id_message} already processing or processed (YDB/SQLite). Ignoring.")
            with _messages_lock:
                if id_message in _processing_messages:
                    _processing_messages.remove(id_message)
                _processed_messages.add(id_message)
            return {"status": "ok"}
            
        session_state["whatsapp_processing_id"] = id_message
        session_state["whatsapp_processing_start_time"] = now_ts
        store.save_session_state(session_id, session_state)
    except Exception as state_err:
        logger.error(f"Error checking/saving update state: {state_err}")
        
    try:
        return await whatsapp_webhook_inner(update, background_tasks)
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
            state["whatsapp_last_processed_id"] = id_message
            if state.get("whatsapp_processing_id") == id_message:
                state["whatsapp_processing_id"] = None
            store.save_session_state(session_id, state)
        except Exception as e:
            logger.error(f"Error saving final update state: {e}")

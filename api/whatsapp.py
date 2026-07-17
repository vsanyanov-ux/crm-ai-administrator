import os
import uuid
from metrics import get_tracer, observe, propagate_attributes
from opentelemetry import trace as otel_trace
import logging
import time
import threading
import requests

from fastapi import APIRouter, BackgroundTasks, Request
from core.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from core.utils import sanitize_user_input
from database import store
from agent_manager import agent_manager
from llm import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.whatsapp_service import send_whatsapp_message
from services.telegram_service import send_telegram_message
from services.crm_service import get_crm_connector
from services.order_service import validate_order_data, normalize_order_keys
from services.chat_service import update_session_state
from services.campaign_manager import is_client_in_database

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_messages = set()
_processed_messages = set()
_messages_lock = threading.Lock()

@router.post("/whatsapp/webhook") # Note: we just decorate the inner webhook handler below
@observe(name="whatsapp-webhook")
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

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
            session_state = store.get_session_state(session_id)
            if session_state.get("ai_paused"):
                logger.info(f"Сессия WhatsApp {session_id} на паузе (ИИ отключен). Записываем входящее сообщение в историю и выходим.")
                session_messages = store.get_session_messages(session_id)
                session_messages.append({"role": "user", "text": sanitize_user_input(text)})
                store.save_session_messages(session_id, session_messages)
                return {"status": "ignored", "reason": "ai_paused"}
                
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
                # Автоматически подставляем телефон из WhatsApp, если он не заполнен в ответе ИИ
                whatsapp_phone = chat_id.split("@")[0]
                if not order_data.get("phone"):
                    order_data["phone"] = whatsapp_phone
                    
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
                        whatsapp_phone = chat_id.split("@")[0]
                        if not order_data.get("phone"):
                            order_data["phone"] = whatsapp_phone
                        update_session_state(session_id, order_data)
                        is_valid, err_msg = validate_order_data(order_data, business_type)
                        
            cleaned_reply = clean_response_text(ai_raw_reply)
            
            # 5. Обработка успешного лида (только если ИИ вернул структуру данных)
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
                    status_text = "Новая запись (салон WhatsApp)"
                    if crm_result.get("result") == "success":
                        status_text += " (Отправлено в CRM)"
                else:
                    status_text = f"Новая запись (салон WhatsApp) - ОШИБКА ВАЛИДАЦИИ: {err_msg}"
                    logger.warning(f"Сессия WhatsApp {session_id}. Валидация не пройдена, но сохраняем данные: {err_msg}")
                
                # 5.2 Сохранение локально (всегда, даже если валидация не пройдена)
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
                
                mock_order = {
                    "business_type": business_type,
                    "name": order_data.get("client_name", sender_name),
                    "phone": chat_id.split("@")[0],  # Сохраняем реальный телефон из WhatsApp для сопоставления статусов
                    "address": formatted_address,
                    "products": [],
                    "descr": fp_descr,
                    "status": status_text
                }
                store.add_order(mock_order)
                
                # 5.3 Отправка в Telegram (всегда, даже если валидация не пройдена)
                admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                if admin_chat_id:
                    lead_card = (
                        f"🚨 <b>Новый лид из WhatsApp!</b>\n\n"
                        f"👤 <b>Имя клиента:</b> {order_data.get('client_name', sender_name)}\n"
                        f"📞 <b>Телефон:</b> {order_data.get('phone', '')}\n"
                        f"💅 <b>Услуга:</b> {order_data.get('service', 'Не указана')}\n"
                        f"⏰ <b>Время:</b> {order_data.get('booking_time', 'Не указано')}\n"
                        f"👩\u200d🎨 <b>Мастер:</b> {order_data.get('master', 'Не выбран')}\n"
                        f"📝 <b>Описание:</b> {fp_descr}\n\n"
                    )
                    if not is_valid:
                        lead_card += f"⚠️ <b>Внимание:</b> Валидация не пройдена - {err_msg}\n\n"
                    lead_card += f"📱 <i>Перешли этот лид администратору салона.</i>"
                    try:
                        send_telegram_message(
                            chat_id=int(admin_chat_id) if admin_chat_id.isdigit() or admin_chat_id.startswith("-") else admin_chat_id,
                            text=lead_card,
                            business_type="salon"
                        )
                    except Exception as tg_err:
                        logger.error(f"Не удалось отправить уведомление в Telegram: {tg_err}")
                        
            # 6. Установка input/output на root span для Phoenix Sessions
            try:
                from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues
                root_span = otel_trace.get_current_span()
                if root_span and root_span.is_recording():
                    root_span.set_attribute(SpanAttributes.INPUT_VALUE, text)
                    root_span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                    root_span.set_attribute(SpanAttributes.OUTPUT_VALUE, cleaned_reply or "")
                    root_span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
            except Exception as _span_err:
                logger.debug(f"Не удалось установить input/output на root span (WA): {_span_err}")

            # 7. Отправка ответа пользователю в WhatsApp
            send_whatsapp_message(chat_id, cleaned_reply)
            return {"status": "ok"}
    finally:
        pass  # Phoenix OTEL flushes automatically


async def trigger_whatsapp_reply(chat_id: str, sender_name: str, background_tasks: BackgroundTasks):
    """
    Генерирует и отправляет ответ ИИ на последнее сообщение пользователя в истории, 
    если оно осталось неотвеченным (вызывается после разблокировки ИИ).
    """
    session_id = f"whatsapp_{chat_id}"
    session_messages = store.get_session_messages(session_id)
    if not session_messages:
        return
        
    last_msg = session_messages[-1]
    if last_msg.get("role") != "user":
        logger.info(f"Сессия {session_id}. Последнее сообщение не от пользователя. Автоответ не требуется.")
        return
        
    last_msg_text = last_msg.get("text", "")
    
    # Удаляем последнее сообщение из истории перед вызовом webhook_inner,
    # чтобы избежать дублирования, так как webhook_inner добавит его заново.
    session_messages.pop()
    store.save_session_messages(session_id, session_messages)
    
    mock_update = {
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
    
    logger.info(f"Сессия {session_id}. Запуск фонового автоответа на неотвеченное сообщение после разблокировки.")
    await whatsapp_webhook_inner(mock_update, background_tasks)


def process_whatsapp_outgoing_bg(update: dict):
    """
    Фоновый обработчик исходящего сообщения от оператора (Сценарий А).
    Выполняет запись в БД и отправку уведомления в Telegram.
    """
    logger.info(f"Запущена фоновая обработка исходящего сообщения WhatsApp: {update}")
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId")
    if not chat_id:
        return
        
    session_id = f"whatsapp_{chat_id}"
    try:
        session_state = store.get_session_state(session_id)
    except Exception as e:
        logger.error(f"Ошибка чтения session_state в фоновом outgoing WhatsApp: {e}")
        session_state = {}
        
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
            session_messages.append({"role": "assistant", "text": out_text})
            store.save_session_messages(session_id, session_messages)
            logger.info(f"Сессия {session_id}. Ручной ответ оператора сохранен в историю в фоновом режиме.")
        except Exception as e:
            logger.error(f"Ошибка сохранения истории в фоновом outgoing WhatsApp: {e}")
            
    # Устанавливаем флаг session_active, чтобы бот мог отвечать на ответы клиента
    session_state["session_active"] = True
    store.save_session_state(session_id, session_state)
        
    if session_state.get("ai_paused"):
        logger.info(f"Сессия WhatsApp {session_id} уже на паузе. Игнорируем повторный ручной ответ в фоне.")
        return
        
    try:
        # Устанавливаем флаг паузы
        session_state["ai_paused"] = True
        store.save_session_state(session_id, session_state)
        logger.info(f"Сессия WhatsApp {session_id} переведена в режим паузы (ИИ отключен) в фоновом режиме.")
    except Exception as e:
        logger.error(f"Ошибка сохранения статуса паузы в фоновом outgoing WhatsApp: {e}")
        
    # Отвечаем на callback_query через API
    admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    if admin_chat_id:
        client_name = sender_data.get("chatName") or session_state.get("client_name") or "Клиент"
        phone = chat_id.split("@")[0]
        
        notify_text = (
            f"⚠️ <b>ИИ отключен для клиента!</b>\n\n"
            f"👤 <b>Клиент:</b> {client_name}\n"
            f"📞 <b>Телефон:</b> +{phone}\n\n"
            f"ℹ️ <i>ИИ-ассистент приостановил автоответы, так как оператор ответил вручную с телефона.</i>"
        )
        
        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_wa_{chat_id}"}
                ]
            ]
        }
        
        try:
            send_telegram_message(
                chat_id=int(admin_chat_id) if admin_chat_id.isdigit() or admin_chat_id.startswith("-") else admin_chat_id,
                text=notify_text,
                business_type="salon",
                reply_markup=reply_markup
            )
        except Exception as tg_err:
            logger.error(f"Не удалось отправить уведомление о паузе в Telegram: {tg_err}")


def process_whatsapp_incoming_bg(update: dict):
    """
    Фоновый обработчик входящего сообщения от клиента.
    Проверяет статус обработки в YDB/SQLite и запускает генерацию ответа.
    ВАЖНО: Бот отвечает только на сообщения в рамках инициированной сессии
    (сообщение, на которое бот сам написал первым) КЛИЕНТАМ ИЗ БАЗЫ.
    """
    id_message = update.get("idMessage")
    sender_data = update.get("senderData", {})
    chat_id = sender_data.get("chatId")
    session_id = f"whatsapp_{chat_id}"
    
    if not id_message or not chat_id:
        return
        
    # КРИТИЧЕСКАЯ ПРОВЕРКА: Клиент должен быть в базе для реактивации
    # Режим WHATSAPP_ALLOW_UNKNOWN_SENDERS позволяет временно отключить эту проверку для тестирования
    allow_unknown = os.getenv("WHATSAPP_ALLOW_UNKNOWN_SENDERS", "false").strip().lower() in ("true", "1", "yes")
    if not allow_unknown and not is_client_in_database(chat_id):
        logger.info(f"WhatsApp {chat_id} не из клиентской базы. Игнорируем входящее сообщение (режим реактивации).")
        return
        
    # ПРОВЕРКА ИНИЦИАЦИИ: Сессия должна быть инициирована (бот написал первым)
    # Сессия считается инициированной, если:
    # 1. Есть история сообщений, ИЛИ
    # 2. Есть reactivation_message (бот уже написал первым в рамках рассылки), ИЛИ
    # 3. Есть флаг session_active (был ручной ответ оператора), ИЛИ
    # 4. Есть заказы от этого клиента (бот уже писал ранее)
    session_messages = store.get_session_messages(session_id)
    session_state = store.get_session_state(session_id)
    
    # Проверяем, есть ли заказы от этого клиента (признак инициации после перезагрузки сервера)
    has_existing_orders = False
    try:
        orders = store.get_all_orders()
        for o in orders:
            if o.get("phone"):
                whatsapp_phone = chat_id.split("@")[0]
                from services.order_service import normalize_phone
                if normalize_phone(o.get("phone")) == normalize_phone(whatsapp_phone):
                    has_existing_orders = True
                    break
    except Exception as oe:
        logger.error(f"Error checking existing orders for initiation: {oe}")
    
    # Проверяем, была ли инициация сессии
    has_initiation = (
        bool(session_messages) or 
        session_state.get("reactivation_message") or 
        session_state.get("session_active") or
        has_existing_orders
    )
    
    # Если сессия не инициирована - игнорируем сообщение от спящего клиента
    if not has_initiation:
        logger.info(f"Сессия WhatsApp {session_id} не инициирована (спящий клиент). Игнорируем входящее сообщение.")
        return
        
    try:
        session_state_check = store.get_session_state(session_id)
        now_ts = time.time()
        processing_start = session_state_check.get("whatsapp_processing_start_time", 0.0)
        is_stale_processing = (now_ts - processing_start > 15.0)
        
        is_processing = session_state_check.get("whatsapp_processing_id") == id_message
        is_processed = session_state_check.get("whatsapp_last_processed_id") == id_message
        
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


@router.post("/whatsapp/webhook")
@observe(name="whatsapp-webhook")
async def whatsapp_webhook(update: dict, request: Request):
    """
    Основной вебхук для Green-API с моментальным ответом и фоновым вызовом через self-invocation.
    """
    logger.info(f"Получен внешний вебхук от WhatsApp: {update}")
    
    type_webhook = update.get("typeWebhook")
    # Используем прямой вызов на localhost, минуя nginx (избегаем редиректов и GET/POST проблем)
    server_port = 8080
    if request.scope and "server" in request.scope:
        server_val = request.scope["server"]
        if server_val and len(server_val) > 1:
            server_port = server_val[1]
    base_url = f"http://127.0.0.1:{server_port}"
    
    # Обработка ручного ответа оператора с телефона (Сценарий А)
    if type_webhook == "outgoingMessageReceived":
        sender_data = update.get("senderData", {})
        chat_id = sender_data.get("chatId")
        if not chat_id:
            return {"status": "ignored", "reason": "no chatId in senderData"}
            
        self_url = f"{base_url.rstrip('/')}/api/whatsapp/process_outgoing_bg"
        def call_self_outgoing():
            try:
                logger.info(f"Sending self-invocation outgoing request to {self_url}")
                requests.post(self_url, json=update, timeout=60)
            except Exception as e:
                logger.error(f"Error calling self process_outgoing_bg: {e}")
                
        threading.Thread(target=call_self_outgoing).start()
        return {"status": "ok"}
        
    if type_webhook != "incomingMessageReceived":
        return {"status": "ignored", "reason": f"unsupported webhook type: {type_webhook}"}
        
    id_message = update.get("idMessage")
    if not id_message:
        # Если нет idMessage, обрабатываем в фоне без дедупликации через self-invocation
        self_url = f"{base_url.rstrip('/')}/api/whatsapp/process_incoming_bg"
        def call_self_incoming_no_id():
            try:
                logger.info(f"Sending self-invocation incoming request (no idMessage) to {self_url}")
                requests.post(self_url, json=update, timeout=60)
            except Exception as e:
                logger.error(f"Error calling self process_incoming_bg: {e}")
                
        threading.Thread(target=call_self_incoming_no_id).start()
        return {"status": "ok"}
        
    with _messages_lock:
        if id_message in _processed_messages or id_message in _processing_messages:
            logger.info(f"WhatsApp webhook: idMessage {id_message} already processing or processed (in-memory). Ignoring.")
            return {"status": "ok"}
        _processing_messages.add(id_message)
        
    self_url = f"{base_url.rstrip('/')}/api/whatsapp/process_incoming_bg"
    def call_self_incoming():
        try:
            logger.info(f"Sending self-invocation incoming request to {self_url}")
            requests.post(self_url, json=update, timeout=60)
        except Exception as e:
            logger.error(f"Error calling self process_incoming_bg: {e}")
            
    threading.Thread(target=call_self_incoming).start()
    return {"status": "ok"}
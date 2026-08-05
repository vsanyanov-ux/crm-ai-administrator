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
from core.utils import sanitize_user_input, is_human_handover_requested, extract_unanswered_user_messages
from database import store
from agent_manager import agent_manager
from llm import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.whatsapp_service import send_whatsapp_message, is_recent_bot_message
from services.telegram_service import send_telegram_message
from services.crm_service import get_crm_connector
from services.order_service import validate_order_data, normalize_order_keys, is_valid_phone, resolve_real_phone, normalize_phone, format_display_phone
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
    
    text = ""
    if type_message == "textMessage":
        text = message_data.get("textMessageData", {}).get("textMessage", "").strip()
    elif type_message == "extendedTextMessage":
        text = message_data.get("extendedTextMessageData", {}).get("text", "").strip()
        
    if not text:
        logger.info(f"Сообщение от WhatsApp {chat_id} не содержит текста (тип: {type_message}). Игнорируем.")
        return {"status": "ignored", "reason": "empty text"}
        
    business_type = os.getenv("WHATSAPP_BUSINESS_TYPE", "gladkaya")
    session_id = f"whatsapp_{chat_id}"
    trace_id = uuid.uuid4().hex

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

            if session_state.get("ai_paused") and not is_unpause_trigger:
                logger.info(f"Сессия WhatsApp {session_id} на паузе (ИИ отключен). Записываем входящее сообщение в историю и проверяем необходимость уведомления.")
                session_messages = store.get_session_messages(session_id)
                sanitized_text = sanitize_user_input(text)
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if not (user_msgs and user_msgs[-1] == sanitized_text):
                    session_messages.append({"role": "user", "text": sanitized_text})
                    store.save_session_messages(session_id, session_messages)
                
                # УМНОЕ УВЕДОМЛЕНИЕ В TELEGRAM: Отправляем пуш, если оператор не ответил в течение 3 минут
                last_op_time = session_state.get("last_operator_message_time", 0.0)
                last_notify_time = session_state.get("last_paused_notify_time", 0.0)
                now_ts = time.time()
                
                # Уведомляем, если оператор отложил телефон (> 3 мин) и мы не спамили в последние 3 мин
                if (now_ts - last_op_time > 180.0 or last_op_time == 0.0) and (now_ts - last_notify_time > 180.0):
                    admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                    if admin_chat_id:
                        client_name = sender_name or session_state.get("client_name") or "Клиент"
                        real_phone = resolve_real_phone(
                            order_phone=session_state.get("phone") or session_state.get("client_phone"),
                            sender_phone=sender_phone_number,
                            chat_id=chat_id,
                            client_name=client_name,
                            store=store
                        )
                        display_phone = format_display_phone(real_phone, chat_id)
                        notify_text = (
                            f"⚠️ <b>Клиент ждёт ответа человека!</b>\n\n"
                            f"👤 <b>Клиент:</b> {client_name}\n"
                            f"📞 <b>Телефон:</b> {display_phone}\n"
                            f"💬 <b>Сообщение:</b> \"{sanitize_user_input(text)}\"\n\n"
                            f"ℹ️ <i>ИИ на паузе. Ответьте вручную из WhatsApp или передайте диалог ИИ.</i>"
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
                            session_state["last_paused_notify_time"] = now_ts
                            store.save_session_state(session_id, session_state)
                            logger.info(f"Сессия {session_id}. Отправлено Telegram-уведомление о сообщении клиента на паузе.")
                        except Exception as tg_err:
                            logger.error(f"Не удалось отправить уведомление о паузе в Telegram: {tg_err}")
                            
                return {"status": "ignored", "reason": "ai_paused"}

            # Пре-интерцепция запроса человека (если клиент просит позвать администратора, КОГДА ИИ НЕ НА ПАУЗЕ)
            if not is_unpause_trigger and not text.startswith("<system_feedback>") and is_human_handover_requested(text):
                logger.info(f"Сессия WhatsApp {session_id}. Обнаружен запрос человека/администратора в тексте: '{text}'. Переводим на паузу.")
                
                # Сохраняем сообщение в историю
                session_messages = store.get_session_messages(session_id)
                sanitized_text = sanitize_user_input(text)
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if not (user_msgs and user_msgs[-1] == sanitized_text):
                    session_messages.append({"role": "user", "text": sanitized_text})
                    store.save_session_messages(session_id, session_messages)
                
                # Ставим сессию на паузу
                session_state = store.get_session_state(session_id)
                session_state["ai_paused"] = True
                session_state["session_active"] = True
                session_state["last_paused_notify_time"] = time.time()
                store.save_session_state(session_id, session_state)
                
                # Отправляем вежливый автоответ клиенту в WhatsApp
                handover_reply = "Минутку, передаю ваш запрос администратору. Пожалуйста, подождите, наш сотрудник свяжется с вами в ближайшее время! 🌸"
                session_messages.append({"role": "assistant", "text": handover_reply})
                store.save_session_messages(session_id, session_messages)
                send_whatsapp_message(chat_id, handover_reply)
                
                # Отправляем уведомление администратору в Telegram
                admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                if admin_chat_id:
                    client_name = sender_name or session_state.get("client_name") or "Клиент"
                    real_phone = resolve_real_phone(
                        order_phone=session_state.get("phone") or session_state.get("client_phone"),
                        sender_phone=sender_phone_number,
                        chat_id=chat_id,
                        client_name=client_name,
                        store=store
                    )
                    display_phone = format_display_phone(real_phone, chat_id)
                    notify_text = (
                        f"⚠️ <b>Клиент попросил позвать администратора!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Телефон:</b> {display_phone}\n"
                        f"💬 <b>Сообщение:</b> \"{sanitized_text}\"\n\n"
                        f"ℹ️ <i>ИИ автоматически переведен на паузу. Ответьте вручную или верните управление боту.</i>"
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
                            business_type=business_type,
                            reply_markup=reply_markup
                        )
                    except Exception as tg_err:
                        logger.error(f"Не удалось отправить уведомление о переходе в паузу в Telegram: {tg_err}")
                
                return {"status": "ok"}
                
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
            
            sanitized_text = sanitize_user_input(text)
            if text.startswith("<system_feedback>"):
                kb_context = f"{kb_context}\n\n{text}" if kb_context else text
            else:
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if user_msgs and user_msgs[-1] == sanitized_text:
                    logger.warning(f"Сессия WhatsApp {session_id}. Запрос '{sanitized_text}' уже был обработан в истории. Пропускаем повторный вебхук.")
                    return {"status": "ok", "reason": "duplicate_user_message"}
                    
                session_messages.append({"role": "user", "text": sanitized_text})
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

            # Проверка, запросил ли ИИ передачу человеку
            is_llm_transfer = "[TRANSFER_TO_HUMAN]" in ai_raw_reply
            if is_llm_transfer and not is_unpause_trigger:
                ai_raw_reply = ai_raw_reply.replace("[TRANSFER_TO_HUMAN]", "").strip()
                cleaned_reply = clean_response_text(ai_raw_reply)
                if not cleaned_reply:
                    cleaned_reply = "Передаю ваш запрос администратору. Пожалуйста, подождите немного! 🌸"

                # Сохраняем ответ ассистента в историю
                session_messages = store.get_session_messages(session_id)
                session_messages.append({"role": "assistant", "text": cleaned_reply})
                store.save_session_messages(session_id, session_messages)
                
                # Переводим сессию в паузу
                latest_state = store.get_session_state(session_id)
                latest_state["ai_paused"] = True
                latest_state["session_active"] = True
                latest_state["last_paused_notify_time"] = time.time()
                latest_state["last_ai_response_time"] = time.time()
                store.save_session_state(session_id, latest_state)
                
                # Отправляем сообщение клиенту в WhatsApp
                send_whatsapp_message(chat_id, cleaned_reply)
                
                # Отправляем уведомление администратору в Telegram
                admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                if admin_chat_id:
                    client_name = sender_name or latest_state.get("client_name") or "Клиент"
                    real_phone = resolve_real_phone(
                        order_phone=latest_state.get("phone") or latest_state.get("client_phone"),
                        sender_phone=sender_phone_number,
                        chat_id=chat_id,
                        client_name=client_name,
                        store=store
                    )
                    display_phone = format_display_phone(real_phone, chat_id)
                    notify_text = (
                        f"⚠️ <b>ИИ передал диалог человеку!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Телефон:</b> {display_phone}\n"
                        f"💬 <b>Ответ ИИ:</b> \"{cleaned_reply}\"\n\n"
                        f"ℹ️ <i>ИИ автоматически отключен. Пожалуйста, продолжите диалог вручную.</i>"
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
                            business_type=business_type,
                            reply_markup=reply_markup
                        )
                    except Exception as tg_err:
                        logger.error(f"Не удалось отправить уведомление о передаче в Telegram: {tg_err}")
                
                return {"status": "ok"}
                
            # Сохраняем первый ответ ассистента
            session_messages = store.get_session_messages(session_id)
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            
            # 4. Проверка на лид
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            
            if order_data:
                # Определяем реальный телефон из источников (senderPhoneNumber, база, chat_id если не LID)
                real_phone_candidate = resolve_real_phone(
                    order_phone=order_data.get("phone"),
                    sender_phone=sender_phone_number,
                    chat_id=chat_id,
                    client_name=order_data.get("client_name", sender_name),
                    store=store
                )
                if real_phone_candidate:
                    order_data["phone"] = real_phone_candidate
                elif order_data.get("phone") and not is_valid_phone(order_data.get("phone")):
                    order_data["phone"] = ""
                    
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
                        real_phone_candidate = resolve_real_phone(
                            order_phone=order_data.get("phone"),
                            sender_phone=sender_phone_number,
                            chat_id=chat_id,
                            client_name=order_data.get("client_name", sender_name),
                            store=store
                        )
                        if real_phone_candidate:
                            order_data["phone"] = real_phone_candidate
                        elif order_data.get("phone") and not is_valid_phone(order_data.get("phone")):
                            order_data["phone"] = ""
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
                
                real_phone = resolve_real_phone(
                    order_phone=order_data.get("phone"),
                    sender_phone=sender_phone_number,
                    chat_id=chat_id,
                    client_name=order_data.get("client_name", sender_name),
                    store=store
                )
                mock_order = {
                    "business_type": business_type,
                    "name": order_data.get("client_name", sender_name),
                    "phone": real_phone,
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

            # 7. Отправка ответа пользователю в WhatsApp (с финальной проверкой на паузу)
            latest_state = store.get_session_state(session_id)
            if latest_state.get("ai_paused"):
                logger.info(f"Сессия WhatsApp {session_id} переведена на паузу во время генерации. Отмена отправки ответа ИИ.")
                return {"status": "ignored", "reason": "ai_paused_during_generation"}

            # Записываем время последнего ответа ИИ для автоматического определения ручного ответа оператора
            latest_state["last_ai_response_time"] = time.time()
            store.save_session_state(session_id, latest_state)
            
            send_whatsapp_message(chat_id, cleaned_reply)
            return {"status": "ok"}
    finally:
        pass  # Phoenix OTEL flushes automatically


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
            # Если последнее сообщение от оператора (assistant), инжектируем системную подсказку для подхвата диалога ИИ
            last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту для клиента {sender_name}. Пожалуйста, вежливо продолжите диалог с клиентом и предложите выбрать удобное время для записи.</system_feedback>"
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

    if admin_chat_id and (now_ts - last_notify_time > 60.0):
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
            send_telegram_message(
                chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                text=notify_text,
                business_type="salon",
                reply_markup=reply_markup
            )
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
    in_text = (msg_data.get("textMessageData", {}).get("textMessage") or msg_data.get("extendedTextMessageData", {}).get("text") or "").strip()
    is_start_cmd = (in_text.lower() == "/start")

    session_messages = store.get_session_messages(session_id)
    is_session_active = bool(session_messages) or session_state.get("session_active") or session_state.get("reactivation_message")

    if not allow_unknown and not is_start_cmd and not is_session_active and not is_client_in_database(client_phone):
        logger.info(f"WhatsApp {chat_id} ({client_phone}) не из клиентской базы и не инициирован. Игнорируем входящее сообщение.")
        return
        
    has_initiation = (
        allow_unknown or
        is_start_cmd or
        is_session_active or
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
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id and (now_ts - last_notify_time > 60.0):
            from services.telegram_service import send_telegram_message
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
            send_telegram_message(
                chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                text=notify_text,
                business_type="salon",
                reply_markup=reply_markup
            )
            session_state["last_paused_notify_time"] = now_ts
            store.save_session_state(session_id, session_state)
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
        
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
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
                send_telegram_message(
                    chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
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
@observe(name="whatsapp-webhook")
async def whatsapp_webhook(update: dict, request: Request):
    """
    Основной вебхук для WhatsApp Web Bridge с мгновенным ответом и фоновой обработкой.
    При ответе оператора ИИ отключается МГНОВЕННО и СИНХРОННО.
    """
    logger.info(f"Получен внешний вебхук от WhatsApp: {update}")
    
    type_webhook = update.get("typeWebhook")
    id_message = update.get("idMessage")
    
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
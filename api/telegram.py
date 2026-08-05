import os
import uuid
from metrics import get_tracer, observe, propagate_attributes
import logging
import requests
import tempfile
import time
import threading
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Request
from core.config import (
    YANDEX_API_KEY, YANDEX_FOLDER_ID, get_telegram_token
)
from core.utils import sanitize_user_input, resolve_date_from_trial_time, is_human_handover_requested, extract_unanswered_user_messages
from database import store
from agent_manager import agent_manager
import llm
from llm import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context
from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys, resolve_real_phone, is_valid_phone
from services.crm_service import get_crm_connector
from services.telegram_service import send_telegram_message

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_updates = set()
_processed_updates = set()
_updates_lock = threading.Lock()

@observe(name="telegram-webhook")
async def telegram_webhook_inner(business_type: str, update: dict, background_tasks: BackgroundTasks):
    """
    Внутренний обработчик вебхука для Telegram-бота.
    """
    logger.info(f"Получен вебхук от Telegram (внутренний): {update}")
    
    message = update.get("message")
    if not message:
        return {"status": "ignored"}
        
    chat = message.get("chat")
    if not chat:
        return {"status": "ignored"}
        
    chat_id = chat.get("id")
    from_user = message.get("from", {})
    first_name = from_user.get("first_name", "Клиент")
    text = message.get("text", "").strip()
    voice = message.get("voice")
    
    if not text and not voice:
        return {"status": "ignored"}
        
    session_id = f"tg_{business_type}_{chat_id}"
    trace_id = uuid.uuid4().hex

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):

            if voice:
                send_telegram_message(chat_id, "❌ Извините, голосовые сообщения временно отключены. Пожалуйста, отправьте текстовое сообщение.", business_type=business_type)
                return {"status": "ignored"}

            agent = agent_manager.get_agent(business_type)

            if text.lower() == "/start":
                store.clear_session(session_id)
                session_state = store.get_session_state(session_id)
                session_state["ai_paused"] = False
                session_state["session_active"] = True
                store.save_session_state(session_id, session_state)
                welcome_text = agent.welcome_message.format(first_name=first_name)
                send_telegram_message(chat_id, welcome_text, business_type=business_type)
                return {"status": "ok"}

            is_unpause_trigger = update.get("is_unpause_trigger", False)

            session_state = store.get_session_state(session_id)
            if session_state.get("ai_paused") and not is_unpause_trigger:
                logger.info(f"Сессия Telegram {session_id} на паузе (ИИ отключен). Записываем входящее сообщение в историю и игнорируем автоответ ИИ.")
                session_messages = store.get_session_messages(session_id)
                sanitized_text = sanitize_user_input(text)
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if not (user_msgs and user_msgs[-1] == sanitized_text):
                    session_messages.append({"role": "user", "text": sanitized_text})
                    store.save_session_messages(session_id, session_messages)
                return {"status": "ignored", "reason": "ai_paused"}

            # Пре-интерцепция запроса человека (если клиент просит позвать администратора)
            if not is_unpause_trigger and not text.startswith("<system_feedback>") and is_human_handover_requested(text):
                logger.info(f"Сессия Telegram {session_id}. Обнаружен запрос человека/администратора в тексте: '{text}'. Переводим на паузу.")
                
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
                
                # Отправляем вежливый автоответ клиенту в Telegram
                handover_reply = "Минутку, передаю ваш запрос администратору. Пожалуйста, подождите, наш сотрудник свяжется с вами в ближайшее время! 🌸"
                session_messages.append({"role": "assistant", "text": handover_reply})
                store.save_session_messages(session_id, session_messages)
                send_telegram_message(chat_id, handover_reply, business_type=business_type)
                
                # Отправляем уведомление администратору в Telegram (если это не сам админский чат)
                admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                if admin_chat_id and str(chat_id) != admin_chat_id:
                    client_name = first_name or session_state.get("client_name") or "Клиент"
                    notify_text = (
                        f"⚠️ <b>Клиент попросил позвать администратора в Telegram!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name} (ID: {chat_id})\n"
                        f"💬 <b>Сообщение:</b> \"{sanitized_text}\"\n\n"
                        f"ℹ️ <i>ИИ автоматически переведен на паузу. Ответьте вручную или верните управление боту.</i>"
                    )
                    reply_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_tg_{chat_id}"}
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


            additional_context = None
            if "check_slot" in agent.features:
                try:
                    today_dt = datetime.now()
                    today_str = today_dt.strftime("%Y-%m-%d")
                    tomorrow_str = (today_dt + timedelta(days=1)).strftime("%Y-%m-%d")

                    dates_to_fetch = [today_str, tomorrow_str]
                    has_saturday = today_dt.weekday() not in (4, 5)
                    sat_str = None
                    if has_saturday:
                        sat_str = get_upcoming_saturday_str(today_dt)
                        dates_to_fetch.append(sat_str)

                    slots_map = get_multiple_free_slots(dates_to_fetch)

                    slots_today = slots_map.get(today_str, [])
                    slots_tomorrow = slots_map.get(tomorrow_str, [])

                    lines = [
                        f"- Сегодня ({today_str}): {', '.join(slots_today) if slots_today else 'нет свободных окон'}",
                        f"- Завтра ({tomorrow_str}): {', '.join(slots_tomorrow) if slots_tomorrow else 'нет свободных окон'}"
                    ]

                    if has_saturday and sat_str:
                        slots_sat = slots_map.get(sat_str, [])
                        lines.append(f"- Суббота ({sat_str}): {', '.join(slots_sat) if slots_sat else 'нет свободных окон'}")

                    additional_context = (
                        "### [АКТУАЛЬНОЕ РАСПИСАНИЕ СВОБОДНЫХ СЛОТОВ]\n"
                        + "\n".join(lines) +
                        "\n(Если клиент спрашивает о свободных часах/слотах, обязательно предлагай ему время из этого списка!)"
                    )
                except Exception as e:
                    logger.error(f"Ошибка при вычислении проактивного расписания Telegram: {e}")

            if "kb" in agent.features and text:
                try:
                    kb_context = get_kb_context(text, business_type)
                    if kb_context:
                        if additional_context:
                            additional_context += "\n\n" + kb_context
                        else:
                            additional_context = kb_context
                        logger.info(f"Сессия Telegram {session_id}. Добавлен контекст базы знаний.")
                except Exception as kb_err:
                    logger.error(f"Ошибка при поиске в базе знаний Telegram: {kb_err}")

            session_messages = store.get_session_messages(session_id)

            if "check_slot" in agent.features:
                try:
                    WAITING_PHRASES = ["проверяю", "проверим", "сейчас проверю", "подождите", "скоро сообщу", "завершаю проверку"]
                    assistant_msgs = [m for m in session_messages if m.get("role") == "assistant"]
                    if len(assistant_msgs) >= 3:
                        last_3 = assistant_msgs[-3:]
                        all_waiting = all(
                            any(p in m.get("text", "").lower() for p in WAITING_PHRASES)
                            for m in last_3
                        )
                        if all_waiting:
                            stuck_state = store.get_session_state(session_id)
                            stuck_date = stuck_state.get("checked_date")
                            stuck_time = stuck_state.get("checked_time")
                            if stuck_time:
                                stuck_date = resolve_date_from_trial_time(
                                    stuck_state.get("trial_time", ""), stuck_date
                                )
                            if stuck_date and stuck_time:
                                logger.warning(
                                    f"Сессия Telegram {session_id}. Обнаружен зависший цикл CHECK_SLOT. "
                                    f"Инжектируем результат проверки: {stuck_date} {stuck_time}"
                                )
                                inject_feedback = (
                                    f"<system_feedback>Результат проверки расписания: выбранное время {stuck_time} "
                                    f"на дату {stuck_date} свободно. Пожалуйста, сообщи об этом клиенту и "
                                    f"предложи продолжить запись.</system_feedback>"
                                )
                                session_messages.append({"role": "user", "text": inject_feedback})
                                store.save_session_messages(session_id, session_messages)
                                logger.info(f"Сессия Telegram {session_id}. Инжектирован system_feedback для разблокировки цикла.")
                except Exception as loop_err:
                    logger.error(f"Ошибка в детекторе зависшего цикла: {loop_err}")

            if text.startswith("<system_feedback>"):
                if additional_context:
                    additional_context += "\n\n" + text
                else:
                    additional_context = text
            else:
                sanitized_text = sanitize_user_input(text)
                user_msgs = [m.get("text") for m in session_messages if m.get("role") == "user"]
                if user_msgs and user_msgs[-1] == sanitized_text:
                    logger.warning(f"Сессия Telegram {session_id}. Запрос '{sanitized_text}' уже был обработан в истории. Пропускаем повторный вебхук.")
                    return {"status": "ok"}
                    
                session_messages.append({"role": "user", "text": sanitized_text})
                store.save_session_messages(session_id, session_messages)
            history = trim_history_by_tokens(session_messages)

            logger.info(f"Сессия Telegram {session_id}. Запрос к ИИ: {text}")
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия Telegram {session_id}. Ответ ИИ: {ai_raw_reply}")

            if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
                if session_messages:
                    session_messages.pop()
                    store.save_session_messages(session_id, session_messages)
                send_telegram_message(chat_id, "Извините, сервис ассистента временно недоступен. Пожалуйста, попробуйте написать позже.", business_type=business_type)
                return {"status": "ok"}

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
                store.save_session_state(session_id, latest_state)
                
                # Отправляем сообщение клиенту в Telegram
                send_telegram_message(chat_id, cleaned_reply, business_type=business_type)
                
                # Отправляем уведомление администратору в Telegram (если это не сам админский чат)
                admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
                if admin_chat_id and str(chat_id) != admin_chat_id:
                    client_name = first_name or latest_state.get("client_name") or "Клиент"
                    notify_text = (
                        f"⚠️ <b>ИИ передал диалог человеку в Telegram!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name} (ID: {chat_id})\n"
                        f"💬 <b>Ответ ИИ:</b> \"{cleaned_reply}\"\n\n"
                        f"ℹ️ <i>ИИ автоматически отключен. Пожалуйста, продолжите диалог вручную.</i>"
                    )
                    reply_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_tg_{chat_id}"}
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


            ai_raw_reply = check_and_process_slot_request(session_id, ai_raw_reply, business_type, trace_id=trace_id, additional_context=additional_context)

            session_messages = store.get_session_messages(session_id)

            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)

            if order_data and "check_slot" in agent.features:
                import re
                is_free, system_feedback = check_booking_slot_availability(session_id, order_data, business_type)
                if not is_free:
                    logger.warning(f"Сессия Telegram {session_id}. Попытка записаться на занятое время. Блокируем.")
                    cleaned_raw = re.sub(r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]", "", ai_raw_reply, flags=re.DOTALL | re.IGNORECASE).strip()
                    if not cleaned_raw:
                        cleaned_raw = "Минутку, сейчас проверю расписание..."

                    if session_messages:
                        session_messages[-1] = {"role": "assistant", "text": cleaned_raw}
                    else:
                        session_messages.append({"role": "assistant", "text": cleaned_raw})
                    session_messages.append({"role": "user", "text": system_feedback})

                    history = trim_history_by_tokens(session_messages)
                    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
                    logger.info(f"Сессия Telegram {session_id}. Повторный ответ ИИ после блокировки занятого слота: {ai_raw_reply}")

                    session_messages.append({"role": "assistant", "text": ai_raw_reply})
                    store.save_session_messages(session_id, session_messages)
                    order_data = extract_order_json(ai_raw_reply)
                    order_data = normalize_order_keys(order_data, business_type)
                    if order_data:
                        update_session_state(session_id, order_data)
                    cleaned_reply = clean_response_text(ai_raw_reply)
                else:
                    cleaned_reply = clean_response_text(ai_raw_reply)
            else:
                cleaned_reply = clean_response_text(ai_raw_reply)

            if order_data:
                is_valid, err_msg = validate_order_data(order_data, business_type)
                if not is_valid:
                    logger.warning(f"Сессия Telegram {session_id}. Валидация провалена: {err_msg}")
                    if session_messages:
                        session_messages[-1]["text"] = cleaned_reply if cleaned_reply.strip() else "..."
                    session_messages.append({
                        "role": "user", 
                        "text": f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>"
                    })

                    logger.info(f"Сессия Telegram {session_id}. Повторный запрос к ИИ для уточнения.")
                    history = trim_history_by_tokens(session_messages)
                    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
                    logger.info(f"Сессия Telegram {session_id}. Повторный ответ ИИ: {ai_raw_reply}")

                    session_messages.append({"role": "assistant", "text": ai_raw_reply})
                    store.save_session_messages(session_id, session_messages)
                    order_data = extract_order_json(ai_raw_reply)
                    order_data = normalize_order_keys(order_data, business_type)
                    if order_data:
                        update_session_state(session_id, order_data)
                    cleaned_reply = clean_response_text(ai_raw_reply)

            if order_data:
                is_valid, err_msg = validate_order_data(order_data, business_type)
                if is_valid:
                    connector = get_crm_connector(business_type)
                    crm_result = connector.send_lead(
                        order_data, 
                        business_type, 
                        session_id, 
                        extra_info={"telegram": True, "first_name": first_name}
                    )

                    fp_descr = order_data.get("descr", "")

                    formatted_address_parts = []
                    key_map = {
                        "child_name": "Имя ребенка",
                        "child_age": "Возраст ребенка",
                        "trial_time": "Время пробного",
                        "booking_time": "Время звонка/встречи",
                        "property_type": "Объект/Услуга",
                        "budget": "Бюджет",
                        "purchase_purpose": "Цель покупки",
                        "mortgage_needed": "Ипотека",
                        "needs_mortgage": "Ипотека",
                        "service": "Услуга",
                        "street": "Улица",
                        "home": "Дом",
                        "apart": "Кв.",
                    }
                    for k, v in order_data.items():
                        if k not in ("phone", "products", "descr", "master", "name", "client_name", "parent_name"):
                            display_key = key_map.get(k, k)
                            formatted_address_parts.append(f"{display_key}: {v}")
                    formatted_address = " | ".join(formatted_address_parts)


                    status_text = agent.status_text_new
                    customer_name = order_data.get(agent.field_mapping.get("name", "name"), first_name)

                    if "master" in order_data:
                        fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()

                    if crm_result.get("result") == "success":
                        status_text += " (Отправлено в CRM)"
                        status_suffix = agent.status_suffix_success
                        if "check_slot" in agent.features:
                            if crm_result.get("lesson_created"):
                                status_suffix += "\n📅 <i>Запись добавлена в календарь.</i>"
                            else:
                                status_suffix += "\n⚠️ <i>Не удалось создать запись в календаре (создан только лид).</i>"
                    else:
                        status_text += " (Ошибка отправки / Ожидает)"
                        status_suffix = agent.status_suffix_error

                    real_phone = resolve_real_phone(
                        order_phone=order_data.get("phone"),
                        chat_id=str(chat_id),
                        client_name=customer_name,
                        store=store
                    )
                    mock_order = {
                        "business_type": business_type,
                        "name": customer_name,
                        "phone": real_phone,
                        "address": formatted_address,
                        "products": order_data.get("products", []),
                        "descr": fp_descr,
                        "status": status_text
                    }
                    order_id = store.add_order(mock_order)
                    logger.info(f"Сессия Telegram {session_id}. Запись сохранена локально под ID {order_id}.")


                    send_telegram_message(chat_id, cleaned_reply + status_suffix, business_type=business_type)
                    return {"status": "ok"}

            send_telegram_message(chat_id, cleaned_reply, business_type=business_type)
            return {"status": "ok"}
    finally:
        pass  # Phoenix OTEL flushes automatically


async def trigger_telegram_reply(chat_id: str | int, business_type: str = "gladkaya", background_tasks: BackgroundTasks = None):
    """
    Генерирует и отправляет ответ ИИ на последнее сообщение пользователя в Telegram после снятия с паузы.
    """
    session_id = f"tg_{business_type}_{chat_id}"
    session_messages = store.get_session_messages(session_id)
    session_state = store.get_session_state(session_id)
    
    first_name = session_state.get("client_name") or "Клиент"

    if not session_messages:
        last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту в Telegram для клиента {first_name}. Пожалуйста, вежливо поприветствуйте клиента по имени и спросите, чем можете помочь.</system_feedback>"
    else:
        unanswered_user_text, cleaned_messages = extract_unanswered_user_messages(session_messages)
        if unanswered_user_text:
            store.save_session_messages(session_id, cleaned_messages)
            logger.info(f"Сессия Telegram {session_id}. Найдено неотвеченное сообщение клиента при снятии с паузы: '{unanswered_user_text}'. Передаем в ИИ.")
            if is_human_handover_requested(unanswered_user_text):
                last_msg_text = f"<system_feedback>Оператор снял паузу и передал управление ИИ-ассистенту для клиента {first_name}. Ранее клиент писал: '{unanswered_user_text}'. Пожалуйста, вежливо ответь клиенту по теме обращения и предложи помощь, НЕ запрашивая администратора снова.</system_feedback>"
            else:
                last_msg_text = unanswered_user_text
        else:
            # Если последнее сообщение от оператора/ассистента, инжектируем системную подсказку
            last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту для клиента {first_name}. Пожалуйста, вежливо продолжите диалог с клиентом и предложите помощь.</system_feedback>"
            logger.info(f"Сессия Telegram {session_id}. Последнее сообщение от оператора/ассистента. Инжектируем системный prompt.")

    mock_update = {
        "update_id": int(time.time() * 1000),
        "is_unpause_trigger": True,
        "message": {
            "chat": {"id": int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id},
            "from": {"first_name": first_name},
            "text": last_msg_text
        }
    }
    
    logger.info(f"Сессия Telegram {session_id}. Запуск фонового автоответа ИИ после снятия с паузы.")
    await telegram_webhook_inner(business_type, mock_update, background_tasks)


def process_telegram_callback_bg(business_type: str, callback_query: dict):
    """
    Выполняет тяжелые операции по обработке callback_query в фоновом режиме:
    - Снятие паузы в БД (YDB/SQLite)
    - Telegram API запросы (answerCallbackQuery, editMessageText)
    - Запуск автоответа в WhatsApp / Telegram
    """
    logger.info(f"Запущена фоновая обработка callback_query: {callback_query}")
    query_id = callback_query.get("id")
    data = callback_query.get("data", "")
    message = callback_query.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    
    token = get_telegram_token(business_type)
    
    if data.startswith("unpause_wa_"):
        wa_chat_id = data.replace("unpause_wa_", "")
        session_id = f"whatsapp_{wa_chat_id}"
        
        try:
            from api.admin import find_matching_sessions
            matching = find_matching_sessions(wa_chat_id)
            if session_id not in matching:
                matching.append(session_id)
            for sid in matching:
                s_state = store.get_session_state(sid)
                s_state["ai_paused"] = False
                s_state["last_paused_notify_time"] = 0.0
                store.save_session_state(sid, s_state)
            session_state = store.get_session_state(session_id)
            logger.info(f"Сессия {session_id}. ИИ-ассистент успешно разблокирован кнопкой из Telegram в фоновом режиме.")
        except Exception as e:
            logger.error(f"Ошибка при работе с YDB в фоновом callback: {e}")
            session_state = {}
            
        # Отвечаем на callback_query, чтобы убрать часики на кнопке в Telegram
        ans_url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
        try:
            requests.post(ans_url, json={"callback_query_id": query_id, "text": "🤖 ИИ-ассистент снова включен!"}, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка ответа на callback_query: {e}")
            
        # Обновляем сообщение в Telegram, убирая кнопку и добавляя статус
        orig_text = message.get("text", "")
        new_text = orig_text
        if "🟢 ИИ-ассистент успешно включен обратно" not in new_text:
            new_text += "\n\n🟢 <b>ИИ-ассистент успешно включен обратно.</b>"
            
        edit_url = f"https://api.telegram.org/bot{token}/editMessageText"
        try:
            # Отправляем пустой reply_markup чтобы убрать кнопку
            requests.post(edit_url, json={
                "chat_id": chat_id,
                "message_id": message_id,
                "text": new_text,
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": []}
            }, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка редактирования сообщения в Telegram: {e}")
            
        # Запускаем фоновую задачу для автоответа на последнее неотвеченное сообщение клиента
        from api.whatsapp import trigger_whatsapp_reply
        client_name = session_state.get("client_name")
        if not client_name or client_name == "Клиент":
            clean_phone = wa_chat_id.split("@")[0]
            client_info = store.get_client_by_phone(clean_phone)
            if client_info and client_info.get("name"):
                client_name = client_info.get("name")
        client_name = client_name or "Клиент"
        try:
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(trigger_whatsapp_reply(wa_chat_id, client_name, None))
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа WhatsApp: {e}")
            
    elif data.startswith("unpause_tg_"):
        tg_chat_id = data.replace("unpause_tg_", "")
        session_id = f"tg_{business_type}_{tg_chat_id}"
        
        try:
            from api.admin import find_matching_sessions
            matching = find_matching_sessions(tg_chat_id)
            if session_id not in matching:
                matching.append(session_id)
            for sid in matching:
                s_state = store.get_session_state(sid)
                s_state["ai_paused"] = False
                s_state["last_paused_notify_time"] = 0.0
                store.save_session_state(sid, s_state)
            session_state = store.get_session_state(session_id)
            logger.info(f"Сессия {session_id}. ИИ-ассистент успешно разблокирован для Telegram кнопкой.")
        except Exception as e:
            logger.error(f"Ошибка при unpause tg в фоновом callback: {e}")
            session_state = {}
            
        # Отвечаем на callback_query, чтобы убрать часики на кнопке в Telegram
        ans_url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
        try:
            requests.post(ans_url, json={"callback_query_id": query_id, "text": "🤖 ИИ-ассистент снова включен для Telegram!"}, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка ответа на callback_query: {e}")
            
        # Обновляем сообщение в Telegram, убирая кнопку и добавляя статус
        orig_text = message.get("text", "")
        new_text = orig_text
        if "🟢 ИИ-ассистент успешно включен обратно" not in new_text:
            new_text += "\n\n🟢 <b>ИИ-ассистент успешно включен обратно.</b>"
            
        edit_url = f"https://api.telegram.org/bot{token}/editMessageText"
        try:
            requests.post(edit_url, json={
                "chat_id": chat_id,
                "message_id": message_id,
                "text": new_text,
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": []}
            }, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка редактирования сообщения в Telegram: {e}")

        # Запускаем фоновую задачу для автоответа на последнее сообщение клиента в Telegram
        try:
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(trigger_telegram_reply(tg_chat_id, business_type))
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа Telegram: {e}")



async def handle_telegram_callback(business_type: str, callback_query: dict, request: Request):
    """
    Принимает клик в Telegram, запускает фоновую обработку через прямой поток и мгновенно возвращает ответ.
    """
    logger.info(f"Получен Telegram callback_query: {callback_query}. Запуск фоновой обработки.")
    query_id = callback_query.get("id")
    if not query_id:
        return {"status": "ignored"}
        
    threading.Thread(target=process_telegram_callback_bg, args=(business_type, callback_query)).start()
    return {"status": "ok"}


def process_telegram_message_bg(business_type: str, update: dict):
    """
    Фоновый обработчик входящего сообщения в Telegram-бот.
    Проверяет статус обработки в YDB/SQLite и запускает обработку сообщения.
    """
    update_id = update.get("update_id")
    message = update.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    session_id = f"tg_{business_type}_{chat_id}"
    
    if update_id:
        try:
            session_state = store.get_session_state(session_id)
            now_ts = time.time()
            processing_start = session_state.get("processing_start_time", 0.0)
            is_stale_processing = (now_ts - processing_start > 60.0)
            
            processed_list = session_state.get("processed_update_ids", [])
            is_processing = session_state.get("processing_update_id") == update_id
            is_processed = (update_id in processed_list) or (session_state.get("last_processed_update_id") == update_id)
            
            if is_processed or (is_processing and not is_stale_processing):
                logger.info(f"Telegram background task: update_id {update_id} already processed or processing in YDB. Skipping.")
                return
                
            session_state["processing_update_id"] = update_id
            session_state["processing_start_time"] = now_ts
            store.save_session_state(session_id, session_state)
        except Exception as state_err:
            logger.error(f"Error checking/saving update_id state in YDB in background: {state_err}")
            
    try:
        import asyncio
        asyncio.run(telegram_webhook_inner(business_type, update, None))
    except Exception as e:
        logger.error(f"Error processing Telegram webhook in background: {e}")
    finally:
        if update_id:
            with _updates_lock:
                if update_id in _processing_updates:
                    _processing_updates.remove(update_id)
                _processed_updates.add(update_id)
                if len(_processed_updates) > 1000:
                    try:
                        _processed_updates.clear()
                    except Exception:
                        pass
            try:
                state = store.get_session_state(session_id)
                processed_list = state.get("processed_update_ids", [])
                if update_id not in processed_list:
                    processed_list.append(update_id)
                    processed_list = processed_list[-100:]
                state["processed_update_ids"] = processed_list
                state["last_processed_update_id"] = update_id
                if state.get("processing_update_id") == update_id:
                    state["processing_update_id"] = None
                store.save_session_state(session_id, state)
            except Exception as e:
                logger.error(f"Error saving final update state to YDB in background: {e}")


@router.post("/telegram/{business_type}/process_bg")
def telegram_process_bg(business_type: str, update: dict):
    """
    Эндпоинт для self-invocation обработки сообщения Telegram.
    """
    logger.info(f"Self-invocation Telegram process_bg: {update}")
    process_telegram_message_bg(business_type, update)
    return {"status": "ok"}


@router.post("/telegram/{business_type}/process_callback_bg")
def telegram_process_callback_bg(business_type: str, callback_query: dict):
    """
    Эндпоинт для self-invocation обработки callback Telegram.
    """
    logger.info(f"Self-invocation Telegram process_callback_bg: {callback_query}")
    process_telegram_callback_bg(business_type, callback_query)
    return {"status": "ok"}


@router.post("/telegram/{business_type}/webhook")
async def telegram_webhook(business_type: str, update: dict, request: Request):
    """
    Основной вебхук для Telegram-бота с моментальным ответом и фоновым вызовом через self-invocation.
    """
    logger.info(f"Получен внешний вебхук от Telegram: {update}")
    
    callback_query = update.get("callback_query")
    if callback_query:
        return await handle_telegram_callback(business_type, callback_query, request)
        
    update_id = update.get("update_id")
    message = update.get("message")
    if not message:
        return {"status": "ignored"}
        
    chat = message.get("chat")
    if not chat:
        return {"status": "ignored"}
        
    if update_id:
        with _updates_lock:
            if update_id in _processed_updates or update_id in _processing_updates:
                logger.info(f"Telegram webhook: update_id {update_id} already processing or processed (in-memory). Ignoring.")
                return {"status": "ok"}
            _processing_updates.add(update_id)
            
    threading.Thread(target=process_telegram_message_bg, args=(business_type, update)).start()
    return {"status": "ok"}


@router.post("/telegram/{business_type}/unpause/{chat_id}")
def unpause_ai_for_telegram_client(business_type: str, chat_id: str):
    """
    Ручной эндпоинт для снятия ИИ с паузы для клиента в Telegram.
    """
    session_id = f"tg_{business_type}_{chat_id}"
    try:
        from api.admin import find_matching_sessions
        matching = find_matching_sessions(chat_id)
        if session_id not in matching:
            matching.append(session_id)

        for sid in matching:
            session_state = store.get_session_state(sid)
            session_state["ai_paused"] = False
            session_state["last_paused_notify_time"] = 0.0
            store.save_session_state(sid, session_state)
            
        logger.info(f"Сессия Telegram {session_id} ручное снятие с паузы (unpause endpoint).")
        
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            client_state = store.get_session_state(session_id)
            client_name = client_state.get("client_name") or client_state.get("name") or "Клиент"
            notify_text = (
                f"🟢 <b>ИИ включен обратно для клиента в Telegram!</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"🆔 <b>Telegram ID:</b> {chat_id}\n\n"
                f"ℹ️ <i>ИИ-ассистент возобновил автоответы.</i>"
            )
            try:
                send_telegram_message(
                    chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                    text=notify_text,
                    business_type=business_type
                )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о снятии с паузы в Telegram: {tg_err}")

        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(trigger_telegram_reply(chat_id, business_type))
        finally:
            loop.close()
            
        return {"status": "ok", "message": f"ИИ включен для Telegram {chat_id}"}
    except Exception as e:
        logger.error(f"Ошибка при ручном снятии с паузы в Telegram: {e}")
        return {"status": "error", "error": str(e)}


@router.post("/telegram/{business_type}/pause/{chat_id}")
def pause_ai_for_telegram_client(business_type: str, chat_id: str):
    """
    Ручной эндпоинт для перевода ИИ в режим паузы для клиента в Telegram.
    """
    session_id = f"tg_{business_type}_{chat_id}"
    try:
        now_ts = time.time()
        from api.admin import find_matching_sessions
        matching = find_matching_sessions(chat_id)
        if session_id not in matching:
            matching.append(session_id)

        for sid in matching:
            session_state = store.get_session_state(sid)
            session_state["ai_paused"] = True
            session_state["session_active"] = True
            session_state["last_operator_message_time"] = now_ts
            store.save_session_state(sid, session_state)
            
        logger.info(f"Сессия Telegram {session_id} ручной перевод в паузу (pause endpoint).")
        
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            client_state = store.get_session_state(session_id)
            client_name = client_state.get("client_name") or client_state.get("name") or "Клиент"
            notify_text = (
                f"⚠️ <b>ИИ отключен для клиента в Telegram!</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"🆔 <b>Telegram ID:</b> {chat_id}\n\n"
                f"ℹ️ <i>ИИ-ассистент переведен на паузу вручную.</i>"
            )
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "▶️ Включить ИИ обратно", "callback_data": f"unpause_tg_{chat_id}"}
                    ]
                ]
            }
            try:
                send_telegram_message(
                    chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                    text=notify_text,
                    business_type=business_type,
                    reply_markup=reply_markup
                )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о паузе в Telegram: {tg_err}")

        return {"status": "ok", "message": f"ИИ отключен для Telegram {chat_id}"}
    except Exception as e:
        logger.error(f"Ошибка при ручном переводе в паузу в Telegram: {e}")
        return {"status": "error", "error": str(e)}

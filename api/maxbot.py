import os
import uuid
from metrics import get_tracer, observe, propagate_attributes
import logging
import tempfile
import time
import threading
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks
from core.config import (
    YANDEX_API_KEY, YANDEX_FOLDER_ID
)
from core.utils import sanitize_user_input, resolve_date_from_trial_time
from database import store
from agent_manager import agent_manager
import llm
from llm import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys
from services.crm_service import get_crm_connector
from services.maxbot_service import send_maxbot_message

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_updates = set()
_processed_updates = set()
_updates_lock = threading.Lock()

@observe(name="maxbot-webhook")
async def maxbot_webhook_inner(business_type: str, update: dict, background_tasks: BackgroundTasks):
    """
    Внутренний обработчик вебхука для MaxBot (Yandex Messenger).
    """
    logger.info(f"Получен вебхук от MaxBot (внутренний): {update}")
    
    # В Yandex Messenger поля chat, from и text лежат прямо в корне update
    chat = update.get("chat")
    if not chat:
        return {"status": "ignored"}
        
    chat_id = chat.get("id")
    from_user = update.get("from", {})
    # Yandex Messenger предоставляет display_name, name и login
    first_name = from_user.get("display_name") or from_user.get("name") or from_user.get("login", "Клиент")
    text = update.get("text", "")
    if text is None:
        text = ""
    text = text.strip()
    
    if not text:
        return {"status": "ignored"}
        
    session_id = f"maxbot_{chat_id}"
    trace_id = uuid.uuid4().hex

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
            agent = agent_manager.get_agent(business_type)
            
            if text.lower() == "/start":
                store.clear_session(session_id)
                welcome_text = agent.welcome_message.format(first_name=first_name)
                send_maxbot_message(chat_id, welcome_text, business_type=business_type)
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
                    logger.error(f"Ошибка при вычислении проактивного расписания MaxBot: {e}")
        
            if "kb" in agent.features and text:
                try:
                    kb_context = get_kb_context(text, business_type)
                    if kb_context:
                        if additional_context:
                            additional_context += "\n\n" + kb_context
                        else:
                            additional_context = kb_context
                        logger.info(f"Сессия MaxBot {session_id}. Добавлен контекст базы знаний.")
                except Exception as kb_err:
                    logger.error(f"Ошибка при поиске в базе знаний MaxBot: {kb_err}")
        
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
                                    f"Сессия MaxBot {session_id}. Обнаружен зависший цикл CHECK_SLOT. "
                                    f"Инжектируем результат проверки: {stuck_date} {stuck_time}"
                                )
                                inject_feedback = (
                                    f"<system_feedback>Результат проверки расписания: выбранное время {stuck_time} "
                                    f"на дату {stuck_date} свободно. Пожалуйста, сообщи об этом клиенту и "
                                    f"предложи продолжить запись.</system_feedback>"
                                )
                                session_messages.append({"role": "user", "text": inject_feedback})
                                store.save_session_messages(session_id, session_messages)
                                logger.info(f"Сессия MaxBot {session_id}. Инжектирован system_feedback для разблокировки цикла.")
                except Exception as loop_err:
                    logger.error(f"Ошибка в детекторе зависшего цикла: {loop_err}")
                
            session_messages.append({"role": "user", "text": sanitize_user_input(text)})
            store.save_session_messages(session_id, session_messages)
            history = trim_history_by_tokens(session_messages)
            
            logger.info(f"Сессия MaxBot {session_id}. Запрос к ИИ: {text}")
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия MaxBot {session_id}. Ответ ИИ: {ai_raw_reply}")
            
            if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
                if session_messages:
                    session_messages.pop()
                    store.save_session_messages(session_id, session_messages)
                send_maxbot_message(chat_id, "Извините, сервис ассистента временно недоступен. Пожалуйста, попробуйте написать позже.", business_type=business_type)
                return {"status": "ok"}
                
            ai_raw_reply = check_and_process_slot_request(session_id, ai_raw_reply, business_type, trace_id=trace_id, additional_context=additional_context)
            
            session_messages = store.get_session_messages(session_id)
            
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            cleaned_reply = clean_response_text(ai_raw_reply)
            
            session_messages.append({"role": "assistant", "text": cleaned_reply})
            store.save_session_messages(session_id, session_messages)
        
            if order_data:
                logger.info(f"Сессия MaxBot {session_id}. Обнаружен JSON заявки: {order_data}")
                is_valid, errors = validate_order_data(order_data, business_type)
                
                if not is_valid:
                    logger.info(f"Сессия MaxBot {session_id}. Ошибка валидации: {errors}")
                    error_msg = f"<system_feedback>В данных заявки есть ошибки или не хватает обязательных полей: {', '.join(errors)}. Извинись и аккуратно уточни у клиента недостающую информацию.</system_feedback>"
                    session_messages.append({"role": "user", "text": error_msg})
                    store.save_session_messages(session_id, session_messages)
                    history = trim_history_by_tokens(session_messages)
                    correction_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
                    cleaned_correction = clean_response_text(correction_reply)
                    session_messages.append({"role": "assistant", "text": cleaned_correction})
                    store.save_session_messages(session_id, session_messages)
                    cleaned_reply = cleaned_correction
                else:
                    logger.info(f"Сессия MaxBot {session_id}. Данные валидны, отправка в CRM...")
                    connector = get_crm_connector(business_type)
                    
                    is_created = False
                    status_text = ""
                    status_suffix = ""
                    if connector:
                        crm_result = connector.send_lead(
                            order_data,
                            business_type,
                            session_id,
                            extra_info={"telegram": False, "first_name": first_name}
                        )
                        if crm_result.get("result") == "success":
                            is_created = True
                        
                    if is_created:
                        logger.info(f"Сессия MaxBot {session_id}. Заявка успешно создана в CRM.")
                        status_suffix = ""
                        if crm_result.get("lesson_created"):
                            status_suffix += "\n📅 Запись добавлена в календарь."
                        elif "check_slot" in agent.features:
                            status_suffix += "\n⚠️ Не удалось создать запись в календаре (создан только лид)."
                    else:
                        logger.warning(f"Сессия MaxBot {session_id}. Заявка в CRM НЕ создана.")
                        status_suffix = "\n\n(❗️ Заявка сохранена только локально)"
        
                    fp_descr = order_data.get("comments", "")
                    child_name = order_data.get("child_name")
                    if child_name:
                        fp_descr = f"Ребенок: {child_name}. " + fp_descr
        
                    formatted_address = order_data.get("address", "")
                    time_slot = order_data.get("trial_time")
                    if time_slot:
                        formatted_address = f"Запись на: {time_slot}"
                    else:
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
                            if k not in ("phone", "products", "descr", "master", "name", "client_name", "parent_name", "comments"):
                                display_key = key_map.get(k, k)
                                formatted_address_parts.append(f"{display_key}: {v}")
                        formatted_address = " | ".join(formatted_address_parts)
        
                    
                    mock_order = {
                        "id": str(uuid.uuid4())[:8],
                        "created_at": datetime.now().isoformat(),
                        "business_type": business_type,
                        "name": order_data.get("client_name", "Без имени"),
                        "phone": order_data.get("phone", ""),
                        "address": formatted_address,
                        "products": order_data.get("products", []),
                        "descr": fp_descr,
                        "status": status_text
                    }
                    order_id = store.add_order(mock_order)
                    logger.info(f"Сессия MaxBot {session_id}. Запись сохранена локально под ID {order_id}.")
                    
                    send_maxbot_message(chat_id, cleaned_reply + status_suffix, business_type=business_type)
                    return {"status": "ok"}
        
            send_maxbot_message(chat_id, cleaned_reply, business_type=business_type)
            return {"status": "ok"}
    finally:
        pass  # Phoenix OTEL flushes automatically


@router.post("/maxbot/{business_type}/webhook")
async def maxbot_webhook(business_type: str, update: dict, background_tasks: BackgroundTasks):
    """
    Основной вебхук с дедупликацией для MaxBot (Yandex Messenger).
    """
    token = os.getenv(f"MAXBOT_TOKEN_{business_type.upper()}")
    if not token or "your_maxbot" in token:
        logger.info(f"MaxBot webhook: Ignoring request for {business_type} because no valid token is configured.")
        return {"status": "ok"}
        
    logger.info(f"Получен внешний вебхук от MaxBot ({business_type}): {update}")
    
    message = update.get("message")
    if not message:
        return {"status": "ignored"}
        
    body = message.get("body", {})
    update_id = body.get("mid")
    
    recipient = message.get("recipient", {})
    sender = message.get("sender", {})
    
    chat_id = recipient.get("chat_id")
    # В диалогах иногда нужно отвечать напрямую user_id отправителя
    if not chat_id and message.get("recipient", {}).get("chat_type") == "dialog":
        chat_id = sender.get("user_id")
        
    if not chat_id:
        # Fallback to sender user_id just in case
        chat_id = sender.get("user_id")
        
    if not chat_id:
        return {"status": "ignored"}
        
    session_id = f"maxbot_{chat_id}"
    
    if update_id:
        with _updates_lock:
            if update_id in _processed_updates or update_id in _processing_updates:
                logger.info(f"MaxBot webhook: update_id {update_id} already processing or processed (in-memory). Ignoring.")
                return {"status": "ok"}
            _processing_updates.add(update_id)
            
        try:
            session_state = store.get_session_state(session_id)
            now_ts = time.time()
            processing_start = session_state.get("processing_start_time", 0.0)
            is_stale_processing = (now_ts - processing_start > 15.0)
            
            is_processing = session_state.get("processing_update_id") == update_id
            is_processed = session_state.get("last_processed_update_id") == update_id
            
            if is_processed or (is_processing and not is_stale_processing):
                logger.info(f"MaxBot webhook: update_id {update_id} already processing or processed (YDB). Ignoring.")
                with _updates_lock:
                    if update_id in _processing_updates:
                        _processing_updates.remove(update_id)
                    _processed_updates.add(update_id)
                return {"status": "ok"}
                
            session_state["processing_update_id"] = update_id
            session_state["processing_start_time"] = now_ts
            store.save_session_state(session_id, session_state)
        except Exception as state_err:
            logger.error(f"Error checking/saving update_id state in YDB: {state_err}")
            
    try:
        # Пакуем распарсенные данные в удобный формат для inner функции
        internal_update = {
            "chat": {"id": chat_id},
            "from": {
                "display_name": sender.get("first_name", ""),
                "name": sender.get("name", "Клиент"),
                "login": sender.get("userId", "")
            },
            "text": body.get("text", "")
        }
        return await maxbot_webhook_inner(business_type, internal_update, background_tasks)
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
                state["last_processed_update_id"] = update_id
                if state.get("processing_update_id") == update_id:
                    state["processing_update_id"] = None
                store.save_session_state(session_id, state)
            except Exception as e:
                logger.error(f"Error saving final update state to YDB: {e}")

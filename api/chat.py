import uuid
from metrics import observe, propagate_attributes
from opentelemetry import trace as otel_trace
import logging
from datetime import datetime, timedelta
import re

from fastapi import APIRouter, BackgroundTasks
from core.schemas import ChatRequest, ResetRequest
from core.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from core.utils import sanitize_user_input
from database import store
import llm
from llm import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys
from services.crm_service import get_crm_connector
from agent_manager import agent_manager

logger = logging.getLogger("ai_admin")
router = APIRouter()

@router.post("/chat")
@observe(name="chat-endpoint")
async def chat_endpoint(request: ChatRequest, background_tasks: BackgroundTasks):
    session_id = request.session_id
    business_type = request.business_type

    if not session_id:
        session_id = str(uuid.uuid4())
        
    trace_id = uuid.uuid4().hex
    
    with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
        agent = agent_manager.get_agent(business_type)
        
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
                logger.error(f"Ошибка при вычислении проактивного расписания: {e}")

        kb_chunks = []
        if "kb" in agent.features and request.message:
            try:
                from rag_search import search_kb
                kb_chunks = search_kb(request.message, business_type, top_n=3)
                kb_context = get_kb_context(request.message, business_type, top_n=3)
                if kb_context:
                    if additional_context:
                        additional_context += "\n\n" + kb_context
                    else:
                        additional_context = kb_context
                    logger.info(f"Сессия {session_id}. Добавлен контекст базы знаний в additional_context.")
            except Exception as kb_err:
                logger.error(f"Ошибка при поиске в базе знаний: {kb_err}")

        session_messages = store.get_session_messages(session_id)
        
        if not session_messages or request.message == "Инициализация чата с корзиной":
            session_messages = []
            if request.cart:
                cart_items_desc = ", ".join([f"{item.get('name')} (SKU: {item.get('sku')}) — {item.get('kol')} шт." for item in request.cart])
                prompt_init = agent.prompt_init_cart.format(cart_items_desc=cart_items_desc)
                    
                session_messages.append({
                    "role": "user", 
                    "text": prompt_init
                })
            
        if request.message and (not request.cart or len(session_messages) > 1 or request.message != "Инициализация чата с корзиной"):
            session_messages.append({"role": "user", "text": sanitize_user_input(request.message)})

        store.save_session_messages(session_id, session_messages)
        history = trim_history_by_tokens(session_messages)
        
        logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Запрос к ИИ: {request.message}")
        ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
        logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Ответ ИИ: {ai_raw_reply}")
        
        if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
            if session_messages:
                session_messages.pop()
                store.save_session_messages(session_id, session_messages)
            return JSONResponse(content={
                "reply": "Извините, сервис ассистента временно недоступен. Пожалуйста, попробуйте написать позже.",
                "session_id": session_id,
                "order_created": False
            })

        ai_raw_reply = check_and_process_slot_request(session_id, ai_raw_reply, business_type, trace_id=trace_id, additional_context=additional_context)
        
        session_messages = store.get_session_messages(session_id)
        
        order_data = extract_order_json(ai_raw_reply)
        order_data = normalize_order_keys(order_data, business_type)
        if order_data:
            update_session_state(session_id, order_data)
        
        if order_data and "check_slot" in agent.features:
            is_free, system_feedback = check_booking_slot_availability(session_id, order_data, business_type)
            if not is_free:
                logger.warning(f"Сессия {session_id}. Попытка записаться на занятое время. Блокируем.")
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
                logger.info(f"Сессия {session_id}. Повторный ответ ИИ после блокировки занятого слота: {ai_raw_reply}")
                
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
                logger.warning(f"Сессия {session_id}. Валидация для {business_type} провалена: {err_msg}")
                if session_messages:
                    session_messages[-1]["text"] = cleaned_reply if cleaned_reply.strip() else "..."
                session_messages.append({
                    "role": "user", 
                    "text": f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>"
                })
                
                logger.info(f"Сессия {session_id}. Повторный запрос к LLM для уточнения данных.")
                history = trim_history_by_tokens(session_messages)
                ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
                logger.info(f"Сессия {session_id}. Повторный ответ ИИ: {ai_raw_reply}")
                
                session_messages.append({"role": "assistant", "text": ai_raw_reply})
                store.save_session_messages(session_id, session_messages)
                
                order_data = extract_order_json(ai_raw_reply)
                order_data = normalize_order_keys(order_data, business_type)
                if order_data:
                    update_session_state(session_id, order_data)
                cleaned_reply = clean_response_text(ai_raw_reply)
                
        order_created = False
        crm_result = None
        
        if order_data:
            is_valid, err_msg = validate_order_data(order_data, business_type)
            if is_valid:
                logger.info(f"Сессия {session_id}. Обнаружен корректный JSON заказа/записи: {order_data}")
                
                connector = get_crm_connector(business_type)
                crm_result = connector.send_lead(order_data, business_type, session_id)
                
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
                customer_name = order_data.get(agent.field_mapping.get("name", "name"), "Клиент")
                
                if "master" in order_data:
                    fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()
                    
                if crm_result.get("result") == "success":
                    order_created = True
                    status_text += " (Отправлено в CRM)"
                    logger.info(f"Сессия {session_id}. Запись успешно создана в CRM!")
                else:
                    order_created = False
                    status_text += " (Ошибка отправки / Ожидает)"
                    logger.warning(f"Сессия {session_id}. Ошибка отправки в CRM: {crm_result.get('message')}. Сохранено локально.")
                    
                mock_order = {
                    "business_type": business_type,
                    "name": customer_name,
                    "phone": order_data.get("phone", ""),
                    "address": formatted_address,
                    "products": order_data.get("products", []),
                    "descr": fp_descr,
                    "status": status_text
                }
                order_id = store.add_order(mock_order)
                mock_order["id"] = order_id

        result = {
            "session_id": session_id,
            "reply": cleaned_reply,
            "order_created": order_created,
            "order_details": order_data,
            "crm_result": crm_result,
            "kb_chunks": kb_chunks
        }

        # Set input/output on the root span so Phoenix Sessions shows first input / last output
        try:
            from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues
            root_span = otel_trace.get_current_span()
            if root_span and root_span.is_recording():
                root_span.set_attribute(SpanAttributes.INPUT_VALUE, request.message or "")
                root_span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                root_span.set_attribute(SpanAttributes.OUTPUT_VALUE, cleaned_reply or "")
                root_span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
        except Exception as _span_err:
            logger.debug(f"Не удалось установить input/output на root span: {_span_err}")

    return result

@router.post("/reset")
async def reset_endpoint(request: ResetRequest):
    session_id = request.session_id
    store.clear_session(session_id)
    logger.info(f"История сессии {session_id} очищена.")
    return {"status": "success", "message": "Сессия очищена"}

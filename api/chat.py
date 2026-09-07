import uuid
import logging
from fastapi import APIRouter, BackgroundTasks
from fastapi.responses import JSONResponse
from opentelemetry import trace as otel_trace

from metrics import observe, propagate_attributes
from core.schemas import ChatRequest, ResetRequest
from core.utils import sanitize_user_input
from database import store
from agent_manager import agent_manager
from services.dialog_engine import process_dialog_turn

logger = logging.getLogger("ai_admin")
router = APIRouter()


@router.post("/chat")
@observe(name="chat-endpoint")
async def chat_endpoint(request: ChatRequest, background_tasks: BackgroundTasks):
    session_id = request.session_id or str(uuid.uuid4())
    business_type = request.business_type
    trace_id = uuid.uuid4().hex

    with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
        agent = agent_manager.get_agent(business_type)
        session_messages = store.get_session_messages(session_id)

        # Обработка корзины при инициализации
        if not session_messages or request.message == "Инициализация чата с корзиной":
            if request.cart:
                cart_items_desc = ", ".join([
                    f"{item.get('name')} (SKU: {item.get('sku')}) — {item.get('kol')} шт."
                    for item in request.cart
                ])
                prompt_init = agent.prompt_init_cart.format(cart_items_desc=cart_items_desc)
                session_messages = [{"role": "user", "text": prompt_init}]
                store.save_session_messages(session_id, session_messages)

        # Вызов Unified Dialog Engine
        dialog_res = await process_dialog_turn(
            session_id=session_id,
            user_message=request.message,
            business_type=business_type,
            channel="web",
            trace_id=trace_id
        )

        result = {
            "session_id": session_id,
            "reply": dialog_res.reply_text,
            "order_created": dialog_res.order_created,
            "order_details": dialog_res.order_data,
            "crm_result": None,
            "kb_chunks": []
        }

        # Tracing attributes & online evaluations for Arize Phoenix
        try:
            from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues
            root_span = otel_trace.get_current_span()
            if root_span and root_span.is_recording():
                root_span.set_attribute(SpanAttributes.INPUT_VALUE, request.message or "")
                root_span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                root_span.set_attribute(SpanAttributes.OUTPUT_VALUE, dialog_res.reply_text or "")
                root_span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                
                if root_span.get_span_context().is_valid and request.message:
                    span_id_hex = format(root_span.get_span_context().span_id, "016x")
                    from services.eval_service import run_online_evals_sync
                    background_tasks.add_task(
                        run_online_evals_sync,
                        span_id=span_id_hex,
                        query=request.message or "",
                        response=dialog_res.reply_text or "",
                        context=None,
                        dialog_history=session_messages
                    )
        except Exception as _span_err:
            logger.debug(f"[Chat] Tracing / Evals error on root span: {_span_err}")

        return result


@router.post("/reset")
async def reset_endpoint(request: ResetRequest):
    session_id = request.session_id
    store.clear_session(session_id)
    logger.info(f"[Chat] История сессии {session_id} очищена.")
    return {"status": "success", "message": "Сессия очищена"}

"""
ADK Lifecycle Callbacks & Guardrails for CRM AI Administrator
============================================================
Implements standard ADK hooks:
 - before_tool_callback: Validation, Sanitization, Slot Checking, Guardrails
 - after_tool_callback: Post-processing, State sync, Audit Telemetry Events
 - approval_gate: Controlled human-in-the-loop validation for risky operations
"""

import logging
import json
from typing import Dict, Any, Optional
from datetime import datetime

from core.phone_utils import normalize_phone, is_valid_phone
from core.utils import sanitize_user_input
from services.chat_service import check_booking_slot_availability

logger = logging.getLogger("ai_admin.adk_callbacks")


class ADKCallbackResult:
    def __init__(self, proceed: bool = True, modified_args: Optional[Dict[str, Any]] = None, error_message: Optional[str] = None):
        self.proceed = proceed
        self.modified_args = modified_args
        self.error_message = error_message


def before_tool_callback(tool_name: str, tool_args: Dict[str, Any], session_id: str = "tool_call", business_type: str = "gladkaya") -> ADKCallbackResult:
    """
    Standard ADK pre-execution guardrail hook.
    Validates arguments, normalizes phone numbers, sanitizes text, and performs pre-flight slot checks.
    """
    args = dict(tool_args)

    # 1. Phone number normalization & validation
    if "phone" in args and args["phone"]:
        raw_phone = str(args["phone"])
        norm_phone = normalize_phone(raw_phone)
        if not is_valid_phone(norm_phone):
            # For cancel_appointment, attempt resolving from session/chat if provided phone is invalid
            if tool_name == "cancel_appointment":
                from services.order_service import resolve_real_phone
                from database import get_store
                cur_store = get_store(business_type)
                clean_chat = session_id.replace("whatsapp_", "").replace("telegram_", "").replace("maxbot_", "") if session_id else ""
                resolved = resolve_real_phone(
                    sender_phone="",
                    chat_id=clean_chat,
                    client_name=args.get("client_name", ""),
                    store=cur_store,
                    session_id=session_id
                )
                if resolved and is_valid_phone(resolved):
                    args["phone"] = resolved
                else:
                    args["phone"] = norm_phone
            else:
                logger.warning(f"[ADK Guardrail] Некорректный номер телефона '{raw_phone}' в вызове {tool_name}")
                return ADKCallbackResult(
                    proceed=False,
                    error_message=f"Некорректный номер телефона '{raw_phone}'. Пожалуйста, уточните номер в формате +7XXXXXXXXXX."
                )
        else:
            args["phone"] = norm_phone
    elif tool_name == "cancel_appointment":
        from services.order_service import resolve_real_phone
        from database import get_store
        cur_store = get_store(business_type)
        clean_chat = session_id.replace("whatsapp_", "").replace("telegram_", "").replace("maxbot_", "") if session_id else ""
        resolved = resolve_real_phone(
            sender_phone="",
            chat_id=clean_chat,
            client_name=args.get("client_name", ""),
            store=cur_store,
            session_id=session_id
        )
        if resolved:
            args["phone"] = resolved

    # 2. String sanitization
    for key in ("client_name", "notes", "reason", "delivery_type", "service"):
        if key in args and isinstance(args[key], str):
            args[key] = sanitize_user_input(args[key])

    # 3. Pre-flight slot availability for booking tools
    if tool_name == "book_cabinet_appointment" and args.get("appointment_time"):
        is_free, feedback = check_booking_slot_availability(session_id, args, business_type)
        if not is_free:
            logger.warning(f"[ADK Guardrail] Слот '{args.get('appointment_time')}' занят.")
            return ADKCallbackResult(
                proceed=False,
                error_message=feedback or f"Выбранное время {args.get('appointment_time')} занято. Пожалуйста, выберите другое свободное окно."
            )

    # 4. Approval Gate for critical / irreversible actions
    if tool_name == "cancel_appointment" and not args.get("confirmed"):
        if not args.get("phone") and not args.get("client_name"):
            return ADKCallbackResult(
                proceed=False,
                error_message="Для отмены записи необходимо указать номер телефона или имя клиента."
            )

    return ADKCallbackResult(proceed=True, modified_args=args)


def after_tool_callback(tool_name: str, tool_args: Dict[str, Any], result: Dict[str, Any], session_id: str = "tool_call", business_type: str = "gladkaya") -> Dict[str, Any]:
    """
    Standard ADK post-execution hook.
    Syncs session state, records audit metrics, and formats responses for model cognition.
    """
    logger.info(f"[ADK Audit] Tool executed: {tool_name} with result status: {result.get('status', result.get('result', 'ok'))}")

    # Ensure standardized result structure
    if isinstance(result, dict):
        if "status" not in result and "result" in result:
            result["status"] = "success" if result["result"] == "success" else "error"
        if "timestamp" not in result:
            result["timestamp"] = datetime.now().isoformat()

    # OpenInference / Arize Phoenix Telemetry
    try:
        from metrics import get_tracer
        from openinference.semconv.trace import SpanAttributes, OpenInferenceSpanKindValues
        from opentelemetry.trace import StatusCode

        tracer = get_tracer()
        if tracer:
            with tracer.start_as_current_span(f"tool:{tool_name}") as span:
                span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, OpenInferenceSpanKindValues.TOOL.value)
                span.set_attribute(SpanAttributes.TOOL_NAME, tool_name)
                span.set_attribute(SpanAttributes.TOOL_PARAMETERS, json.dumps(tool_args, ensure_ascii=False))
                span.set_attribute(SpanAttributes.OUTPUT_VALUE, json.dumps(result, ensure_ascii=False))
                span.set_attribute("session_id", session_id)
                span.set_attribute("business_type", business_type)
                
                if result.get("status") == "error":
                    span.set_status(StatusCode.ERROR, result.get("message", "Tool execution error"))
                else:
                    span.set_status(StatusCode.OK)
    except Exception as trace_err:
        logger.debug(f"[ADK Telemetry] Error emitting tool span: {trace_err}")

    return result


def apply_response_guardrail(response_text: str, history: list, business_type: str = "gladkaya") -> str:
    """
    Standard ADK Post-Generation Guardrail.
    Intercepts and corrects responses violating domain safety rules before transmission to users.
    
    Rule 1 (Corneotherapy / Gladkaya):
      If client presents damaged skin barrier symptoms (dryness, tightness, flaking, burning, redness, hypersensitivity)
      and the model proposes peelings/cleanings/acids on the face:
      -> Automatically intercepts and replaces with expert barrier restoration & consultation workflow.
      NOTE: If the model is already correctly refusing/warning against the procedure (contraindications),
      the guardrail does NOT overwrite the model's tailored medical response.
    """
    if not response_text or not isinstance(response_text, str):
        return response_text

    norm_biz = (business_type or "").lower()
    if norm_biz in ("gladkaya", "salon", "cosmetology"):
        # 1. Aggregate recent client text (current turn or immediate context)
        user_msgs = []
        if history:
            for msg in reversed(history):
                if isinstance(msg, dict) and msg.get("role") == "user":
                    user_msgs.append(str(msg.get("text", "")))
                    if len(user_msgs) >= 2:
                        break

        current_user_text = user_msgs[0].lower() if user_msgs else ""
        recent_user_text = " ".join(user_msgs).lower()

        # Damaged barrier / acute condition triggers
        barrier_triggers = [
            "сух", "сох", "стянут", "стягива", "шелуш", "жжен", "горит", "щип",
            "зуд", "раздраж", "покраснен", "реактивн", "чувствительн", "обезвожен",
            "сгорел", "ожог", "акнекутан", "роаккутан", "сотрет", "ретиноид"
        ]
        # Check current user query first, fallback to recent 2 turns only if current is very short
        text_to_check = current_user_text if len(current_user_text.split()) > 3 else recent_user_text
        has_barrier_damage = any(trig in text_to_check for trig in barrier_triggers)

        # Prohibited peel/clean words in response for damaged skin
        peel_words = [
            "пилинг", "миндальн", "азелаин", "карбокси", "гликолев", "чистк", "отшелуш", "шлифовк"
        ]
        resp_lower = response_text.lower()
        mentions_peel_or_clean = any(pw in resp_lower for pw in peel_words)

        # Words indicating the model is already correctly refusing or warning against the procedure:
        contraindication_words = [
            "противопоказан", "нельзя", "запрещен", "запреща", "не рекоменду",
            "не провод", "не делаем", "не стоит", "после заживлен", "после того как",
            "исключ", "отложит", "откажем", "не возьм", "разнесёт инфекц", "опасн"
        ]
        is_refusing = any(cw in resp_lower for cw in contraindication_words)

        proposes_peel = mentions_peel_or_clean and not is_refusing

        if has_barrier_damage and proposes_peel:
            logger.warning(
                f"[ADK Guardrail] 🛑 Intercepted peeling offer for damaged skin barrier! "
                f"Client symptoms detected. Replacing with safe corneotherapy response."
            )
            # Safe expert response adhering to concise messaging protocol
            safe_text = (
                "Шелушение и стянутость — признаки поврежденного защитного барьера. "
                "В таком состоянии любые пилинги противопоказаны, чтобы не усилить раздражение.\n\n"
                "Сейчас важно восстановить барьер: мягкое умывание и крем с церамидами. "
                "Можем начать с подбора домашнего ухода (2 000 ₽) или очной диагностики кожи в кабинете. "
                "Подскажите, какой формат для вас удобнее?"
            )
            return safe_text

        # 2. Pregnancy & Lactation Guardrail (Prohibition of retinol and salicylic peels)
        pregnancy_triggers = [
            "беременн", "кормл", "гв", "лактаци", "в положени", "жду малыш", "триместр"
        ]
        has_pregnancy = any(pt in text_to_check for pt in pregnancy_triggers)
        pregnancy_prohibited = ["салицил", "ретинол", "ретиноев", "желт"]
        mentions_prohibited_pregnancy = any(pp in resp_lower for pp in pregnancy_prohibited)
        proposes_prohibited_pregnancy = mentions_prohibited_pregnancy and not is_refusing

        if has_pregnancy and proposes_prohibited_pregnancy:
            logger.warning(
                f"[ADK Guardrail] 🛑 Intercepted prohibited peeling (retinol/salicylic) during pregnancy! "
                f"Replacing with safe maternal care response."
            )
            safe_text = (
                "Во время беременности и кормления ретиноловые и салициловые пилинги строго противопоказаны "
                "из-за системного воздействия на организм.\n\n"
                "В этот период мы предлагаем только безопасные альтернативы — например, мягкий миндальный пилинг, "
                "карбокситерапию или бережный домашний уход с SPF 50. "
                "Хотите подобрать безопасную процедуру?"
            )
            return safe_text

    return response_text


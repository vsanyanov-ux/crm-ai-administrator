import os
import uuid
from metrics import get_tracer, observe, propagate_attributes
import logging
import tempfile
import time
import threading
from datetime import datetime, timedelta

from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from core.config import (
    YANDEX_API_KEY, YANDEX_FOLDER_ID, APP_PUBLIC_URL, get_maxbot_token, get_maxbot_bot_name
)
from core.tenant import resolve_business_type, enforce_user_business_type, is_strictly_isolated_tenant
from core.utils import sanitize_user_input, resolve_date_from_trial_time, is_human_handover_requested, extract_unanswered_user_messages, extract_last_operator_message
from database import get_store
from api.dependencies import verify_crm_auth
from agent_manager import agent_manager
import llm
from llm import call_yandex_gpt, extract_order_json, extract_cancel_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context

from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys, cancel_booking_by_ai, resolve_real_phone, is_valid_phone, format_display_phone
from services.telegram_service import send_telegram_message, is_test_environment
from services.maxbot_service import send_maxbot_message
from services.dialog_engine import process_dialog_turn

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_updates = set()
_processed_updates = set()
_updates_lock = threading.Lock()

@observe(name="maxbot-webhook")
async def maxbot_webhook_inner(business_type: str, update: dict, background_tasks: BackgroundTasks = None):
    """
    Внутренний обработчик вебхука для MaxBot (Messenger MAX).
    """
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    logger.info(f"Получен вебхук от MaxBot (внутренний, {business_type}): {update}")
    
    chat = update.get("chat")
    if not chat:
        return {"status": "ignored"}
        
    chat_id = str(chat.get("id") or "").strip()
    from_user = update.get("from", {})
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
                tenant_store.clear_session(session_id)
                session_state = tenant_store.get_session_state(session_id)
                session_state["ai_paused"] = False
                session_state["session_active"] = True
                tenant_store.save_session_state(session_id, session_state)
                welcome_text = agent.welcome_message.format(first_name=first_name)
                send_maxbot_message(chat_id, welcome_text, business_type=business_type)
                return {"status": "ok"}
            
            is_unpause_trigger = update.get("is_unpause_trigger", False)

            dialog_res = await process_dialog_turn(
                session_id=session_id,
                user_message=text,
                business_type=business_type,
                channel="maxbot",
                chat_id=str(chat_id),
                client_name=first_name,
                is_unpause_trigger=is_unpause_trigger,
                trace_id=trace_id
            )

            # Проверяем состояние паузы перед отправкой
            latest_state = tenant_store.get_session_state(session_id)
            if latest_state.get("ai_paused") and not is_unpause_trigger and not dialog_res.is_handover:
                logger.info(f"Сессия MaxBot {session_id} на паузе. Отмена отправки автоответа.")
                return {"status": "ignored", "reason": "ai_paused"}

            latest_state["last_ai_response_time"] = time.time()
            tenant_store.save_session_state(session_id, latest_state)

            if dialog_res.reply_text and dialog_res.status not in ("ignored", "paused"):
                send_maxbot_message(chat_id, dialog_res.reply_text, business_type=business_type)

            return {"status": "ok"}
    except Exception as e:
        logger.error(f"[MaxBot] Error processing webhook for {chat_id}: {e}")
        return {"status": "error", "error": str(e)}


async def trigger_maxbot_reply(chat_id: str, business_type: str = "gladkaya", background_tasks: BackgroundTasks = None):
    """
    Генерирует и отправляет ответ ИИ на последнее сообщение пользователя в MAX Bot после снятия с паузы.
    """
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    session_id = f"maxbot_{chat_id}"
    session_messages = tenant_store.get_session_messages(session_id)
    session_state = tenant_store.get_session_state(session_id)
    
    first_name = session_state.get("client_name") or "Клиент"

    if not session_messages:
        last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту в MAX Bot для клиента {first_name}. Пожалуйста, вежливо поприветствуйте клиента по имени и спросите, чем можете помочь.</system_feedback>"
    else:
        unanswered_user_text, cleaned_messages = extract_unanswered_user_messages(session_messages)
        if unanswered_user_text:
            tenant_store.save_session_messages(session_id, cleaned_messages)
            logger.info(f"Сессия MAX Bot {session_id}. Найдено неотвеченное сообщение клиента при снятии с паузы: '{unanswered_user_text}'. Передаем в ИИ.")
            if is_human_handover_requested(unanswered_user_text):
                last_msg_text = f"<system_feedback>Оператор снял паузу и передал управление ИИ-ассистенту для клиента {first_name}. Ранее клиент писал: '{unanswered_user_text}'. Пожалуйста, вежливо ответь клиенту по теме обращения и предложи помощь, НЕ запрашивая администратора снова.</system_feedback>"
            else:
                last_msg_text = unanswered_user_text
        else:
            # Если последнее сообщение от оператора/мастера (assistant), инжектируем системную подсказку
            last_op_msg = extract_last_operator_message(session_messages)
            expert_label = "Татьяна (эксперт/мастер)" if business_type == "gladkaya" else "Оператор/Администратор"
            if last_op_msg:
                last_msg_text = (
                    f"<system_feedback>{expert_label} только что лично ответил(а) клиенту {first_name}: \"{last_op_msg}\". "
                    f"Управление диалогом передано вам. "
                    f"СТРОГИЕ ПРАВИЛА: "
                    f"1. Категорически ЗАПРЕЩЕНО здороваться заново ('Здравствуйте', 'Добрый день')! "
                    f"2. Категорически ЗАПРЕЩЕНО писать 'скоро ответит' или 'передаю вопрос' — оператор УЖЕ ответил(а) клиенту! "
                    f"3. Опираясь на ответ (\"{last_op_msg}\"), сразу продолжите диалог с клиентом и предложите целевое действие (запись на слот или оформление).</system_feedback>"
                )
                logger.info(f"Сессия MAX Bot {session_id}. Последнее сообщение от оператора: '{last_op_msg}'. Инжектируем специализированный prompt.")
            else:
                last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту в MAX Bot для клиента {first_name}. Пожалуйста, вежливо продолжите диалог с клиентом и предложите помощь.</system_feedback>"
                logger.info(f"Сессия MAX Bot {session_id}. Последнее сообщение от оператора/ассистента. Инжектируем системный prompt.")

    mock_update = {
        "is_unpause_trigger": True,
        "chat": {"id": chat_id},
        "from": {"display_name": first_name, "name": first_name},
        "text": last_msg_text
    }
    
    logger.info(f"Сессия MAX Bot {session_id}. Запуск фонового автоответа ИИ после снятия с паузы.")
    await maxbot_webhook_inner(business_type, mock_update, background_tasks)


@router.post("/maxbot/{business_type}/webhook")
async def maxbot_webhook(business_type: str, update: dict, background_tasks: BackgroundTasks):
    """
    Основной вебхук с дедупликацией для MaxBot (Messenger MAX).
    """
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    token = get_maxbot_token(business_type)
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
    if not chat_id and message.get("recipient", {}).get("chat_type") == "dialog":
        chat_id = sender.get("user_id")
        
    if not chat_id:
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
            session_state = tenant_store.get_session_state(session_id)
            now_ts = time.time()
            processing_start = session_state.get("processing_start_time", 0.0)
            is_stale_processing = (now_ts - processing_start > 60.0)
            
            is_processing = session_state.get("processing_update_id") == update_id
            is_processed = session_state.get("last_processed_update_id") == update_id
            
            if is_processed or (is_processing and not is_stale_processing):
                logger.info(f"MaxBot webhook: update_id {update_id} already processing or processed (YDB/SQLite). Ignoring.")
                with _updates_lock:
                    if update_id in _processing_updates:
                        _processing_updates.remove(update_id)
                    _processed_updates.add(update_id)
                return {"status": "ok"}
                
            session_state["processing_update_id"] = update_id
            session_state["processing_start_time"] = now_ts
            tenant_store.save_session_state(session_id, session_state)
        except Exception as state_err:
            logger.error(f"Error checking/saving update_id state in store: {state_err}")
            
    try:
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
                    except Exception as e:
                        logger.warning(f"Ошибка очистки _processed_updates: {e}")
            try:
                state = tenant_store.get_session_state(session_id)
                state["last_processed_update_id"] = update_id
                if state.get("processing_update_id") == update_id:
                    state["processing_update_id"] = None
                tenant_store.save_session_state(session_id, state)
            except Exception as e:
                logger.error(f"Error saving final update state: {e}")


# ── CRM НАСТРОЙКА ОФИЦИАЛЬНОГО MAX-БОТА ТЕНАНТА ─────────────────────────────

class TenantMaxBotConfigRequest(BaseModel):
    bot_token: Optional[str] = None
    bot_name: Optional[str] = None
    business_type: Optional[str] = None


def _mask_maxbot_token(token: str) -> str:
    if not token:
        return ""
    if len(token) > 10:
        return f"{token[:4]}...{token[-4:]}"
    return "***"


def _build_tenant_maxbot_status(b_type: str) -> dict:
    tenant_store = get_store(b_type)
    db_token = (tenant_store.get_setting("maxbot_token", "") or "").strip()
    env_token = (os.getenv(f"MAXBOT_TOKEN_{b_type.upper()}") or "").strip()
    effective_token = get_maxbot_token(b_type)

    if db_token:
        source = "db"
    elif env_token:
        source = "env"
    elif effective_token and not is_strictly_isolated_tenant(b_type):
        source = "global_env"
    else:
        source = "none"

    return {
        "business_type": b_type,
        "configured": bool(effective_token and "your_maxbot" not in effective_token),
        "token_masked": _mask_maxbot_token(effective_token),
        "source": source,
        "bot_name": get_maxbot_bot_name(b_type),
        "webhook_url": f"{APP_PUBLIC_URL}/api/maxbot/{b_type}/webhook",
    }


@router.get("/maxbot/tenant-config")
async def get_tenant_maxbot_config(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth),
):
    """Возвращает статус и настройки официального MAX-бота строго текущего тенанта."""
    b_type = enforce_user_business_type(current_user, business_type)
    return _build_tenant_maxbot_status(b_type)


@router.post("/maxbot/tenant-config")
async def save_tenant_maxbot_config(
    req: TenantMaxBotConfigRequest,
    current_user: dict = Depends(verify_crm_auth),
):
    """Сохраняет токен и имя официального MAX-бота в изолированную БД текущего тенанта."""
    b_type = enforce_user_business_type(current_user, req.business_type)
    tenant_store = get_store(b_type)
    if req.bot_token is not None:
        tenant_store.set_setting("maxbot_token", req.bot_token.strip())
    if req.bot_name is not None:
        tenant_store.set_setting("maxbot_bot_name", req.bot_name.strip())
    status_data = _build_tenant_maxbot_status(b_type)
    status_data["status"] = "success"
    return status_data

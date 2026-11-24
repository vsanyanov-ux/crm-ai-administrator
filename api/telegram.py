import os
import uuid
from metrics import get_tracer, observe, propagate_attributes, annotate_current_span
import logging
import tempfile
import time
import threading
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Request, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from core.config import (
    YANDEX_API_KEY, YANDEX_FOLDER_ID, APP_PUBLIC_URL,
    get_telegram_token, get_admin_telegram_chat_ids, get_alert_telegram_chat_ids
)
from core.utils import sanitize_user_input, resolve_date_from_trial_time, is_human_handover_requested, extract_unanswered_user_messages, extract_last_operator_message
from core.tenant import resolve_business_type, enforce_user_business_type, is_strictly_isolated_tenant
from database import get_store
from api.dependencies import verify_crm_auth
from agent_manager import agent_manager
import llm
from llm import call_yandex_gpt, extract_order_json, extract_cancel_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context
from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys, resolve_real_phone, is_valid_phone, cancel_booking_by_ai
from services.telegram_service import (
    send_telegram_message,
    async_download_telegram_file,
    answer_callback_query,
    edit_telegram_message_text,
    notify_admins_telegram,
    is_test_environment,
)
from services.dialog_engine import process_dialog_turn

logger = logging.getLogger("ai_admin")
router = APIRouter()

_processing_updates = set()
_processed_updates = set()
_updates_lock = threading.Lock()

async def _handle_telegram_voice_msg(voice: dict, chat_id: int, business_type: str) -> tuple[str | None, dict | None]:
    token = get_telegram_token(business_type)
    file_id = voice.get("file_id")
    audio_bytes = None
    if token and file_id:
        audio_bytes = await async_download_telegram_file(token, file_id)

    if not audio_bytes:
        send_telegram_message(
            chat_id,
            "🎤 К сожалению, не удалось загрузить голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом!",
            business_type=business_type
        )
        return None, {"status": "ok", "reason": "download_failed"}

    from services.stt_service import async_transcribe_audio
    logger.info(f"[Telegram STT] Распознавание голосового сообщения для chat_id={chat_id} (размер: {len(audio_bytes)} байт, tenant={business_type})...")
    transcribed = await async_transcribe_audio(audio_bytes, mime_type=voice.get("mime_type", "audio/ogg"), business_type=business_type)
    if transcribed and transcribed.strip():
        text = transcribed.strip()
        logger.info(f"🎤 [Telegram STT] Успешно распознано голосовое от {chat_id}: '{text}'")
        return text, None
    else:
        send_telegram_message(
            chat_id,
            "🎤 К сожалению, не удалось разобрать голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом, и я с радостью отвечу!",
            business_type=business_type
        )
        return None, {"status": "ok", "reason": "unrecognized_voice_notified"}


async def _handle_telegram_photo_msg(photo: list, caption: str, chat_id: int, business_type: str) -> tuple[str | None, dict | None]:
    token = get_telegram_token(business_type)
    file_id = photo[-1].get("file_id") if isinstance(photo, list) and photo else None
    image_bytes = None
    if token and file_id:
        image_bytes = await async_download_telegram_file(token, file_id)

    if not image_bytes:
        if caption:
            return caption, None
        send_telegram_message(
            chat_id,
            "📸 К сожалению, не удалось загрузить фотографию. Пожалуйста, напишите ваш вопрос или название средства текстом!",
            business_type=business_type
        )
        return None, {"status": "ok", "reason": "download_failed"}

    from services.vision_service import async_describe_cosmetics_image
    logger.info(f"[Telegram Vision] Распознавание фото для chat_id={chat_id} (размер: {len(image_bytes)} байт)...")
    cosmetics_info = await async_describe_cosmetics_image(image_bytes)
    if cosmetics_info and cosmetics_info.strip():
        if caption:
            text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nВопрос клиента: {caption}"
        else:
            text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nКлиент интересуется: «Подскажите, пожалуйста, подойдет ли мне это средство и как его правильно применять в моем уходе?»"
        logger.info(f"📸 [Telegram Vision] Успешно распознано средство для {chat_id}")
        return text, None
    else:
        logger.warning(f"[Telegram Vision] Не удалось распознать фото для {chat_id}")
        if caption:
            return f"[Клиент прикрепил фото косметического средства, но этикетку разобрать не удалось]\nВопрос клиента: {caption}", None
        send_telegram_message(
            chat_id,
            "📸 К сожалению, не удалось четко рассмотреть этикетку на фото. Пожалуйста, пришлите более четкий снимок флакона с названием или напишите название средства текстом, и я с радостью подскажу!",
            business_type=business_type
        )
        return None, {"status": "ok", "reason": "unrecognized_photo_notified"}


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
    photo = message.get("photo")
    caption = message.get("caption", "").strip()
    
    if not text and not voice and not photo:
        return {"status": "ignored"}
        
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    session_id = f"tg_{business_type}_{chat_id}"
    trace_id = uuid.uuid4().hex

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):
            if voice:
                v_text, err_resp = await _handle_telegram_voice_msg(voice, chat_id, business_type)
                if err_resp:
                    return err_resp
                text = v_text or ""
            elif photo:
                p_text, err_resp = await _handle_telegram_photo_msg(photo, caption, chat_id, business_type)
                if err_resp:
                    return err_resp
                text = p_text or ""

            agent = agent_manager.get_agent(business_type)

            if text.lower() == "/start":
                tenant_store.clear_session(session_id)
                session_state = tenant_store.get_session_state(session_id)
                session_state["ai_paused"] = False
                session_state["session_active"] = True
                tenant_store.save_session_state(session_id, session_state)
                welcome_text = agent.welcome_message.format(first_name=first_name)
                send_telegram_message(chat_id, welcome_text, business_type=business_type)
                return {"status": "ok"}

            is_unpause_trigger = update.get("is_unpause_trigger", False)

            dialog_res = await process_dialog_turn(
                session_id=session_id,
                user_message=text,
                business_type=business_type,
                channel="telegram",
                chat_id=str(chat_id),
                client_name=first_name,
                is_unpause_trigger=is_unpause_trigger,
                trace_id=trace_id
            )

            # Phoenix: показываем реальный диалог (вопрос клиента ➔ ответ ИИ)
            # прямо на корневом спане вебхука, а не пустую строку kind=unknown.
            annotate_current_span(
                input_value=text,
                output_value=dialog_res.reply_text,
                session_id=session_id,
            )

            if dialog_res.reply_text and dialog_res.status not in ("ignored", "paused"):
                send_telegram_message(chat_id, dialog_res.reply_text, business_type=business_type)

            return {"status": "ok"}
    except Exception as e:
        logger.error(f"[Telegram] Error processing message for {chat_id}: {e}")
        return {"status": "error", "error": str(e)}


async def trigger_telegram_reply(chat_id: str | int, business_type: str = "gladkaya", background_tasks: BackgroundTasks = None):
    """
    Генерирует и отправляет ответ ИИ на последнее сообщение пользователя в Telegram после снятия с паузы.
    """
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    session_id = f"tg_{business_type}_{chat_id}"
    session_messages = tenant_store.get_session_messages(session_id)
    session_state = tenant_store.get_session_state(session_id)
    
    first_name = session_state.get("client_name") or "Клиент"

    if not session_messages:
        last_msg_text = f"<system_feedback>Оператор передал управление ИИ-ассистенту в Telegram для клиента {first_name}. Пожалуйста, вежливо поприветствуйте клиента по имени и спросите, чем можете помочь.</system_feedback>"
    else:
        unanswered_user_text, cleaned_messages = extract_unanswered_user_messages(session_messages)
        if unanswered_user_text:
            tenant_store.save_session_messages(session_id, cleaned_messages)
            logger.info(f"Сессия Telegram {session_id}. Найдено неотвеченное сообщение клиента при снятии с паузы: '{unanswered_user_text}'. Передаем в ИИ.")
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
                logger.info(f"Сессия Telegram {session_id}. Последнее сообщение от оператора: '{last_op_msg}'. Инжектируем специализированный prompt.")
            else:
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


def _unpause_session_for_channel(target_id: str, session_id: str, business_type: str = "gladkaya") -> dict:
    try:
        from api.admin import find_matching_sessions
        tenant_store = get_store(resolve_business_type(business_type=business_type))
        matching = find_matching_sessions(target_id, target_store=tenant_store)
        if session_id not in matching:
            matching.append(session_id)
        for sid in matching:
            s_state = tenant_store.get_session_state(sid)
            s_state["ai_paused"] = False
            s_state["last_paused_notify_time"] = 0.0
            tenant_store.save_session_state(sid, s_state)
        return tenant_store.get_session_state(session_id)
    except Exception as e:
        logger.error(f"Ошибка при снятии паузы для сессии {session_id}: {e}")
        return {}


def _finish_unpause_ui(token: str, query_id: str, chat_id: int, message_id: int, orig_text: str, alert_title: str):
    answer_callback_query(token, query_id, text=f"🤖 ИИ-ассистент снова включен ({alert_title})!")
    new_text = orig_text
    if "🟢 ИИ-ассистент успешно включен обратно" not in new_text:
        new_text += "\n\n🟢 <b>ИИ-ассистент успешно включен обратно.</b>"
    edit_telegram_message_text(token, chat_id, message_id, new_text, reply_markup={"inline_keyboard": []})


def process_telegram_callback_bg(business_type: str, callback_query: dict):
    """
    Выполняет операции по обработке callback_query в фоновом режиме:
    - Снятие паузы в БД (YDB/SQLite)
    - Telegram API запросы (answerCallbackQuery, editMessageText)
    - Запуск автоответа в WhatsApp / Telegram / MAX Bot / Personal MAX
    """
    logger.info(f"Запущена фоновая обработка callback_query: {callback_query}")
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    query_id = callback_query.get("id")
    data = callback_query.get("data", "")
    message = callback_query.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    orig_text = message.get("text", "")
    token = get_telegram_token(business_type)

    if data.startswith("unpause_wa_") or data.startswith("unpause_wh_"):
        wa_chat_id = data.replace("unpause_wa_", "").replace("unpause_wh_", "")
        session_id = f"whatsapp_{wa_chat_id}"
        session_state = _unpause_session_for_channel(wa_chat_id, session_id, business_type=business_type)
        _finish_unpause_ui(token, query_id, chat_id, message_id, orig_text, "WhatsApp")
        
        from api.whatsapp import trigger_whatsapp_reply
        client_name = session_state.get("client_name")
        if not client_name or client_name == "Клиент":
            clean_phone = wa_chat_id.split("@")[0]
            client_info = tenant_store.get_client_by_phone(clean_phone)
            if client_info and client_info.get("name"):
                client_name = client_info.get("name")
        try:
            import asyncio
            asyncio.run(trigger_whatsapp_reply(wa_chat_id, client_name or "Клиент", business_type=business_type))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа WhatsApp: {e}")

    elif data.startswith("unpause_maxp_"):
        max_chat_id = data.replace("unpause_maxp_", "")
        session_id = f"max_personal_{max_chat_id}"
        session_state = _unpause_session_for_channel(max_chat_id, session_id, business_type=business_type)
        _finish_unpause_ui(token, query_id, chat_id, message_id, orig_text, "MAX (личный)")
        from api.max_personal import trigger_max_personal_reply
        client_name = session_state.get("client_name")
        try:
            import asyncio
            asyncio.run(trigger_max_personal_reply(max_chat_id, sender_name=client_name, business_type=business_type))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа MAX (личный): {e}")

    elif data == "maxp_check_status" or data.startswith("maxp_check_status_"):
        from services.max_personal_service import get_max_bridge_status
        b_key = data.replace("maxp_check_status_", "") if data.startswith("maxp_check_status_") else business_type
        status_info = get_max_bridge_status(business_type=b_key)
        status_name = status_info.get("status", "DISCONNECTED")
        is_ready = status_name == "READY" or status_info.get("authenticated")
        phone_text = f" (+{status_info.get('phone')})" if status_info.get("phone") else ""
        alert_msg = f"🟢 Личный MAX активен и готов к работе!{phone_text}" if is_ready else (
            "🟡 Требуется авторизация (QR или SMS) в личном кабинете." if status_name in ("QR_READY", "WAIT_CODE", "WAIT_2FA")
            else f"🔴 Статус MAX: {status_name}"
        )
        answer_callback_query(token, query_id, text=alert_msg, show_alert=True)

    elif data.startswith("maxp_mute_alerts_") or data.startswith("maxp_unmute_alerts_"):
        from services.max_personal_service import set_max_disconnect_alerts_enabled
        is_mute = data.startswith("maxp_mute_alerts_")
        b_key = data.replace("maxp_mute_alerts_", "").replace("maxp_unmute_alerts_", "")
        set_max_disconnect_alerts_enabled(not is_mute, business_type=b_key)
        if is_mute:
            answer_callback_query(
                token,
                query_id,
                text="🔕 Оповещения об отключении личного MAX отключены. Включить можно в ЛК.",
                show_alert=True
            )
            new_text = orig_text
            if "🔕 Оповещения об отключении MAX" not in new_text:
                new_text += "\n\n🔕 <i>Оповещения об отключении MAX отключены.</i>"
            new_markup = {
                "inline_keyboard": [
                    [{"text": "🔔 Включить оповещения MAX", "callback_data": f"maxp_unmute_alerts_{b_key}"}]
                ]
            }
            edit_telegram_message_text(token, chat_id, message_id, new_text, reply_markup=new_markup)
        else:
            answer_callback_query(
                token,
                query_id,
                text="🔔 Оповещения об отключении личного MAX снова включены!",
                show_alert=True
            )
            new_text = orig_text.replace("\n\n🔕 Оповещения об отключении MAX отключены.", "")
            if "🔔 Оповещения об отключении MAX" not in new_text:
                new_text += "\n\n🔔 <i>Оповещения об отключении MAX включены.</i>"
            new_markup = {
                "inline_keyboard": [
                    [{"text": "🔕 Отключить оповещения MAX", "callback_data": f"maxp_mute_alerts_{b_key}"}]
                ]
            }
            edit_telegram_message_text(token, chat_id, message_id, new_text, reply_markup=new_markup)

    elif data == "wa_check_status" or data.startswith("wa_check_status_"):
        from services.whatsapp_service import get_whatsapp_bridge_status
        b_key = data.replace("wa_check_status_", "") if data.startswith("wa_check_status_") else business_type
        status_info = get_whatsapp_bridge_status(business_type=b_key)
        status_name = status_info.get("status", "UNKNOWN")
        is_ready = status_name in ("READY", "AUTHENTICATED")
        phone_text = f" (+{status_info.get('phone')})" if status_info.get("phone") else ""
        alert_msg = f"🟢 WhatsApp активен и готов к работе!{phone_text}" if is_ready else (
            "🟡 Требуется сканирование QR-кода! Перейдите по ссылке в сообщении." if status_name == "QR_READY"
            else f"🔴 Статус WhatsApp: {status_name}"
        )
        answer_callback_query(token, query_id, text=alert_msg, show_alert=True)

    elif data.startswith("wa_mute_alerts_") or data.startswith("wa_unmute_alerts_"):
        from services.whatsapp_service import set_whatsapp_disconnect_alerts_enabled
        is_mute = data.startswith("wa_mute_alerts_")
        b_key = data.replace("wa_mute_alerts_", "").replace("wa_unmute_alerts_", "")
        set_whatsapp_disconnect_alerts_enabled(not is_mute, business_type=b_key)
        tenant_label = "Салон «Форма»" if b_key == "forma" else "Татьяна Гладкая"
        if is_mute:
            answer_callback_query(
                token,
                query_id,
                text=f"🔕 Оповещения об отключении WhatsApp ({tenant_label}) отключены. Включить их можно в личном кабинете CRM.",
                show_alert=True
            )
            new_text = orig_text
            if "🔕 Оповещения об отключении WhatsApp" not in new_text:
                new_text += f"\n\n🔕 <i>Оповещения об отключении WhatsApp ({tenant_label}) отключены.</i>"
            new_markup = {
                "inline_keyboard": [
                    [{"text": "🔔 Включить оповещения WA", "callback_data": f"wa_unmute_alerts_{b_key}"}]
                ]
            }
            edit_telegram_message_text(token, chat_id, message_id, new_text, reply_markup=new_markup)
        else:
            answer_callback_query(
                token,
                query_id,
                text=f"🔔 Оповещения об отключении WhatsApp ({tenant_label}) снова включены!",
                show_alert=True
            )
            new_text = orig_text.replace(f"\n\n🔕 Оповещения об отключении WhatsApp ({tenant_label}) отключены.", "")
            if "🔔 Оповещения об отключении WhatsApp" not in new_text:
                new_text += f"\n\n🔔 <i>Оповещения об отключении WhatsApp ({tenant_label}) включены.</i>"
            new_markup = {
                "inline_keyboard": [
                    [{"text": "🔕 Отключить оповещения WA", "callback_data": f"wa_mute_alerts_{b_key}"}]
                ]
            }
            edit_telegram_message_text(token, chat_id, message_id, new_text, reply_markup=new_markup)

    elif data.startswith("unpause_tg_") or data.startswith("unpause_te_"):
        tg_chat_id = data.replace("unpause_tg_", "").replace("unpause_te_", "")
        session_id = f"tg_{business_type}_{tg_chat_id}"
        _unpause_session_for_channel(tg_chat_id, session_id, business_type=business_type)
        _finish_unpause_ui(token, query_id, chat_id, message_id, orig_text, "Telegram")
        try:
            import asyncio
            asyncio.run(trigger_telegram_reply(tg_chat_id, business_type))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа Telegram: {e}")

    elif data.startswith("unpause_max_") or data.startswith("unpause_ma_"):
        max_chat_id = data.replace("unpause_max_", "").replace("unpause_ma_", "")
        session_id = f"maxbot_{max_chat_id}"
        _unpause_session_for_channel(max_chat_id, session_id, business_type=business_type)
        _finish_unpause_ui(token, query_id, chat_id, message_id, orig_text, "MAX Bot")
        from api.maxbot import trigger_maxbot_reply
        try:
            import asyncio
            asyncio.run(trigger_maxbot_reply(max_chat_id, business_type))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа MAX Bot: {e}")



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
    business_type = resolve_business_type(business_type=business_type)
    tenant_store = get_store(business_type)
    update_id = update.get("update_id")
    message = update.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    session_id = f"tg_{business_type}_{chat_id}"
    
    if update_id:
        try:
            session_state = tenant_store.get_session_state(session_id)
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
            tenant_store.save_session_state(session_id, session_state)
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
                    except Exception as e:
                        logger.warning(f"Ошибка очистки _processed_updates в telegram: {e}")
            try:
                state = tenant_store.get_session_state(session_id)
                processed_list = state.get("processed_update_ids", [])
                if update_id not in processed_list:
                    processed_list.append(update_id)
                    processed_list = processed_list[-100:]
                state["processed_update_ids"] = processed_list
                state["last_processed_update_id"] = update_id
                if state.get("processing_update_id") == update_id:
                    state["processing_update_id"] = None
                tenant_store.save_session_state(session_id, state)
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
async def unpause_ai_for_telegram_client(
    business_type: str,
    chat_id: str,
    current_user: dict = Depends(verify_crm_auth),
):
    """
    Ручной эндпоинт для снятия ИИ с паузы для клиента в Telegram.
    """
    business_type = enforce_user_business_type(current_user, business_type)
    tenant_store = get_store(business_type)
    session_id = f"tg_{business_type}_{chat_id}"
    try:
        from api.admin import find_matching_sessions
        matching = find_matching_sessions(chat_id, target_store=tenant_store)
        if session_id not in matching:
            matching.append(session_id)

        for sid in matching:
            session_state = tenant_store.get_session_state(sid)
            session_state["ai_paused"] = False
            session_state["last_paused_notify_time"] = 0.0
            tenant_store.save_session_state(sid, session_state)
            
        logger.info(f"Сессия Telegram {session_id} ручное снятие с паузы (unpause endpoint).")
        
        client_state = tenant_store.get_session_state(session_id)
        client_name = client_state.get("client_name") or client_state.get("name") or "Клиент"
        notify_text = (
            f"🟢 <b>ИИ включен обратно для клиента в Telegram!</b>\n\n"
            f"👤 <b>Клиент:</b> {client_name}\n"
            f"🆔 <b>Telegram ID:</b> {chat_id}\n\n"
            f"ℹ️ <i>ИИ-ассистент возобновил автоответы.</i>"
        )
        try:
            notify_admins_telegram(
                text=notify_text,
                business_type=business_type
            )
        except Exception as tg_err:
            logger.error(f"Не удалось отправить уведомление о снятии с паузы в Telegram: {tg_err}")

        await trigger_telegram_reply(chat_id, business_type)
            
        return {"status": "ok", "message": f"ИИ включен для Telegram {chat_id}"}
    except Exception as e:
        logger.error(f"Ошибка при ручном снятии с паузы в Telegram: {e}")
        return {"status": "error", "error": str(e)}


@router.post("/telegram/{business_type}/pause/{chat_id}")
def pause_ai_for_telegram_client(
    business_type: str,
    chat_id: str,
    current_user: dict = Depends(verify_crm_auth),
):
    """
    Ручной эндпоинт для перевода ИИ в режим паузы для клиента в Telegram.
    """
    business_type = enforce_user_business_type(current_user, business_type)
    tenant_store = get_store(business_type)
    session_id = f"tg_{business_type}_{chat_id}"
    try:
        now_ts = time.time()
        from api.admin import find_matching_sessions
        matching = find_matching_sessions(chat_id, target_store=tenant_store)
        if session_id not in matching:
            matching.append(session_id)

        for sid in matching:
            session_state = tenant_store.get_session_state(sid)
            session_state["ai_paused"] = True
            session_state["session_active"] = True
            session_state["last_operator_message_time"] = now_ts
            tenant_store.save_session_state(sid, session_state)
            
        logger.info(f"Сессия Telegram {session_id} ручной перевод в паузу (pause endpoint).")
        
        client_state = tenant_store.get_session_state(session_id)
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
            notify_admins_telegram(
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


# ── НАСТРОЙКА ОТДЕЛЬНОГО TELEGRAM-БОТА ТЕНАНТА ──────────────────────────────

class TenantTelegramConfigRequest(BaseModel):
    bot_token: Optional[str] = None
    admin_chat_ids: Optional[str] = None
    business_type: Optional[str] = None


def _mask_bot_token(token: str) -> str:
    if not token:
        return ""
    if ":" in token:
        bot_id, secret = token.split(":", 1)
        if len(secret) > 8:
            return f"{bot_id}:{secret[:4]}...{secret[-4:]}"
        return f"{bot_id}:***"
    if len(token) > 10:
        return f"{token[:4]}...{token[-4:]}"
    return "***"


async def _build_tenant_telegram_status(b_type: str) -> dict:
    tenant_store = get_store(b_type)
    db_token = (tenant_store.get_setting("telegram_bot_token", "") or "").strip()
    env_token = (os.getenv(f"TELEGRAM_BOT_TOKEN_{b_type.upper()}") or "").strip()
    effective_token = get_telegram_token(b_type)

    if db_token:
        source = "db"
    elif env_token:
        source = "env"
    elif effective_token and not is_strictly_isolated_tenant(b_type):
        source = "global_env"
    else:
        source = "none"

    if is_strictly_isolated_tenant(b_type):
        chat_ids = get_admin_telegram_chat_ids(business_type=b_type) or get_alert_telegram_chat_ids(business_type=b_type)
    else:
        chat_ids = get_admin_telegram_chat_ids() or get_alert_telegram_chat_ids()

    webhook_url = f"{APP_PUBLIC_URL}/api/telegram/{b_type}/webhook"
    bot_username = ""
    bot_name = ""
    current_webhook_url = ""

    if effective_token and "your_telegram" not in effective_token and not is_test_environment():
        import httpx
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                me_res = await client.get(f"https://api.telegram.org/bot{effective_token}/getMe")
                if me_res.status_code == 200 and me_res.json().get("ok"):
                    me_data = me_res.json().get("result", {})
                    bot_username = me_data.get("username", "")
                    bot_name = me_data.get("first_name", "")
                wh_res = await client.get(f"https://api.telegram.org/bot{effective_token}/getWebhookInfo")
                if wh_res.status_code == 200 and wh_res.json().get("ok"):
                    current_webhook_url = wh_res.json().get("result", {}).get("url", "")
        except Exception as e:
            logger.debug(f"[Telegram TenantConfig] Ошибка опроса Bot API ({b_type}): {e}")

    return {
        "business_type": b_type,
        "strict_isolation": is_strictly_isolated_tenant(b_type),
        "configured": bool(effective_token and "your_telegram" not in effective_token),
        "token_masked": _mask_bot_token(effective_token),
        "source": source,
        "bot_username": bot_username,
        "bot_name": bot_name,
        "admin_chat_ids": [str(c) for c in chat_ids],
        "admin_chat_ids_str": ", ".join(str(c) for c in chat_ids),
        "webhook_url": webhook_url,
        "current_webhook_url": current_webhook_url,
    }


@router.get("/telegram/tenant-config")
async def get_tenant_telegram_config(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth),
):
    """Возвращает статус и настройки отдельного Telegram-бота для текущего тенанта."""
    b_type = enforce_user_business_type(current_user, business_type)
    return await _build_tenant_telegram_status(b_type)


@router.post("/telegram/tenant-config")
async def save_tenant_telegram_config(
    req: TenantTelegramConfigRequest,
    current_user: dict = Depends(verify_crm_auth),
):
    """Сохраняет токен отдельного Telegram-бота и/или список chat_id в изолированную БД тенанта."""
    b_type = enforce_user_business_type(current_user, req.business_type)
    tenant_store = get_store(b_type)

    if req.bot_token is not None:
        clean_token = req.bot_token.strip()
        if clean_token:
            if not is_test_environment():
                import httpx
                try:
                    async with httpx.AsyncClient(timeout=4.0) as client:
                        res = await client.get(f"https://api.telegram.org/bot{clean_token}/getMe")
                        data = res.json()
                        if res.status_code != 200 or not data.get("ok"):
                            raise HTTPException(status_code=400, detail="Недействительный токен Telegram-бота (Bot API отклонил getMe).")
                except HTTPException:
                    raise
                except Exception as e:
                    raise HTTPException(status_code=400, detail=f"Не удалось проверить токен через Telegram API: {e}")
            tenant_store.set_setting("telegram_bot_token", clean_token)
        else:
            tenant_store.set_setting("telegram_bot_token", "")

    if req.admin_chat_ids is not None:
        tenant_store.set_setting("telegram_admin_chat_ids", req.admin_chat_ids.strip())

    status_data = await _build_tenant_telegram_status(b_type)
    status_data["status"] = "success"
    return status_data


@router.post("/telegram/tenant-test")
async def send_tenant_telegram_test(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth),
):
    """Отправляет тестовое сообщение СТРОГО в отдельного Telegram-бота текущего тенанта."""
    b_type = enforce_user_business_type(current_user, business_type)
    token = get_telegram_token(b_type)
    if not token or "your_telegram" in token:
        raise HTTPException(
            status_code=400,
            detail=f"Отдельный Telegram-бот для '{b_type}' еще не настроен. Укажите токен бота."
        )

    test_msg = (
        f"✅ <b>Тест отдельного Telegram-бота ({b_type})</b>\n\n"
        f"Этот сигнал отправлен из изолированного кабинета <code>{b_type}</code>.\n"
        f"🔒 Уведомления этого ЛК остаются строго в данном боте и не попадают в боты других салонов."
    )
    sent = notify_admins_telegram(text=test_msg, business_type=b_type)
    if not sent:
        raise HTTPException(
            status_code=400,
            detail="Не заданы получатели уведомлений (Telegram Chat ID) для данного тенанта."
        )
    return {
        "status": "success",
        "business_type": b_type,
        "sent_to": [str(c) for c in sent],
        "message": f"Тестовое сообщение отправлено в {', '.join(str(c) for c in sent)}"
    }


@router.post("/telegram/tenant-set-webhook")
async def set_tenant_telegram_webhook(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth),
):
    """Регистрирует webhook /api/telegram/{business_type}/webhook строго на боте текущего тенанта."""
    b_type = enforce_user_business_type(current_user, business_type)
    token = get_telegram_token(b_type)
    if not token or "your_telegram" in token:
        raise HTTPException(status_code=400, detail=f"Токен Telegram-бота для '{b_type}' не настроен.")

    webhook_url = f"{APP_PUBLIC_URL}/api/telegram/{b_type}/webhook"
    if is_test_environment():
        return {"status": "success", "business_type": b_type, "webhook_url": webhook_url, "ok": True}

    import httpx
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(
                f"https://api.telegram.org/bot{token}/setWebhook",
                json={"url": webhook_url},
            )
            data = res.json()
            if res.status_code != 200 or not data.get("ok"):
                raise HTTPException(status_code=400, detail=f"Telegram API вернул ошибку: {data}")
            return {
                "status": "success",
                "business_type": b_type,
                "webhook_url": webhook_url,
                "telegram_response": data,
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка регистрации webhook: {e}")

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
from core.utils import sanitize_user_input, resolve_date_from_trial_time, is_human_handover_requested, extract_unanswered_user_messages, extract_last_operator_message
from database import store
from agent_manager import agent_manager
import llm
from llm import call_yandex_gpt, extract_order_json, extract_cancel_json, clean_response_text, trim_history_by_tokens
from rag_search import get_kb_context
from services.slots_service import get_multiple_free_slots, get_upcoming_saturday_str
from services.chat_service import check_and_process_slot_request, check_booking_slot_availability, update_session_state
from services.order_service import validate_order_data, normalize_order_keys, resolve_real_phone, is_valid_phone, cancel_booking_by_ai
from services.telegram_service import send_telegram_message
from services.dialog_engine import process_dialog_turn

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
    photo = message.get("photo")
    caption = message.get("caption", "").strip()
    
    if not text and not voice and not photo:
        return {"status": "ignored"}
        
    session_id = f"tg_{business_type}_{chat_id}"
    trace_id = uuid.uuid4().hex

    try:
        with propagate_attributes(session_id=session_id, metadata={"business_type": business_type}):

            if voice:
                token = get_telegram_token(business_type)
                file_id = voice.get("file_id")
                audio_bytes = None
                if token and file_id:
                    try:
                        file_info_url = f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}"
                        res = requests.get(file_info_url, timeout=10)
                        if res.status_code == 200:
                            file_path = res.json().get("result", {}).get("file_path")
                            if file_path:
                                download_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
                                dl_res = requests.get(download_url, timeout=15)
                                if dl_res.status_code == 200:
                                    audio_bytes = dl_res.content
                    except Exception as tg_err:
                        logger.error(f"[Telegram STT] Ошибка загрузки голосового сообщения: {tg_err}")

                if audio_bytes:
                    from services.stt_service import transcribe_audio
                    logger.info(f"[Telegram STT] Распознавание голосового сообщения для chat_id={chat_id} (размер: {len(audio_bytes)} байт)...")
                    transcribed = transcribe_audio(audio_bytes, mime_type=voice.get("mime_type", "audio/ogg"))
                    if transcribed and transcribed.strip():
                        text = transcribed.strip()
                        logger.info(f"🎤 [Telegram STT] Успешно распознано голосовое от {chat_id}: '{text}'")
                    else:
                        send_telegram_message(
                            chat_id,
                            "🎤 К сожалению, не удалось разобрать голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом, и я с радостью отвечу!",
                            business_type=business_type
                        )
                        return {"status": "ok", "reason": "unrecognized_voice_notified"}
                else:
                    send_telegram_message(
                        chat_id,
                        "🎤 К сожалению, не удалось загрузить голосовое сообщение. Пожалуйста, напишите ваш вопрос текстом!",
                        business_type=business_type
                    )
                    return {"status": "ok", "reason": "download_failed"}

            elif photo:
                token = get_telegram_token(business_type)
                # В Telegram массив photo содержит объекты PhotoSize по возрастанию разрешения
                file_id = photo[-1].get("file_id") if isinstance(photo, list) and photo else None
                image_bytes = None
                if token and file_id:
                    try:
                        file_info_url = f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}"
                        res = requests.get(file_info_url, timeout=10)
                        if res.status_code == 200:
                            file_path = res.json().get("result", {}).get("file_path")
                            if file_path:
                                download_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
                                dl_res = requests.get(download_url, timeout=15)
                                if dl_res.status_code == 200:
                                    image_bytes = dl_res.content
                    except Exception as tg_err:
                        logger.error(f"[Telegram Vision] Ошибка загрузки фотографии: {tg_err}")

                if image_bytes:
                    from services.vision_service import describe_cosmetics_image
                    logger.info(f"[Telegram Vision] Распознавание фото для chat_id={chat_id} (размер: {len(image_bytes)} байт)...")
                    cosmetics_info = describe_cosmetics_image(image_bytes)
                    if cosmetics_info and cosmetics_info.strip():
                        if caption:
                            text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nВопрос клиента: {caption}"
                        else:
                            text = f"[Клиент прислал фото средства:\n{cosmetics_info.strip()}]\nКлиент интересуется: «Подскажите, пожалуйста, подойдет ли мне это средство и как его правильно применять в моем уходе?»"
                        logger.info(f"📸 [Telegram Vision] Успешно распознано средство для {chat_id}")
                    else:
                        logger.warning(f"[Telegram Vision] Не удалось распознать фото для {chat_id}")
                        if caption:
                            text = f"[Клиент прикрепил фото косметического средства, но этикетку разобрать не удалось]\nВопрос клиента: {caption}"
                        else:
                            send_telegram_message(
                                chat_id,
                                "📸 К сожалению, не удалось четко рассмотреть этикетку на фото. Пожалуйста, пришлите более четкий снимок флакона с названием или напишите название средства текстом, и я с радостью подскажу!",
                                business_type=business_type
                            )
                            return {"status": "ok", "reason": "unrecognized_photo_notified"}
                else:
                    if caption:
                        text = caption
                    else:
                        send_telegram_message(
                            chat_id,
                            "📸 К сожалению, не удалось загрузить фотографию. Пожалуйста, напишите ваш вопрос или название средства текстом!",
                            business_type=business_type
                        )
                        return {"status": "ok", "reason": "download_failed"}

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
    
    if data.startswith("unpause_wa_") or data.startswith("unpause_wh_"):
        wa_chat_id = data.replace("unpause_wa_", "").replace("unpause_wh_", "")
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
            asyncio.run(trigger_whatsapp_reply(wa_chat_id, client_name, None))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа WhatsApp: {e}")
            
    elif data == "wa_check_status":
        from services.whatsapp_service import get_whatsapp_bridge_status
        status_info = get_whatsapp_bridge_status()
        status_name = status_info.get("status", "UNKNOWN")
        is_ready = status_name in ("READY", "AUTHENTICATED")
        phone = status_info.get("phone")
        phone_text = f" (+{phone})" if phone else ""
        
        if is_ready:
            alert_msg = f"🟢 WhatsApp активен и готов к работе!{phone_text}"
        elif status_name == "QR_READY":
            alert_msg = "🟡 Требуется сканирование QR-кода! Перейдите по ссылке в сообщении."
        else:
            alert_msg = f"🔴 Статус WhatsApp: {status_name}"
            
        ans_url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
        try:
            requests.post(ans_url, json={"callback_query_id": query_id, "text": alert_msg, "show_alert": True}, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка ответа на wa_check_status callback: {e}")

    elif data.startswith("unpause_tg_") or data.startswith("unpause_te_"):
        tg_chat_id = data.replace("unpause_tg_", "").replace("unpause_te_", "")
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
            asyncio.run(trigger_telegram_reply(tg_chat_id, business_type))
        except Exception as e:
            logger.error(f"Ошибка при запуске фонового автоответа Telegram: {e}")

    elif data.startswith("unpause_max_") or data.startswith("unpause_ma_"):
        max_chat_id = data.replace("unpause_max_", "").replace("unpause_ma_", "")
        session_id = f"maxbot_{max_chat_id}"
        
        try:
            from api.admin import find_matching_sessions
            matching = find_matching_sessions(max_chat_id)
            if session_id not in matching:
                matching.append(session_id)
            for sid in matching:
                s_state = store.get_session_state(sid)
                s_state["ai_paused"] = False
                s_state["last_paused_notify_time"] = 0.0
                store.save_session_state(sid, s_state)
            session_state = store.get_session_state(session_id)
            logger.info(f"Сессия {session_id}. ИИ-ассистент успешно разблокирован для MAX Bot кнопкой.")
        except Exception as e:
            logger.error(f"Ошибка при unpause MAX Bot в фоновом callback: {e}")
            session_state = {}
            
        # Отвечаем на callback_query, чтобы убрать часики на кнопке в Telegram
        ans_url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
        try:
            requests.post(ans_url, json={"callback_query_id": query_id, "text": "🤖 ИИ-ассистент снова включен для MAX Bot!"}, timeout=5)
        except Exception as e:
            logger.error(f"Ошибка ответа на callback_query MAX Bot: {e}")
            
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
            logger.error(f"Ошибка редактирования сообщения в Telegram для MAX Bot: {e}")

        # Запускаем фоновую задачу для автоответа на последнее сообщение клиента в MAX Bot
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
async def unpause_ai_for_telegram_client(business_type: str, chat_id: str):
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
        
        from services.telegram_service import notify_admins_telegram
        client_state = store.get_session_state(session_id)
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
        
        from services.telegram_service import notify_admins_telegram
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

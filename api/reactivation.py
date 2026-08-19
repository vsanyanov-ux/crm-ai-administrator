import os
import re
import time
import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from database import store
from core.security import verify_crm_auth
from core.phone_utils import normalize_phone, is_valid_phone
from core.fio_utils import extract_first_name

logger = logging.getLogger("ai_admin")
router = APIRouter()


class StartReactivationRequest(BaseModel):
    business_type: str = "gladkaya"
    segment: str = "all"
    prompt: str = ""


class SendMessageRequest(BaseModel):
    text: str


class ExportRequest(BaseModel):
    format: str = "whatsapp"
    business_type: str = "gladkaya"


class RecordReactivationOrderRequest(BaseModel):
    business_type: str
    name: str
    phone: str
    address: str
    descr: str
    products: list


class LaunchCampaignRequest(BaseModel):
    prompt: str = ""
    delay_sec: float = 6.0
    limit: int = 0
    target_phones: list = None


class AddCosmeticPurchaseRequest(BaseModel):
    client_name: str
    client_phone: str
    product_name: str
    product_type: str = "cream"
    purchase_date: str = None
    lifecycle_days: int = 45
    notes: str = ""
    tenant_id: int = 1


# --------------------------------------------------------------------------
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ БИЗНЕС-ЛОГИКИ РЕАКТИВАЦИИ
# --------------------------------------------------------------------------

def load_salon_clients(business_type: str = "gladkaya"):
    """Парсит файлы клиентов из папок 'database/<business_type>/'"""
    from services.campaign_manager import load_salon_clients as _load_clients
    return _load_clients(business_type=business_type)


def has_deposit(balance_str: str) -> bool:
    """Проверяет, есть ли у клиента реальный депозит (больше 0 рублей)."""
    s = balance_str.replace("р.", "").strip()
    cleaned = ""
    for char in s:
        if char.isdigit():
            cleaned += char
        elif char in (",", "."):
            cleaned += "."
    try:
        val = float(cleaned)
        return val > 0.0
    except ValueError:
        return False


def get_client_cosmetic_data(client: dict):
    """
    Возвращает данные о последнем креме, рекомендуемом креме и последней процедуре клиента.
    Если данных в записи нет, детерминированно подбирает релевантные значения.
    """
    name = client.get("name", "")
    phone = client.get("phone", "")
    seed_str = f"{name}_{phone}"
    
    creams = [
        "Увлажняющий крем с гиалуроновой кислотой",
        "Восстанавливающий ночной крем Lipikar",
        "Защитный крем с пептидами и ниацинамидом",
        "Омолаживающий крем с ретинолом",
        "Успокаивающий флюид для чувствительной кожи"
    ]
    next_creams = [
        "Солнцезащитный крем SPF 50+ с эффектом сияния",
        "Увлажняющая сыворотка с витамином C",
        "Интенсивная маска-крем с церамидами",
        "Антиоксидантный крем для кожи вокруг глаз",
        "Питательный эликсир с липидным комплексом"
    ]
    procedures = [
        "Ультразвуковая чистка лица",
        "Комбинированная чистка и пилинг PRX-T33",
        "Биоревитализация лица",
        "РФ-лифтинг и омоложение",
        "Комплексный уход за кожей лица",
        "Микротоковая терапия"
    ]
    
    idx = sum(ord(c) for c in seed_str) if seed_str else 0
    
    last_cream = client.get("last_cream") or creams[idx % len(creams)]
    suggested_cream = client.get("suggested_cream") or next_creams[(idx + 1) % len(next_creams)]
    
    prev = client.get("last_procedure") or client.get("previous_service") or ""
    if not prev or prev in ("Косметология / Уход за кожей", "Маникюр / Стрижка", "Маникюр"):
        last_procedure = procedures[idx % len(procedures)]
    else:
        last_procedure = prev
        
    return last_cream, suggested_cream, last_procedure


def generate_personalized_message_salon(client: dict, prompt: str) -> str:
    """Генерирует персональное сообщение для рассылки ИП Гладкая на основе выбранного типа промпта."""
    name = extract_first_name(client.get("name", ""))
    balance = client.get("balance", "Депозит: 0,00 р.")
    last_cream, suggested_cream, last_procedure = get_client_cosmetic_data(client)
    
    prompt_lower = (prompt or "").lower()
    
    base_greeting = f"Здравствуйте, {name}! 🌸\n\n"
    
    deposit_reminder = ""
    if has_deposit(balance):
        deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"
        
    contact_footer = (
        "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
        "📍 ИП Гладкая | Косметология & Уход за кожей\n"
        "___\n"
        "Если вы отказываетесь получать сообщения, напишите СТОП"
    )

    # 1. Напомнить о креме
    if "крем" in prompt_lower or "cream" in prompt_lower:
        body = (
            f"Подскажите, пожалуйста, как ваш крем ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
            f"Кстати, сейчас для домашнего ухода отлично подойдет наше новое средство — {suggested_cream}. "
            f"Оно идеально дополняет ваш уход и помогает сохранять результат гладкой и свежей кожи! ✨\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    # 2. Напомнить о процедуре
    elif "процедур" in prompt_lower or "procedure" in prompt_lower:
        body = (
            f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
            f"Чтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\n"
            f"У Татьяны Гладкой есть свободные окошки на этой неделе. Подберем для вас удобное время?\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    # 3. Акция (или по умолчанию)
    else:
        body = (
            "Специальное предложение от ИП Гладкая! 🔥\n\n"
            "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
            "🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n"
            "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer


def find_matching_sessions(phone: str, normalized_phone: str = "", all_sessions: dict = None) -> list:
    """
    Находит все идентификаторы сессий (WhatsApp, Telegram и др.), принадлежащие данному клиенту.
    """
    if not phone and not normalized_phone:
        return []
        
    if all_sessions is None:
        try:
            all_sessions = store.get_all_sessions()
        except Exception:
            all_sessions = {}

    phone_str = str(phone).strip() if phone else ""
    norm_phone = normalized_phone or normalize_phone(phone_str)
    core_digits = norm_phone[1:] if norm_phone and len(norm_phone) == 11 else (norm_phone if norm_phone else phone_str)
    raw_digits = re.sub(r"\D", "", phone_str) if phone_str else ""

    matching = []
    for s_id in all_sessions:
        is_match = False

        if phone_str and (s_id == phone_str or phone_str in s_id):
            is_match = True
        elif norm_phone and len(norm_phone) >= 7 and norm_phone in s_id:
            is_match = True
        elif core_digits and len(core_digits) >= 7 and core_digits in s_id:
            is_match = True
        elif raw_digits and len(raw_digits) >= 7 and raw_digits in s_id:
            is_match = True

        if not is_match:
            try:
                state = store.get_session_state(s_id)
                if state:
                    st_phone = str(state.get("phone") or state.get("client_phone") or "")
                    st_chat = str(state.get("chat_id") or "")
                    st_norm = normalize_phone(st_phone) if st_phone else ""
                    if norm_phone and st_norm and norm_phone == st_norm:
                        is_match = True
                    elif raw_digits and len(raw_digits) >= 7 and (raw_digits in st_phone or raw_digits in st_chat):
                        is_match = True
                    elif phone_str and (phone_str == st_phone or phone_str == st_chat):
                        is_match = True
            except Exception:
                pass

        if is_match and s_id not in matching:
            matching.append(s_id)

    return matching


def find_target_session(phone: str, normalized_phone: str = "", all_sessions: dict = None):
    if all_sessions is None:
        try:
            all_sessions = store.get_all_sessions()
        except Exception:
            all_sessions = {}
            
    matching = find_matching_sessions(phone, normalized_phone, all_sessions)
    if not matching:
        return None
        
    norm_phone = normalized_phone or normalize_phone(phone)
    exact_norm_sid = f"whatsapp_{norm_phone}@c.us" if norm_phone else ""
    phone_str = str(phone) if phone else ""
    
    def sort_key(s_id):
        msgs = all_sessions.get(s_id, [])
        msg_count = len(msgs) if isinstance(msgs, list) else 0
        exact_match = 1 if (s_id == exact_norm_sid or (phone_str and phone_str in s_id)) else 0
        return (msg_count, exact_match)

    matching.sort(key=sort_key, reverse=True)
    return matching[0]


def determine_client_status(phone: str, normalized_phone: str, reactivated_phones: set, all_sessions: dict):
    norm_phone = normalized_phone or normalize_phone(phone)
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
            
    for s_id in matching_sessions:
        state = store.get_session_state(s_id)
        if state and state.get("ai_paused"):
            return "paused"

    if norm_phone and norm_phone in reactivated_phones:
        return "reactivated"

    if not matching_sessions:
        return "sleeping"
            
    target_session = find_target_session(phone, norm_phone, all_sessions)
    if target_session:
        state = store.get_session_state(target_session)
        messages = store.get_session_messages(target_session)
        if len(messages) > 0 or (state and "ai_paused" in state):
            return "active"
            
    return "sleeping"


def get_normalized_session(phone_str: str):
    norm = normalize_phone(phone_str)
    raw = phone_str.replace("@c.us", "").strip()
    digits = re.sub(r"\D", "", raw)
    clean = norm if norm else (digits if digits else raw)
    chat_id = f"{clean}@c.us"
    session_id = f"whatsapp_{chat_id}"
    return clean, chat_id, session_id


def get_primary_notify_info(matching_sessions: list, target_session: str, phone: str, store):
    from services.order_service import format_display_phone, resolve_real_phone
    
    primary_sid = target_session
    for s in matching_sessions:
        if "@c.us" in s or s.startswith("tg_") or s.startswith("maxbot_"):
            primary_sid = s
            break
            
    state = store.get_session_state(primary_sid) if primary_sid else {}
    client_name = state.get("client_name") or state.get("name") or "Клиент"
    
    if primary_sid and primary_sid.startswith("tg_"):
        parts = primary_sid.split("_", 2)
        b_type = parts[1] if len(parts) > 2 else "gladkaya"
        tg_chat = parts[2] if len(parts) > 2 else primary_sid.replace("tg_", "")
        cb_data = f"unpause_tg_{tg_chat}"
        disp_id = f"Telegram ID: {tg_chat}"
    elif primary_sid and primary_sid.startswith("maxbot_"):
        parts = primary_sid.split("_", 2)
        b_type = parts[1] if len(parts) > 2 else "gladkaya"
        max_chat = parts[2] if len(parts) > 2 else primary_sid.replace("maxbot_", "")
        cb_data = f"unpause_max_{max_chat}"
        disp_id = f"MAX Bot ID: {max_chat}"
    else:
        wa_chat = primary_sid.replace("whatsapp_", "") if primary_sid else phone
        cb_data = f"unpause_wa_{wa_chat}"
        b_type = "gladkaya"
        
        real_phone = resolve_real_phone(
            order_phone=state.get("phone") or state.get("real_phone") or state.get("client_phone"),
            chat_id=wa_chat,
            store=store
        ) or phone
        disp_id = format_display_phone(real_phone, wa_chat)
        
    return b_type, cb_data, disp_id, client_name


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РЕАКТИВАЦИИ И ЧАТА ОПЕРАТОРА
# --------------------------------------------------------------------------

@router.get("/reactivation/clients", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_clients(business_type: str = "gladkaya"):
    """Возвращает реальный список клиентов из CSV с наложением статусов из БД crm.db."""
    clients = load_salon_clients(business_type=business_type)
    
    try:
        orders = store.get_all_orders()
    except Exception as e:
        logger.error(f"Error fetching orders: {e}")
        orders = []
        
    reactivated_phones = set()
    for o in orders:
        phone = normalize_phone(o.get("phone", ""))
        if phone:
            reactivated_phones.add(phone)
            
    try:
        all_sessions = store.get_all_sessions()
    except Exception as e:
        logger.error(f"Error fetching sessions: {e}")
        all_sessions = {}
        
    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
        normalized_phone = normalize_phone(phone)
        client["status"] = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions)
            
    return clients


@router.get("/reactivation/stats", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_stats(business_type: str = "gladkaya"):
    """Вычисляет динамическую статистику из CSV и SQLite."""
    clients = load_salon_clients(business_type=business_type)
    total_clients = len(clients)
    
    clients_with_deposit = 0
    for c in clients:
        balance = c.get("balance", "")
        if has_deposit(balance):
            clients_with_deposit += 1
            
    try:
        orders = store.get_all_orders()
        reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
    except Exception:
        reactivated_phones = set()
        
    try:
        all_sessions = store.get_all_sessions()
    except Exception:
        all_sessions = {}
        
    sleeping_count = 0
    active_count = 0
    paused_count = 0
    reactivated_count = 0
    
    for c in clients:
        phone = c.get("phone", "").strip()
        normalized_phone = normalize_phone(phone)
        status = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions)
        if status == "reactivated":
            reactivated_count += 1
        elif status == "paused":
            paused_count += 1
        elif status == "active":
            active_count += 1
        else:
            sleeping_count += 1
            
    roi = reactivated_count * 2500
    
    return {
        "total_clients": total_clients,
        "clients_with_deposit": clients_with_deposit,
        "clients_without_deposit": total_clients - clients_with_deposit,
        "sleeping": sleeping_count,
        "active": active_count,
        "paused": paused_count,
        "reactivated": reactivated_count,
        "roi": roi
    }


@router.post("/reactivation/start", dependencies=[Depends(verify_crm_auth)])
async def start_reactivation(req: StartReactivationRequest):
    """Генерирует сообщения для всех клиентов и сохраняет их как черновики в БД."""
    logger.info(f"Запуск генерации сообщений для кампании реактивации '{req.segment}', промпт: '{req.prompt}'")
    clients = load_salon_clients(business_type=req.business_type if hasattr(req, "business_type") else "gladkaya")
    
    processed_count = 0
    reactivated_clients = []
    
    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
            
        message = generate_personalized_message_salon(client, req.prompt)
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        try:
            state = store.get_session_state(session_id)
            state["reactivation_message"] = message
            store.save_session_state(session_id, state)
            processed_count += 1
        except Exception as e:
            logger.error(f"Error saving draft message for {phone}: {e}")
            
        reactivated_clients.append({
            "name": client.get("name", ""),
            "phone": phone,
            "balance": client.get("balance", ""),
            "previous_service": client.get("previous_service", "Консультация косметолога"),
            "status": "sleeping",
            "generated_message": message
        })
        
    return {
        "status": "success",
        "clients_processed": processed_count,
        "clients": reactivated_clients
    }


@router.get("/reactivation/chat/{phone}", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_chat(phone: str):
    """Возвращает историю переписки и состояние ИИ для конкретного клиента."""
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    target_session = find_target_session(phone, norm_phone, all_sessions)
    
    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = chat_id.replace("@c.us", "")

    try:
        try:
            orders = store.get_all_orders()
            reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
        except Exception:
            reactivated_phones = set()

        status = determine_client_status(phone, norm_phone, reactivated_phones, all_sessions)
        is_sleeping = (status == "sleeping")
        
        if not target_session:
            return {
                "phone": clean_phone,
                "messages": [],
                "ai_paused": False,
                "is_sleeping": True,
                "status": "sleeping",
                "reactivation_message": ""
            }
            
        messages = store.get_session_messages(target_session)
        state = store.get_session_state(target_session)
        ai_paused = (status == "paused") or state.get("ai_paused", False)
        
        return {
            "phone": clean_phone,
            "messages": messages,
            "ai_paused": ai_paused,
            "is_sleeping": is_sleeping,
            "status": status,
            "reactivation_message": state.get("reactivation_message", "")
        }
    except Exception as e:
        logger.error(f"Error reading chat for {phone}: {e}")
        return {
            "phone": clean_phone,
            "messages": [],
            "ai_paused": False,
            "is_sleeping": True,
            "status": "sleeping",
            "reactivation_message": ""
        }


@router.post("/reactivation/chat/{phone}/toggle_ai", dependencies=[Depends(verify_crm_auth)])
async def toggle_ai(phone: str, ai_paused: bool):
    """Включает или выключает ИИ для конкретного клиента во всех его сессиях."""
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
    
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        matching_sessions = [session_id]

    try:
        for target_session in matching_sessions:
            state = store.get_session_state(target_session)
            state["ai_paused"] = ai_paused
            if not ai_paused:
                state["last_paused_notify_time"] = 0.0
            else:
                state["last_paused_notify_time"] = time.time()
            store.save_session_state(target_session, state)
            
            chat_id = target_session.replace("whatsapp_", "")
            clean_phone = chat_id.replace("@c.us", "")
            logger.info(f"AI state for {clean_phone} ({target_session}) set to paused={ai_paused}")

        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, matching_sessions[0], phone, store
            )

            try:
                if ai_paused:
                    notify_text = (
                        f"⚠️ <b>ИИ переведен на паузу из Кабинета мастера!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Контакты:</b> {disp_id}\n\n"
                        f"ℹ️ <i>ИИ-ассистент приостановил автоответы по команде из Кабинета мастера.</i>"
                    )
                    reply_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
                            ]
                        ]
                    }
                    send_telegram_message(
                        chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                        text=notify_text,
                        business_type=b_type,
                        reply_markup=reply_markup
                    )
                else:
                    notify_text = (
                        f"🟢 <b>ИИ успешно включен обратно из Кабинета мастера!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Контакты:</b> {disp_id}\n\n"
                        f"ℹ️ <i>ИИ-ассистент возобновил работу с клиентом.</i>"
                    )
                    send_telegram_message(
                        chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                        text=notify_text,
                        business_type=b_type
                    )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о статусе ИИ в Telegram: {tg_err}")

        return {"status": "success", "ai_paused": ai_paused}
    except Exception as e:
        logger.error(f"Error toggling AI for {phone}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reactivation/chat/{phone}/send", dependencies=[Depends(verify_crm_auth)])
async def send_manual_message(phone: str, req: SendMessageRequest):
    """Отправляет ручное сообщение клиенту в WhatsApp/Telegram/MaxBot и ставит ИИ на паузу."""
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
    target_session = find_target_session(phone, norm_phone, all_sessions)

    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        target_session = session_id
        matching_sessions = [session_id]
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = chat_id.replace("@c.us", "")

    try:
        if target_session.startswith("tg_"):
            from api.telegram import send_telegram_message
            parts = target_session.split("_", 2)
            b_type = parts[1] if len(parts) > 2 else "gladkaya"
            tg_chat = parts[2] if len(parts) > 2 else target_session.replace("tg_", "")
            send_telegram_message(tg_chat, req.text, business_type=b_type)
        elif target_session.startswith("maxbot_"):
            from services.maxbot_service import send_maxbot_message
            parts = target_session.split("_", 2)
            b_type = parts[1] if len(parts) > 2 else "gladkaya"
            max_chat = parts[2] if len(parts) > 2 else target_session.replace("maxbot_", "")
            send_maxbot_message(max_chat, req.text, business_type=b_type)
        else:
            from services.whatsapp_service import send_whatsapp_message
            send_whatsapp_message(chat_id, req.text)
    except Exception as e:
        logger.error(f"Failed to send manual message for {clean_phone}: {e}")
        raise HTTPException(status_code=500, detail="Ошибка при отправке сообщения")

    try:
        messages = store.get_session_messages(target_session)
        messages.append({"role": "assistant", "text": req.text})
        store.save_session_messages(target_session, messages)

        now_ts = time.time()
        for s_id in matching_sessions:
            state = store.get_session_state(s_id)
            state["ai_paused"] = True
            state["session_active"] = True
            state["last_operator_message_time"] = now_ts
            if "reactivation_message" in state:
                state["reactivation_message"] = ""
            store.save_session_state(s_id, state)

        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, target_session, phone, store
            )

            notify_text = (
                f"⚠️ <b>ИИ переведен на паузу (оператор ответил из Кабинета мастера)</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"📞 <b>Контакты:</b> {disp_id}\n"
                f"💬 <b>Отправлено сообщение:</b> \"{req.text}\"\n\n"
                f"ℹ️ <i>ИИ-ассистент приостановил автоответы.</i>"
            )
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
                    ]
                ]
            }
            try:
                send_telegram_message(
                    chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                    text=notify_text,
                    business_type=b_type,
                    reply_markup=reply_markup
                )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о ручном сообщении в Telegram: {tg_err}")

        return {"status": "success", "messages": messages}
    except Exception as e:
        logger.error(f"Failed to save manual message to DB for {clean_phone}: {e}")
        raise HTTPException(status_code=500, detail="Сообщение отправлено, но произошла ошибка при сохранении в базу данных")


@router.post("/reactivation/export", dependencies=[Depends(verify_crm_auth)])
async def export_reactivation_messages(req: ExportRequest):
    """Экспортирует сгенерированные сообщения."""
    clients = load_salon_clients(business_type=req.business_type if hasattr(req, "business_type") else "gladkaya")
    
    export_data = []
    for client in clients:
        phone = client.get("phone", "").strip()
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        
        try:
            state = store.get_session_state(session_id)
            message = state.get("reactivation_message", "")
        except Exception:
            message = ""
            
        if not message:
            message = generate_personalized_message_salon(client, "")
            
        export_data.append({
            "client_name": client.get("name", ""),
            "phone": phone,
            "message": message,
            "balance": client.get("balance", "")
        })
        
    return {
        "format": req.format,
        "messages": export_data,
        "count": len(export_data)
    }


@router.post("/reactivation/record_order", dependencies=[Depends(verify_crm_auth)])
async def record_reactivation_order(req: RecordReactivationOrderRequest):
    """Регистрирует успешный заказ/запись в CRM."""
    normalized_phone = normalize_phone(req.phone)
    mock_order = {
        "business_type": req.business_type,
        "name": req.name,
        "phone": normalized_phone,
        "address": req.address,
        "products": req.products,
        "descr": req.descr,
        "status": "Реактивирован (Запись)"
    }
    order_id = store.add_order(mock_order)
    return {"status": "success", "order_id": order_id}


@router.post("/reactivation/chat/{phone}/reset", dependencies=[Depends(verify_crm_auth)])
async def reset_client_status_and_chat(phone: str):
    """Сбрасывает статус 'записан' и историю переписки клиента для отладки."""
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    
    try:
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                store.delete_orders_by_phone(p)
        
        if hasattr(store, "clear_session_by_phone"):
            store.clear_session_by_phone(clean_phone)
            if norm_phone and norm_phone != clean_phone:
                store.clear_session_by_phone(norm_phone)
            if phone and phone not in (clean_phone, norm_phone):
                store.clear_session_by_phone(phone)
                
        session_ids_to_clear = set([
            session_id,
            f"whatsapp_{phone}@c.us",
            f"whatsapp_{norm_phone}@c.us",
            f"whatsapp_+{norm_phone}@c.us"
        ])
        for s_id in session_ids_to_clear:
            if s_id:
                store.clear_session(s_id)
        
        logger.info(f"Сброшен статус и история для клиента с телефоном {clean_phone} ({session_id})")
        return {"status": "success", "message": "Статус и история переписки успешно сброшены"}
    except Exception as e:
        logger.error(f"Ошибка при сбросе клиента {phone}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/whatsapp/status", dependencies=[Depends(verify_crm_auth)])
async def get_whatsapp_status_endpoint():
    """Возвращает статус подключения WhatsApp Web Моста и QR код для автосканирования."""
    from services.whatsapp_service import get_whatsapp_bridge_status
    return get_whatsapp_bridge_status()


@router.post("/reactivation/launch", dependencies=[Depends(verify_crm_auth)])
async def launch_reactivation_campaign_endpoint(req: LaunchCampaignRequest):
    """Запускает автоматическую рассылку персональных сообщений клиентам в WhatsApp."""
    from services.campaign_manager import launch_campaign_async
    return launch_campaign_async(
        prompt=req.prompt,
        delay_sec=req.delay_sec,
        limit=req.limit,
        target_phones=req.target_phones
    )


@router.get("/reactivation/campaign_status", dependencies=[Depends(verify_crm_auth)])
async def get_campaign_status_endpoint():
    """Возвращает прогресс выполнения активной рассылки и последние логи."""
    from services.campaign_manager import get_campaign_status
    return get_campaign_status()


@router.get("/cosmetics/purchases", dependencies=[Depends(verify_crm_auth)])
async def get_cosmetic_purchases_endpoint(phone: str = None, tenant_id: int = None):
    """Возвращает список покупок косметических средств и статусы напоминаний."""
    try:
        purchases = store.get_all_cosmetic_purchases(client_phone=phone, tenant_id=tenant_id)
        return {"status": "success", "purchases": purchases, "total": len(purchases)}
    except Exception as e:
        logger.error(f"Ошибка при получении покупок косметики: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/cosmetics/purchases", dependencies=[Depends(verify_crm_auth)])
async def add_cosmetic_purchase_endpoint(req: AddCosmeticPurchaseRequest):
    """Добавляет запись о покупке косметики клиентом с расчетом даты напоминания."""
    try:
        purchase_id = store.add_cosmetic_purchase(
            client_name=req.client_name,
            client_phone=req.client_phone,
            product_name=req.product_name,
            product_type=req.product_type,
            purchase_date=req.purchase_date,
            lifecycle_days=req.lifecycle_days,
            notes=req.notes,
            tenant_id=req.tenant_id
        )
        return {"status": "success", "purchase_id": purchase_id, "message": "Покупка успешно зарегистрирована"}
    except Exception as e:
        logger.error(f"Ошибка при добавлении покупки косметики: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/cosmetics/check-reminders", dependencies=[Depends(verify_crm_auth)])
async def check_cosmetic_reminders_endpoint(target_date: str = None):
    """Принудительно запускает проверку и отправку напоминаний о косметике."""
    from services.cosmetic_reminder_service import check_and_send_cosmetic_reminders
    try:
        sent_count = check_and_send_cosmetic_reminders(target_date=target_date)
        return {"status": "success", "sent_count": sent_count, "message": f"Отправлено напоминаний: {sent_count}"}
    except Exception as e:
        logger.error(f"Ошибка при проверке напоминаний о косметике: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/cosmetics/purchases/{purchase_id}", dependencies=[Depends(verify_crm_auth)])
async def delete_cosmetic_purchase_endpoint(purchase_id: int):
    """Удаляет запись о покупке косметики."""
    try:
        success = store.delete_cosmetic_purchase(purchase_id)
        if success:
            return {"status": "success", "message": f"Покупка ID {purchase_id} успешно удалена"}
        else:
            raise HTTPException(status_code=404, detail="Покупка не найдена")
    except Exception as e:
        logger.error(f"Ошибка при удалении покупки ID {purchase_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

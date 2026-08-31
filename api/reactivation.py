import os
import re
import time
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from database import store, get_store
from core.security import verify_crm_auth
from core.phone_utils import normalize_phone, is_valid_phone
from core.fio_utils import extract_first_name

logger = logging.getLogger("ai_admin")
router = APIRouter()


def resolve_business_type(current_user: dict = None, business_type: Optional[str] = None) -> str:
    """
    Определяет изолированный бизнес-контекст:
    - forma: салон красоты и подологии «Форма» Ольги Потаповой
    - it_school: IT-школа KIBERone / Новое поколение
    - gladkaya: косметология ИП Гладкая
    """
    if business_type and business_type not in ("salon", "default", ""):
        b_lower = business_type.lower().strip()
        if b_lower in ("forma", "potapova", "forma_potapova"):
            return "forma"
        elif b_lower in ("it_school", "school", "new_generation", "cyberschool"):
            return "it_school"
        elif b_lower in ("gladkaya", "cosmetology"):
            return "gladkaya"
        return b_lower

    if current_user:
        username = (current_user.get("username") or "").lower()
        user_id = current_user.get("user_id")
        if "potapova" in username or "forma" in username or user_id == 3:
            return "forma"
        elif "school" in username or "generation" in username or user_id == 2:
            return "it_school"
        elif "gladkaya" in username or user_id == 1:
            return "gladkaya"

    return "gladkaya"


class StartReactivationRequest(BaseModel):
    business_type: Optional[str] = None
    segment: str = "all"
    prompt: str = ""
    target_phones: Optional[list] = None


class SendMessageRequest(BaseModel):
    text: str


class ExportRequest(BaseModel):
    format: str = "whatsapp"
    business_type: Optional[str] = None


class RecordReactivationOrderRequest(BaseModel):
    business_type: Optional[str] = None
    name: str
    phone: str
    address: str = ""
    descr: str = ""
    products: list = []


class LaunchCampaignRequest(BaseModel):
    prompt: str = ""
    delay_sec: float = 6.0
    limit: int = 0
    target_phones: list = None
    business_type: Optional[str] = None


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
    """Парсит файлы клиентов из папок 'database/<business_type>/' или загружает из изолированной БД."""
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
        "Комбинированная чистка и всесезонный пилинг BioRePeel",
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


def generate_personalized_message_salon(client: dict, prompt: str = "", business_type: str = "gladkaya") -> str:
    """Генерирует персональное сообщение для рассылки на основе тенанта (Гладкая / Форма / IT-школа)."""
    b_type = (business_type or "gladkaya").lower()
    name = extract_first_name(client.get("name", ""))
    balance = client.get("balance", "Депозит: 0,00 р.")
    last_cream, suggested_cream, last_procedure = get_client_cosmetic_data(client)
    
    prompt_lower = (prompt or "").lower()
    base_greeting = f"Здравствуйте, {name}! 🌸\n\n"
    
    deposit_reminder = ""
    if has_deposit(balance):
        deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"

    # 1. Центр подологии и салон красоты «Форма» Ольги Потаповой
    if b_type in ("forma", "salon", "potapova", "forma_potapova"):
        contact_footer = (
            "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
            "📍 Центр красоты и подологии «Форма» | г. Волгодонск, ул. Молодёжная, 7 и Ленина, 111\n"
            "___\n"
            "Если вы отказываетесь получать сообщения, напишите СТОП"
        )
        
        # Если промпт пустой и у клиента есть готовое персонализированное сообщение из CSV
        if not prompt and client.get("message"):
            return client["message"]

        if "волос" in prompt_lower or "hair" in prompt_lower or "восстановлен" in prompt_lower:
            body = (
                "Августовский БУМ СКИДОК в «Форма»! ❤️🔥\n\n"
                "🍀 Холодное восстановление волос (1 норма) — 3 400 ₽ + в ПОДАРОК ровный срез и кондиционер для волос 250 мл! 💇‍♀️🎁\n\n"
                "Количество мест по акции ограничено. Подберем для вас удобное время?\n\n"
            )
        elif "кегел" in prompt_lower or "трон" in prompt_lower or "кресло" in prompt_lower:
            body = (
                "Специальное предложение от Центра «Форма»! 🪑⚡️\n\n"
                "🍀 10 посещений трона Кегеля (укрепление мышц тазового дна) — всего 13 000 ₽!\n\n"
                "Процедура комфортна, проводится в обычной одежде в филиале на ул. Молодёжная, 7. Забронировать курс?\n\n"
            )
        elif "маникюр" in prompt_lower or "бров" in prompt_lower or "педикюр" in prompt_lower:
            body = (
                "Выгодный комплекс от Центра «Форма»! 💅👁️\n\n"
                "🍀 Маникюр «все включено» + брови «все включено» — всего 1 999 ₽ (ул. Молодёжная, 7)!\n\n"
                "Записать вас на удобный день и время?\n\n"
            )
        elif "крем" in prompt_lower or "cream" in prompt_lower or "косметик" in prompt_lower:
            body = (
                f"Подскажите, пожалуйста, как ваш домашний уход ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
                f"Сейчас в центре «Форма» для домашнего ухода отлично подойдет {suggested_cream}. "
                "Оно идеально дополняет ваш уход и помогает сохранять результат свежей и красивой кожи! ✨\n\n"
            )
        elif "процедур" in prompt_lower or "procedure" in prompt_lower:
            body = (
                f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
                "Чтобы сохранить отличный эффект и здоровье, рекомендуем повторить процедуру!\n\n"
                "В центре «Форма» есть свободные окошки на этой неделе. Подберем для вас время?\n\n"
            )
        else:
            body = (
                "Августовский БУМ СКИДОК И ПОДАРКОВ в «Форма»! ❤️🔥\n\n"
                "🍀 Холодное восстановление волос (1 норма) — 3 400 ₽ + в ПОДАРОК ровный срез и кондиционер 250 мл! 💇‍♀️🎁\n"
                "🍀 10 посещений трона Кегеля — 13 000 ₽! 🪑⚡️\n"
                "🍀 Маникюр «все включено» + брови «все включено» — 1 999 ₽ (ул. Молодёжная, 7)! 💅👁️\n"
                "🍀 Татуировка по себестоимости — от 3 000 ₽! 🎨\n\n"
                "☝🏻 Количество мест ограничено!\n\n"
            )
        return base_greeting + body + deposit_reminder + contact_footer

    # 2. IT-школа
    elif b_type in ("it_school", "school", "new_generation", "cyberschool"):
        contact_footer = (
            "📩 Записаться на бесплатный пробный урок можно прямо в ответном сообщении! 💻\n\n"
            "📍 Международная КиберШкола KIBERone\n"
            "___\n"
            "Если вы отказываетесь получать сообщения, напишите СТОП"
        )
        body = (
            "Приглашаем вашего ребенка на практический мастер-класс по программированию и цифровому творчеству! 🚀\n\n"
            "🍀 Создание первой 3D-игры в Roblox / Minecraft 🎮\n"
            "🍀 Основы искусственного интеллекта и кибербезопасности 🤖\n"
            "🍀 Бесплатный пробный урок для новых учеников! 🎁\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    # 3. Косметолог Татьяна Гладкая (по умолчанию)
    contact_footer = (
        "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
        "📍 ИП Гладкая | Косметология & Уход за кожей\n"
        "___\n"
        "Если вы отказываетесь получать сообщения, напишите СТОП"
    )

    if "крем" in prompt_lower or "cream" in prompt_lower:
        body = (
            f"Подскажите, пожалуйста, как ваш крем ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
            f"Кстати, сейчас для домашнего ухода отлично подойдет наше новое средство — {suggested_cream}. "
            f"Оно идеально дополняет ваш уход и помогает сохранять результат гладкой и свежей кожи! ✨\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    elif "процедур" in prompt_lower or "procedure" in prompt_lower:
        body = (
            f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
            f"Чтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\n"
            f"У Татьяны Гладкой есть свободные окошки на этой неделе. Подберем для вас удобное время?\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    else:
        body = (
            "Специальное предложение от ИП Гладкая! 🔥\n\n"
            "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
            "🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n"
            "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer


def find_matching_sessions(phone: str, normalized_phone: str = "", all_sessions: dict = None, target_store = None, states_cache: dict = None) -> list:
    """
    Находит все идентификаторы сессий (WhatsApp, Telegram и др.), принадлежащие данному клиенту.
    """
    if not phone and not normalized_phone:
        return []
        
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    if all_sessions is None:
        try:
            all_sessions = target_store.get_all_sessions()
        except Exception:
            all_sessions = {}

    if states_cache is None:
        try:
            states_cache = target_store.get_all_session_states()
        except Exception:
            states_cache = {}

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
                state = states_cache.get(s_id) if states_cache is not None else target_store.get_session_state(s_id)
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


def find_target_session(phone: str, normalized_phone: str = "", all_sessions: dict = None, target_store = None, states_cache: dict = None):
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    if all_sessions is None:
        try:
            all_sessions = target_store.get_all_sessions()
        except Exception:
            all_sessions = {}
            
    matching = find_matching_sessions(phone, normalized_phone, all_sessions, target_store=target_store, states_cache=states_cache)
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


def determine_client_status(phone: str, normalized_phone: str, reactivated_phones: set, all_sessions: dict, target_store = None, states_cache: dict = None):
    if target_store is None:
        from database import store as default_store
        target_store = default_store

    norm_phone = normalized_phone or normalize_phone(phone)
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache)
            
    for s_id in matching_sessions:
        state = states_cache.get(s_id) if states_cache is not None else target_store.get_session_state(s_id)
        if state and state.get("ai_paused"):
            return "paused"

    if norm_phone and norm_phone in reactivated_phones:
        return "reactivated"

    if not matching_sessions:
        return "sleeping"
            
    target_session = find_target_session(phone, norm_phone, all_sessions, target_store=target_store, states_cache=states_cache)
    if target_session:
        state = states_cache.get(target_session) if states_cache is not None else target_store.get_session_state(target_session)
        msgs = all_sessions.get(target_session) if all_sessions else None
        messages = msgs if msgs is not None else target_store.get_session_messages(target_session)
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


def get_primary_notify_info(matching_sessions: list, target_session: str, phone: str, target_store = None):
    from services.order_service import format_display_phone, resolve_real_phone
    if target_store is None:
        from database import store as default_store
        target_store = default_store
    
    primary_sid = target_session
    for s in matching_sessions:
        if "@c.us" in s or s.startswith("tg_") or s.startswith("maxbot_"):
            primary_sid = s
            break
            
    state = target_store.get_session_state(primary_sid) if primary_sid else {}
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
            store=target_store
        ) or phone
        disp_id = format_display_phone(real_phone, wa_chat)
        
    return b_type, cb_data, disp_id, client_name


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РЕАКТИВАЦИИ И ЧАТА ОПЕРАТОРА
# --------------------------------------------------------------------------

@router.get("/reactivation/clients")
async def get_reactivation_clients(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список клиентов для текущего мастера (тенанта) с наложением статусов из изолированной БД."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    
    try:
        orders = target_store.get_all_orders()
    except Exception as e:
        logger.error(f"Error fetching orders for {b_type}: {e}")
        orders = []
        
    reactivated_phones = set()
    for o in orders:
        phone = normalize_phone(o.get("phone", ""))
        if phone:
            reactivated_phones.add(phone)
            
    try:
        all_sessions = target_store.get_all_sessions()
        states_cache = target_store.get_all_session_states()
    except Exception as e:
        logger.error(f"Error fetching sessions for {b_type}: {e}")
        all_sessions = {}
        states_cache = {}
        
    for client in clients:
        phone = (client.get("phone") or "").strip()
        if not phone:
            continue
        normalized_phone = normalize_phone(phone)
        client["status"] = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions, target_store=target_store, states_cache=states_cache)
            
    return clients


@router.get("/reactivation/stats")
async def get_reactivation_stats(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Вычисляет динамическую статистику для активного мастера (тенанта)."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    total_clients = len(clients)
    
    clients_with_deposit = 0
    for c in clients:
        balance = c.get("balance", "")
        if has_deposit(balance):
            clients_with_deposit += 1
            
    try:
        orders = target_store.get_all_orders()
        reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
    except Exception:
        reactivated_phones = set()
        
    try:
        all_sessions = target_store.get_all_sessions()
        states_cache = target_store.get_all_session_states()
    except Exception:
        all_sessions = {}
        states_cache = {}
        
    sleeping_count = 0
    active_count = 0
    paused_count = 0
    reactivated_count = 0
    
    for c in clients:
        phone = (c.get("phone") or "").strip()
        normalized_phone = normalize_phone(phone)
        status = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions, target_store=target_store, states_cache=states_cache)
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


@router.post("/reactivation/start")
async def start_reactivation(
    req: StartReactivationRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Генерирует сообщения для всех клиентов тенанта и сохраняет их как черновики в изолированной БД."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    logger.info(f"Запуск генерации сообщений для бизнеса '{b_type}' ('{req.segment}'), промпт: '{req.prompt}'")
    clients = load_salon_clients(business_type=b_type)
    if req.target_phones:
        target_norm = set(normalize_phone(p) for p in req.target_phones if p)
        clients = [c for c in clients if normalize_phone(c.get("phone", "")) in target_norm]
    
    processed_count = 0
    reactivated_clients = []
    
    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
            
        message = generate_personalized_message_salon(client, req.prompt, business_type=b_type)
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        try:
            state = target_store.get_session_state(session_id)
            state["reactivation_message"] = message
            state["business_type"] = b_type
            target_store.save_session_state(session_id, state)
            processed_count += 1
        except Exception as e:
            logger.error(f"Error saving draft message for {phone} ({b_type}): {e}")
            
        prev_serv = client.get("previous_service") or ("Салон «Форма»" if b_type == "forma" else "Консультация косметолога")
        reactivated_clients.append({
            "name": client.get("name", ""),
            "phone": phone,
            "balance": client.get("balance", ""),
            "previous_service": prev_serv,
            "status": "sleeping",
            "generated_message": message
        })
        
    return {
        "status": "success",
        "clients_processed": processed_count,
        "clients": reactivated_clients
    }


@router.get("/reactivation/chat/{phone}")
async def get_reactivation_chat(
    phone: str,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает историю переписки и состояние ИИ для конкретного клиента в изолированной БД."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    target_session = find_target_session(phone, norm_phone, all_sessions, target_store=target_store)
    
    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = chat_id.replace("@c.us", "")

    try:
        try:
            orders = target_store.get_all_orders()
            reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
        except Exception:
            reactivated_phones = set()

        status = determine_client_status(phone, norm_phone, reactivated_phones, all_sessions, target_store=target_store)
        is_sleeping = (status == "sleeping")
        
        if not target_session:
            return {
                "phone": clean_phone,
                "session_id": session_id,
                "business_type": b_type,
                "messages": [],
                "ai_paused": False,
                "is_sleeping": True,
                "status": "sleeping",
                "reactivation_message": ""
            }
            
        messages = target_store.get_session_messages(target_session)
        state = target_store.get_session_state(target_session)
        ai_paused = (status == "paused") or state.get("ai_paused", False)
        
        return {
            "phone": clean_phone,
            "session_id": target_session,
            "business_type": b_type,
            "messages": messages,
            "ai_paused": ai_paused,
            "is_sleeping": is_sleeping,
            "status": status,
            "reactivation_message": state.get("reactivation_message", "")
        }
    except Exception as e:
        logger.error(f"Error reading chat for {phone} ({b_type}): {e}")
        return {
            "phone": clean_phone,
            "session_id": target_session or (session_id if 'session_id' in locals() else f"whatsapp_{clean_phone}@c.us"),
            "business_type": b_type,
            "messages": [],
            "ai_paused": False,
            "is_sleeping": True,
            "status": "sleeping",
            "reactivation_message": ""
        }


@router.post("/reactivation/chat/{phone}/toggle_ai")
async def toggle_ai(
    phone: str,
    ai_paused: bool,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Включает или выключает ИИ для конкретного клиента во всех его сессиях."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        matching_sessions = [session_id]

    try:
        for target_session in matching_sessions:
            state = target_store.get_session_state(target_session)
            state["ai_paused"] = ai_paused
            if not ai_paused:
                state["last_paused_notify_time"] = 0.0
            else:
                state["last_paused_notify_time"] = time.time()
            target_store.save_session_state(target_session, state)
            
            chat_id = target_session.replace("whatsapp_", "")
            clean_phone = chat_id.replace("@c.us", "")
            logger.info(f"AI state for {clean_phone} ({target_session}, {b_type}) set to paused={ai_paused}")

        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_notif_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, matching_sessions[0], phone, target_store=target_store
            )

            try:
                if ai_paused:
                    notify_text = (
                        f"⚠️ <b>ИИ переведен на паузу из Кабинета мастера ({b_type})!</b>\n\n"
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
                        f"🟢 <b>ИИ успешно включен обратно из Кабинета мастера ({b_type})!</b>\n\n"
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
        logger.error(f"Error toggling AI for {phone} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reactivation/chat/{phone}/send")
async def send_manual_message(
    phone: str,
    req: SendMessageRequest,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Отправляет ручное сообщение клиенту в WhatsApp/Telegram/MaxBot и ставит ИИ на паузу."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    target_session = find_target_session(phone, norm_phone, all_sessions, target_store=target_store)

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
            tg_biz = parts[1] if len(parts) > 2 else b_type
            tg_chat = parts[2] if len(parts) > 2 else target_session.replace("tg_", "")
            send_telegram_message(tg_chat, req.text, business_type=tg_biz)
        elif target_session.startswith("maxbot_"):
            from services.maxbot_service import send_maxbot_message
            parts = target_session.split("_", 2)
            max_biz = parts[1] if len(parts) > 2 else b_type
            max_chat = parts[2] if len(parts) > 2 else target_session.replace("maxbot_", "")
            send_maxbot_message(max_chat, req.text, business_type=max_biz)
        else:
            from services.whatsapp_service import send_whatsapp_message
            send_whatsapp_message(chat_id, req.text)
    except Exception as e:
        logger.error(f"Failed to send manual message for {clean_phone} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail="Ошибка при отправке сообщения")

    try:
        messages = target_store.get_session_messages(target_session)
        messages.append({"role": "assistant", "text": req.text})
        target_store.save_session_messages(target_session, messages)

        now_ts = time.time()
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            state["ai_paused"] = True
            state["session_active"] = True
            state["last_operator_message_time"] = now_ts
            if "reactivation_message" in state:
                state["reactivation_message"] = ""
            target_store.save_session_state(s_id, state)

        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_notif_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, target_session, phone, target_store=target_store
            )

            notify_text = (
                f"⚠️ <b>ИИ переведен на паузу (оператор {b_type} ответил из Кабинета мастера)</b>\n\n"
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
        logger.error(f"Failed to save manual message to DB for {clean_phone} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail="Сообщение отправлено, но произошла ошибка при сохранении в базу данных")


@router.post("/reactivation/export")
async def export_reactivation_messages(
    req: ExportRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Экспортирует сгенерированные сообщения для текущего мастера (тенанта)."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    
    export_data = []
    for client in clients:
        phone = client.get("phone", "").strip()
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        
        try:
            state = target_store.get_session_state(session_id)
            message = state.get("reactivation_message", "")
        except Exception:
            message = ""
            
        if not message:
            message = generate_personalized_message_salon(client, "", business_type=b_type)
            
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


@router.post("/reactivation/record_order")
async def record_reactivation_order(
    req: RecordReactivationOrderRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Регистрирует успешный заказ/запись в CRM тенанта."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    normalized_phone = normalize_phone(req.phone)
    mock_order = {
        "business_type": b_type,
        "name": req.name,
        "phone": normalized_phone,
        "address": req.address,
        "products": req.products,
        "descr": req.descr,
        "status": "Реактивирован (Запись)"
    }
    order_id = target_store.add_order(mock_order)
    return {"status": "success", "order_id": order_id}


@router.post("/reactivation/chat/{phone}/reset")
async def reset_client_status_and_chat(
    phone: str,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Сбрасывает статус 'записан' и историю переписки клиента для отладки в изолированной БД."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    
    try:
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
        
        if hasattr(target_store, "clear_session_by_phone"):
            target_store.clear_session_by_phone(clean_phone)
            if norm_phone and norm_phone != clean_phone:
                target_store.clear_session_by_phone(norm_phone)
            if phone and phone not in (clean_phone, norm_phone):
                target_store.clear_session_by_phone(phone)
                
        session_ids_to_clear = set([
            session_id,
            f"whatsapp_{phone}@c.us",
            f"whatsapp_{norm_phone}@c.us",
            f"whatsapp_+{norm_phone}@c.us"
        ])
        for s_id in session_ids_to_clear:
            if s_id:
                target_store.clear_session(s_id)
        
        logger.info(f"Сброшен статус и история для клиента с телефоном {clean_phone} ({session_id}, {b_type})")
        return {"status": "success", "message": "Статус и история переписки успешно сброшены"}
    except Exception as e:
        logger.error(f"Ошибка при сбросе клиента {phone} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/whatsapp/status", dependencies=[Depends(verify_crm_auth)])
async def get_whatsapp_status_endpoint():
    """Возвращает статус подключения WhatsApp Web Моста и QR код для автосканирования."""
    from services.whatsapp_service import get_whatsapp_bridge_status
    return get_whatsapp_bridge_status()


@router.post("/reactivation/launch")
async def launch_reactivation_campaign_endpoint(
    req: LaunchCampaignRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Запускает автоматическую рассылку персональных сообщений клиентам в WhatsApp для тенанта."""
    b_type = resolve_business_type(current_user, req.business_type)
    from services.campaign_manager import launch_campaign_async
    return launch_campaign_async(
        prompt=req.prompt,
        delay_sec=req.delay_sec,
        limit=req.limit,
        target_phones=req.target_phones,
        business_type=b_type
    )


@router.get("/reactivation/campaign_status", dependencies=[Depends(verify_crm_auth)])
async def get_campaign_status_endpoint():
    """Возвращает прогресс выполнения активной рассылки и последние логи."""
    from services.campaign_manager import get_campaign_status
    return get_campaign_status()


@router.get("/cosmetics/purchases")
async def get_cosmetic_purchases_endpoint(
    phone: str = None,
    tenant_id: int = None,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список покупок косметических средств и статусы напоминаний."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    try:
        purchases = target_store.get_all_cosmetic_purchases(client_phone=phone, tenant_id=tenant_id)
        return {"status": "success", "purchases": purchases, "total": len(purchases)}
    except Exception as e:
        logger.error(f"Ошибка при получении покупок косметики ({b_type}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/cosmetics/purchases")
async def add_cosmetic_purchase_endpoint(
    req: AddCosmeticPurchaseRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Добавляет запись о покупке косметики клиентом с расчетом даты напоминания."""
    b_type = resolve_business_type(current_user)
    target_store = get_store(b_type)
    try:
        purchase_id = target_store.add_cosmetic_purchase(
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
        logger.error(f"Ошибка при добавлении покупки косметики ({b_type}): {e}")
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


@router.delete("/cosmetics/purchases/{purchase_id}")
async def delete_cosmetic_purchase_endpoint(
    purchase_id: int,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет запись о покупке косметики."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    try:
        success = target_store.delete_cosmetic_purchase(purchase_id)
        if success:
            return {"status": "success", "message": f"Покупка ID {purchase_id} успешно удалена"}
        else:
            raise HTTPException(status_code=404, detail="Покупка не найдена")
    except Exception as e:
        logger.error(f"Ошибка при удалении покупки ID {purchase_id} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail=str(e))

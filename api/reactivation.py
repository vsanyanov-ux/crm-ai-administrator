import os
import re
import time
import logging
from datetime import datetime, timedelta, date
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
    raw_mode: bool = False
    include_footer: bool = True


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
    raw_mode: bool = False
    include_footer: bool = True


class AIComposeRequest(BaseModel):
    prompt: str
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


class SetClientStatusRequest(BaseModel):
    status: str  # "active", "paused", "reactivated", "sleeping"
    business_type: Optional[str] = None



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


def generate_personalized_message_salon(
    client: dict,
    prompt: str = "",
    business_type: str = "gladkaya",
    raw_mode: bool = False,
    include_footer: bool = True
) -> str:
    """
    Генерирует персональное сообщение для рассылки на основе тенанта (Гладкая / Форма / IT-школа).
    - Если prompt содержит собственный текст пользователя, он используется как шаблон рассылки.
    - Поддерживает переменные: {имя}, {name}, {баланс}, {balance}, {процедура}, {procedure}, {крем}, {cream}.
    - Если переменная {имя} не указана, автоматически адаптирует или добавляет персональное приветствие (если raw_mode=False).
    - Если include_footer=True и raw_mode=False, добавляет контакты салона и подпись со словом СТОП.
    """
    b_type = (business_type or "gladkaya").lower()
    name = extract_first_name(client.get("name", ""))
    balance = client.get("balance", "Депозит: 0,00 р.")
    last_cream, suggested_cream, last_procedure = get_client_cosmetic_data(client)
    prev_service = client.get("previous_service") or last_procedure

    # Контакты тенантов для подвала
    if b_type in ("forma", "salon", "potapova", "forma_potapova"):
        contact_footer = (
            "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
            "📍 Центр красоты и подологии «Форма» | г. Волгодонск, ул. Молодёжная, 7 и Ленина, 111\n"
            "___\n"
            "Если вы отказываетесь получать сообщения, напишите СТОП"
        )
    elif b_type in ("it_school", "school", "new_generation", "cyberschool"):
        contact_footer = (
            "📩 Записаться на бесплатный пробный урок можно прямо в ответном сообщении! 💻\n\n"
            "📍 Международная КиберШкола KIBERone\n"
            "___\n"
            "Если вы отказываетесь получать сообщения, напишите СТОП"
        )
    else:
        contact_footer = (
            "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
            "📍 ИП Гладкая | Косметология & Уход за кожей\n"
            "___\n"
            "Если вы отказываетесь получать сообщения, напишите СТОП"
        )

    user_text = (prompt or "").strip()

    # 1. Если текст пустой, проверяем персональное сообщение из базы/CSV или стандартный шаблон
    if not user_text:
        if client.get("message"):
            return client["message"]

        base_greeting = f"Здравствуйте, {name}! 🌸\n\n" if name else "Здравствуйте! 🌸\n\n"
        deposit_reminder = ""
        if has_deposit(balance):
            deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"

        if b_type in ("forma", "salon", "potapova", "forma_potapova"):
            body = (
                "Сентябрьский сезон обновления в «Форме»! ❤️✨\n\n"
                "🍀 Холодное восстановление волос — 3 400 ₽ + в ПОДАРОК ровный срез и кондиционер 250 мл! 💇‍♀️🎁\n"
                "🍀 Осеннее комбо: Маникюр «все включено» + брови — 1 999 ₽! 💅👁️\n"
                "🍀 Курс из 10 посещений трона Кегеля — 13 000 ₽ (ул. Молодёжная, 7)! 🪑⚡️\n"
                "🍀 Здоровье стоп к осени: комплексный подологический педикюр! 🦶\n\n"
                "☝🏻 Количество свободных окошек ограничено!\n\n"
            )
        elif b_type in ("it_school", "school", "new_generation", "cyberschool"):
            body = (
                "Приглашаем вашего ребенка на практический мастер-класс по программированию и цифровому творчеству! 🚀\n\n"
                "🍀 Создание первой 3D-игры в Roblox / Minecraft 🎮\n"
                "🍀 Основы искусственного интеллекта и кибербезопасности 🤖\n"
                "🍀 Бесплатный пробный урок для новых учеников! 🎁\n\n"
            )
        else:
            body = (
                "Специальное предложение от ИП Гладкая! 🔥\n\n"
                "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
                "🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n"
                "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
            )
        return base_greeting + body + deposit_reminder + contact_footer

    # 2. Legacy поддержка кодовых слов кнопок (если отправлено строго одно из кодовых слов)
    prompt_lower = user_text.lower()
    if prompt_lower in ("promo", "cream", "procedure", "july", "deposit", "discount"):
        base_greeting = f"Здравствуйте, {name}! 🌸\n\n" if name else "Здравствуйте! 🌸\n\n"
        deposit_reminder = ""
        if has_deposit(balance):
            deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"

        if prompt_lower in ("cream", "deposit"):
            body = (
                f"Подскажите, пожалуйста, как ваш крем ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
                f"Кстати, сейчас для домашнего ухода отлично подойдет наше новое средство — {suggested_cream}. "
                f"Оно идеально дополняет ваш уход и помогает сохранять результат гладкой и свежей кожи! ✨\n\n"
            )
        elif prompt_lower in ("procedure", "discount"):
            body = (
                f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
                f"Чтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\n"
                f"У нас есть свободные окошки на этой неделе. Подберем для вас удобное время?\n\n"
            )
        else:
            body = (
                "Специальное предложение! 🔥\n\n"
                "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
                "🍀 Подбор домашнего ухода и консультация в ПОДАРОК! 🎁\n"
                "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
            )
        return base_greeting + body + deposit_reminder + contact_footer

    # 3. Пользовательский текст рассылки (сохраняем и форматируем текст пользователя)
    text = user_text

    # Подстановка переменных
    client_name_val = name if name else ""
    vars_map = {
        "{имя}": client_name_val,
        "{Имя}": client_name_val,
        "{name}": client_name_val,
        "{Name}": client_name_val,
        "{NAME}": client_name_val,
        "{{имя}}": client_name_val,
        "{{name}}": client_name_val,
        "{клиент}": client_name_val or "дорогой клиент",
        "{client}": client_name_val or "клиент",
        "{баланс}": balance,
        "{Баланс}": balance,
        "{balance}": balance,
        "{процедура}": last_procedure or prev_service or "процедура",
        "{procedure}": last_procedure or prev_service or "процедура",
        "{услуга}": last_procedure or prev_service or "процедура",
        "{service}": last_procedure or prev_service or "процедура",
        "{крем}": suggested_cream or last_cream or "домашний уход",
        "{cream}": suggested_cream or last_cream or "домашний уход",
        "{рекомендованный_крем}": suggested_cream or "крем для домашнего ухода",
        "{прошлый_крем}": last_cream or "домашний уход",
        "{last_cream}": last_cream or "домашний уход",
        "{телефон}": client.get("phone", ""),
        "{phone}": client.get("phone", "")
    }

    has_explicit_name = any(tag in user_text for tag in ("{имя}", "{Имя}", "{name}", "{Name}", "{NAME}", "{{имя}}", "{{name}}"))

    for tag, val in vars_map.items():
        if tag in text:
            if tag in ("{имя}", "{Имя}", "{name}", "{Name}", "{NAME}", "{{имя}}", "{{name}}") and not val:
                # Очищаем лишние запятые перед отсутствующим именем
                text = text.replace(f", {tag}", "").replace(f",{tag}", "").replace(f" {tag}", "").replace(tag, "")
            else:
                text = text.replace(tag, str(val))

    # Если включен raw_mode — возвращаем ровно получившийся текст без изменений
    if raw_mode:
        return text.strip()

    # Адаптивное приветствие (если в тексте не было явного тега имени)
    if not has_explicit_name and name:
        greeting_pattern = r'^(здравствуйте|добрый день|добрый вечер|доброе утро|привет|доброго времени суток)[!.,\s]*'
        match = re.match(greeting_pattern, text, flags=re.IGNORECASE)
        if match:
            orig_greet = match.group(1)
            punct = "!" if "!" in match.group(0) else "."
            text = re.sub(greeting_pattern, f"{orig_greet}, {name}{punct} ", text, count=1, flags=re.IGNORECASE)
        elif not text.lower().startswith(("уважаем", "дорог", "здравствуй", "привет", "добр")):
            text = f"Здравствуйте, {name}! 🌸\n\n" + text

    # Напоминание о депозите (если есть депозит и он еще не был упомянут в тексте)
    if has_deposit(balance) and "{баланс}" not in user_text and "{balance}" not in user_text:
        if "баланс" not in text.lower() and "депозит" not in text.lower():
            text += f"\n\n💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰"

    # Добавление подвала контактов (если включено и в тексте еще нет контактов или отписки)
    if include_footer:
        lower_res = text.lower()
        if "стоп" not in lower_res and "записаться" not in lower_res and "📍" not in lower_res:
            text += "\n\n" + contact_footer

    return text.strip()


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


DEFAULT_RETENTION_DAYS = 45
DEFAULT_ACTIVE_WINDOW_DAYS = 30


def get_reactivated_phones(target_store, retention_days: int = DEFAULT_RETENTION_DAYS) -> set:
    """
    Возвращает множество нормализованных номеров телефонов клиентов с актуальными записями.
    Клиент считается 'Записан' (reactivated), если:
    1) Есть будущая запись на прием (booking_date >= сегодня)
    2) Или недавний визит/заказ состоялся не более retention_days назад.
    Если прошло больше retention_days дней (и нет новых записей) — запись считается завершенной,
    а клиент автоматически возвращается в статус 'sleeping' (Спит).
    """
    now_date = datetime.now().date()
    active_phones = set()

    # 1. Проверяем бронирования (bookings)
    try:
        bookings = target_store.get_all_bookings()
    except Exception as e:
        logger.error(f"Error fetching bookings for reactivated phones: {e}")
        bookings = []

    for b in bookings:
        status = str(b.get("status") or "").lower().strip()
        if status in ("cancelled", "canceled", "отменен", "отмена"):
            continue
        phone = normalize_phone(b.get("client_phone") or "")
        if not phone:
            continue

        b_date_str = str(b.get("booking_date") or "").strip()
        is_active = False
        if b_date_str:
            try:
                b_date = datetime.strptime(b_date_str[:10], "%Y-%m-%d").date()
                if b_date >= now_date:
                    is_active = True
                elif (now_date - b_date).days <= retention_days:
                    is_active = True
            except Exception:
                is_active = True
        else:
            created_str = str(b.get("created_at") or "").strip()
            if created_str:
                try:
                    c_date = datetime.strptime(created_str[:10], "%Y-%m-%d").date()
                    if (now_date - c_date).days <= retention_days:
                        is_active = True
                except Exception:
                    is_active = True
            else:
                is_active = True

        if is_active:
            active_phones.add(phone)

    # 2. Проверяем заказы (orders)
    try:
        orders = target_store.get_all_orders()
    except Exception as e:
        logger.error(f"Error fetching orders for reactivated phones: {e}")
        orders = []

    for o in orders:
        status = str(o.get("status") or "").lower().strip()
        if status in ("cancelled", "canceled", "отменен", "отмена"):
            continue
        phone = normalize_phone(o.get("phone") or "")
        if not phone:
            continue

        if phone in active_phones:
            continue

        created_str = str(o.get("created_at") or "").strip()
        is_active = False
        if created_str:
            try:
                c_date = datetime.strptime(created_str[:10], "%Y-%m-%d").date()
                if (now_date - c_date).days <= retention_days:
                    is_active = True
            except Exception:
                is_active = True
        else:
            is_active = True

        if is_active:
            active_phones.add(phone)

    return active_phones


def determine_client_status(
    phone: str,
    normalized_phone: str,
    reactivated_phones: set,
    all_sessions: dict,
    target_store = None,
    states_cache: dict = None,
    active_window_days: int = DEFAULT_ACTIVE_WINDOW_DAYS
):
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
            # Проверяем давность активности диалога
            last_act = (state.get("last_campaign_send") or state.get("updated_at")) if state else None
            if last_act:
                try:
                    if isinstance(last_act, (int, float)):
                        act_dt = datetime.fromtimestamp(last_act).date()
                    else:
                        act_dt = datetime.fromisoformat(str(last_act).replace("Z", "")[:19]).date()
                    if (datetime.now().date() - act_dt).days > active_window_days:
                        return "sleeping"
                except Exception:
                    pass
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
    retention_days: int = Query(DEFAULT_RETENTION_DAYS, ge=1, le=365, description="Период актуальности записи в днях"),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список клиентов для текущего мастера (тенанта) с наложением статусов из изолированной БД с учетом срока давности."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    
    reactivated_phones = get_reactivated_phones(target_store, retention_days=retention_days)
            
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
    retention_days: int = Query(DEFAULT_RETENTION_DAYS, ge=1, le=365, description="Период актуальности записи в днях"),
    current_user: dict = Depends(verify_crm_auth)
):
    """Вычисляет динамическую статистику для активного мастера (тенанта) с учетом срока давности записей."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clients = load_salon_clients(business_type=b_type)
    total_clients = len(clients)
    
    clients_with_deposit = 0
    for c in clients:
        balance = c.get("balance", "")
        if has_deposit(balance):
            clients_with_deposit += 1
            
    reactivated_phones = get_reactivated_phones(target_store, retention_days=retention_days)
        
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
        "roi": roi,
        "retention_days": retention_days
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
            
        message = generate_personalized_message_salon(
            client,
            req.prompt,
            business_type=b_type,
            raw_mode=req.raw_mode,
            include_footer=req.include_footer
        )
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


@router.post("/reactivation/ai_compose")
async def ai_compose_message_endpoint(
    req: AIComposeRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Генерирует продающий текст для рассылки в WhatsApp с помощью нейросети на основе идеи или задачи пользователя."""
    b_type = resolve_business_type(current_user, req.business_type)
    task = (req.prompt or "").strip()
    if not task:
        raise HTTPException(status_code=400, detail="Задача для генерации не указана")
    
    biz_names = {
        "forma": "салона красоты и центра подологии «Форма»",
        "it_school": "детской IT-школы программирования KIBERone",
        "gladkaya": "кабинета косметологии Татьяны Гладкой"
    }
    biz_title = biz_names.get(b_type, "бьюти-салона")

    sys_prompt = (
        f"Ты опытный копирайтер и маркетолог для {biz_title}.\n"
        "Твоя задача — написать короткое, теплое, вовлекающее сообщение для WhatsApp рассылки клиентам по запросу пользователя.\n\n"
        "Правила:\n"
        "1. Обязательно начни с приветствия: 'Здравствуйте, {имя}! 🌸'\n"
        "2. Текст должен быть компактным (3-6 предложений), живым, с уместными эмодзи (2-4 штуки).\n"
        "3. Четко раскрой суть предложения или напоминания из задачи пользователя.\n"
        "4. В конце добавь мягкий призыв к действию (например: 'Подберем для вас удобное время? Записаться можно прямо в ответном сообщении! ☝🏼').\n"
        "5. НЕ придумывай вводных слов вроде 'Вот ваше сообщение:'. Верни ТОЛЬКО готовый текст сообщения."
    )

    try:
        from llm import call_llm
        history = [{"role": "user", "text": f"Составь текст рассылки по задаче: {task}"}]
        llm_resp = call_llm(history, system_prompt=sys_prompt, business_type=b_type)
        composed_text = llm_resp.text.strip()
        if composed_text.startswith('"') and composed_text.endswith('"'):
            composed_text = composed_text[1:-1].strip()
        return {"status": "success", "text": composed_text}
    except Exception as e:
        logger.error(f"Error in ai_compose: {e}")
        fallback_text = (
            f"Здравствуйте, {{имя}}! 🌸\n\n"
            f"У нас отличная новость: {task}!\n\n"
            f"📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼"
        )
        return {"status": "success", "text": fallback_text}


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
        reactivated_phones = get_reactivated_phones(target_store, retention_days=DEFAULT_RETENTION_DAYS)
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

        from services.telegram_service import notify_admins_telegram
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
                notify_admins_telegram(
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
                notify_admins_telegram(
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

        from services.telegram_service import notify_admins_telegram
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
            notify_admins_telegram(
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
    """Сбрасывает статус 'записан' (заказы и брони) и историю переписки клиента для отладки в изолированной БД."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    
    try:
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
                if hasattr(target_store, "delete_bookings_by_phone"):
                    target_store.delete_bookings_by_phone(p)
        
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


@router.post("/reactivation/chat/{phone}/reset_status")
async def reset_client_status_only(
    phone: str,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Сбрасывает статус 'записан' (удаляет заказы и брони) и снимает паузу ИИ, сохраняя историю сообщений клиента."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        matching_sessions = [session_id]

    try:
        # 1. Удаляем заказы и бронирования, снимая статус 'Записан'
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                target_store.delete_orders_by_phone(p)
                if hasattr(target_store, "delete_bookings_by_phone"):
                    target_store.delete_bookings_by_phone(p)

        # 2. Снимаем паузу ИИ во всех сессиях клиента
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            if state and state.get("ai_paused"):
                state["ai_paused"] = False
                state["last_paused_notify_time"] = 0.0
                target_store.save_session_state(s_id, state)

        logger.info(f"Сброшен статус клиента {clean_phone} ({b_type}) без удаления сообщений")
        return {"status": "success", "message": "Статус клиента успешно сброшен (история сохранена)"}
    except Exception as e:
        logger.error(f"Ошибка при сбросе статуса клиента {phone} ({b_type}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reactivation/chat/{phone}/set_status")
async def set_client_status(
    phone: str,
    req: SetClientStatusRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Устанавливает статус клиента вручную: 'active', 'paused', 'reactivated', 'sleeping'."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        matching_sessions = [session_id]

    target_status = (req.status or "").lower().strip()
    try:
        if target_status == "reactivated":
            # Снимаем паузу и создаем запись о реактивации
            for s_id in matching_sessions:
                state = target_store.get_session_state(s_id)
                state["ai_paused"] = False
                target_store.save_session_state(s_id, state)

            client_name = "Клиент"
            clients = load_salon_clients(business_type=b_type)
            for c in clients:
                if normalize_phone(c.get("phone", "")) == norm_phone:
                    client_name = c.get("name", "Клиент")
                    break

            mock_order = {
                "business_type": b_type,
                "name": client_name,
                "phone": norm_phone,
                "address": "",
                "products": [],
                "descr": "Ручная отметка статуса 'Записан'",
                "status": "Реактивирован (Запись)"
            }
            target_store.add_order(mock_order)

        elif target_status == "paused":
            # Удаляем бронирования и ставим ИИ на паузу
            for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
                if p:
                    target_store.delete_orders_by_phone(p)
                    if hasattr(target_store, "delete_bookings_by_phone"):
                        target_store.delete_bookings_by_phone(p)
            for s_id in matching_sessions:
                state = target_store.get_session_state(s_id)
                state["ai_paused"] = True
                state["last_paused_notify_time"] = time.time()
                target_store.save_session_state(s_id, state)

        elif target_status == "active":
            # Удаляем бронирования и снимаем паузу
            for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
                if p:
                    target_store.delete_orders_by_phone(p)
                    if hasattr(target_store, "delete_bookings_by_phone"):
                        target_store.delete_bookings_by_phone(p)
            for s_id in matching_sessions:
                state = target_store.get_session_state(s_id)
                state["ai_paused"] = False
                state["last_paused_notify_time"] = 0.0
                state["updated_at"] = datetime.now().isoformat()
                target_store.save_session_state(s_id, state)

        elif target_status == "sleeping":
            # Удаляем заказы/брони, снимаем паузу и переводим в спящий
            for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
                if p:
                    target_store.delete_orders_by_phone(p)
                    if hasattr(target_store, "delete_bookings_by_phone"):
                        target_store.delete_bookings_by_phone(p)
            for s_id in matching_sessions:
                state = target_store.get_session_state(s_id)
                state["ai_paused"] = False
                state["last_campaign_send"] = 0
                state["updated_at"] = (datetime.now() - timedelta(days=60)).isoformat()
                target_store.save_session_state(s_id, state)

        logger.info(f"Статус клиента {clean_phone} ({b_type}) вручную изменен на '{target_status}'")
        return {"status": "success", "new_status": target_status, "message": f"Статус клиента изменен на '{target_status}'"}
    except Exception as e:
        logger.error(f"Ошибка при установке статуса клиента {phone} ({b_type}): {e}")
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
        business_type=b_type,
        raw_mode=req.raw_mode,
        include_footer=req.include_footer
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


@router.post("/reactivation/chat/{phone}/clear_draft")
async def clear_client_draft(
    phone: str,
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Очищает сохраненный черновик рассылки для конкретного клиента."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    norm_phone = normalize_phone(phone)
    all_sessions = target_store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions, target_store=target_store)
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        matching_sessions = [session_id]

    try:
        for s_id in matching_sessions:
            state = target_store.get_session_state(s_id)
            if "reactivation_message" in state:
                state["reactivation_message"] = ""
                target_store.save_session_state(s_id, state)
        return {"status": "success", "message": "Черновик очищен"}
    except Exception as e:
        logger.error(f"Error clearing draft for {phone}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reactivation/clear_all_drafts")
async def clear_all_drafts_endpoint(
    business_type: Optional[str] = None,
    current_user: dict = Depends(verify_crm_auth)
):
    """Очищает все сохраненные черновики рассылки для текущего тенанта."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    try:
        states = target_store.get_all_session_states()
        cleared_count = 0
        for s_id, state in states.items():
            if state.get("reactivation_message"):
                state["reactivation_message"] = ""
                target_store.save_session_state(s_id, state)
                cleared_count += 1
        return {"status": "success", "cleared_count": cleared_count, "message": f"Очищено {cleared_count} черновиков"}
    except Exception as e:
        logger.error(f"Error clearing all drafts for {b_type}: {e}")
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

import xml.etree.ElementTree as ET
import os
import re
import json
import csv
import logging
import time
import random
import threading

from core.phone_utils import normalize_phone, clean_phones_from_text as clean_phone, is_valid_phone
from core.fio_utils import is_male, MALE_NAMES, MALE_KEYWORDS, extract_first_name

logger = logging.getLogger("ai_admin")

# Состояние активной кампании в памяти
_campaign_state = {
    "is_running": False,
    "total": 0,
    "processed": 0,
    "sent": 0,
    "failed": 0,
    "logs": [],
    "last_updated": 0
}
_campaign_lock = threading.Lock()

def get_campaign_status() -> dict:
    with _campaign_lock:
        return dict(_campaign_state)

def is_out_of_town(row_text: str) -> bool:
    if not row_text:
        return False
    return "иногород" in row_text.lower()

def parse_balance(balance_str: str) -> tuple:
    if not balance_str:
        return None, 0.0, ""
    balance_str_clean = balance_str.replace('\xa0', ' ').strip()
    balance_type = None
    if "депозит" in balance_str_clean.lower():
        balance_type = "Депозит"
    elif "бонус" in balance_str_clean.lower():
        balance_type = "Бонусы"
    if not balance_type:
        return None, 0.0, ""
    match = re.search(r'([\d\s]+,\d{2}|[\d\s]+)\s*р\.', balance_str_clean)
    if match:
        amount_str = match.group(1).replace(' ', '').replace(',', '.')
        try:
            amount = float(amount_str)
            return balance_type, amount, balance_str_clean
        except ValueError:
            pass
    return balance_type, 0.0, balance_str_clean

def _enrich_clients_from_csv(target_biz: str, clients_by_phone: dict, prev_service: str):
    possible_paths = [
        os.path.join("database", target_biz, "clients.csv"),
        os.path.join("database", target_biz, "cleaned_clients_july.csv"),
        os.path.join("database", target_biz, "Клиенты.xls"),
    ]
    csv_path = None
    for p in possible_paths:
        if os.path.exists(p):
            csv_path = p
            break

    if not csv_path:
        biz_dir = os.path.join("database", target_biz)
        if os.path.exists(biz_dir):
            for fname in os.listdir(biz_dir):
                if fname.lower().endswith((".csv", ".xls", ".xlsx")):
                    csv_path = os.path.join(biz_dir, fname)
                    break

    if not csv_path or not os.path.exists(csv_path):
        return

    try:
        raw_lines = None
        try:
            with open(csv_path, mode="r", encoding="utf-8-sig") as f:
                raw_lines = f.read()
        except UnicodeDecodeError:
            with open(csv_path, mode="r", encoding="cp1251") as f:
                raw_lines = f.read()

        import io
        f = io.StringIO(raw_lines)
        delimiter = ";" if ";" in raw_lines[:100] else ","
        reader = csv.DictReader(f, delimiter=delimiter)
        for row in reader:
            clean_row = {k.lstrip('\ufeff').replace('"', '').strip(): v.replace('"', '').strip() for k, v in row.items() if k}
            fio = clean_row.get("ФИО", "") or clean_row.get("Имя", "")
            if not fio:
                continue
            if fio.endswith(" уч"):
                fio = fio[:-3]
            phone = clean_row.get("Телефон", "").strip()
            balance = clean_row.get("Баланс в Клатч", "").strip() or clean_row.get("Баланс", "").strip()
            message_text = clean_row.get("Текст Сообщения", "").strip()
            norm_p = normalize_phone(phone) or phone
            if not norm_p:
                continue

            if norm_p in clients_by_phone:
                if message_text:
                    clients_by_phone[norm_p]["message"] = message_text
                if balance and clients_by_phone[norm_p]["balance"] in ("Депозит: 0,00 р.", "0.00", "", None):
                    clients_by_phone[norm_p]["balance"] = balance
                if not clients_by_phone[norm_p].get("first_name"):
                    clients_by_phone[norm_p]["first_name"] = extract_first_name(fio)
            else:
                clients_by_phone[norm_p] = {
                    "name": fio.strip(),
                    "first_name": extract_first_name(fio),
                    "phone": phone,
                    "balance": balance if balance else "Депозит: 0,00 р.",
                    "previous_service": prev_service,
                    "status": "Спит",
                    "message": message_text
                }
    except Exception as e:
        logger.error(f"Error parsing client CSV {csv_path}: {e}")


STOP_KEYWORDS = ("нет рассыл", "не звонить", "отказ", "стоп")

_OPT_OUT_EXACT = {
    "стоп", "stop", "отписка", "отписаться", "отпишите", "отпишите меня",
    "не пишите", "не пишите мне", "не пиши", "удалите", "удалите номер",
    "хватит", "без рассылок", "отказ от рассылки",
}
_OPT_OUT_PATTERN = re.compile(
    r"^(?:стоп|stop)(?:\s|[!.,:;—-]|$)|"
    r"\b(?:отпишите(?:\s+меня)?|отписаться\s+от\s+рассылк|не\s+пишите(?:\s+мне)?|уберите\s+из\s+рассылк)\b",
    re.IGNORECASE,
)


def is_opt_out_message(text: str) -> bool:
    """Проверяет, является ли входящее сообщение запросом на отписку от рассылок."""
    if not text:
        return False
    cleaned = re.sub(r"[«»\"'`]+", "", text).strip().lower()
    cleaned_no_punct = cleaned.rstrip(".!?,:; ")
    if cleaned_no_punct in _OPT_OUT_EXACT:
        return True
    if len(cleaned) <= 80 and _OPT_OUT_PATTERN.search(cleaned):
        return True
    return False


def _has_stop_keyword(text: str) -> bool:
    lowered = (text or "").lower()
    return any(kw in lowered for kw in STOP_KEYWORDS)


def is_client_opted_out(
    client: dict = None,
    store=None,
    phone: str = "",
    session_state: dict = None,
) -> bool:
    """Проверяет, находится ли клиент в стоп-листе (по заметкам, имени или состоянию сессии)."""
    if session_state and (session_state.get("unsubscribed") or session_state.get("stop_list")):
        return True
    if client and (_has_stop_keyword(client.get("name")) or _has_stop_keyword(client.get("notes"))):
        return True
    if store is not None and phone:
        try:
            db_client = store.get_client_by_phone(phone)
            if db_client and (_has_stop_keyword(db_client.get("name")) or _has_stop_keyword(db_client.get("notes"))):
                return True
        except Exception as e:
            logger.error(f"Error checking opt-out status for {phone}: {e}")
    return False


def mark_client_opted_out(
    store,
    phone: str = "",
    session_id: str = "",
    reason: str = "стоп",
) -> bool:
    """Помечает клиента в стоп-листе: добавляет [стоп] в notes карточки и ставит unsubscribed + ai_paused в сессии."""
    updated = False
    if store is None:
        return False

    if phone:
        try:
            db_client = store.get_client_by_phone(phone)
            if db_client:
                existing_notes = (db_client.get("notes") or "").strip()
                if not _has_stop_keyword(existing_notes):
                    tag = f"[стоп: {reason}]" if reason and reason != "стоп" else "[стоп]"
                    new_notes = f"{existing_notes} {tag}".strip() if existing_notes else tag
                    store.update_client(db_client["id"], notes=new_notes)
                updated = True
        except Exception as e:
            logger.error(f"Error marking client {phone} as opted out in DB: {e}")

    if session_id:
        try:
            state = store.get_session_state(session_id) or {}
            state["unsubscribed"] = True
            state["ai_paused"] = True
            state["opt_out_reason"] = reason
            store.save_session_state(session_id, state)
            updated = True
        except Exception as e:
            logger.error(f"Error marking session {session_id} as opted out: {e}")

    return updated


CAMPAIGN_EXCLUDED_PHONES = {
    "79997776655", "79998880011", "79051239988",
    "79001312983", "79001312984", "79001312985",
    "79001312998", "79001312999", "79001329491",
}


def _filter_campaign_clients(clients_by_phone: dict, business_type: str = "gladkaya") -> list:
    from core.tenant import is_strictly_isolated_tenant
    is_test_tenant = is_strictly_isolated_tenant(business_type)
    filtered_clients = []
    for c in clients_by_phone.values():
        name_lower = (c.get("name") or "").lower().strip()
        norm_p = normalize_phone(c.get("phone", ""))
        if not is_test_tenant:
            if any(kw in name_lower for kw in ("тестовый", "рескедьюл", "лид со звонка")) or name_lower in ("тест", "test"):
                continue
        if is_client_opted_out(client=c):
            continue
        if not norm_p or not is_valid_phone(norm_p, allow_dummy=False) or norm_p in CAMPAIGN_EXCLUDED_PHONES:
            continue
        filtered_clients.append(c)
    return filtered_clients


def load_salon_clients(business_type: str = "gladkaya") -> list:
    """Загружает список клиентов из SQLite БД CRM и объединяет с данными таблиц в database/<business_type>/."""
    from core.tenant import resolve_business_type
    target_biz = resolve_business_type(business_type=business_type)

    prev_service = "Косметология / Уход за кожей"
    if target_biz == "forma":
        prev_service = "Салон красоты / Подология «Форма»"
    elif target_biz == "it_school":
        prev_service = "Программирование / IT-курсы"

    clients_by_phone = {}
    try:
        from database import get_store
        biz_store = get_store(target_biz)
        db_clients = biz_store.get_all_clients()
        for c in db_clients:
            fio = (c.get("name") or "").strip()
            if not fio:
                continue
            if fio.endswith(" уч"):
                fio = fio[:-3]
            phone = str(c.get("phone") or "").strip()
            norm_p = normalize_phone(phone) or phone
            if not norm_p:
                continue
            notes_str = str(c.get("notes") or "").strip()
            clients_by_phone[norm_p] = {
                "name": fio.strip(),
                "first_name": extract_first_name(fio),
                "phone": phone,
                "balance": c.get("balance") or "Депозит: 0,00 р.",
                "previous_service": prev_service,
                "notes": notes_str,
                "status": "Спит",
                "message": ""
            }
    except Exception as e:
        logger.error(f"Error loading clients from DB for '{target_biz}': {e}")

    _enrich_clients_from_csv(target_biz, clients_by_phone, prev_service)
    return _filter_campaign_clients(clients_by_phone, business_type=target_biz)

def generate_personal_message(
    fio: str,
    balance_str: str,
    prompt: str = "",
    client: dict = None,
    business_type: str = "gladkaya",
    raw_mode: bool = False,
    include_footer: bool = True,
    include_name: bool = True
) -> str:
    from api.admin import generate_personalized_message_salon
    c_dict = client.copy() if client else {}
    if fio:
        c_dict["name"] = fio
    if balance_str:
        c_dict["balance"] = balance_str
    return generate_personalized_message_salon(
        c_dict,
        prompt,
        business_type=business_type,
        raw_mode=raw_mode,
        include_footer=include_footer,
        include_name=include_name
    )

def is_client_in_database(phone: str, business_type: str = None) -> bool:
    if not phone:
        return False
    normalized_phone = normalize_phone(phone)
    
    # Определяем, какие клиентские папки проверять
    if business_type:
        businesses = [business_type]
    else:
        db_dir = "database"
        if os.path.exists(db_dir):
            businesses = [d for d in os.listdir(db_dir) if os.path.isdir(os.path.join(db_dir, d))]
        else:
            businesses = ["forma", "gladkaya", "new_generation"]

    for b in businesses:
        clients = load_salon_clients(business_type=b)
        for client in clients:
            client_phone = client.get("phone", "").strip()
            if normalize_phone(client_phone) == normalized_phone:
                return True
    return False

def _run_campaign_thread(
    prompt: str,
    delay_sec: float,
    limit: int,
    target_phones: list = None,
    business_type: str = "gladkaya",
    raw_mode: bool = False,
    include_footer: bool = True,
    include_name: bool = True
):
    from services.whatsapp_service import send_whatsapp_message
    from services.max_personal_service import send_max_personal_message
    from services.maxbot_service import send_maxbot_message
    from core.tenant import get_tenant_primary_channel, resolve_business_type
    from database import get_store

    business_type = resolve_business_type(business_type=business_type)
    primary_channel = get_tenant_primary_channel(business_type)
    target_store = get_store(business_type)
    clients = load_salon_clients(business_type=business_type)
    if target_phones:
        target_norm = set(normalize_phone(p) for p in target_phones if p)
        clients = [c for c in clients if normalize_phone(c.get("phone", "")) in target_norm]

    # Лимит рассылки
    if limit and limit > 0:
        clients = clients[:limit]

    channel_label = (
        "личный MAX" if primary_channel == "max_personal"
        else ("MAX-бот" if primary_channel == "maxbot" else "WhatsApp")
    )
    with _campaign_lock:
        _campaign_state["is_running"] = True
        _campaign_state["total"] = len(clients)
        _campaign_state["processed"] = 0
        _campaign_state["sent"] = 0
        _campaign_state["failed"] = 0
        _campaign_state["logs"] = [f"Запуск рассылки ({channel_label}) по {len(clients)} контактам (задержка {delay_sec}с)..."]

    user_prompt_clean = (prompt or "").strip()

    for idx, client in enumerate(clients, start=1):
        phone = client.get("phone", "").strip()
        name = client.get("name", "Клиент")
        norm_phone = normalize_phone(phone)
        if not norm_phone:
            continue

        if primary_channel == "max_personal":
            chat_id = norm_phone
            session_id = f"max_personal_{norm_phone}"
        elif primary_channel == "maxbot":
            chat_id = norm_phone
            session_id = f"maxbot_{norm_phone}"
        else:
            chat_id = f"{norm_phone}@c.us"
            session_id = f"whatsapp_{chat_id}"

        # Получаем состояние сессии
        try:
            state = target_store.get_session_state(session_id)
        except Exception:
            state = {}

        if state.get("ai_paused") or is_client_opted_out(client=client, store=target_store, phone=norm_phone, session_state=state):
            skip_entry = f"[{idx}/{len(clients)}] Пропуск {name} (+{norm_phone}): на паузе или в стоп-листе."
            logger.info(skip_entry)
            with _campaign_lock:
                _campaign_state["logs"].append(skip_entry)
                _campaign_state["processed"] = idx
                _campaign_state["last_updated"] = time.time()
            continue

        # Если задан текст/промпт в рассылке — форматируем персонально для клиента на его основе
        if user_prompt_clean:
            message = generate_personal_message(
                name,
                client.get("balance", ""),
                prompt=user_prompt_clean,
                client=client,
                business_type=business_type,
                raw_mode=raw_mode,
                include_footer=include_footer,
                include_name=include_name
            )
        else:
            message = state.get("reactivation_message", "")
            if not message:
                message = generate_personal_message(
                    name,
                    client.get("balance", ""),
                    prompt="",
                    client=client,
                    business_type=business_type,
                    raw_mode=raw_mode,
                    include_footer=include_footer,
                    include_name=include_name
                )

        log_entry = f"[{idx}/{len(clients)}] Отправка ({channel_label}) для {name} (+{norm_phone})..."
        logger.info(log_entry)

        with _campaign_lock:
            _campaign_state["logs"].append(log_entry)

        try:
            if primary_channel == "max_personal":
                target_max_chat = str(state.get("max_chat_id") or norm_phone)
                res = send_max_personal_message(target_max_chat, message, phone=norm_phone, business_type=business_type)
                if isinstance(res, dict) and res.get("chatId"):
                    state["max_chat_id"] = str(res["chatId"])
                    state["chat_id"] = str(res["chatId"])
            elif primary_channel == "maxbot":
                target_maxbot_chat = str(state.get("maxbot_chat_id") or state.get("chat_id") or norm_phone)
                res = send_maxbot_message(target_maxbot_chat, message, business_type=business_type)
            else:
                res = send_whatsapp_message(chat_id, message, business_type=business_type)
            
            # Обновляем сессию клиента и сбрасываем устаревшие черновики прошлых записей
            for stale_key in ("checked_date", "checked_time", "booking_time", "crm_order_id", "last_notified_service"):
                state.pop(stale_key, None)
            state["session_active"] = True
            state["ai_paused"] = False # Бот ответит если клиент напишет
            state["last_campaign_send"] = time.time()
            state["reactivation_message"] = message
            state["real_phone"] = norm_phone
            state["phone"] = norm_phone
            state["client_phone"] = norm_phone
            if name and str(name).strip().lower() not in ("клиент", "оператор", "администратор"):
                state["client_name"] = name
            # Сохраняем исходящее сообщение в историю и фиксируем точку отсчёта новой рассылки для LLM
            msgs = target_store.get_session_messages(session_id)
            state["broadcast_reset_index"] = len(msgs)
            target_store.save_session_state(session_id, state)
            msgs.append({"role": "assistant", "text": message})
            target_store.save_session_messages(session_id, msgs)

            with _campaign_lock:
                _campaign_state["sent"] += 1
                _campaign_state["logs"].append(f"Успешно отправлено +{norm_phone}!")

        except Exception as e:
            logger.error(f"Ошибка отправки рассылки клиенту {name} (+{norm_phone}): {e}")
            with _campaign_lock:
                _campaign_state["failed"] += 1
                _campaign_state["logs"].append(f"Ошибка +{norm_phone}: {e}")

        with _campaign_lock:
            _campaign_state["processed"] = idx
            _campaign_state["last_updated"] = time.time()

        # Задержка с рандомизацией
        if idx < len(clients):
            jitter = random.uniform(-0.5, 1.5)
            actual_delay = max(2.0, delay_sec + jitter)
            time.sleep(actual_delay)

    with _campaign_lock:
        _campaign_state["is_running"] = False
        _campaign_state["logs"].append(f"Рассылка завершена! Отправлено: {_campaign_state['sent']}, Ошибок: {_campaign_state['failed']}")

def launch_campaign_async(
    prompt: str = "",
    delay_sec: float = 60.0,
    limit: int = 0,
    target_phones: list = None,
    business_type: str = "gladkaya",
    raw_mode: bool = False,
    include_footer: bool = True,
    include_name: bool = True
) -> dict:
    with _campaign_lock:
        if _campaign_state["is_running"]:
            return {"status": "error", "message": "Рассылка уже выполняется!"}

    t = threading.Thread(
        target=_run_campaign_thread,
        args=(prompt, delay_sec, limit, target_phones, business_type, raw_mode, include_footer, include_name),
        daemon=True
    )
    t.start()
    return {"status": "started", "message": "Рассылка сообщений успешно запущена в фоновом режиме"}
import xml.etree.ElementTree as ET
import os
import re
import json
import csv
import logging
import time
import random
import threading

from services.order_service import normalize_phone

logger = logging.getLogger("ai_admin")

# Список распространенных мужских имен в России для эвристического анализа
MALE_NAMES = {
    'александр', 'алексей', 'анатолий', 'андрей', 'антон', 'аркадий', 'арсений', 'артем', 'артур',
    'борис', 'вадим', 'валерий', 'василий', 'вениамин', 'виктор', 'виталий', 'владимир', 'владислав',
    'всеволод', 'вячеслав', 'георгий', 'герман', 'глеб', 'григорий', 'даниил', 'данила', 'денис',
    'дмитрий', 'евгений', 'егор', 'елисей', 'ефим', 'захар', 'иван', 'игорь', 'илья', 'кирилл',
    'климент', 'константин', 'леонид', 'макар', 'максим', 'марат', 'марк', 'матвей', 'михаил',
    'никита', 'николай', 'олег', 'павел', 'петр', 'роман', 'ростислав', 'руслан', 'рустам',
    'савелий', 'святослав', 'семен', 'сергей', 'станислав', 'степан', 'тарас', 'тимофей', 'тимур',
    'федор', 'феликс', 'филипп', 'харитон', 'эдуард', 'юрий', 'яков', 'ярослав',
    'магомед', 'тохиржон', 'сейарат', 'вилен', 'василий', 'николай', 'руслан', 'алексей'
}

MALE_KEYWORDS = {'муж', 'сын', 'папа', 'отец', 'дедушка'}

JULY_TEMPLATE = """Ах этот ИЮЛЬ❤️🔥 ❤️🔥 ❤️🔥 
⠀
Я, ваш виртуальный помощник Анатолий, спешу порадовать вас 🔥 июльскими скидками и подарками от центра «Форма»🔥 
⠀
{balance_info}
🍀 При Педикюре выбирайте бонус:
   - Кресло Кегеля по специальной цене 999₽ ⚡️
   - Маникюр + покрытие за 999₽ 💅
   *Также можно воспользоваться ОБОИМИ бонусами сразу!

🍀 Забота о близких: приходите вдвоем и получите скидку 15% каждая! 🌸

🍀 Любая услуга в центре — оформление бровей в ПОДАРОК! 🎁

🍀 При чеке от 4000₽ у стилистов — ампульный уход для волос в ПОДАРОК! 💆‍♀️
⠀
☝🏻 Количество мест ограничено.
⠀
📩 Записаться на консультацию или процедуру нужно в ответном сообщении уже сейчас☝🏼 
⠀
Наши адреса
📍 г. Волгодонск, Молодёжная, 7 и Ленина, 111
⠀
📄 Медицинская лицензия ЛО-61-01-008119
___
Если вы отказываетесь получать мои знаки внимания, напишите мне СТОП"""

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

def clean_phone(phone_str: str) -> list:
    if not phone_str:
        return []
    found = re.findall(r'\b\d{10,11}\b', str(phone_str))
    cleaned_list = []
    for rp in found:
        cleaned = rp
        if len(cleaned) == 11 and cleaned.startswith('8'):
            cleaned = '7' + cleaned[1:]
        elif len(cleaned) == 10:
            cleaned = '7' + cleaned
        cleaned_list.append(cleaned)
    return cleaned_list

def is_male(fio: str) -> tuple:
    if not fio:
        return False, "Empty FIO"
    fio_lower = fio.lower()
    words = re.findall(r'\b[а-яё\-]+\b', fio_lower)
    for word in words:
        if (word.endswith('ович') or word.endswith('евич') or (word.endswith('ич') and not word.endswith('ична') and not word.endswith('инична'))):
            return True, f"Отчество '{word}'"
    for word in words:
        if word in MALE_NAMES:
            return True, f"Имя '{word}'"
    for word in words:
        if word in MALE_KEYWORDS:
            return True, f"Ключевое слово '{word}'"
    if " муж " in f" {fio_lower} " or " сын " in f" {fio_lower} ":
        return True, "Приписка о родстве (муж/сын)"
    return False, ""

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

def load_salon_clients(business_type: str = "forma") -> list:
    """Загружает список клиентов из таблицы в директории database/<business_type>/"""
    target_biz = "forma" if business_type in ("salon", "forma") else business_type
    possible_paths = [
        os.path.join("database", target_biz, "cleaned_clients_july.csv"),
        os.path.join("database", target_biz, "Клиенты.xls"),
        os.path.join("Forma Customers DB", "cleaned_clients_july.csv"),
        os.path.join("database", "cleaned_clients_july.csv")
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
        logger.warning(f"Client database file for '{business_type}' not found in database/{target_biz}")
        return []

    clients = []
    try:
        with open(csv_path, mode="r", encoding="utf-8") as f:
            content = f.read(100)
            delimiter = ";" if ";" in content else ","
            f.seek(0)
            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                clean_row = {k.lstrip('\ufeff'): v for k, v in row.items()}
                fio = clean_row.get("ФИО", "") or clean_row.get("Имя", "")
                if not fio:
                    continue
                if fio.endswith(" уч"):
                    fio = fio[:-3]
                phone = clean_row.get("Телефон", "").strip()
                balance = clean_row.get("Баланс в Клатч", "").strip() or clean_row.get("Баланс", "").strip()
                message_text = clean_row.get("Текст Сообщения", "").strip()
                clients.append({
                    "name": fio.strip(),
                    "phone": phone,
                    "balance": balance if balance else "Депозит: 0,00 р.",
                    "previous_service": "Маникюр / Стрижка",
                    "status": "Спит",
                    "message": message_text
                })
    except Exception as e:
        logger.error(f"Error parsing client CSV {csv_path}: {e}")
    return clients

def generate_personal_message(fio: str, balance_str: str) -> str:
    first_name = "клиент"
    if fio:
        parts = [p.strip() for p in re.split(r'[\s,()]+', fio) if p.strip()]
        clean_parts = [p for p in parts if p.lower() not in {'нет', 'рассылке', 'рассылки', 'акция', 'вк', 'новая', 'серебро'}]
        if len(clean_parts) >= 2:
            name_candidate = clean_parts[1]
            if not name_candidate.endswith('а') and not name_candidate.endswith('я') and not name_candidate.endswith('и') and not name_candidate.endswith('на'):
                if clean_parts[0].endswith('а') or clean_parts[0].endswith('я'):
                    first_name = clean_parts[0]
                else:
                    first_name = name_candidate
            else:
                first_name = name_candidate
        elif len(clean_parts) == 1:
            first_name = clean_parts[0]
    first_name = first_name.capitalize()
    balance_type, amount, raw_bal = parse_balance(balance_str)
    balance_info = ""
    if balance_type and amount > 0:
        raw_bal_clean = raw_bal.rstrip('.')
        balance_info = f"💡 Кстати! У вас на балансе есть {raw_bal_clean}. Вы можете полностью или частично оплатить ими процедуры по акции! 🥰\n⠀\n"
    message = JULY_TEMPLATE.format(balance_info=balance_info)
    message = f"Здравствуйте, {first_name}! 🌸\n\n" + message
    return message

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

def _run_campaign_thread(prompt: str, delay_sec: float, limit: int, target_phones: list = None):
    from services.whatsapp_service import send_whatsapp_message
    from database import store

    clients = load_salon_clients()
    if target_phones:
        target_norm = set(normalize_phone(p) for p in target_phones if p)
        clients = [c for c in clients if normalize_phone(c.get("phone", "")) in target_norm]

    if limit and limit > 0:
        clients = clients[:limit]

    with _campaign_lock:
        _campaign_state["is_running"] = True
        _campaign_state["total"] = len(clients)
        _campaign_state["processed"] = 0
        _campaign_state["sent"] = 0
        _campaign_state["failed"] = 0
        _campaign_state["logs"] = [f"Запуск рассылки по {len(clients)} контактам (задержка {delay_sec}с)..."]

    for idx, client in enumerate(clients, start=1):
        phone = client.get("phone", "").strip()
        name = client.get("name", "Клиент")
        norm_phone = normalize_phone(phone)
        if not norm_phone:
            continue

        chat_id = f"{norm_phone}@c.us"
        session_id = f"whatsapp_{chat_id}"

        # Получаем сохраненный черновик или генерируем новый
        try:
            state = store.get_session_state(session_id)
            message = state.get("reactivation_message", "")
        except Exception:
            state = {}
            message = ""

        if not message:
            message = generate_personal_message(name, client.get("balance", ""))

        log_entry = f"[{idx}/{len(clients)}] Отправка для {name} (+{norm_phone})..."
        logger.info(log_entry)

        with _campaign_lock:
            _campaign_state["logs"].append(log_entry)

        try:
            res = send_whatsapp_message(chat_id, message)
            
            # Обновляем сессию клиента
            state["session_active"] = True
            state["ai_paused"] = False # Бот ответит если клиент напишет
            state["last_campaign_send"] = time.time()
            state["reactivation_message"] = message
            store.save_session_state(session_id, state)

            # Сохраняем исходящее сообщение в историю
            msgs = store.get_session_messages(session_id)
            msgs.append({"role": "assistant", "text": message})
            store.save_session_messages(session_id, msgs)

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

def launch_campaign_async(prompt: str = "", delay_sec: float = 60.0, limit: int = 0, target_phones: list = None) -> dict:
    with _campaign_lock:
        if _campaign_state["is_running"]:
            return {"status": "error", "message": "Рассылка уже выполняется!"}

    t = threading.Thread(
        target=_run_campaign_thread,
        args=(prompt, delay_sec, limit, target_phones),
        daemon=True
    )
    t.start()
    return {"status": "started", "message": "Рассылка сообщений успешно запущена в фоновом режиме"}
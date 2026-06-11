import socket
import sys

# Force IPv4 only to prevent connection timeout delays due to IPv6 in YCloud Serverless
original_getaddrinfo = socket.getaddrinfo

def ipv4_only_getaddrinfo(*args, **kwargs):
    args = list(args)
    if len(args) > 2:
        if args[2] == socket.AF_UNSPEC or args[2] == 0:
            args[2] = socket.AF_INET
    elif 'family' in kwargs:
        if kwargs['family'] == socket.AF_UNSPEC or kwargs['family'] == 0:
            kwargs['family'] = socket.AF_INET
    else:
        kwargs['family'] = socket.AF_INET
    return original_getaddrinfo(*args, **kwargs)

socket.getaddrinfo = ipv4_only_getaddrinfo

import os
import uuid
import logging
import requests
import threading
import time
from fastapi import FastAPI, HTTPException, Header, Depends, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv
from datetime import datetime, timedelta
from langfuse_metrics import run_ragas_evaluation

import tempfile
from audio_service import download_file, transcribe_audio

# Загрузка переменных окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Хранилище (SQLite/Redis)
from database import store

# Ключ администрирования
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")

def verify_admin_key(x_admin_api_key: str | None = Header(None)):
    if not ADMIN_API_KEY:
        raise HTTPException(status_code=500, detail="Административный API-ключ не настроен на сервере.")
    if x_admin_api_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Неверный заголовок X-Admin-API-Key.")

import yandex_gpt
logger.info(f"YANDEX_GPT MODULE IMPORTED FROM: {yandex_gpt.__file__}")
from yandex_gpt import call_yandex_gpt, extract_order_json, clean_response_text, trim_history_by_tokens
from frontpad_api import send_to_frontpad
from alfacrm_api import send_to_alfacrm, get_lessons_for_date, create_lesson
from rag_search import get_kb_context



def resolve_date_from_trial_time(trial_time: str, checked_date: str = None) -> str | None:
    """
    Определяет корректную дату (YYYY-MM-DD) для записи в календарь.
    Если checked_date передан, проверяет, что он соответствует дню недели
    из строки trial_time ('четверг в 18:00', 'суббота 12:00' и т.п.).
    Если несоответствие — пересчитывает ближайшую подходящую дату.
    Если в trial_time уже есть YYYY-MM-DD — возвращает его напрямую.
    """
    import re
    from datetime import datetime, timedelta
    
    # Если в строке уже есть ISO-дата — используем её сразу
    m = re.search(r"(\d{4}-\d{2}-\d{2})", trial_time)
    if m:
        return m.group(1)
    
    weekday_map = {
        "понедельник": 0, "вторник": 1, "среда": 2, "среды": 2,
        "четверг": 3, "четверга": 3, "пятница": 4, "пятницу": 4,
        "суббота": 5, "субботу": 5, "суббоы": 5,
        "воскресенье": 6, "воскресенья": 6,
    }
    
    trial_lower = trial_time.lower()
    target_weekday = None
    for word, wd in weekday_map.items():
        if word in trial_lower:
            target_weekday = wd
            break
    
    if target_weekday is None:
        # День недели не распознан — возвращаем checked_date как есть
        return checked_date
    
    # Если есть checked_date — проверяем соответствие
    if checked_date:
        try:
            cd = datetime.strptime(checked_date, "%Y-%m-%d")
            if cd.weekday() == target_weekday:
                logger.info(f"resolve_date: checked_date {checked_date} соответствует дню недели '{trial_time}' — OK")
                return checked_date
            else:
                days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
                logger.warning(
                    f"resolve_date: checked_date {checked_date} ({days_ru[cd.weekday()]}) "
                    f"НЕ соответствует дню из trial_time '{trial_time}' (ожидался {days_ru[target_weekday]}). "
                    f"Пересчитываем дату."
                )
        except Exception:
            pass
    
    # Пересчитываем: ближайший нужный день недели начиная с сегодня
    now = datetime.now()
    days_ahead = (target_weekday - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7  # Если сегодня тот же день — берём следующую неделю
    target_date = now + timedelta(days=days_ahead)
    result = target_date.strftime("%Y-%m-%d")
    days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
    logger.info(f"resolve_date: пересчитана дата {result} ({days_ru[target_weekday]}) для trial_time='{trial_time}'")
    return result

app = FastAPI(title="ИИ-Администратор Мульти-Бизнес")

@app.get("/api/test-telegram")
def test_telegram():
    results = {}
    # Test google.com
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    # Test api.telegram.org
    try:
        res = requests.get("https://api.telegram.org", timeout=2)
        results["telegram"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["telegram"] = {"status": "error", "error": str(e)}
        
    return results

# Настройки API
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
FRONTPAD_API_SECRET = os.getenv("FRONTPAD_API_SECRET", "")

# Настройки Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_BUSINESS_TYPE = os.getenv("TELEGRAM_BOT_BUSINESS_TYPE", "cyberschool")

# Настройки AlfaCRM
ALFACRM_HOSTNAME = os.getenv("ALFACRM_HOSTNAME", "")
ALFACRM_EMAIL = os.getenv("ALFACRM_EMAIL", "")
ALFACRM_API_KEY = os.getenv("ALFACRM_API_KEY", "")
ALFACRM_BRANCH_ID = int(os.getenv("ALFACRM_BRANCH_ID", "1") or "1")

# lead_source_id может быть не указан
lead_source_str = os.getenv("ALFACRM_LEAD_SOURCE_ID", "")
ALFACRM_LEAD_SOURCE_ID = int(lead_source_str) if lead_source_str.strip().isdigit() else None

# Ragas evaluation settings
ENABLE_RAGAS = os.getenv("ENABLE_RAGAS", "False").lower() in ("true", "1", "yes")

# --- CRM Connectors Architecture ---
from abc import ABC, abstractmethod

class BaseCRMConnector(ABC):
    @abstractmethod
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        """Отправляет лид/заказ в CRM и возвращает результат."""
        pass

class FrontpadCRMConnector(BaseCRMConnector):
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        fp_name = ""
        fp_street = ""
        fp_home = ""
        fp_apart = ""
        fp_descr = order_data.get("descr", "")
        
        if business_type == "pizza":
            fp_name = order_data.get("name", "")
            fp_street = order_data.get("street", "")
            fp_home = order_data.get("home", "")
            fp_apart = order_data.get("apart", "")
        elif business_type == "cyberschool":
            fp_name = order_data.get("parent_name", "")
            fp_street = order_data.get("trial_time", "")
            fp_home = order_data.get("child_age", "")
            fp_apart = order_data.get("child_name", "")
        elif business_type == "realty":
            fp_name = order_data.get("client_name", "")
            fp_street = order_data.get("booking_time", "")
            fp_home = order_data.get("property_type", "")
            fp_apart = order_data.get("budget", "")
        elif business_type == "salon":
            fp_name = order_data.get("client_name", "")
            fp_street = order_data.get("booking_time", "")
            fp_home = order_data.get("service", "")
            fp_apart = order_data.get("client_name", "")
            fp_descr = f"Мастер: {order_data.get('master', '')}. {order_data.get('descr', '')}".strip()

        logger.info(f"Сессия {session_id}. Отправка в Frontpad CRM...")
        try:
            res = send_to_frontpad(
                secret=FRONTPAD_API_SECRET,
                phone=order_data.get("phone", ""),
                name=fp_name,
                street=fp_street,
                home=fp_home,
                apart=fp_apart,
                pod=order_data.get("pod", ""),
                et=order_data.get("et", ""),
                descr=fp_descr,
                products=order_data.get("products", [])
            )
            return res
        except Exception as e:
            logger.error(f"Ошибка при вызове Frontpad API: {e}")
            return {"result": "error", "message": str(e)}

class AlfaCRMConnector(BaseCRMConnector):
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        parent_name = order_data.get("parent_name", "")
        if not parent_name:
            parent_name = extra_info.get("first_name", "Родитель") if extra_info else "Родитель"
            
        phone = order_data.get("phone", "")
        child_name = order_data.get("child_name", "")
        child_age = order_data.get("child_age", "")
        trial_time = order_data.get("trial_time", "")
        descr = order_data.get("descr", "")
        
        # Подготовка примечания лида
        note_prefix = "Запись через Telegram-бот." if extra_info and extra_info.get("telegram") else "Запись через сайт."
        note = f"{note_prefix}\nРодитель: {parent_name}\nРебенок: {child_name} ({child_age} лет)\nВремя пробного: {trial_time}"
        if descr:
            note += f"\nПримечания: {descr}"
            
        logger.info(f"Сессия {session_id}. Отправка в AlfaCRM...")
        try:
            crm_result = send_to_alfacrm(
                hostname=ALFACRM_HOSTNAME,
                email=ALFACRM_EMAIL,
                api_key=ALFACRM_API_KEY,
                branch_id=ALFACRM_BRANCH_ID,
                lead_source_id=ALFACRM_LEAD_SOURCE_ID,
                phone=phone,
                name=parent_name,
                note=note
            )
            logger.info(f"Сессия {session_id}. Результат AlfaCRM: {crm_result}")
            
            # Попробуем создать урок (запись в календаре), если лид успешно создан
            if crm_result.get("result") == "success":
                customer_id = None
                if crm_result.get("mock"):
                    customer_id = crm_result.get("customer_id")
                elif crm_result.get("data") and isinstance(crm_result["data"], dict):
                    customer_id = crm_result["data"].get("model", {}).get("id")
                    
                if customer_id:
                    # Определяем ID предмета
                    subject_id = 149  # Дефолт (Робототехника)
                    SUBJECT_MAP = {
                        101: 5,   # Scratch
                        102: 60,  # Minecraft
                        103: 1,   # Робототехника
                        104: 56,  # Python
                        105: 11,  # Создание сайтов
                        106: 4,   # Unity
                    }
                    products = order_data.get("products", [])
                    if products and isinstance(products, list):
                        sku = products[0].get("sku")
                        if sku in SUBJECT_MAP:
                            subject_id = SUBJECT_MAP[sku]
                            
                    # Парсим дату и время
                    import re
                    match_time = re.search(r"(\d{1,2}:\d{2})", trial_time)
                    
                    req_date = None
                    req_time = match_time.group(1) if match_time else None
                    
                    state = store.get_session_state(session_id)
                    raw_checked_date = state.get("checked_date")
                    if not req_time:
                        req_time = state.get("checked_time")
                    
                    # Валидируем/пересчитываем дату с учётом дня недели из trial_time
                    req_date = resolve_date_from_trial_time(trial_time, raw_checked_date)
                    
                    logger.info(
                        f"Сессия {session_id}. trial_time='{trial_time}', "
                        f"raw_checked_date='{raw_checked_date}', resolved req_date='{req_date}', req_time='{req_time}'"
                    )
                        
                    if req_date and req_time:
                        logger.info(f"Сессия {session_id}. Создание урока в календаре для клиента {customer_id}, предмет {subject_id}...")
                        lesson_res = create_lesson(
                            hostname=ALFACRM_HOSTNAME,
                            email=ALFACRM_EMAIL,
                            api_key=ALFACRM_API_KEY,
                            branch_id=ALFACRM_BRANCH_ID,
                            date_str=req_date,
                            time_str=req_time,
                            customer_id=customer_id,
                            subject_id=subject_id,
                            lesson_type_id=3  # Пробный
                        )
                        logger.info(f"Сессия {session_id}. Результат создания урока: {lesson_res}")
                        if lesson_res.get("result") == "success":
                            crm_result["lesson_created"] = True
            return crm_result
        except Exception as e:
            logger.error(f"Ошибка при вызове AlfaCRM API: {e}")
            return {"result": "error", "message": str(e)}

def get_crm_connector(business_type: str) -> BaseCRMConnector:
    if business_type == "cyberschool":
        return AlfaCRMConnector()
    else:
        return FrontpadCRMConnector()



def sanitize_user_input(text: str) -> str:
    """
    Экранирует XML-теги во входящих сообщениях пользователя для предотвращения Prompt Injection.
    """
    if not text:
        return text
    return text.replace("<", "&lt;").replace(">", "&gt;")


def update_session_state(session_id: str, order_data: dict):
    """
    Обновляет накопленные в сессии сущности на основе извлеченного JSON заказа.
    """
    if not order_data:
        return
    try:
        state = store.get_session_state(session_id)
        for k, v in order_data.items():
            if v is not None and v != "":
                state[k] = v
        store.save_session_state(session_id, state)
        logger.info(f"Сессия {session_id}. Обновлен Session State: {state}")
    except Exception as e:
        logger.error(f"Ошибка при обновлении session_state: {e}")


import time
import threading

_slots_cache = {}
_slots_fetching = False
_slots_fetch_lock = threading.Lock()
CACHE_TTL_SECONDS = 300  # 5 минут

def start_background_slots_fetch(dates: list[str]):
    """
    Запускает фоновый поток для обновления кэша слотов,
    если обновление еще не запущено.
    """
    global _slots_fetching
    with _slots_fetch_lock:
        if _slots_fetching:
            return
        _slots_fetching = True
        
    def worker():
        global _slots_fetching
        try:
            logger.info(f"Фоновый поток: Начало обновления слотов для дат {dates}")
            from alfacrm_api import _get_alfacrm_token
            # Прогреваем токен авторизации
            _get_alfacrm_token(ALFACRM_HOSTNAME, ALFACRM_EMAIL, ALFACRM_API_KEY)
            
            for d in dates:
                try:
                    lessons = get_lessons_for_date(
                        hostname=ALFACRM_HOSTNAME,
                        email=ALFACRM_EMAIL,
                        api_key=ALFACRM_API_KEY,
                        branch_id=ALFACRM_BRANCH_ID,
                        date_str=d
                    )
                    slots = get_busy_and_free_slots(lessons, d)
                    _slots_cache[d] = (time.time(), slots)
                    logger.info(f"Фоновый поток: Успешно обновлены слоты для {d}: {slots}")
                except Exception as ex:
                    logger.error(f"Фоновый поток: Ошибка обновления слотов для {d}: {ex}")
        finally:
            with _slots_fetch_lock:
                _slots_fetching = False
                
    t = threading.Thread(target=worker, daemon=True)
    t.start()

def get_free_slots_cached(date_str: str) -> list[str]:
    """
    Возвращает список свободных слотов для даты YYYY-MM-DD из кэша.
    Если кэша нет или он устарел, возвращает текущее значение и запускает фоновое обновление.
    """
    now = time.time()
    if date_str in _slots_cache:
        cached_time, slots = _slots_cache[date_str]
        if now - cached_time < CACHE_TTL_SECONDS:
            return slots
        else:
            # Данные устарели, запускаем фоновый сбор
            start_background_slots_fetch([date_str])
            return slots
    else:
        # Данных нет совсем, запускаем фоновый сбор
        start_background_slots_fetch([date_str])
        return []

def get_multiple_free_slots(dates: list[str]) -> dict[str, list[str]]:
    """
    Получает свободные слоты для нескольких дат мгновенно из кэша (stale-while-revalidate).
    """
    now = time.time()
    needs_update = False
    results = {}
    
    for d in dates:
        if d in _slots_cache:
            cached_time, slots = _slots_cache[d]
            results[d] = slots
            if now - cached_time >= CACHE_TTL_SECONDS:
                needs_update = True
        else:
            results[d] = []
            needs_update = True
            
    if needs_update:
        start_background_slots_fetch(dates)
        
    return results

def get_upcoming_saturday_str(today_dt) -> str:
    """
    Возвращает строку даты YYYY-MM-DD для ближайшей субботы.
    """
    days_ahead = 5 - today_dt.weekday()
    if days_ahead < 0:
        days_ahead += 7
    return (today_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")


# Расписание работы школы:
# Пн–Пт: 09:00–19:00, перерыв 12:00–13:00 → слоты 09:00–18:00 (без 12:00)
# Сб–Вс: 10:00–17:00, перерыв 12:00–13:00 → слоты 10:00–16:00 (без 12:00)
SLOTS_WEEKDAY = ["09:00", "10:00", "11:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00"]
SLOTS_WEEKEND = ["10:00", "11:00", "13:00", "14:00", "15:00", "16:00"]
MAX_CONCURRENT_LESSONS = int(os.getenv("MAX_CONCURRENT_LESSONS", "1") or "1")


def get_slots_for_date(date_str: str) -> list[str]:
    """
    Возвращает список допустимых временных слотов для указанной даты (YYYY-MM-DD)
    в соответствии с режимом работы школы.
    """
    try:
        from datetime import datetime
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        if dt.weekday() < 5:  # Пн=0 … Пт=4
            return SLOTS_WEEKDAY
        else:                  # Сб=5, Вс=6
            return SLOTS_WEEKEND
    except Exception:
        return SLOTS_WEEKDAY  # фолбек на будни


def get_busy_and_free_slots(lessons: list, date_str: str = "") -> list[str]:
    """
    Анализирует список занятий из AlfaCRM за день и возвращает список свободных слотов.
    Временные интервалы занятий проверяются на пересечение с нашими слотами.
    """
    slots = get_slots_for_date(date_str) if date_str else SLOTS_WEEKDAY
    free_slots = []
    for slot in slots:
        # Предполагаем длительность урока 60 минут
        slot_start = slot
        try:
            h, m = map(int, slot.split(":"))
            slot_end = f"{h+1:02d}:{m:02d}"
        except Exception:
            slot_end = slot
            
        count = 0
        for lesson in lessons:
            time_from_raw = lesson.get("time_from", "")
            time_to_raw = lesson.get("time_to", "")
            if not time_from_raw or not time_to_raw:
                continue
                
            # Извлекаем чистое время HH:MM (убираем дату, если она присутствует)
            t_from = ":".join(time_from_raw.split()[-1].split(":")[:2])
            t_to = ":".join(time_to_raw.split()[-1].split(":")[:2])
            
            # Проверяем пересечение интервалов:
            # t_from < slot_end AND slot_start < t_to
            if t_from < slot_end and slot_start < t_to:
                count += 1
                
        if count < MAX_CONCURRENT_LESSONS:
            free_slots.append(slot)
            
    return free_slots


def check_and_process_slot_request(session_id: str, ai_raw_reply: str, business_type: str, trace_id: str = None, additional_context: str = None) -> str:
    """
    Проверяет, содержит ли ответ ИИ запрос на проверку слота [CHECK_SLOT].
    Если содержит, запрашивает расписание из AlfaCRM, добавляет системное уведомление в историю
    и делает повторный запрос к YandexGPT, возвращая новый ответ.
    В противном случае возвращает исходный ответ, добавив его в историю.
    """
    import re
    import json
    
    # Загружаем историю сообщений из базы данных
    messages = store.get_session_messages(session_id)
    
    match_slot = re.search(r"\[CHECK_SLOT\](.*?)\[/CHECK_SLOT\]", ai_raw_reply, re.DOTALL | re.IGNORECASE)
    if match_slot and business_type == "cyberschool":
        try:
            slot_info = json.loads(match_slot.group(1).strip())
            req_date = slot_info.get("date")  # YYYY-MM-DD
            req_time = slot_info.get("time")  # HH:MM
            
            lessons = get_lessons_for_date(
                hostname=ALFACRM_HOSTNAME,
                email=ALFACRM_EMAIL,
                api_key=ALFACRM_API_KEY,
                branch_id=ALFACRM_BRANCH_ID,
                date_str=req_date  # Используем YYYY-MM-DD напрямую, так как AlfaCRM API ожидает именно его
            )
            
            # Нормализуем запрашиваемое время и рассчитываем его конец (60 минут)
            req_time_norm = req_time.strip()
            if len(req_time_norm) == 4 and req_time_norm[1] == ':':
                req_time_norm = "0" + req_time_norm
                
            try:
                h, m = map(int, req_time_norm.split(":"))
                req_end = f"{h+1:02d}:{m:02d}"
            except Exception:
                req_end = req_time_norm
                
            # Подсчитываем пересечения с уроками
            count = 0
            for lesson in lessons:
                time_from_raw = lesson.get("time_from", "")
                time_to_raw = lesson.get("time_to", "")
                if not time_from_raw or not time_to_raw:
                    continue
                t_from = ":".join(time_from_raw.split()[-1].split(":")[:2])
                t_to = ":".join(time_to_raw.split()[-1].split(":")[:2])
                
                # Пересекаются ли?
                if t_from < req_end and req_time_norm < t_to:
                    count += 1
                    
            is_free = count < MAX_CONCURRENT_LESSONS
            free_slots = get_busy_and_free_slots(lessons, req_date)
            
            if is_free:
                system_feedback = f"<system_feedback>Результат проверки расписания: выбранное время {req_time} на дату {req_date} свободно. Пожалуйста, сообщи об этом клиенту и предложи продолжить запись.</system_feedback>"
                try:
                    state = store.get_session_state(session_id)
                    state["checked_date"] = req_date
                    state["checked_time"] = req_time
                    store.save_session_state(session_id, state)
                except Exception as se:
                    logger.error(f"Ошибка сохранения проверенного слота в session_state: {se}")
            else:
                alternatives = ", ".join(free_slots) if free_slots else "нет свободных окон"
                system_feedback = f"<system_feedback>Результат проверки расписания: выбранное время {req_time} на дату {req_date} уже занято. Свободные слоты в этот день: {alternatives}. Пожалуйста, сообщи об этом клиенту и предложи выбрать из свободных окон.</system_feedback>"
                try:
                    state = store.get_session_state(session_id)
                    state.pop("checked_date", None)
                    state.pop("checked_time", None)
                    store.save_session_state(session_id, state)
                except Exception as se:
                    logger.error(f"Ошибка сброса проверенного слота в session_state: {se}")
            
            # Очищаем исходный ответ от тега CHECK_SLOT перед записью в историю
            cleaned_raw = re.sub(r"\[CHECK_SLOT\].*?\[/CHECK_SLOT\]", "", ai_raw_reply, flags=re.DOTALL | re.IGNORECASE).strip()
            if not cleaned_raw:
                cleaned_raw = "Минутку, сейчас проверю расписание..."
            
            # Записываем очищенный ответ ассистента в историю
            messages.append({"role": "assistant", "text": cleaned_raw})
            # Записываем системный ответ в историю
            messages.append({"role": "user", "text": system_feedback})
            
            logger.info(f"Сессия {session_id}. CHECK_SLOT перехвачен. Повторный запрос к YandexGPT с результатами расписания.")
            history = trim_history_by_tokens(messages)
            new_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия {session_id}. Повторный ответ ИИ после CHECK_SLOT: {new_reply}")
            
            # Записываем новый ответ ассистента в историю
            messages.append({"role": "assistant", "text": new_reply})
            store.save_session_messages(session_id, messages)
            return new_reply
            
        except Exception as e:
            logger.exception("Ошибка при обработке CHECK_SLOT")
            
    # Если проверки слота не было или произошла ошибка, просто сохраняем исходный ответ
    messages.append({"role": "assistant", "text": ai_raw_reply})
    store.save_session_messages(session_id, messages)
    return ai_raw_reply


def check_booking_slot_availability(session_id: str, order_data: dict, business_type: str) -> tuple[bool, str | None]:
    """
    Проверяет, свободно ли время в заказе/записи перед окончательным оформлением.
    Возвращает (is_free, system_feedback_if_busy).
    """
    if business_type != "cyberschool" or not order_data:
        return True, None
        
    trial_time = order_data.get("trial_time", "")
    if not trial_time:
        return True, None
        
    import re
    # Извлекаем время HH:MM из trial_time
    match_time = re.search(r"(\d{1,2}:\d{2})", trial_time)
    req_time = match_time.group(1) if match_time else None
    
    # Для даты используем validate/пересчёт через resolve_date_from_trial_time
    state = store.get_session_state(session_id)
    raw_checked_date = state.get("checked_date")
    if not req_time:
        req_time = state.get("checked_time")
    
    req_date = resolve_date_from_trial_time(trial_time, raw_checked_date)
        
    if not req_date or not req_time:
        logger.warning(f"check_booking_slot_availability: не удалось определить дату/время для trial_time='{trial_time}'")
        return True, None
    
    # Нормализуем к "HH:MM" и рассчитываем конец слота (60 мин)
    req_time_norm = req_time.strip()
    if len(req_time_norm) == 4 and req_time_norm[1] == ':':
        req_time_norm = "0" + req_time_norm
        
    try:
        h, m = map(int, req_time_norm.split(":"))
        req_end = f"{h+1:02d}:{m:02d}"
    except Exception:
        req_end = req_time_norm
        
    logger.info(
        f"check_booking_slot_availability: trial_time='{trial_time}', "
        f"req_date={req_date}, req_time={req_time_norm}, req_end={req_end}"
    )
        
    try:
        lessons = get_lessons_for_date(
            hostname=ALFACRM_HOSTNAME,
            email=ALFACRM_EMAIL,
            api_key=ALFACRM_API_KEY,
            branch_id=ALFACRM_BRANCH_ID,
            date_str=req_date
        )
        
        count = 0
        for lesson in lessons:
            time_from_raw = lesson.get("time_from", "")
            time_to_raw = lesson.get("time_to", "")
            if not time_from_raw or not time_to_raw:
                continue
            t_from = ":".join(time_from_raw.split()[-1].split(":")[:2])
            t_to = ":".join(time_to_raw.split()[-1].split(":")[:2])
            
            overlaps = t_from < req_end and req_time_norm < t_to
            logger.info(
                f"  lesson t_from={t_from} t_to={t_to} | "
                f"req={req_time_norm}-{req_end} | overlaps={overlaps}"
            )
            if overlaps:
                count += 1
                
        is_free = count < MAX_CONCURRENT_LESSONS
        logger.info(f"check_booking_slot_availability: count={count}, MAX={MAX_CONCURRENT_LESSONS}, is_free={is_free}")
        
        if is_free:
            return True, None
        else:
            free_slots = get_busy_and_free_slots(lessons, req_date)
            alternatives = ", ".join(free_slots) if free_slots else "нет свободных окон"
            system_feedback = (
                f"<system_feedback>Результат проверки расписания: выбранное время {req_time_norm} "
                f"на дату {req_date} уже занято. Свободные слоты в этот день: {alternatives}. "
                f"Пожалуйста, сообщи об этом клиенту и предложи выбрать из свободных окон.</system_feedback>"
            )
            return False, system_feedback
            
    except Exception as e:
        logger.exception("Ошибка проверки занятости времени при бронировании")
        return True, None

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    business_type: str = "pizza"
    cart: list | None = None # list of {"sku": int, "kol": int, "name": str}

class ResetRequest(BaseModel):
    session_id: str

@app.get("/api/orders")
async def get_orders():
    return store.get_all_orders()

@app.get("/api/debug/sessions", dependencies=[Depends(verify_admin_key)])
async def debug_sessions():
    return store.get_all_sessions()

@app.post("/api/orders/clear", dependencies=[Depends(verify_admin_key)])
async def clear_orders():
    store.clear_orders()
    logger.info("База заказов FrontPad очищена.")
    return {"status": "success"}


def validate_order_data(order_data: dict, business_type: str) -> tuple[bool, str]:
    """
    Проверяет корректность собранных данных заказа/записи перед отправкой во Frontpad/CRM.
    """
    if not order_data:
        return False, "Данные отсутствуют."
    
    # Извлечение имени в зависимости от бизнеса
    if business_type == "pizza":
        name = str(order_data.get("name", "")).strip()
    elif business_type == "cyberschool":
        name = str(order_data.get("parent_name", "")).strip()
    elif business_type in ("realty", "salon"):
        name = str(order_data.get("client_name", "")).strip()
    else:
        name = ""

    if not name or len(name) < 2:
        return False, "Имя контакта отсутствует или слишком короткое."
    
    phone = str(order_data.get("phone", ""))
    phone_digits = "".join([c for c in phone if c.isdigit()])
    if len(phone_digits) < 10:
        return False, "Номер телефона отсутствует или введен некорректно (нужно хотя бы 10 цифр)."
        
    if business_type == "pizza":
        street = str(order_data.get("street", "")).strip()
        home = str(order_data.get("home", "")).strip()
        if not street or len(street) < 2:
            return False, "Название улицы отсутствует или слишком короткое."
        if not home:
            return False, "Номер дома отсутствует."
            
    elif business_type == "cyberschool":
        trial_time = str(order_data.get("trial_time", "")).strip()
        child_age = str(order_data.get("child_age", "")).strip()
        child_name = str(order_data.get("child_name", "")).strip()
        if not trial_time or len(trial_time) < 3:
            return False, "Желаемое время пробного урока отсутствует или введено неполно."
        if not child_name or len(child_name) < 2:
            return False, "Имя ребенка отсутствует или слишком короткое."
        if not child_age:
            return False, "Возраст ребенка отсутствует."
        try:
            age_val = int(child_age)
            if age_val < 5 or age_val > 18:
                return False, "Возраст ребенка должен быть в диапазоне от 5 до 18 лет."
        except ValueError:
            return False, "Возраст ребенка должен быть числом."
            
    elif business_type == "realty":
        booking_time = str(order_data.get("booking_time", "")).strip()
        property_type = str(order_data.get("property_type", "")).strip()
        if not booking_time or len(booking_time) < 3:
            return False, "Время встречи или просмотра недвижимости отсутствует или указано нечетко."
        if not property_type or len(property_type) < 3:
            return False, "Выбранный объект или услуга отсутствует."
            
    elif business_type == "salon":
        booking_time = str(order_data.get("booking_time", "")).strip()
        service = str(order_data.get("service", "")).strip()
        if not booking_time or len(booking_time) < 3:
            return False, "Время бронирования отсутствует или указано нечетко."
        if not service or len(service) < 3:
            return False, "Название бьюти-услуги отсутствует."
            
    return True, "OK"

def normalize_order_keys(order_data: dict, business_type: str) -> dict:
    """
    Автоматически переводит старые/альтернативные ключи JSON в новые семантические
    для обеспечения отказоустойчивости в случае неточностей модели ИИ.
    """
    if not order_data:
        return order_data
    
    if business_type == "cyberschool":
        if "name" in order_data and "parent_name" not in order_data:
            order_data["parent_name"] = order_data["name"]
        if "street" in order_data and "trial_time" not in order_data:
            order_data["trial_time"] = order_data["street"]
        if "home" in order_data and "child_age" not in order_data:
            order_data["child_age"] = order_data["home"]
        if "apart" in order_data and "child_name" not in order_data:
            order_data["child_name"] = order_data["apart"]
            
    elif business_type == "realty":
        if "name" in order_data and "client_name" not in order_data:
            order_data["client_name"] = order_data["name"]
        if "street" in order_data and "booking_time" not in order_data:
            order_data["booking_time"] = order_data["street"]
        if "home" in order_data and "property_type" not in order_data:
            order_data["property_type"] = order_data["home"]
        if "apart" in order_data and "budget" not in order_data:
            order_data["budget"] = order_data["apart"]
            
    elif business_type == "salon":
        if "name" in order_data and "client_name" not in order_data:
            order_data["client_name"] = order_data["name"]
        if "street" in order_data and "booking_time" not in order_data:
            order_data["booking_time"] = order_data["street"]
        if "home" in order_data and "service" not in order_data:
            order_data["service"] = order_data["home"]
            
    return order_data

@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest, background_tasks: BackgroundTasks):
    session_id = request.session_id
    business_type = request.business_type

    if not session_id:
        session_id = str(uuid.uuid4())
        
    trace_id = uuid.uuid4().hex
    
    # Подготавливаем проактивный контекст свободных слотов AlfaCRM для cyberschool
    additional_context = None
    if business_type == "cyberschool":
        try:
            today_dt = datetime.now()
            today_str = today_dt.strftime("%Y-%m-%d")
            tomorrow_str = (today_dt + timedelta(days=1)).strftime("%Y-%m-%d")
            
            dates_to_fetch = [today_str, tomorrow_str]
            has_saturday = today_dt.weekday() not in (4, 5)
            sat_str = None
            if has_saturday:
                sat_str = get_upcoming_saturday_str(today_dt)
                dates_to_fetch.append(sat_str)
                
            # Запрашиваем слоты параллельно
            slots_map = get_multiple_free_slots(dates_to_fetch)
            
            slots_today = slots_map.get(today_str, [])
            slots_tomorrow = slots_map.get(tomorrow_str, [])
            
            lines = [
                f"- Сегодня ({today_str}): {', '.join(slots_today) if slots_today else 'нет свободных окон'}",
                f"- Завтра ({tomorrow_str}): {', '.join(slots_tomorrow) if slots_tomorrow else 'нет свободных окон'}"
            ]
            
            if has_saturday and sat_str:
                slots_sat = slots_map.get(sat_str, [])
                lines.append(f"- Суббота ({sat_str}): {', '.join(slots_sat) if slots_sat else 'нет свободных окон'}")
                
            additional_context = (
                "### [АКТУАЛЬНОЕ РАСПИСАНИЕ СВОБОДНЫХ СЛОТОВ]\n"
                + "\n".join(lines) +
                "\n(Если клиент спрашивает о свободных часах/слотах, обязательно предлагай ему время из этого списка!)"
            )
        except Exception as e:
            logger.error(f"Ошибка при вычислении проактивного расписания: {e}")

    # Подмешиваем контекст из базы знаний
    if business_type == "cyberschool" and request.message:
        try:
            kb_context = get_kb_context(request.message)
            if kb_context:
                if additional_context:
                    additional_context += "\n\n" + kb_context
                else:
                    additional_context = kb_context
                logger.info(f"Сессия {session_id}. Добавлен контекст базы знаний в additional_context.")
        except Exception as kb_err:
            logger.error(f"Ошибка при поиске в базе знаний: {kb_err}")

    session_messages = store.get_session_messages(session_id)

    
    # Специфический лог сброса/инициализации для разных бизнесов
    if not session_messages or request.message == "Инициализация чата с корзиной":
        session_messages = []
        if request.cart:
            cart_items_desc = ", ".join([f"{item.get('name')} (SKU: {item.get('sku')}) — {item.get('kol')} шт." for item in request.cart])
            
            if business_type == "pizza":
                prompt_init = f"<system_feedback>Я уже добавил в корзину на сайте следующие товары: {cart_items_desc}. Поприветствуй меня, назови товары из моей корзины и помоги быстро оформить доставку, предложив соус или напиток</system_feedback>"
            elif business_type == "cyberschool":
                prompt_init = f"<system_feedback>Я интересуюсь следующими курсами: {cart_items_desc}. Поприветствуй меня, назови эти направления и предложи записать ребенка на бесплатное пробное занятие, спросив имя ребенка, возраст и удобное время</system_feedback>"
            elif business_type == "realty":
                prompt_init = f"<system_feedback>Я хочу записаться на просмотр или консультацию по объектам: {cart_items_desc}. Поприветствуй меня, назови выбранные объекты/услуги и спроси о моих предпочтениях и бюджете, а также когда мне будет удобно встретиться или прийти на просмотр</system_feedback>"
            else: # salon
                prompt_init = f"<system_feedback>Я хочу записаться на процедуры: {cart_items_desc}. Поприветствуй меня, подтверди выбранные процедуры и спроси, к какому мастеру я хочу записаться, а также желаемые дату и время</system_feedback>"
                
            session_messages.append({
                "role": "user", 
                "text": prompt_init
            })
        
    if request.message and (not request.cart or len(session_messages) > 1 or request.message != "Инициализация чата с корзиной"):
        session_messages.append({"role": "user", "text": sanitize_user_input(request.message)})

    # Сохраняем перед вызовом ИИ
    store.save_session_messages(session_id, session_messages)

    history = trim_history_by_tokens(session_messages)
    
    logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Запрос к ИИ: {request.message}")
    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
    logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Ответ ИИ: {ai_raw_reply}")
    
    ai_raw_reply = check_and_process_slot_request(session_id, ai_raw_reply, business_type, trace_id=trace_id, additional_context=additional_context)
    
    session_messages = store.get_session_messages(session_id)
    
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    if order_data:
        update_session_state(session_id, order_data)
    
    # Дополнительная проверка на занятость слота в полученном ORDER_JSON
    if order_data and business_type == "cyberschool":
        import re
        is_free, system_feedback = check_booking_slot_availability(session_id, order_data, business_type)
        if not is_free:
            logger.warning(f"Сессия {session_id}. Попытка записаться на занятое время. Блокируем.")
            # Очищаем тег ORDER_JSON из исходного ответа
            cleaned_raw = re.sub(r"\[ORDER_JSON\].*?\[/ORDER_JSON\]", "", ai_raw_reply, flags=re.DOTALL | re.IGNORECASE).strip()
            if not cleaned_raw:
                cleaned_raw = "Минутку, сейчас проверю расписание..."
            
            # Записываем очищенный ответ ассистента в историю
            if session_messages:
                session_messages[-1] = {"role": "assistant", "text": cleaned_raw}
            else:
                session_messages.append({"role": "assistant", "text": cleaned_raw})
            session_messages.append({"role": "user", "text": system_feedback})
            
            # Запрашиваем YandexGPT заново
            history = trim_history_by_tokens(session_messages)
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия {session_id}. Повторный ответ ИИ после блокировки занятого слота: {ai_raw_reply}")
            
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            # Переопределяем order_data и cleaned_reply из нового ответа
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)
            cleaned_reply = clean_response_text(ai_raw_reply)
        else:
            cleaned_reply = clean_response_text(ai_raw_reply)
    else:
        cleaned_reply = clean_response_text(ai_raw_reply)
    
    # Валидация на основе текущего типа бизнеса
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if not is_valid:
            logger.warning(f"Сессия {session_id}. Валидация для {business_type} провалена: {err_msg}")
            if session_messages:
                session_messages[-1]["text"] = cleaned_reply if cleaned_reply.strip() else "..."
            session_messages.append({
                "role": "user", 
                "text": f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>"
            })
            
            logger.info(f"Сессия {session_id}. Повторный запрос к YandexGPT для уточнения данных.")
            history = trim_history_by_tokens(session_messages)
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия {session_id}. Повторный ответ ИИ: {ai_raw_reply}")
            
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)
            cleaned_reply = clean_response_text(ai_raw_reply)
            
    order_created = False
    crm_result = None
    
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if is_valid:
            logger.info(f"Сессия {session_id}. Обнаружен корректный JSON заказа/записи: {order_data}")
            
            # Отправляем в CRM через соответствующий коннектор
            connector = get_crm_connector(business_type)
            crm_result = connector.send_lead(order_data, business_type, session_id)
            
            # Форматируем адрес/детали в зависимости от сферы для локального эмулятора
            fp_descr = order_data.get("descr", "")
            if business_type == "pizza":
                formatted_address = f"ул. {order_data.get('street', '')}, д. {order_data.get('home', '')}, кв. {order_data.get('apart', '')}"
                status_text = "Новый (передан на кухню)"
                customer_name = order_data.get("name", "Клиент")
            elif business_type == "cyberschool":
                formatted_address = f"Ребенок: {order_data.get('child_name', '')} ({order_data.get('child_age', '')} лет) | Время: {order_data.get('trial_time', '')}"
                status_text = "Новый лид (пробный урок)"
                if crm_result.get("lesson_created"):
                    status_text += " [Урок создан]"
                customer_name = order_data.get("parent_name", "Родитель")
            elif business_type == "realty":
                formatted_address = f"Объект: {order_data.get('property_type', '')} | Время: {order_data.get('booking_time', '')} | Бюджет: {order_data.get('budget', '')}"
                status_text = "Новый лид (недвижимость)"
                customer_name = order_data.get("client_name", "Клиент")
            else: # salon
                formatted_address = f"Мастер: {order_data.get('master', '')} | Время: {order_data.get('booking_time', '')} | Услуга: {order_data.get('service', '')}"
                status_text = "Бронь подтверждена"
                customer_name = order_data.get("client_name", "Клиент")
                fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()
                
            if crm_result.get("result") == "success":
                order_created = True
                status_text += " (Отправлено в CRM)"
                logger.info(f"Сессия {session_id}. Запись успешно создана в CRM!")
            else:
                order_created = False
                status_text += " (Ошибка отправки / Ожидает)"
                logger.warning(f"Сессия {session_id}. Ошибка отправки в CRM: {crm_result.get('message')}. Сохранено локально.")
                
            mock_order = {
                "business_type": business_type,
                "name": customer_name,
                "phone": order_data.get("phone", ""),
                "address": formatted_address,
                "products": order_data.get("products", []),
                "descr": fp_descr,
                "status": status_text
            }
            order_id = store.add_order(mock_order)
            mock_order["id"] = order_id

    # Запускаем фоновую оценку RAGAS только если она включена
    if ENABLE_RAGAS:
        background_tasks.add_task(
            run_ragas_evaluation,
            trace_id=trace_id,
            question=request.message,
            answer=cleaned_reply,
            context=getattr(ai_raw_reply, "constructed_prompt", "") or yandex_gpt.SYSTEM_PROMPTS.get(business_type, "")
        )


    return {
        "session_id": session_id,
        "reply": cleaned_reply,
        "order_created": order_created,
        "order_details": order_data,
        "crm_result": crm_result
    }


@app.post("/api/reset")
async def reset_endpoint(request: ResetRequest):
    session_id = request.session_id
    store.clear_session(session_id)
    logger.info(f"История сессии {session_id} очищена.")
    return {"status": "success", "message": "Сессия очищена"}


def send_telegram_message(chat_id: int, text: str, max_retries: int = 3):
    """
    Отправляет текстовое сообщение в Telegram через Bot API с повторными попытками.
    """
    if not TELEGRAM_BOT_TOKEN or "your_telegram" in TELEGRAM_BOT_TOKEN:
        logger.warning(f"[MOCK] Telegram Token отсутствует. Имитируем отправку сообщения в chat_id {chat_id}: {text}")
        return
        
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Отправка сообщения в Telegram chat_id {chat_id} (попытка {attempt}/{max_retries}): {text[:100]}...")
            res = requests.post(url, json=payload, timeout=2)
            if res.status_code != 200:
                logger.error(f"Ошибка отправки в Telegram (попытка {attempt}): {res.status_code}, Ответ: {res.text}")
                
                # Если ошибка вызвана некорректными HTML-тегами (например, сгенерированными ИИ), пробуем отправить как простой текст
                if res.status_code == 400 and ("can't parse entities" in res.text or "parse" in res.text.lower()):
                    logger.warning("Обнаружена ошибка разметки. Повторяю отправку сообщения в Telegram без HTML-форматирования...")
                    plain_payload = payload.copy()
                    plain_payload.pop("parse_mode", None)
                    # Дополнительно очищаем текст от любых XML-подобных тегов для надежности
                    import re
                    plain_payload["text"] = re.sub(r"<[^>]*>", "", text)
                    res_plain = requests.post(url, json=plain_payload, timeout=2)
                    if res_plain.status_code == 200:
                        logger.info("Сообщение успешно отправлено в Telegram в текстовом режиме без HTML.")
                        return
                
                if attempt == max_retries:
                    break
                time.sleep(0.2)
            else:
                logger.info(f"Сообщение успешно отправлено в Telegram chat_id {chat_id}")
                return
        except Exception as e:
            logger.warning(f"Исключение при отправке сообщения в Telegram (попытка {attempt}): {e}")
            if attempt == max_retries:
                logger.exception("Все попытки отправки сообщения в Telegram исчерпаны")
                break
            time.sleep(0.2)

async def telegram_webhook_inner(update: dict, background_tasks: BackgroundTasks):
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
    
    if not text and not voice:
        return {"status": "ignored"}
        
    session_id = f"tg_{chat_id}"
    trace_id = uuid.uuid4().hex
    business_type = TELEGRAM_BOT_BUSINESS_TYPE

    if voice:
        file_id = voice.get("file_id")
        send_telegram_message(chat_id, "🎧 Скачиваю и расшифровываю голосовое сообщение...")
        
        tg_token = TELEGRAM_BOT_TOKEN
        file_url = f"https://api.telegram.org/bot{tg_token}/getFile?file_id={file_id}"
        try:
            resp = requests.get(file_url).json()
            if resp.get("ok"):
                file_path = resp["result"]["file_path"]
                download_url = f"https://api.telegram.org/file/bot{tg_token}/{file_path}"
                
                with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as temp_audio:
                    temp_audio_path = temp_audio.name
                
                await download_file(download_url, temp_audio_path)
                text = await transcribe_audio(temp_audio_path)
                os.remove(temp_audio_path)
                
                # Переключаем бизнес-логику на ассистента для обработки расшифровки
                business_type = "assistant"
            else:
                send_telegram_message(chat_id, "❌ Ошибка получения файла от Telegram.")
                return {"status": "error"}
        except Exception as e:
            logger.error(f"Ошибка обработки аудио: {e}")
            send_telegram_message(chat_id, "❌ Произошла ошибка при расшифровке голосового сообщения.")
            return {"status": "error"}

    # Сброс и приветствие при команде /start
    if text.lower() == "/start":
        store.clear_session(session_id)
        if business_type == "cyberschool":
            welcome_text = (
                f"Здравствуйте, {first_name}! Вас приветствует ИИ-ассистент IT-школы «Новое поколение». 🚀\n"
                "Я помогу вам подобрать подходящий курс программирования или школьный предмет для вашего ребенка, "
                "отвечу на вопросы о занятиях и запишу на урок!\n\n"
                "Какой курс или предмет вас интересует?"
            )
        elif business_type == "realty":
            welcome_text = (
                f"Здравствуйте, {first_name}! Вас приветствует ИИ-брокер агентства недвижимости «Royal Estate». 🏢\n"
                "Я помогу вам подобрать квартиру, дом или коммерческий объект, проконсультирую по ипотеке и запишу на встречу со специалистом или просмотр!\n\n"
                "Какой объект или услуга вас интересует?"
            )
        elif business_type == "pizza":
            welcome_text = (
                f"Здравствуйте, {first_name}! Вас приветствует ИИ-ассистент пиццерии «Pizza Bella». 🍕\n"
                "Я помогу вам заказать вкусную пиццу и закуски, а также быстро оформить доставку!\n\n"
                "Что бы вы хотели заказать?"
            )
        else: # salon
            welcome_text = (
                f"Здравствуйте, {first_name}! Вас приветствует ИИ-администратор салона красоты «Beauty Studio». 💅\n"
                "Я помогу вам записаться к мастеру на стрижку, маникюр или массаж в удобное время!\n\n"
                "Какая процедура вас интересует?"
            )
        send_telegram_message(chat_id, welcome_text)
        return {"status": "ok"}
    
    # Подготавливаем проактивный контекст свободных слотов AlfaCRM для cyberschool
    additional_context = None
    if business_type == "cyberschool":
        try:
            today_dt = datetime.now()
            today_str = today_dt.strftime("%Y-%m-%d")
            tomorrow_str = (today_dt + timedelta(days=1)).strftime("%Y-%m-%d")
            
            dates_to_fetch = [today_str, tomorrow_str]
            has_saturday = today_dt.weekday() not in (4, 5)
            sat_str = None
            if has_saturday:
                sat_str = get_upcoming_saturday_str(today_dt)
                dates_to_fetch.append(sat_str)
                
            # Запрашиваем слоты параллельно
            slots_map = get_multiple_free_slots(dates_to_fetch)
            
            slots_today = slots_map.get(today_str, [])
            slots_tomorrow = slots_map.get(tomorrow_str, [])
            
            lines = [
                f"- Сегодня ({today_str}): {', '.join(slots_today) if slots_today else 'нет свободных окон'}",
                f"- Завтра ({tomorrow_str}): {', '.join(slots_tomorrow) if slots_tomorrow else 'нет свободных окон'}"
            ]
            
            if has_saturday and sat_str:
                slots_sat = slots_map.get(sat_str, [])
                lines.append(f"- Суббота ({sat_str}): {', '.join(slots_sat) if slots_sat else 'нет свободных окон'}")
                
            additional_context = (
                "### [АКТУАЛЬНОЕ РАСПИСАНИЕ СВОБОДНЫХ СЛОТОВ]\n"
                + "\n".join(lines) +
                "\n(Если клиент спрашивает о свободных часах/слотах, обязательно предлагай ему время из этого списка!)"
            )
        except Exception as e:
            logger.error(f"Ошибка при вычислении проактивного расписания Telegram: {e}")

    # Подмешиваем контекст из базы знаний
    if business_type == "cyberschool" and text:
        try:
            kb_context = get_kb_context(text)
            if kb_context:
                if additional_context:
                    additional_context += "\n\n" + kb_context
                else:
                    additional_context = kb_context
                logger.info(f"Сессия Telegram {session_id}. Добавлен контекст базы знаний.")
        except Exception as kb_err:
            logger.error(f"Ошибка при поиске в базе знаний Telegram: {kb_err}")

    session_messages = store.get_session_messages(session_id)

    
    # --- Детектор зависшего цикла CHECK_SLOT ---
    # Если последние 3+ ответа ассистента выглядят как "сейчас проверю/подождите",
    # а system_feedback о результате проверки так и не появился — инжектируем его принудительно.
    if business_type == "cyberschool":
        try:
            WAITING_PHRASES = ["проверяю", "проверим", "сейчас проверю", "подождите", "скоро сообщу", "завершаю проверку"]
            assistant_msgs = [m for m in session_messages if m.get("role") == "assistant"]
            if len(assistant_msgs) >= 3:
                last_3 = assistant_msgs[-3:]
                all_waiting = all(
                    any(p in m.get("text", "").lower() for p in WAITING_PHRASES)
                    for m in last_3
                )
                if all_waiting:
                    stuck_state = store.get_session_state(session_id)
                    stuck_date = stuck_state.get("checked_date")
                    stuck_time = stuck_state.get("checked_time")
                    if stuck_time:
                        stuck_date = resolve_date_from_trial_time(
                            stuck_state.get("trial_time", ""), stuck_date
                        )
                    if stuck_date and stuck_time:
                        logger.warning(
                            f"Сессия Telegram {session_id}. Обнаружен зависший цикл CHECK_SLOT. "
                            f"Инжектируем результат проверки: {stuck_date} {stuck_time}"
                        )
                        inject_feedback = (
                            f"<system_feedback>Результат проверки расписания: выбранное время {stuck_time} "
                            f"на дату {stuck_date} свободно. Пожалуйста, сообщи об этом клиенту и "
                            f"предложи продолжить запись.</system_feedback>"
                        )
                        session_messages.append({"role": "user", "text": inject_feedback})
                        store.save_session_messages(session_id, session_messages)
                        logger.info(f"Сессия Telegram {session_id}. Инжектирован system_feedback для разблокировки цикла.")
        except Exception as loop_err:
            logger.error(f"Ошибка в детекторе зависшего цикла: {loop_err}")
    # --- Конец детектора ---
        
    # Добавляем сообщение в историю
    session_messages.append({"role": "user", "text": sanitize_user_input(text)})
    store.save_session_messages(session_id, session_messages)
    history = trim_history_by_tokens(session_messages)
    
    logger.info(f"Сессия Telegram {session_id}. Запрос к ИИ: {text}")
    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
    logger.info(f"Сессия Telegram {session_id}. Ответ ИИ: {ai_raw_reply}")
    
    if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
        # Если ИИ выдал ошибку соединения, убираем запрос из истории и пишем пользователю
        if session_messages:
            session_messages.pop()
            store.save_session_messages(session_id, session_messages)
        send_telegram_message(chat_id, "Извините, сервис ИИ-ассистента временно недоступен. Пожалуйста, попробуйте написать позже.")
        return {"status": "ok"}
        
    ai_raw_reply = check_and_process_slot_request(session_id, ai_raw_reply, business_type, trace_id=trace_id, additional_context=additional_context)
    
    session_messages = store.get_session_messages(session_id)
    
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    if order_data:
        update_session_state(session_id, order_data)
    
    # Дополнительная проверка на занятость слота в полученном ORDER_JSON
    if order_data and business_type == "cyberschool":
        import re
        is_free, system_feedback = check_booking_slot_availability(session_id, order_data, business_type)
        if not is_free:
            logger.warning(f"Сессия Telegram {session_id}. Попытка записаться на занятое время. Блокируем.")
            # Очищаем тег ORDER_JSON из исходного ответа
            cleaned_raw = re.sub(r"\[ORDER_JSON\].*?\[/ORDER_JSON\]", "", ai_raw_reply, flags=re.DOTALL | re.IGNORECASE).strip()
            if not cleaned_raw:
                cleaned_raw = "Минутку, сейчас проверю расписание..."
            
            # Записываем очищенный ответ ассистента в историю
            if session_messages:
                session_messages[-1] = {"role": "assistant", "text": cleaned_raw}
            else:
                session_messages.append({"role": "assistant", "text": cleaned_raw})
            session_messages.append({"role": "user", "text": system_feedback})
            
            # Запрашиваем YandexGPT заново
            history = trim_history_by_tokens(session_messages)
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия Telegram {session_id}. Повторный ответ ИИ после блокировки занятого слота: {ai_raw_reply}")
            
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            # Переопределяем order_data и cleaned_reply из нового ответа
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)
            cleaned_reply = clean_response_text(ai_raw_reply)
        else:
            cleaned_reply = clean_response_text(ai_raw_reply)
    else:
        cleaned_reply = clean_response_text(ai_raw_reply)
    
    # Валидация данных заказа в диалоге
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if not is_valid:
            logger.warning(f"Сессия Telegram {session_id}. Валидация провалена: {err_msg}")
            if session_messages:
                session_messages[-1]["text"] = cleaned_reply if cleaned_reply.strip() else "..."
            session_messages.append({
                "role": "user", 
                "text": f"<system_feedback>Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.</system_feedback>"
            })
            
            logger.info(f"Сессия Telegram {session_id}. Повторный запрос к ИИ для уточнения.")
            history = trim_history_by_tokens(session_messages)
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            logger.info(f"Сессия Telegram {session_id}. Повторный ответ ИИ: {ai_raw_reply}")
            
            session_messages.append({"role": "assistant", "text": ai_raw_reply})
            store.save_session_messages(session_id, session_messages)
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            if order_data:
                update_session_state(session_id, order_data)
            cleaned_reply = clean_response_text(ai_raw_reply)
                # Отправляем в CRM, если все данные валидны
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if is_valid:
            # 1. Отправляем во внешнюю CRM через соответствующий коннектор
            connector = get_crm_connector(business_type)
            crm_result = connector.send_lead(
                order_data, 
                business_type, 
                session_id, 
                extra_info={"telegram": True, "first_name": first_name}
            )
            
            # 2. Форматируем детали для локального эмулятора
            fp_descr = order_data.get("descr", "")
            if business_type == "pizza":
                formatted_address = f"ул. {order_data.get('street', '')}, д. {order_data.get('home', '')}, кв. {order_data.get('apart', '')}"
                status_text = "Новый заказ (пицца)"
                customer_name = order_data.get("name", "Клиент")
            elif business_type == "cyberschool":
                formatted_address = f"Ребенок: {order_data.get('child_name', '')} ({order_data.get('child_age', '')} лет) | Время: {order_data.get('trial_time', '')}"
                status_text = "Новый лид (пробный урок)"
                if crm_result.get("lesson_created"):
                    status_text += " [Урок создан]"
                customer_name = order_data.get("parent_name", first_name)
            elif business_type == "realty":
                formatted_address = f"Объект: {order_data.get('property_type', '')} | Время: {order_data.get('booking_time', '')} | Бюджет: {order_data.get('budget', '')}"
                status_text = "Новый лид (недвижимость)"
                customer_name = order_data.get("client_name", "Клиент")
            else: # salon
                formatted_address = f"Мастер: {order_data.get('master', '')} | Время: {order_data.get('booking_time', '')} | Услуга: {order_data.get('service', '')}"
                status_text = "Новая запись (салон)"
                customer_name = order_data.get("client_name", "Клиент")
                fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()

            if crm_result.get("result") == "success":
                status_text += " (Отправлено в CRM)"
                if business_type == "cyberschool":
                    status_suffix = "\n\n🤖 <i>Заявка успешно внесена в AlfaCRM.</i>"
                    if crm_result.get("lesson_created"):
                        status_suffix += "\n📅 <i>Запись добавлена в календарь AlfaCRM.</i>"
                    else:
                        status_suffix += "\n⚠️ <i>Не удалось создать запись в календаре (создан только лид).</i>"
                else:
                    status_suffix = f"\n\n🤖 <i>Заявка зарегистрирована в системе.</i>"
            else:
                status_text += " (Ошибка отправки / Ожидает)"
                status_suffix = "\n\n⚠️ <i>Заявка сохранена локально (ошибка отправки в API).</i>"

            mock_order = {
                "business_type": business_type,
                "name": customer_name,
                "phone": order_data.get("phone", ""),
                "address": formatted_address,
                "products": order_data.get("products", []),
                "descr": fp_descr,
                "status": status_text
            }
            order_id = store.add_order(mock_order)
            logger.info(f"Сессия Telegram {session_id}. Запись сохранена локально под ID {order_id}.")
            
            # Запускаем фоновую оценку RAGAS только если она включена
            if ENABLE_RAGAS:
                background_tasks.add_task(
                    run_ragas_evaluation,
                    trace_id=trace_id,
                    question=text,
                    answer=cleaned_reply,
                    context=getattr(ai_raw_reply, "constructed_prompt", "") or yandex_gpt.SYSTEM_PROMPTS.get(business_type, "")
                )
            
            send_telegram_message(chat_id, cleaned_reply + status_suffix)
            return {"status": "ok"}

    # Если заказ/запись еще не оформлена (или не прошла валидацию), просто отправляем ответ ИИ пользователю
    if ENABLE_RAGAS:
        background_tasks.add_task(
            run_ragas_evaluation,
            trace_id=trace_id,
            question=text,
            answer=cleaned_reply,
            context=getattr(ai_raw_reply, "constructed_prompt", "") or yandex_gpt.SYSTEM_PROMPTS.get(business_type, "")
        )
    send_telegram_message(chat_id, cleaned_reply)
    return {"status": "ok"}


_processing_updates = set()
_processed_updates = set()
_updates_lock = threading.Lock()

@app.post("/api/telegram/webhook")
async def telegram_webhook(update: dict, background_tasks: BackgroundTasks):
    """
    Основной вебхук с дедупликацией для Telegram-бота.
    """
    logger.info(f"Получен внешний вебхук от Telegram: {update}")
    
    update_id = update.get("update_id")
    message = update.get("message")
    if not message:
        return {"status": "ignored"}
        
    chat = message.get("chat")
    if not chat:
        return {"status": "ignored"}
        
    chat_id = chat.get("id")
    session_id = f"tg_{chat_id}"
    
    if update_id:
        with _updates_lock:
            if update_id in _processed_updates or update_id in _processing_updates:
                logger.info(f"Telegram webhook: update_id {update_id} already processing or processed (in-memory). Ignoring.")
                return {"status": "ok"}
            _processing_updates.add(update_id)
            
        try:
            # Проверяем состояние сессии в YDB
            session_state = store.get_session_state(session_id)
            now_ts = time.time()
            processing_start = session_state.get("processing_start_time", 0.0)
            is_stale_processing = (now_ts - processing_start > 15.0)
            
            is_processing = session_state.get("processing_update_id") == update_id
            is_processed = session_state.get("last_processed_update_id") == update_id
            
            if is_processed or (is_processing and not is_stale_processing):
                logger.info(f"Telegram webhook: update_id {update_id} already processing or processed (YDB). Ignoring.")
                # Синхронизируем локальный кэш
                with _updates_lock:
                    if update_id in _processing_updates:
                        _processing_updates.remove(update_id)
                    _processed_updates.add(update_id)
                return {"status": "ok"}
                
            # Устанавливаем статус обработки в YDB
            session_state["processing_update_id"] = update_id
            session_state["processing_start_time"] = now_ts
            store.save_session_state(session_id, session_state)
        except Exception as state_err:
            logger.error(f"Error checking/saving update_id state in YDB: {state_err}")
            
    try:
        return await telegram_webhook_inner(update, background_tasks)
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
                state["last_processed_update_id"] = update_id
                if state.get("processing_update_id") == update_id:
                    state["processing_update_id"] = None
                store.save_session_state(session_id, state)
            except Exception as e:
                logger.error(f"Error saving final update state to YDB: {e}")


# Подключаем статические файлы фронтенда
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir)

app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

@app.get("/")
async def root():
    return FileResponse(os.path.join(static_dir, "index.html"))


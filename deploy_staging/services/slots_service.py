import time
import threading
import logging
from datetime import datetime, timedelta

from alfacrm_api import get_lessons_for_date, _get_alfacrm_token
from core.config import (
    ALFACRM_HOSTNAME, ALFACRM_EMAIL, ALFACRM_API_KEY,
    ALFACRM_BRANCH_ID, MAX_CONCURRENT_LESSONS
)

logger = logging.getLogger("ai_admin")

_slots_cache = {}
_slots_fetching = False
_slots_fetch_lock = threading.Lock()
CACHE_TTL_SECONDS = 300  # 5 минут

# Расписание работы школы:
SLOTS_WEEKDAY = ["09:00", "10:00", "11:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00"]
SLOTS_WEEKEND = ["10:00", "11:00", "13:00", "14:00", "15:00", "16:00"]

def get_slots_for_date(date_str: str) -> list[str]:
    """Возвращает список допустимых временных слотов для указанной даты (YYYY-MM-DD)"""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        if dt.weekday() < 5:  # Пн=0 … Пт=4
            return SLOTS_WEEKDAY
        else:                  # Сб=5, Вс=6
            return SLOTS_WEEKEND
    except Exception:
        return SLOTS_WEEKDAY  # фолбек на будни

def get_busy_and_free_slots(lessons: list, date_str: str = "") -> list[str]:
    """Анализирует список занятий из AlfaCRM за день и возвращает список свободных слотов."""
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
                
            t_from = ":".join(time_from_raw.split()[-1].split(":")[:2])
            t_to = ":".join(time_to_raw.split()[-1].split(":")[:2])
            
            if t_from < slot_end and slot_start < t_to:
                count += 1
                
        if count < MAX_CONCURRENT_LESSONS:
            free_slots.append(slot)
            
    return free_slots

def start_background_slots_fetch(dates: list[str]):
    """Запускает фоновый поток для обновления кэша слотов"""
    global _slots_fetching
    with _slots_fetch_lock:
        if _slots_fetching:
            return
        _slots_fetching = True
        
    def worker():
        global _slots_fetching
        try:
            logger.info(f"Фоновый поток: Начало обновления слотов для дат {dates}")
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
    """Возвращает список свободных слотов для даты YYYY-MM-DD из кэша."""
    now = time.time()
    if date_str in _slots_cache:
        cached_time, slots = _slots_cache[date_str]
        if now - cached_time < CACHE_TTL_SECONDS:
            return slots
        else:
            start_background_slots_fetch([date_str])
            return slots
    else:
        start_background_slots_fetch([date_str])
        return []

def get_multiple_free_slots(dates: list[str]) -> dict[str, list[str]]:
    """Получает свободные слоты для нескольких дат мгновенно из кэша (stale-while-revalidate)."""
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
    """Возвращает строку даты YYYY-MM-DD для ближайшей субботы."""
    days_ahead = 5 - today_dt.weekday()
    if days_ahead < 0:
        days_ahead += 7
    return (today_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

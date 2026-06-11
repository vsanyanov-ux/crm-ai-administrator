import re
import json
import logging

from database import store
from agent_manager import agent_manager
from yandex_gpt import call_yandex_gpt, trim_history_by_tokens
from alfacrm_api import get_lessons_for_date

from core.utils import resolve_date_from_trial_time
from services.slots_service import get_busy_and_free_slots
from core.config import (
    ALFACRM_HOSTNAME, ALFACRM_EMAIL, ALFACRM_API_KEY, 
    ALFACRM_BRANCH_ID, MAX_CONCURRENT_LESSONS, YANDEX_API_KEY, YANDEX_FOLDER_ID
)

logger = logging.getLogger("ai_admin")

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

def check_and_process_slot_request(session_id: str, ai_raw_reply: str, business_type: str, trace_id: str = None, additional_context: str = None) -> str:
    """
    Проверяет, содержит ли ответ ИИ запрос на проверку слота [CHECK_SLOT].
    Если содержит, запрашивает расписание из AlfaCRM, добавляет системное уведомление в историю
    и делает повторный запрос к YandexGPT, возвращая новый ответ.
    В противном случае возвращает исходный ответ, добавив его в историю.
    """
    # Загружаем историю сообщений из базы данных
    messages = store.get_session_messages(session_id)
    agent = agent_manager.get_agent(business_type)
    
    match_slot = re.search(r"\[CHECK_SLOT\](.*?)\[/CHECK_SLOT\]", ai_raw_reply, re.DOTALL | re.IGNORECASE)
    if match_slot and "check_slot" in agent.features:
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
    agent = agent_manager.get_agent(business_type)
    if "check_slot" not in agent.features or not order_data:
        return True, None
        
    trial_time = order_data.get("trial_time", "")
    if not trial_time:
        return True, None
        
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

import logging
import re
from abc import ABC, abstractmethod

from frontpad_api import send_to_frontpad
from alfacrm_api import send_to_alfacrm, create_lesson
from agent_manager import agent_manager
from database import store

from core.utils import resolve_date_from_trial_time
from core.config import (
    FRONTPAD_API_SECRET, ALFACRM_HOSTNAME, ALFACRM_EMAIL,
    ALFACRM_API_KEY, ALFACRM_BRANCH_ID, ALFACRM_LEAD_SOURCE_ID,
    ALFACRM_LEAD_SOURCE_ID_MAXBOT
)

logger = logging.getLogger("ai_admin")

class BaseCRMConnector(ABC):
    @abstractmethod
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        """Отправляет лид/заказ в CRM и возвращает результат."""
        pass

class FrontpadCRMConnector(BaseCRMConnector):
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        agent = agent_manager.get_agent(business_type)
        fp_mapping = agent.frontpad_mapping
        
        fp_name = order_data.get(fp_mapping.get("name", "name"), "")
        fp_street = order_data.get(fp_mapping.get("street", "street"), "")
        fp_home = order_data.get(fp_mapping.get("home", "home"), "")
        fp_apart = order_data.get(fp_mapping.get("apart", "apart"), "")
        
        fp_descr = order_data.get("descr", "")
        # Если есть мастер в данных, добавляем в описание
        if "master" in order_data:
            fp_descr = f"Мастер: {order_data.get('master', '')}. {fp_descr}".strip()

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
        
        # Подготовка примечания лида и выбор источника
        is_telegram = extra_info and extra_info.get("telegram")
        
        if is_telegram:
            note_prefix = "Запись через Telegram-бот."
            source_id = ALFACRM_LEAD_SOURCE_ID
        elif extra_info and "telegram" in extra_info and not extra_info["telegram"]:
            # Это MaxBot (VK Teams)
            note_prefix = "MAX"
            source_id = ALFACRM_LEAD_SOURCE_ID_MAXBOT
        else:
            note_prefix = "Запись через сайт."
            source_id = ALFACRM_LEAD_SOURCE_ID
            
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
                lead_source_id=source_id,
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
    agent = agent_manager.get_agent(business_type)
    if agent.crm_connector == "alfacrm":
        return AlfaCRMConnector()
    else:
        return FrontpadCRMConnector()

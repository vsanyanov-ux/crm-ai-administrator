import logging
from metrics import get_tracer

def observe_crm_sync(func):
    def wrapper(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        tracer = get_tracer()
        if tracer:
            from opentelemetry.trace import SpanKind, StatusCode
            from openinference.semconv.trace import SpanAttributes
            with tracer.start_as_current_span("CRM-Sync", kind=SpanKind.INTERNAL) as span:
                span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, "CHAIN")
                span.set_attribute(SpanAttributes.INPUT_VALUE, str(order_data))
                if session_id:
                    span.set_attribute(SpanAttributes.SESSION_ID, session_id)
                try:
                    res = func(self, order_data, business_type, session_id, extra_info)
                    span.set_attribute(SpanAttributes.OUTPUT_VALUE, str(res))
                    span.set_status(StatusCode.OK)
                    return res
                except Exception as exc:
                    span.set_status(StatusCode.ERROR, str(exc))
                    span.record_exception(exc)
                    raise
        return func(self, order_data, business_type, session_id, extra_info)
    return wrapper

import re
from abc import ABC, abstractmethod

from alfacrm_api import send_to_alfacrm, create_lesson
from agent_manager import agent_manager
from database import store

from core.utils import resolve_date_from_trial_time
from core.config import (
    ALFACRM_HOSTNAME, ALFACRM_EMAIL,
    ALFACRM_API_KEY, ALFACRM_BRANCH_ID, ALFACRM_LEAD_SOURCE_ID,
    ALFACRM_LEAD_SOURCE_ID_MAXBOT, BITRIX24_WEBHOOK_URL
)

logger = logging.getLogger("ai_admin")

class BaseCRMConnector(ABC):
    @abstractmethod
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        """Отправляет лид/заказ в CRM и возвращает результат."""
        pass



class AlfaCRMConnector(BaseCRMConnector):
    @observe_crm_sync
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

class Bitrix24CRMConnector(BaseCRMConnector):
    @observe_crm_sync
    def send_lead(self, order_data: dict, business_type: str, session_id: str, extra_info: dict = None) -> dict:
        import requests
        
        client_name = order_data.get("client_name", "Клиент")
        phone = order_data.get("phone", "")
        descr = order_data.get("descr", "")
        
        logger.info(f"Сессия {session_id}. Отправка лида в Bitrix24...")
        
        service = order_data.get("service", "Не выбрана")
        booking_time = order_data.get("booking_time", "Не указано")
        master = order_data.get("master", "Любой")
        
        title = f"Запись в салон: {client_name}"
        comments = f"<b>Услуга:</b> {service}<br>"
        comments += f"<b>Время записи:</b> {booking_time}<br>"
        comments += f"<b>Мастер:</b> {master}<br>"
        if descr:
            comments += f"<b>Дополнительно:</b> {descr}"
            
        tags = "салон-красоты"
        mock_data = {
            "client_name": client_name,
            "phone": phone,
            "service": service,
            "booking_time": booking_time,
            "master": master,
            "descr": descr
        }
        
        # Если вебхук пустой или содержит плейсхолдер — переходим в режим MOCK
        if not BITRIX24_WEBHOOK_URL or "your_webhook_token_here" in BITRIX24_WEBHOOK_URL or BITRIX24_WEBHOOK_URL.strip() == "":
            logger.info("BITRIX24_WEBHOOK_URL отсутствует или является плейсхолдером. Включена эмуляция (MOCK режим).")
            return {
                "result": "success",
                "mock": True,
                "message": "Лид успешно сэмулирован для Bitrix24 (режим MOCK)",
                "data": mock_data
            }
            
        url = BITRIX24_WEBHOOK_URL.strip()
        if not url.endswith("/"):
            url += "/"
        url += "crm.lead.add.json"
        
        payload = {
            "fields": {
                "TITLE": title,
                "NAME": client_name,
                "PHONE": [{"VALUE": phone, "VALUE_TYPE": "WORK"}],
                "COMMENTS": comments,
                "STATUS_ID": "NEW",
                "OPENED": "Y",
                "TAGS": tags
            },
            "params": {"REGISTER_SONET_EVENT": "Y"}
        }
        
        try:
            response = requests.post(url, json=payload, timeout=15)
            if response.status_code == 200:
                res_json = response.json()
                if "result" in res_json:
                    logger.info(f"Лид успешно создан в Bitrix24, ID: {res_json['result']}")
                    return {"result": "success", "lead_id": res_json["result"]}
                else:
                    error_msg = res_json.get("error_description", "Неизвестная ошибка API")
                    logger.error(f"Ошибка при создании лида в Bitrix24: {error_msg}")
                    return {"result": "error", "message": error_msg}
            else:
                logger.error(f"Ошибка Bitrix24 API: Код {response.status_code}, Ответ: {response.text}")
                return {"result": "error", "message": f"HTTP {response.status_code}: {response.text}"}
        except Exception as e:
            logger.exception("Исключение при отправке лида в Bitrix24")
            return {"result": "error", "message": str(e)}

def get_crm_connector(business_type: str) -> BaseCRMConnector:
    agent = agent_manager.get_agent(business_type)
    if agent.crm_connector == "alfacrm":
        return AlfaCRMConnector()
    return Bitrix24CRMConnector()

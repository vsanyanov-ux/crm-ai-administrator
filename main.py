import os
import uuid
import logging
import requests
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv

# Загрузка переменных окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

import yandex_gpt
logger.info(f"YANDEX_GPT MODULE IMPORTED FROM: {yandex_gpt.__file__}")
from yandex_gpt import call_yandex_gpt, extract_order_json, clean_response_text
from frontpad_api import send_to_frontpad
from alfacrm_api import send_to_alfacrm

app = FastAPI(title="ИИ-Администратор Мульти-Бизнес")

# Настройки API
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
FRONTPAD_API_SECRET = os.getenv("FRONTPAD_API_SECRET", "")

# Настройки Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")

# Настройки AlfaCRM
ALFACRM_HOSTNAME = os.getenv("ALFACRM_HOSTNAME", "")
ALFACRM_EMAIL = os.getenv("ALFACRM_EMAIL", "")
ALFACRM_API_KEY = os.getenv("ALFACRM_API_KEY", "")
ALFACRM_BRANCH_ID = int(os.getenv("ALFACRM_BRANCH_ID", "1") or "1")

# lead_source_id может быть не указан
lead_source_str = os.getenv("ALFACRM_LEAD_SOURCE_ID", "")
ALFACRM_LEAD_SOURCE_ID = int(lead_source_str) if lead_source_str.strip().isdigit() else None

# Внутриигровая база данных сессий (в памяти для MVP)
sessions = {}
# База данных заказов для имитации FrontPad
orders_db = []

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    business_type: str = "pizza"
    cart: list | None = None # list of {"sku": int, "kol": int, "name": str}

class ResetRequest(BaseModel):
    session_id: str

@app.get("/api/orders")
async def get_orders():
    return orders_db

@app.get("/api/debug/sessions")
async def debug_sessions():
    return sessions

@app.post("/api/orders/clear")
async def clear_orders():
    orders_db.clear()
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
async def chat_endpoint(request: ChatRequest):
    session_id = request.session_id
    business_type = request.business_type

    if not session_id:
        session_id = str(uuid.uuid4())
        
    # Специфический лог сброса/инициализации для разных бизнесов
    if session_id not in sessions or request.message == "Инициализация чата с корзиной":
        sessions[session_id] = []
        if request.cart:
            cart_items_desc = ", ".join([f"{item.get('name')} (SKU: {item.get('sku')}) — {item.get('kol')} шт." for item in request.cart])
            
            if business_type == "pizza":
                prompt_init = f"[Системное уведомление: Я уже добавил в корзину на сайте следующие товары: {cart_items_desc}. Поприветствуй меня, назови товары из моей корзины и помоги быстро оформить доставку, предложив соус или напиток]"
            elif business_type == "cyberschool":
                prompt_init = f"[Системное уведомление: Я интересуюсь следующими курсами: {cart_items_desc}. Поприветствуй меня, назови эти направления и предложи записать ребенка на бесплатное пробное занятие, спросив имя ребенка, возраст и удобное время]"
            elif business_type == "realty":
                prompt_init = f"[Системное уведомление: Я хочу записаться на просмотр или консультацию по объектам: {cart_items_desc}. Поприветствуй меня, назови выбранные объекты/услуги и спроси о моих предпочтениях и бюджете, а также когда мне будет удобно встретиться или прийти на просмотр]"
            else: # salon
                prompt_init = f"[Системное уведомление: Я хочу записаться на процедуры: {cart_items_desc}. Поприветствуй меня, подтверди выбранные процедуры и спроси, к какому мастеру я хочу записаться, а также желаемые дату и время]"
                
            sessions[session_id].append({
                "role": "user", 
                "text": prompt_init
            })
        
    if request.message and (not request.cart or len(sessions[session_id]) > 1 or request.message != "Инициализация чата с корзиной"):
        sessions[session_id].append({"role": "user", "text": request.message})

    history = sessions[session_id][-15:]
    
    logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Запрос к ИИ: {request.message}")
    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type)
    logger.info(f"Бизнес: {business_type}. Сессия {session_id}. Ответ ИИ: {ai_raw_reply}")
    
    sessions[session_id].append({"role": "assistant", "text": ai_raw_reply})
    
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    cleaned_reply = clean_response_text(ai_raw_reply)
    
    # Валидация на основе текущего типа бизнеса
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if not is_valid:
            logger.warning(f"Сессия {session_id}. Валидация для {business_type} провалена: {err_msg}")
            sessions[session_id][-1]["text"] = cleaned_reply
            sessions[session_id].append({
                "role": "user", 
                "text": f"[Системное уведомление: Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.]"
            })
            
            logger.info(f"Сессия {session_id}. Повторный запрос к YandexGPT для уточнения данных.")
            history = sessions[session_id][-15:]
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type)
            logger.info(f"Сессия {session_id}. Повторный ответ ИИ: {ai_raw_reply}")
            
            sessions[session_id].append({"role": "assistant", "text": ai_raw_reply})
            
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            cleaned_reply = clean_response_text(ai_raw_reply)
            
    order_created = False
    crm_result = None
    
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if is_valid:
            logger.info(f"Сессия {session_id}. Обнаружен корректный JSON заказа/записи: {order_data}")
            
            # Маппинг семантических полей в плоский формат Frontpad CRM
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
            
            # Отправляем во Frontpad (если передан реальный ключ, он примет данные с маппингом полей)
            crm_result = send_to_frontpad(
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
            
            # Форматируем адрес/детали в зависимости от сферы для эмулятора CRM
            if business_type == "pizza":
                formatted_address = f"ул. {order_data.get('street', '')}, д. {order_data.get('home', '')}, кв. {order_data.get('apart', '')}"
                status_text = "Новый (передан на кухню)"
                customer_name = order_data.get("name", "Клиент")
            elif business_type == "cyberschool":
                formatted_address = f"Ребенок: {order_data.get('child_name', '')} ({order_data.get('child_age', '')} лет) | Время: {order_data.get('trial_time', '')}"
                status_text = "Новый лид (пробный урок)"
                customer_name = order_data.get("parent_name", "Родитель")
            elif business_type == "realty":
                formatted_address = f"Объект: {order_data.get('property_type', '')} | Время: {order_data.get('booking_time', '')} | Бюджет: {order_data.get('budget', '')}"
                status_text = "Новый лид (недвижимость)"
                customer_name = order_data.get("client_name", "Клиент")
            else: # salon
                formatted_address = f"Мастер: {order_data.get('master', '')} | Время: {order_data.get('booking_time', '')} | Услуга: {order_data.get('service', '')}"
                status_text = "Бронь подтверждена"
                customer_name = order_data.get("client_name", "Клиент")
                
            mock_order = {
                "id": len(orders_db) + 1001,
                "business_type": business_type,
                "name": customer_name,
                "phone": order_data.get("phone", ""),
                "address": formatted_address,
                "products": order_data.get("products", []),
                "descr": fp_descr,
                "status": status_text
            }
            orders_db.append(mock_order)
            
            if crm_result.get("result") == "success" and not crm_result.get("mock"):
                order_created = True
                logger.info(f"Сессия {session_id}. Запись успешно создана в CRM!")
            else:
                order_created = False
                logger.info(f"Сессия {session_id}. Запись сохранена в локальном эмуляторе CRM.")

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
    if session_id in sessions:
        sessions[session_id] = []
        logger.info(f"История сессии {session_id} очищена.")
        return {"status": "success", "message": "Сессия очищена"}
    raise HTTPException(status_code=404, detail="Сессия не найдена")

def send_telegram_message(chat_id: int, text: str):
    """
    Отправляет текстовое сообщение в Telegram через Bot API.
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
    try:
        logger.info(f"Отправка сообщения в Telegram chat_id {chat_id}: {text}")
        res = requests.post(url, json=payload, timeout=10)
        if res.status_code != 200:
            logger.error(f"Ошибка отправки в Telegram: {res.status_code}, Ответ: {res.text}")
        else:
            logger.info(f"Сообщение успешно отправлено в Telegram chat_id {chat_id}")
    except Exception as e:
        logger.exception("Исключение при отправке сообщения в Telegram")

@app.post("/api/telegram/webhook")
async def telegram_webhook(update: dict):
    """
    Вебхук для обработки сообщений из Telegram-бота.
    """
    logger.info(f"Получен вебхук от Telegram: {update}")
    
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
    
    if not text:
        return {"status": "ignored"}
        
    session_id = f"tg_{chat_id}"
    business_type = "cyberschool" # Бот работает в режиме кибершколы
    
    # Сброс и приветствие при команде /start
    if text.lower() == "/start":
        sessions[session_id] = []
        welcome_text = (
            f"Здравствуйте, {first_name}! Вас приветствует ИИ-ассистент кибершколы 'Кибершкола'. 🚀\n"
            "Я помогу вам подобрать подходящий курс программирования для вашего ребенка, "
            "отвечу на вопросы о занятиях и запишу на бесплатный пробный урок!\n\n"
            "Какой курс вас интересует или сколько лет вашему ребенку?"
        )
        send_telegram_message(chat_id, welcome_text)
        return {"status": "ok"}
        
    if session_id not in sessions:
        sessions[session_id] = []
        
    # Добавляем сообщение в историю
    sessions[session_id].append({"role": "user", "text": text})
    history = sessions[session_id][-15:]
    
    logger.info(f"Сессия Telegram {session_id}. Запрос к ИИ: {text}")
    ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type)
    logger.info(f"Сессия Telegram {session_id}. Ответ ИИ: {ai_raw_reply}")
    
    if "Ошибка" in ai_raw_reply or not ai_raw_reply.strip():
        # Если ИИ выдал ошибку соединения, убираем запрос из истории и пишем пользователю
        sessions[session_id].pop()
        send_telegram_message(chat_id, "Извините, сервис ИИ-ассистента временно недоступен. Пожалуйста, попробуйте написать позже.")
        return {"status": "ok"}
        
    sessions[session_id].append({"role": "assistant", "text": ai_raw_reply})
    
    order_data = extract_order_json(ai_raw_reply)
    order_data = normalize_order_keys(order_data, business_type)
    cleaned_reply = clean_response_text(ai_raw_reply)
    
    # Валидация данных заказа в диалоге
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if not is_valid:
            logger.warning(f"Сессия Telegram {session_id}. Валидация провалена: {err_msg}")
            sessions[session_id][-1]["text"] = cleaned_reply
            sessions[session_id].append({
                "role": "user", 
                "text": f"[Системное уведомление: Запись/Заказ НЕ оформлен. Обнаружена ошибка валидации: {err_msg}. Не выводите тег [ORDER_JSON]! Пожалуйста, вежливо переспросите у клиента недостающие данные.]"
            })
            
            logger.info(f"Сессия Telegram {session_id}. Повторный запрос к ИИ для уточнения.")
            history = sessions[session_id][-15:]
            ai_raw_reply = call_yandex_gpt(YANDEX_API_KEY, YANDEX_FOLDER_ID, history, business_type)
            logger.info(f"Сессия Telegram {session_id}. Повторный ответ ИИ: {ai_raw_reply}")
            
            sessions[session_id].append({"role": "assistant", "text": ai_raw_reply})
            order_data = extract_order_json(ai_raw_reply)
            order_data = normalize_order_keys(order_data, business_type)
            cleaned_reply = clean_response_text(ai_raw_reply)
            
    # Отправляем лид в AlfaCRM, если все данные валидны
    if order_data:
        is_valid, err_msg = validate_order_data(order_data, business_type)
        if is_valid:
            parent_name = order_data.get("parent_name", first_name)
            phone = order_data.get("phone", "")
            child_name = order_data.get("child_name", "")
            child_age = order_data.get("child_age", "")
            trial_time = order_data.get("trial_time", "")
            descr = order_data.get("descr", "")
            
            # Подготовка примечания лида
            note = f"Запись через Telegram-бот.\nРодитель: {parent_name}\nРебенок: {child_name} ({child_age} лет)\nВремя пробного: {trial_time}"
            if descr:
                note += f"\nПримечания: {descr}"
                
            logger.info(f"Сессия Telegram {session_id}. Отправка в AlfaCRM...")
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
            logger.info(f"Сессия Telegram {session_id}. Результат AlfaCRM: {crm_result}")
            
            # Дополняем текстовый ответ статусом отправки в CRM
            if crm_result.get("result") == "success":
                status_suffix = "\n\n🤖 <i>Заявка успешно внесена в AlfaCRM.</i>"
            else:
                status_suffix = "\n\n⚠️ <i>Заявка сохранена локально (ошибка отправки в API).</i>"
                
            send_telegram_message(chat_id, cleaned_reply + status_suffix)
            return {"status": "ok"}
            
    # Обычный текстовый ответ
    send_telegram_message(chat_id, cleaned_reply)
    return {"status": "ok"}

# Подключаем статические файлы фронтенда
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir)

app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

@app.get("/")
async def root():
    return FileResponse(os.path.join(static_dir, "index.html"))


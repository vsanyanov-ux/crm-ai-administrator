from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import requests
import os
import csv
import json
import logging
from database import store
from core.security import verify_admin_key
from yandex_gpt import clear_prompt_cache
from rag_search import KB_DIR, load_and_index_kb, search_kb

logger = logging.getLogger("ai_admin")
router = APIRouter()

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")

# Схемы Pydantic
class SaveFileRequest(BaseModel):
    filename: str
    content: str
    is_prompt: bool = False

class StartReactivationRequest(BaseModel):
    business_type: str
    segment: str
    prompt: str

# --------------------------------------------------------------------------
# ЭНДПОИНТЫ ДЕБАГА И ТЕЛЕГРАМА (СТАРЫЕ)
# --------------------------------------------------------------------------

@router.get("/debug/sessions", dependencies=[Depends(verify_admin_key)])
async def debug_sessions():
    return store.get_all_sessions()

@router.get("/test-telegram")
def test_telegram(business_type: str = "cyberschool"):
    results = {}
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    try:
        from core.config import get_telegram_token
        token = get_telegram_token(business_type)
        res = requests.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=5)
        results["webhook_info"] = res.json()
    except Exception as e:
        results["webhook_info"] = {"status": "error", "error": str(e)}
        
    try:
        import time
        t0 = time.time()
        msgs = store.get_session_messages("tg_869947280")
        results["ydb"] = {"status": "ok", "msg_count": len(msgs), "latency_sec": round(time.time() - t0, 3)}
    except Exception as e:
        results["ydb"] = {"status": "error", "error": str(e)}
        
    return results


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РАБОТЫ С БАЗОЙ ЗНАНИЙ (KNOWLEDGE BASE)
# --------------------------------------------------------------------------

@router.get("/kb/files")
async def get_kb_files(business_type: str = "cyberschool"):
    """
    Возвращает список файлов базы знаний для данного бизнеса + системный промпт.
    """
    files_list = []
    
    # 1. Добавляем системный промпт
    prompt_filename = f"{business_type}.md"
    prompt_path = os.path.join(PROMPTS_DIR, prompt_filename)
    if os.path.exists(prompt_path):
        files_list.append({
            "filename": prompt_filename,
            "size": os.path.getsize(prompt_path),
            "is_prompt": True,
            "display_name": "⚙️ Системный промпт (Инструкция ИИ)"
        })
        
    # 2. Сканируем файлы базы знаний
    if os.path.exists(KB_DIR):
        for f in os.listdir(KB_DIR):
            if f.lower().endswith(".txt"):
                # Фильтруем файлы по бизнесу
                f_lower = f.lower()
                belongs_to = "cyberschool"
                if "salita" in f_lower or "realty" in f_lower:
                    belongs_to = "realty"
                elif "pizza" in f_lower:
                    belongs_to = "pizza"
                elif "salon" in f_lower:
                    belongs_to = "salon"
                
                if belongs_to == business_type:
                    file_path = os.path.join(KB_DIR, f)
                    files_list.append({
                        "filename": f,
                        "size": os.path.getsize(file_path),
                        "is_prompt": False,
                        "display_name": f"📄 База: {f}"
                    })
                    
    return files_list


@router.get("/kb/file")
async def get_kb_file(filename: str, is_prompt: bool = False):
    """
    Возвращает содержимое текстового файла базы знаний или промпта.
    """
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        file_path = os.path.join(KB_DIR, filename)
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Файл не найден")
        
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"filename": filename, "content": content, "is_prompt": is_prompt}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка чтения файла: {str(e)}")


@router.post("/kb/file")
async def save_kb_file(req: SaveFileRequest):
    """
    Сохраняет (создает или обновляет) файл базы знаний или промпта.
    Сбрасывает кэш промптов ИИ и повторно индексирует BM25.
    """
    if req.is_prompt:
        file_path = os.path.join(PROMPTS_DIR, req.filename)
        # Разрешаем сохранять только валидные файлы промптов
        business_type = req.filename.replace(".md", "")
    else:
        file_path = os.path.join(KB_DIR, req.filename)
        # Выделяем тип бизнеса по имени файла для очистки
        fn_lower = req.filename.lower()
        if "salita" in fn_lower or "realty" in fn_lower:
            business_type = "realty"
        elif "pizza" in fn_lower:
            business_type = "pizza"
        elif "salon" in fn_lower:
            business_type = "salon"
        else:
            business_type = "cyberschool"
            
    try:
        # Создаем папки если их нет
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(req.content)
            
        # Сброс кэша
        if req.is_prompt:
            clear_prompt_cache(business_type)
        else:
            logger.info("Re-indexing knowledge base after file save...")
            load_and_index_kb()
            
        return {"status": "success", "message": f"Файл {req.filename} успешно сохранен и проиндексирован"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка записи файла: {str(e)}")


@router.delete("/kb/file")
async def delete_kb_file(filename: str, is_prompt: bool = False):
    """
    Удаляет файл базы знаний или промпта.
    """
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        file_path = os.path.join(KB_DIR, filename)
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Файл не найден")
        
    try:
        os.remove(file_path)
        if not is_prompt:
            load_and_index_kb()
        return {"status": "success", "message": f"Файл {filename} успешно удален"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка удаления: {str(e)}")


@router.get("/kb/search")
async def test_kb_search(query: str, business_type: str = "cyberschool"):
    """
    Возвращает сырые результаты поиска в RAG (BM25) со скорами релевантности.
    """
    chunks = search_kb(query, business_type, top_n=5)
    return {"query": query, "chunks": chunks}


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РЕАКТИВАЦИИ КЛИЕНТОВ (CUSTOMER DATABASE REACTIVATION)
# --------------------------------------------------------------------------

def load_salon_clients():
    """
    Парсит файл 'Forma Customers DB/Очищенные_клиенты_июль.csv'
    """
    csv_path = os.path.join("Forma Customers DB", "Очищенные_клиенты_июль.csv")
    if not os.path.exists(csv_path):
        logger.warning(f"CSV file not found at {csv_path}")
        return []
        
    clients = []
    try:
        with open(csv_path, mode="r", encoding="utf-8") as f:
            # Читаем первую строчку для проверки разделителя и полей
            content = f.read(100)
            delimiter = ";" if ";" in content else ","
            f.seek(0)
            
            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                fio = row.get("ФИО", "")
                if not fio:
                    continue
                # Убираем суффикс " уч" (ученик/учетная запись)
                if fio.endswith(" уч"):
                    fio = fio[:-3]
                    
                phone = row.get("Телефон", "").strip()
                balance = row.get("Баланс в Клатч", "").strip()
                message_text = row.get("Текст Сообщения", "").strip()
                
                clients.append({
                    "name": fio.strip(),
                    "phone": phone,
                    "balance": balance if balance else "Депозит: 0,00 р.",
                    "previous_service": "Маникюр / Стрижка",
                    "status": "Спит",
                    "message": message_text
                })
    except Exception as e:
        logger.error(f"Error parsing Salon CSV: {e}")
        
    return clients

def load_cyberschool_clients():
    """
    Генерирует список спящих клиентов для Кибершколы
    """
    return [
        {"name": "Иванова Наталья Петровна (мама Матвея, 9 лет)", "phone": "79889501234", "balance": "Депозит: 1 500,00 р.", "previous_service": "Scratch-программирование", "status": "Спит"},
        {"name": "Кузнецов Андрей Сергеевич (папа Артема, 11 лет)", "phone": "79185504321", "balance": "Депозит: 0,00 р.", "previous_service": "Логика в Minecraft", "status": "Спит"},
        {"name": "Смирнова Ольга Владимировна (мама Алисы, 8 лет)", "phone": "79094005566", "balance": "Депозит: 2 000,00 р.", "previous_service": "Scratch-программирование", "status": "Спит"},
        {"name": "Попов Дмитрий Александрович (папа Артема, 11 лет)", "phone": "79518009900", "balance": "Депозит: 500,00 р.", "previous_service": "Робототехника и Arduino", "status": "Спит"},
        {"name": "Васильева Елена Николаевна (мама Даниила, 12 лет)", "phone": "79607008899", "balance": "Депозит: 0,00 р.", "previous_service": "Web-дизайн HTML/CSS", "status": "Спит"},
        {"name": "Павлов Сергей Викторович (папа Максима, 10 лет)", "phone": "79034002233", "balance": "Депозит: 1 200,00 р.", "previous_service": "Логика в Minecraft", "status": "Спит"},
        {"name": "Морозова Ирина Игоревна (мама Ксении, 13 лет)", "phone": "79053004455", "balance": "Депозит: 0,00 р.", "previous_service": "Создание игр на Unity 3D", "status": "Спит"},
        {"name": "Федоров Алексей Петрович (папа Егора, 14 лет)", "phone": "79281007788", "balance": "Депозит: 3 000,00 р.", "previous_service": "Программирование Python", "status": "Спит"},
    ]


@router.get("/reactivation/clients")
async def get_reactivation_clients(business_type: str = "cyberschool"):
    """
    Возвращает список спящих контактов для указанного бизнеса.
    """
    if business_type == "salon":
        clients = load_salon_clients()
        # Если CSV пуст или не найден, вернем дефолтный список салона
        if not clients:
            clients = [
                {"name": "Папкова Татьяна Геннадьевна", "phone": "79889523035", "balance": "Депозит: 1 000,00 р.", "previous_service": "Педикюр / Маникюр", "status": "Спит"},
                {"name": "Смирнова Юлия Викторовна", "phone": "79094005566", "balance": "Депозит: 0,00 р.", "previous_service": "Сложное окрашивание", "status": "Спит"},
                {"name": "Кузнецова Анна Павловна", "phone": "79185504321", "balance": "Депозит: 2 500,00 р.", "previous_service": "Косметология лица", "status": "Спит"},
                {"name": "Васильева Ольга Борисовна", "phone": "79607008899", "balance": "Депозит: 0,00 р.", "previous_service": "Женская стрижка", "status": "Спит"}
            ]
        return clients
    else:
        return load_cyberschool_clients()


@router.post("/reactivation/start")
async def start_reactivation(req: StartReactivationRequest):
    """
    Запускает кампанию и возвращает сценарий симуляции для фронтенда.
    """
    logger.info(f"Запуск кампании реактивации для бизнеса '{req.business_type}', сегмент: '{req.segment}', промпт: '{req.prompt}'")
    
    # Сценарий симуляции в зависимости от выбранного бизнеса
    if req.business_type == "salon":
        script = [
            {
                "client_phone": "79889523035",
                "client_name": "Папкова Татьяна Геннадьевна",
                "steps": [
                    {"type": "info", "text": "Анализ профиля клиента Папкова Т.Г. Обнаружен неиспользованный Депозит: 1 000,00 р."},
                    {"type": "send", "text": "Здравствуйте, Татьяна! 🌸 Ах этот ИЮЛЬ❤️🔥 И вновь я, ваш бот-администратор Анатолий хочу поделиться с вами 🔥 июльскими СКИДКАМИ и ПОДАРКАМИ от центра «Форма»🔥 \n\n💡 Кстати! У вас на балансе есть Депозит: 1 000,00 р. Вы можете полностью или частично оплатить ими процедуры по акции! 🥰\n\n🍀 При Педикюре выбирайте бонус:\n - Кресло Кегеля по специальной цене 999₽ ⚡️\n - Маникюр + покрытие за 999₽ 💅\n\nЗаписаться на консультацию или процедуру нужно в ответном сообщении уже сейчас! 📩"},
                    {"type": "delay", "duration": 1800},
                    {"type": "receive", "text": "Добрый день! Ой, как здорово про депозит, я совсем про него забыла. А можно записаться на маникюр и педикюр с бонусом на субботу?"},
                    {"type": "delay", "duration": 1200},
                    {"type": "ai_reply", "text": "Конечно, Татьяна! С удовольствием поможем вам использовать депозит. 😊 На субботу (4 июля) есть отличное время:\n- в 11:00 к мастеру Анне\n- в 15:30 к мастеру Екатерине\n\nКакое время вам забронировать?"},
                    {"type": "delay", "duration": 1500},
                    {"type": "receive", "text": "Давайте в 11:00 к Анне, запишите пожалуйста."},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_booking", "text": "Секунду, формирую запись... ⚙️"},
                    {"type": "order_created", "order": {
                        "parent_name": "Татьяна Папкова",
                        "phone": "79889523035",
                        "service": "Маникюр + Педикюр",
                        "booking_time": "Суббота, 11:00",
                        "master": "Анна",
                        "descr": "Реактивация спящей базы. Списание депозита 1000р.",
                        "products": [{"sku": 102, "kol": 1}]
                    }},
                    {"type": "success", "text": "Запись успешно внесена в CRM Vogue Beauty по API! Лид реактивирован. Ожидаемая выручка: +2 800 ₽."}
                ]
            },
            {
                "client_phone": "79094005566",
                "client_name": "Смирнова Юлия Викторовна",
                "steps": [
                    {"type": "info", "text": "Анализ профиля клиента Смирнова Ю.В. Баланс депозита: 0,00 р. Предыдущая услуга: Сложное окрашивание."},
                    {"type": "send", "text": "Добрый день, Юлия! 🌸 Салон красоты Vogue Beauty дарит вам в этом месяце специальный бонус: при записи на сложное окрашивание волос, глубокий восстанавливающий уход за 1500₽ вы получаете полностью в ПОДАРОК! 💆‍♀️\n\nХотите подобрать удобное время?"},
                    {"type": "delay", "duration": 2000},
                    {"type": "receive", "text": "Здравствуйте! Окрашивание как раз нужно обновить. А сколько стоит у вас сейчас Airtouch? И делает ли его мастер Кристина?"},
                    {"type": "delay", "duration": 1200},
                    {"type": "ai_reply", "text": "Сложное окрашивание Airtouch у нас стоит 5 000 руб. Да, Кристина — наш ведущий топ-стилист, она делает потрясающие плавные переходы! И уход для вас будет совершенно бесплатным по акции. Подыскать для вас свободные окошки к Кристине на этой неделе?"},
                    {"type": "delay", "duration": 1800},
                    {"type": "receive", "text": "Да, посмотрите на пятницу вечер или субботу утро."},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_reply", "text": "К Кристине есть отличные слоты:\n- Пятница (3 июля) в 17:00\n- Суббота (4 июля) в 10:00\n\nКакое время вам зарезервировать?"},
                    {"type": "delay", "duration": 1500},
                    {"type": "receive", "text": "Давайте в субботу в 10 утра."},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_booking", "text": "Записываю вас... 💅"},
                    {"type": "order_created", "order": {
                        "parent_name": "Юлия Смирнова",
                        "phone": "79094005566",
                        "service": "Сложное окрашивание Airtouch",
                        "booking_time": "Суббота, 10:00",
                        "master": "Кристина",
                        "descr": "Реактивация базы: Airtouch + подарок уход",
                        "products": [{"sku": 104, "kol": 1}]
                    }},
                    {"type": "success", "text": "Запись успешно зарегистрирована в CRM! Лид реактивирован. Ожидаемая выручка: +5 000 ₽."}
                ]
            }
        ]
    else:
        # Для Кибершколы
        script = [
            {
                "client_phone": "79889501234",
                "client_name": "Иванова Наталья Петровна",
                "steps": [
                    {"type": "info", "text": "Анализ профиля клиента Иванова Н.П. Предыдущий курс: Scratch (2025). Депозит: 1 500,00 р."},
                    {"type": "send", "text": "Здравствуйте, Наталья! 🚀 Это ИИ-ассистент IT-школы «Новое поколение». Мы заглянули в журнал успеваемости и увидели, что Матвей делал отличные проекты на Scratch в прошлом году! Сейчас у нас стартует новый летний интенсив по логике в Minecraft (8-10 лет).\n\n💡 Кстати, у вас на балансе остался неиспользованный Депозит: 1 500,00 р. Мы можем полностью списать его в счет оплаты нового курса, а также подарить скидку 10%!\n\nХотите записать Матвея на бесплатный пробный урок в эту субботу?"},
                    {"type": "delay", "duration": 1800},
                    {"type": "receive", "text": "Здравствуйте! Ой, про депозит помню, отлично. А во сколько в субботу проходит занятие?"},
                    {"type": "delay", "duration": 1200},
                    {"type": "ai_reply", "text": "В эту субботу группы по Minecraft стартуют в 11:00 и в 14:00. Пробный урок длится 45 минут. Какое время вам и Матвею было бы удобнее?"},
                    {"type": "delay", "duration": 1500},
                    {"type": "receive", "text": "Давайте в 14:00. И подскажите, сколько уроков в абонементе и какая полная цена?"},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_reply", "text": "Записала Матвея на субботу в 14:00! По поводу стоимости: групповой абонемент на 8 уроков стоит 4 000 руб. С учетом вашего депозита в 1 500 руб. и скидки 10% (400 руб.), доплата за весь курс составит всего 2 100 руб.!\n\nБудем ждать Матвея на уроке?"},
                    {"type": "delay", "duration": 1200},
                    {"type": "receive", "text": "Да, отлично, мы придем! Спасибо."},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_booking", "text": "Регистрирую сделку в AlfaCRM... ⚙️"},
                    {"type": "order_created", "order": {
                        "parent_name": "Наталья Иванова",
                        "phone": "79889501234",
                        "child_name": "Матвей",
                        "child_age": "9",
                        "trial_time": "Суббота, 14:00",
                        "descr": "Реактивация спящей базы. Списание депозита 1500р + скидка 10% на Minecraft.",
                        "products": [{"sku": 102, "kol": 1}]
                    }},
                    {"type": "success", "text": "Заявка успешно создана в AlfaCRM по API! Лид реактивирован. Ожидаемая выручка: +4 000 ₽."}
                ]
            },
            {
                "client_phone": "79518009900",
                "client_name": "Попов Дмитрий Александрович",
                "steps": [
                    {"type": "info", "text": "Анализ профиля клиента Попов Д.А. Предыдущий курс: Робототехника (2025). Депозит: 500,00 р."},
                    {"type": "send", "text": "Добрый день, Дмитрий! 🤖 Кибершкола «Новое поколение» приветствует вас. Артем в прошлом году собрал отличные схемы на Робототехнике! Мы обновили конструкторы и запустили продвинутый курс «Робототехника и Arduino (с пайкой и программированием на C++)».\n\nДля Артема как для выпускника действует специальное предложение: скидка 15% и списание ваших 500 руб. депозита. Записать Артема на пробный урок в субботу в 11:00?"},
                    {"type": "delay", "duration": 2200},
                    {"type": "receive", "text": "Привет! А с какого возраста этот курс? Артему сейчас 11 исполнилось, подойдет?"},
                    {"type": "delay", "duration": 1200},
                    {"type": "ai_reply", "text": "Да, курс Arduino идеально рассчитан на ребят 9-12 лет! В 11 лет они уже отлично понимают основы схемотехники, учатся паять настоящие датчики и программировать микроконтроллеры. Артему точно понравится после базовой робототехники. В субботу в 11:00 как раз стартует новая группа, есть свободное место. Забронировать?"},
                    {"type": "delay", "duration": 1500},
                    {"type": "receive", "text": "Да, запишите нас на субботу на 11:00."},
                    {"type": "delay", "duration": 1000},
                    {"type": "ai_booking", "text": "Создаю карточку в AlfaCRM... 🤖"},
                    {"type": "order_created", "order": {
                        "parent_name": "Дмитрий Попов",
                        "phone": "79518009900",
                        "child_name": "Артем",
                        "child_age": "11",
                        "trial_time": "Суббота, 11:00",
                        "descr": "Реактивация базы: Arduino после Робототехники. Скидка 15% + 500р депозит.",
                        "products": [{"sku": 103, "kol": 1}]
                    }},
                    {"type": "success", "text": "Заявка успешно занесена в CRM! Лид реактивирован. Ожидаемая выручка: +3 680 ₽."}
                ]
            }
        ]
        
    return {"status": "success", "script": script}


class RecordReactivationOrderRequest(BaseModel):
    business_type: str
    name: str
    phone: str
    address: str
    descr: str
    products: list

@router.post("/reactivation/record_order")
async def record_reactivation_order(req: RecordReactivationOrderRequest):
    mock_order = {
        "business_type": req.business_type,
        "name": req.name,
        "phone": req.phone,
        "address": req.address,
        "products": req.products,
        "descr": req.descr,
        "status": "Реактивация (ИИ-рассылка)"
    }
    order_id = store.add_order(mock_order)
    return {"status": "success", "order_id": order_id}



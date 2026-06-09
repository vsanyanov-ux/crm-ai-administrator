import os
import requests
import logging
import json
import re
import time

logger = logging.getLogger(__name__)

# Промпты для ИИ-Администраторов различных сфер бизнеса загружаются динамически из внешних Markdown-файлов.
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent / "prompts"

# Global cache for system prompts from Langfuse Registry
_prompt_cache = {}
_prompt_cache_time = {}
PROMPT_CACHE_TTL_SECONDS = 300.0  # 5 minutes TTL

def load_prompt_from_file(business_type: str) -> str:
    """
    Загружает промпт из локального файла prompts/<business_type>.md с фолбеком на pizza.md.
    """
    file_path = PROMPTS_DIR / f"{business_type}.md"
    if file_path.exists():
        try:
            return file_path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Ошибка при чтении файла промпта {file_path}: {e}")
            
    # Фолбек на дефолтный бизнес (pizza)
    default_path = PROMPTS_DIR / "pizza.md"
    if default_path.exists():
        try:
            return default_path.read_text(encoding="utf-8")
        except Exception:
            pass
    return ""

def get_system_prompt(business_type: str) -> str:
    """
    Пытается получить промпт из Langfuse Prompt Registry с кэшированием в памяти.
    Если не удается (или сервис выключен), делает фолбек на локальный файл.
    """
    global _prompt_cache, _prompt_cache_time
    now = time.time()
    
    if business_type in _prompt_cache:
        cached_time = _prompt_cache_time[business_type]
        if now - cached_time < PROMPT_CACHE_TTL_SECONDS:
            logger.debug(f"Получен промпт '{business_type}' из локального кэша.")
            return _prompt_cache[business_type]
            
    try:
        from langfuse_metrics import get_langfuse_client
        lf = get_langfuse_client()
        if lf:
            # Имя промпта в Langfuse Registry
            prompt_name = f"crm-ai-admin-{business_type}"
            lf_prompt = lf.get_prompt(prompt_name)
            if lf_prompt:
                logger.info(f"Промпт '{prompt_name}' успешно получен из Langfuse Prompt Registry")
                _prompt_cache[business_type] = lf_prompt.prompt
                _prompt_cache_time[business_type] = now
                return lf_prompt.prompt
    except Exception as e:
        logger.debug(f"Не удалось получить промпт '{business_type}' из Langfuse (Registry/Сеть): {e}")
        
    # Local fallback
    local_prompt = load_prompt_from_file(business_type)
    _prompt_cache[business_type] = local_prompt
    _prompt_cache_time[business_type] = now
    return local_prompt

class DynamicSystemPrompts:
    """
    Класс-заглушка под словарь, обеспечивающий динамическую загрузку промптов 
    без необходимости менять обращения к yandex_gpt.SYSTEM_PROMPTS во всем проекте.
    """
    def get(self, business_type: str, default: str = "") -> str:
        val = get_system_prompt(business_type)
        return val if val else default

    def __getitem__(self, item: str) -> str:
        val = get_system_prompt(item)
        if not val:
            raise KeyError(item)
        return val

SYSTEM_PROMPTS = DynamicSystemPrompts()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "yandex").strip().lower()
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_API_URL = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1/chat/completions").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()
DEEPSEEK_USE_MESSAGES = os.getenv("DEEPSEEK_USE_MESSAGES", "true").strip().lower() in ("1", "true", "yes")


def build_conversation_input(prompt: str, history: list) -> str:
    conversation = [f"### Системное сообщение:\n{prompt.strip()}"]
    for msg in history:
        role = "Пользователь" if msg.get("role") == "user" else "Ассистент"
        text = msg.get("text", "").strip() or "..."
        conversation.append(f"\n### {role}:\n{text}")
    return "\n".join(conversation)


def extract_text_from_llm_result(result: dict) -> str:
    if isinstance(result, str):
        return result
    if not isinstance(result, dict):
        return str(result)

    if "text" in result and isinstance(result["text"], str):
        return result["text"]
    if "output" in result and isinstance(result["output"], str):
        return result["output"]
    if "message" in result:
        message = result["message"]
        if isinstance(message, dict):
            for key in ("text", "content", "output"):
                if key in message and isinstance(message[key], str):
                    return message[key]
        if isinstance(message, str):
            return message
    if "choices" in result and isinstance(result["choices"], list) and result["choices"]:
        choice = result["choices"][0]
        if isinstance(choice, dict):
            for key in ("text", "message", "content", "output"):
                if key in choice and isinstance(choice[key], str):
                    return choice[key]
            if "message" in choice and isinstance(choice["message"], dict):
                for key in ("text", "content"):
                    if key in choice["message"] and isinstance(choice["message"][key], str):
                        return choice["message"][key]
    if "result" in result:
        return extract_text_from_llm_result(result["result"])
    return json.dumps(result, ensure_ascii=False)


def generate_mock_response(user_text: str, history: list, business_type: str = "pizza") -> str:
    """
    Генерирует ответы эмуляции (MOCK) в зависимости от выбранного типа бизнеса.
    """
    user_text_lower = user_text.lower()
    
    if business_type == "cyberschool":
        if "инициализация чата" in user_text_lower or "системное уведомление" in user_text_lower:
            course = "программированию на Python" if "104" in user_text_lower else "Scratch"
            return f"Здравствуйте! Я вижу, вы интересуетесь курсом по {course}. Это отличный выбор для старта! Подскажите, сколько лет вашему ребенку и как его зовут? Я с радостью подберу группу и предложу бесплатное пробное занятие!"
        
        if "привет" in user_text_lower or "здравствуй" in user_text_lower:
            return "Здравствуйте! Вас приветствует ИИ-консультант кибершколы 'Новое поколение'. 🚀 У нас дети учатся программированию, созданию игр и робототехнике. Хотите записать ребенка на бесплатный пробный урок?"
            
        if "почему" in user_text_lower or "зачем" in user_text_lower or "полезно" in user_text_lower:
            return "Занятия IT развивают у детей логическое и алгоритмическое мышление, творческие способности и помогают в школьной математике! Кроме того, это отличный задел для будущей высокооплачиваемой профессии. Запишемся на пробное бесплатное занятие, чтобы ребенок сам попробовал?"

        # Обработка перехваченных системных уведомлений в эмуляторе
        if "результат проверки расписания:" in user_text_lower:
            if "свободно" in user_text_lower:
                match_dt = re.search(r"выбранное время (.*?) на дату (.*?) свободно", user_text, re.IGNORECASE)
                time_val = match_dt.group(1) if match_dt else "14:00"
                date_val = match_dt.group(2) if match_dt else "субботу"
                return f"Отлично! Я сверился с расписанием: время {time_val} на дату {date_val} полностью свободно. Напишите, пожалуйста, ваше имя, контактный телефон, имя ребенка и его возраст (от 5 до 18 лет), чтобы я завершил бронирование!"
            elif "занято" in user_text_lower:
                match_dt = re.search(r"выбранное время (.*?) на дату (.*?)[ \. \]]", user_text, re.IGNORECASE)
                time_val = match_dt.group(1) if match_dt else "14:00"
                match_alt = re.search(r"Свободные слоты в этот день: (.*?)\.", user_text, re.IGNORECASE)
                alternatives = match_alt.group(1) if match_alt else "10:00, 12:00, 16:00, 18:00"
                return f"К сожалению, время {time_val} на этот день уже занято. Но в этот день свободны другие окна: {alternatives}. Какое время вам больше подходит?"

        # Пользователь предложил время
        if "14:00" in user_text_lower or "14.00" in user_text_lower:
            return "Минутку, сейчас я проверю наше расписание на субботу 14:00...\n\n[CHECK_SLOT]{\"date\": \"2026-06-06\", \"time\": \"14:00\"}[/CHECK_SLOT]"
        if "12:00" in user_text_lower or "12.00" in user_text_lower:
            return "Секунду, сверяюсь с календарем на 12:00...\n\n[CHECK_SLOT]{\"date\": \"2026-06-06\", \"time\": \"12:00\"}[/CHECK_SLOT]"

        if "пробн" in user_text_lower or "записа" in user_text_lower or "да" in user_text_lower or "хочу" in user_text_lower or "python" in user_text_lower or "scratch" in user_text_lower:
            return "Отлично! Для записи на бесплатный пробный урок мне понадобятся: имя ребенка, его возраст и желаемый день/время (например, суббота 14:00)."

        # Эмуляция отправки данных после прохождения всех этапов
        if any(char.isdigit() for char in user_text) and ("лет" in user_text_lower or "возраст" in user_text_lower or "+" in user_text or "суббот" in user_text_lower or "воскрес" in user_text_lower):
            return (
                "Супер! Записал вас на пробный урок. Мы ждем вас! Наш преподаватель подготовит персональное рабочее место. До встречи!\n\n"
                "[ORDER_JSON]\n"
                "{\n"
                '  "parent_name": "Татьяна (Родитель)",\n'
                '  "phone": "+79998887766",\n'
                '  "child_name": "Алексей",\n'
                '  "child_age": "10",\n'
                '  "trial_time": "Суббота 14:00",\n'
                '  "descr": "Курс: Python. Пробное бесплатное занятие (Эмуляция)",\n'
                '  "products": [\n'
                '    {"sku": 104, "kol": 1}\n'
                '  ]\n'
                "}\n"
                "[/ORDER_JSON]"
            )
        return "Подскажите, пожалуйста, имя вашего ребенка, его возраст, ваш телефон и удобное время для пробного занятия."

    elif business_type == "realty":
        if "инициализация чата" in user_text_lower or "системное уведомление" in user_text_lower:
            service = "просмотр 1-комн. квартиры" if "104" in user_text_lower else "консультацию по ипотеке"
            return f"Здравствуйте! Я вижу, вы интересуетесь услугой '{service}'. С удовольствием проконсультирую вас! Напишите, пожалуйста, какую недвижимость вы ищете, какой у вас примерный бюджет и как я могу к вам обращаться?"
        
        if "привет" in user_text_lower or "здравствуй" in user_text_lower:
            return "Здравствуйте! Вас приветствует ИИ-риелтор премиального агентства недвижимости 'Royal Estate'. 🏢 Мы помогаем выгодно купить, продать или арендовать жилье. Хотите записаться на консультацию или просмотр объекта?"

        if "просмотр" in user_text_lower or "купить" in user_text_lower or "квартир" in user_text_lower or "ипотек" in user_text_lower or "запис" in user_text_lower or "да" in user_text_lower:
            return "Отличный выбор! Чтобы договориться о встрече или просмотре, укажите ваше имя, контактный телефон, интересующий объект или услугу, а также удобные дату и время."

        if any(char.isdigit() for char in user_text) and ("бюджет" in user_text_lower or "млн" in user_text_lower or "руб" in user_text_lower or "встреч" in user_text_lower or "просмотр" in user_text_lower or "+" in user_text):
            return (
                "Спасибо! Встреча успешно запланирована. Наш ведущий специалист свяжется с вами для подтверждения деталей. Будем рады помочь вам найти идеальный дом!\n\n"
                "[ORDER_JSON]\n"
                "{\n"
                '  "client_name": "Александр",\n'
                '  "phone": "+79051112233",\n'
                '  "booking_time": "Четверг 14:00",\n'
                '  "property_type": "Просмотр 1-комн. квартиры в ЖК \'Панорама\'",\n'
                '  "budget": "до 12 млн руб.",\n'
                '  "descr": "Тестовый заказ через режим эмуляции Royal Estate",\n'
                '  "products": [\n'
                '    {"sku": 104, "kol": 1}\n'
                '  ]\n'
                "}\n"
                "[/ORDER_JSON]"
            )
        return "Пожалуйста, укажите ваши имя, телефон, интересующий объект/услугу и удобное время для встречи."

    elif business_type == "salon":
        if "инициализация чата" in user_text_lower or "системное уведомление" in user_text_lower:
            service = "стрижку" if "101" in user_text_lower else "маникюр"
            return f"Добрый день! Вы выбрали услугу '{service}' в нашем салоне 'Vogue'. ✨ К какому мастеру вы бы хотели записаться или вам подобрать удобное время у любого свободного специалиста?"
            
        if "привет" in user_text_lower or "здравствуй" in user_text_lower:
            return "Здравствуйте! Салон красоты 'Vogue' приветствует вас. ✨ Мы предлагаем премиальные услуги стрижки, окрашивания, маникюра и косметологии. Желаете записаться на процедуру?"

        if "стриж" in user_text_lower or "маникюр" in user_text_lower or "макияж" in user_text_lower or "запис" in user_text_lower or "да" in user_text_lower:
            return "С удовольствием запишем вас! Напишите ваше имя, телефон, желаемую услугу, удобную дату/время и есть ли у вас предпочтения по мастеру."

        if any(char.isdigit() for char in user_text) and ("мастер" in user_text_lower or "ногт" in user_text_lower or "волос" in user_text_lower or "+" in user_text or "завтра" in user_text_lower):
            return (
                "Чудесно! Вы записаны в салон Vogue. За час до визита мы пришлем вам напоминание. Ждем вас для создания красоты!\n\n"
                "[ORDER_JSON]\n"
                "{\n"
                '  "client_name": "Елена",\n'
                '  "phone": "+79554443322",\n'
                '  "booking_time": "Пятница 18:00",\n'
                '  "service": "Маникюр с покрытием гель-лак",\n'
                '  "master": "Анастасия",\n'
                '  "descr": "Мастер: Анастасия. Ждет чая/кофе",\n'
                '  "products": [\n'
                '    {"sku": 102, "kol": 1}\n'
                '  ]\n'
                "}\n"
                "[/ORDER_JSON]"
            )
        return "Пожалуйста, напишите ваше имя, телефон, выбранную услугу и желаемое время, чтобы я оформила бронирование."

    else:
        # Default pizza mock
        if "инициализация чата с корзиной" in user_text_lower or "системное уведомление" in user_text_lower:
            pizza_name = "Пепперони" if "102" in user_text_lower else "Маргариту"
            return f"Здравствуйте! Я вижу, что вы отложили в корзину пиццу {pizza_name}. Отличный итальянский вкус! Желаете добавить к ней наш фирменный чесночный соус для бортиков всего за 50 рублей?"

        if "привет" in user_text_lower or "здравствуй" in user_text_lower:
            return "Здравствуйте! Вас приветствует цифровой администратор пиццерии 'Pizza Bella'. Что бы вы хотели заказать? У нас есть вкуснейшие Маргарита (600р) и Пепперони (700р)!"
        
        if "маргарит" in user_text_lower or "пепперон" in user_text_lower:
            pizza = "Маргарита" if "маргарит" in user_text_lower else "Пепперони"
            return f"Отличный выбор! Добавить к пицце {pizza} наш фирменный чесночный соус за 50 рублей или прохладную Кока-Колу за 150 рублей?"
        
        if "соус" in user_text_lower or "да" in user_text_lower or "колу" in user_text_lower or "кола" in user_text_lower:
            return "Записал! Для оформления заказа, пожалуйста, напишите ваше имя, телефон и адрес доставки (улица, дом, квартира)."
        
        if any(char.isdigit() for char in user_text) and ("улиц" in user_text_lower or "дом" in user_text_lower or "кв" in user_text_lower or "квартир" in user_text_lower or "+" in user_text):
            return (
                "Спасибо за заказ! Все данные приняты, пицца уже готовится. Ожидайте в течение 40 минут.\n\n"
                "[ORDER_JSON]\n"
                "{\n"
                '  "name": "Иван",\n'
                '  "phone": "+79054791881",\n'
                '  "street": "Карла Маркса",\n'
                '  "home": "21",\n'
                '  "apart": "12",\n'
                '  "pod": "1",\n'
                '  "et": "3",\n'
                '  "descr": "Тестовый заказ через режим эмуляции Pizza Bella",\n'
                '  "products": [\n'
                '    {"sku": 102, "kol": 1},\n'
                '    {"sku": 202, "kol": 1}\n'
                '  ]\n'
                "}\n"
                "[/ORDER_JSON]"
            )
        
        return "Я вас понял. Подскажите, какую пиццу вы хотите заказать и куда доставить?"


class LLMResponse(str):
    """
    Подкласс str для передачи количества токенов вместе с текстом ответа.
    """
    def __new__(cls, content: str, input_tokens: int = 0, output_tokens: int = 0, constructed_prompt: str = None):
        obj = super().__new__(cls, content)
        obj.input_tokens = input_tokens
        obj.output_tokens = output_tokens
        obj.constructed_prompt = constructed_prompt
        return obj

def estimate_tokens(text: str) -> int:
    """
    Грубая оценка количества токенов для русскоязычного текста (в среднем 3.5 символа на токен).
    """
    return len(text) // 3 + 5

def trim_history_by_tokens(history: list, max_tokens: int = 2500) -> list:
    """
    Обрезает историю сообщений с конца, чтобы суммарный размер сообщений в токенах 
    не превышал max_tokens.
    """
    trimmed = []
    total_tokens = 0
    for msg in reversed(history):
        text = msg.get("text", "")
        tokens = estimate_tokens(text) + 10  # 10 токенов запас на служебную разметку
        if total_tokens + tokens > max_tokens:
            break
        trimmed.append(msg)
        total_tokens += tokens
    return list(reversed(trimmed))

def call_yandex_provider(api_key: str, folder_id: str, history: list, business_type: str = "pizza", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    """
    Отправляет историю переписки с соответствующим системным промптом в YandexGPT.
    Возвращает LLMResponse (который наследует str и содержит input_tokens и output_tokens).
    """
    # Выбираем промпт под текущий бизнес
    prompt = SYSTEM_PROMPTS.get(business_type, SYSTEM_PROMPTS["pizza"])
    
    # Динамически подставляем текущую дату с указанием дня недели
    from datetime import datetime
    now_dt = datetime.now()
    weekdays_ru = {
        0: "понедельник",
        1: "вторник",
        2: "среда",
        3: "четверг",
        4: "пятница",
        5: "суббота",
        6: "воскресенье"
    }
    current_date = f"{now_dt.strftime('%Y-%m-%d')} ({weekdays_ru[now_dt.weekday()]})"
    prompt = prompt.replace("{current_date}", current_date)
    
    # Инжектируем справочник дат
    try:
        from datetime import timedelta
        weekdays_list_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
        lines = []
        
        # Генерируем ровно 7 дней, чтобы каждый день недели встречался ровно 1 раз без дубликатов
        for i in range(7):
            dt = now_dt + timedelta(days=i)
            day_name = weekdays_list_ru[dt.weekday()]
            if i == 0:
                label = f"{day_name} (сегодня)"
            elif i == 1:
                label = f"{day_name} (завтра)"
            elif i == 2:
                label = f"{day_name} (послезавтра)"
            else:
                label = day_name
            lines.append(f"- {label}: {dt.strftime('%Y-%m-%d')}")
            
        date_mapping = (
            "### [СПРАВОЧНИК ДАТ ДЛЯ ТЕГОВ CHECK_SLOT]\n"
            "Используй этот справочник для точного определения даты YYYY-MM-DD при формировании тега [CHECK_SLOT]:\n"
            + "\n".join(lines)
        )
        prompt += f"\n\n{date_mapping}"
    except Exception as de:
        logger.error(f"Ошибка при генерации справочника дат: {de}")
    
    # Динамически инжектируем накопленный Session State (память сущностей) в системный промпт
    if session_id:
        try:
            from database import store
            state = store.get_session_state(session_id)
            if state:
                active_state = {k: v for k, v in state.items() if v is not None and v != ""}
                if active_state:
                    state_lines = []
                    for k, v in active_state.items():
                        label = k
                        if k in ("name", "client_name", "parent_name"):
                            label = "Имя контакта"
                        elif k == "phone":
                            label = "Телефон"
                        elif k in ("street", "trial_time", "booking_time"):
                            label = "Время / Улица доставки"
                        elif k in ("home", "child_age", "property_type", "service"):
                            label = "Дом / Возраст ребенка / Услуга"
                        elif k in ("apart", "child_name", "budget"):
                            label = "Квартира / Имя ребенка / Бюджет"
                        
                        state_lines.append(f"- {label}: {v}")
                    
                    state_text = "\n\n### [ТЕКУЩИЕ ИЗВЕСТНЫЕ ДАННЫЕ КЛИЕНТА]\n" + "\n".join(state_lines) + "\n(Используй эти данные при подтверждении. Ни в коем случае не запрашивай их повторно!)"
                    prompt += state_text
                    logger.info(f"Сессия {session_id}. Инжектированы сущности в промпт: {active_state}")
        except Exception as e:
            logger.error(f"Ошибка при инжекции session_state в промпт: {e}")
            
    # Добавляем дополнительный контекст (например, расписание)
    if additional_context:
        prompt += f"\n\n{additional_context}"

    # Если API-ключи отсутствуют, возвращаем mock-ответ с заполненным constructed_prompt
    if not api_key or api_key == "your_yandex_api_key_here" or not folder_id or folder_id == "your_folder_id_here":
        last_user_message = history[-1]["text"] if history else ""
        text = generate_mock_response(last_user_message, history, business_type)
        # Примерная оценка токенов для mock-режима (3-4 символа на токен кириллицы)
        input_tokens = sum(len(msg.get("text", "")) for msg in history) // 3
        output_tokens = len(text) // 3
        
        response_obj = LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
        if session_id:
            try:
                from langfuse_metrics import log_session_generation
                log_session_generation(
                    session_id=session_id,
                    business_type=business_type,
                    messages=history,
                    ai_raw_reply=text,
                    model_name="yandexgpt-mock",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    trace_id=trace_id
                )
            except Exception as le:
                logger.error(f"Failed to log mock generation to Langfuse: {le}")
        return response_obj

    url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
    headers = {
        "Authorization": f"Api-Key {api_key}",
        "Content-Type": "application/json"
    }
    
    messages = [{"role": "system", "text": prompt}]
    for msg in history:
        msg_text = msg.get("text", "").strip()
        if not msg_text:
            msg_text = "..."
        messages.append({
            "role": "user" if msg["role"] == "user" else "assistant",
            "text": msg_text
        })
        
    model_name = os.getenv("YANDEX_MODEL", "yandexgpt-5.1")
    if model_name.startswith("gpt://"):
        model_uri = model_name
    else:
        model_uri = f"gpt://{folder_id}/{model_name}"

    payload = {
        "modelUri": model_uri,
        "completionOptions": {
            "stream": False,
            "temperature": 0.3,
            "maxTokens": "2000"
        },
        "messages": messages
    }
    
    logger.info(f"YandexGPT Request Payload: {json.dumps(payload, ensure_ascii=False)}")
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        if response.status_code == 200:
            result = response.json()
            text = result["result"]["alternatives"][0]["message"]["text"]
            
            # Извлекаем статистику использования токенов
            usage = result.get("result", {}).get("usage", {})
            input_tokens = int(usage.get("inputTextTokens", 0))
            output_tokens = int(usage.get("completionTokens", 0))
            
            response_obj = LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
            if session_id:
                try:
                    from langfuse_metrics import log_session_generation
                    log_session_generation(
                        session_id=session_id,
                        business_type=business_type,
                        messages=history,
                        ai_raw_reply=text,
                        model_name=model_name,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        trace_id=trace_id
                    )
                except Exception as le:
                    logger.error(f"Failed to log generation to Langfuse: {le}")
            return response_obj
        else:
            logger.error(f"YandexGPT API Error: {response.status_code}, Response: {response.text}")
            err_text = f"Ошибка YandexGPT API ({response.status_code}). Попробуйте позже."
            return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
    except Exception as e:
        logger.exception("Исключение при обращении к YandexGPT")
        err_text = f"Ошибка при подключении к YandexGPT: {str(e)}"
        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)




def call_deepseek(api_key: str, history: list, business_type: str = "pizza", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    prompt = SYSTEM_PROMPTS.get(business_type, SYSTEM_PROMPTS["pizza"])
    from datetime import datetime
    now_dt = datetime.now()
    weekdays_ru = {
        0: "понедельник",
        1: "вторник",
        2: "среда",
        3: "четверг",
        4: "пятница",
        5: "суббота",
        6: "воскресенье"
    }
    current_date = f"{now_dt.strftime('%Y-%m-%d')} ({weekdays_ru[now_dt.weekday()]})"
    prompt = prompt.replace("{current_date}", current_date)

    try:
        from datetime import timedelta
        weekdays_list_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
        lines = []
        for i in range(7):
            dt = now_dt + timedelta(days=i)
            day_name = weekdays_list_ru[dt.weekday()]
            if i == 0:
                label = f"{day_name} (сегодня)"
            elif i == 1:
                label = f"{day_name} (завтра)"
            elif i == 2:
                label = f"{day_name} (послезавтра)"
            else:
                label = day_name
            lines.append(f"- {label}: {dt.strftime('%Y-%m-%d')}")

        date_mapping = (
            "### [СПРАВОЧНИК ДАТ ДЛЯ ТЕГОВ CHECK_SLOT]\n"
            "Используй этот справочник для точного определения даты YYYY-MM-DD при формировании тега [CHECK_SLOT]:\n"
            + "\n".join(lines)
        )
        prompt += f"\n\n{date_mapping}"
    except Exception as de:
        logger.error(f"Ошибка при генерации справочника дат: {de}")

    if session_id:
        try:
            from database import store
            state = store.get_session_state(session_id)
            if state:
                active_state = {k: v for k, v in state.items() if v is not None and v != ""}
                if active_state:
                    state_lines = []
                    for k, v in active_state.items():
                        label = k
                        if k in ("name", "client_name", "parent_name"):
                            label = "Имя контакта"
                        elif k == "phone":
                            label = "Телефон"
                        elif k in ("street", "trial_time", "booking_time"):
                            label = "Время / Улица доставки"
                        elif k in ("home", "child_age", "property_type", "service"):
                            label = "Дом / Возраст ребенка / Услуга"
                        elif k in ("apart", "child_name", "budget"):
                            label = "Квартира / Имя ребенка / Бюджет"
                        state_lines.append(f"- {label}: {v}")

                    state_text = "\n\n### [ТЕКУЩИЕ ИЗВЕСТНЫЕ ДАННЫЕ КЛИЕНТА]\n" + "\n".join(state_lines) + "\n(Используй эти данные при подтверждении. Ни в коем случае не запрашивай их повторно!)"
                    prompt += state_text
                    logger.info(f"Сессия {session_id}. Инжектированы сущности в промпт: {active_state}")
        except Exception as e:
            logger.error(f"Ошибка при инжекции session_state в промпт: {e}")

    if additional_context:
        prompt += f"\n\n{additional_context}"

    if not api_key or api_key == "your_yandex_api_key_here":
        last_user_message = history[-1]["text"] if history else ""
        text = generate_mock_response(last_user_message, history, business_type)
        input_tokens = sum(len(msg.get("text", "")) for msg in history) // 3
        output_tokens = len(text) // 3
        response_obj = LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
        if session_id:
            try:
                from langfuse_metrics import log_session_generation
                log_session_generation(
                    session_id=session_id,
                    business_type=business_type,
                    messages=history,
                    ai_raw_reply=text,
                    model_name="deepseek-mock",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    trace_id=trace_id
                )
            except Exception as le:
                logger.error(f"Failed to log mock generation to Langfuse: {le}")
        return response_obj

    url = DEEPSEEK_API_URL
    if not url.endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    if DEEPSEEK_USE_MESSAGES:
        messages = [{"role": "system", "content": prompt}]
        for msg in history:
            messages.append({
                "role": msg["role"],
                "content": msg.get("text", "").strip() or "..."
            })
        payload = {
            "model": os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
            "messages": messages,
            "temperature": 0.3,
            "max_output_tokens": 2000
        }
    else:
        payload = {
            "model": os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
            "input": build_conversation_input(prompt, history),
            "temperature": 0.3,
            "max_output_tokens": 2000
        }

    logger.info(f"DeepSeek Request Payload: {json.dumps(payload, ensure_ascii=False)}")
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        if response.status_code == 200:
            result = response.json()
            text = extract_text_from_llm_result(result)
            usage = result.get("usage", {}) if isinstance(result, dict) else {}
            input_tokens = int(usage.get("input_tokens", 0) or usage.get("inputTokens", 0) or 0)
            output_tokens = int(usage.get("output_tokens", 0) or usage.get("completionTokens", 0) or 0)
            response_obj = LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
            if session_id:
                try:
                    from langfuse_metrics import log_session_generation
                    log_session_generation(
                        session_id=session_id,
                        business_type=business_type,
                        messages=history,
                        ai_raw_reply=text,
                        model_name=os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        trace_id=trace_id
                    )
                except Exception as le:
                    logger.error(f"Failed to log generation to Langfuse: {le}")
            return response_obj
        else:
            logger.error(f"DeepSeek API Error: {response.status_code}, Response: {response.text}")
            err_text = f"Ошибка DeepSeek API ({response.status_code}). Попробуйте позже."
            return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
    except Exception as e:
        logger.exception("Исключение при обращении к DeepSeek")
        err_text = f"Ошибка при подключении к DeepSeek: {str(e)}"
        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)


def call_llm(api_key: str, folder_id: str, history: list, business_type: str = "pizza", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    provider = os.getenv("LLM_PROVIDER", LLM_PROVIDER).strip().lower()
    if provider == "deepseek":
        effective_key = os.getenv("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY) or api_key
        return call_deepseek(effective_key, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
    return call_yandex_provider(api_key, folder_id, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)


call_yandex_gpt = call_llm


def extract_order_json(text: str) -> dict:
    """
    Ищет теги [ORDER_JSON] и [/ORDER_JSON] в тексте и парсит JSON, 
    очищая его от возможных markdown-тегов разметки кода.
    """
    pattern = r"\[ORDER_JSON\](.*?)\[/ORDER_JSON\]"
    match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if match:
        json_str = match.group(1).strip()
        # Очищаем от ```json и ```
        json_str = re.sub(r"^```[a-zA-Z]*", "", json_str).strip()
        json_str = re.sub(r"```$", "", json_str).strip()
        try:
            order_data = json.loads(json_str)
            return order_data
        except json.JSONDecodeError:
            logger.error(f"Не удалось распарсить JSON заказа: {json_str}")
    return None


def clean_response_text(text: str) -> str:
    """
    Удаляет JSON-структуру из текста ответа и зачищает галлюцинации диалога (для Lite моделей).
    """
    pattern = r"\[ORDER_JSON\].*?\[/ORDER_JSON\]"
    cleaned = re.sub(pattern, "", text, flags=re.DOTALL | re.IGNORECASE)
    
    # 1. Если модель повторила историю диалога и вывела "Ассистент: ...",
    # забираем последнюю реплику ассистента.
    assistant_patterns = [r"(?i)ассистент\s*:", r"(?i)assistant\s*:"]
    for ap in assistant_patterns:
        parts = re.split(ap, cleaned)
        if len(parts) > 1:
            # Берём последний кусок (последнюю реплику ассистента)
            cleaned = parts[-1]
            
    # 2. Отрезаем любые галлюцинации продолжения диалога со стороны пользователя или системы
    # после реплики ассистента
    hallucination_patterns = [
        r"(?i)\n*пользователь\s*:",
        r"(?i)\n*user\s*:",
        r"\n*<system_feedback>",
        r"\n*\[CHECK_SLOT\]"
    ]
    for hp in hallucination_patterns:
        parts = re.split(hp, cleaned)
        if len(parts) > 1:
            cleaned = parts[0]
            
    return cleaned.strip()

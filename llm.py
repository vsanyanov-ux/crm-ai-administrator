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

# Global cache for system prompts (local files + Phoenix Prompt Registry)
_prompt_cache = {}
_prompt_cache_time = {}
PROMPT_CACHE_TTL_SECONDS = 300.0  # 5 minutes TTL

def load_prompt_from_file(business_type: str) -> str:
    """
    Загружает промпт из локального файла prompts/<business_type>.md с фолбеком на gladkaya.md / forma.md.
    """
    if business_type in ("salon", "cosmetology"):
        business_type = "gladkaya"
    file_path = PROMPTS_DIR / f"{business_type}.md"
    if file_path.exists():
        try:
            return file_path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Ошибка при чтении файла промпта {file_path}: {e}")
            
    # Фолбек на дефолтный бизнес (gladkaya, затем forma)
    default_path = PROMPTS_DIR / "gladkaya.md"
    if not default_path.exists():
        default_path = PROMPTS_DIR / "forma.md"
    if default_path.exists():
        try:
            return default_path.read_text(encoding="utf-8")
        except Exception:
            pass
    return ""

def format_regulations_block(business_type: str) -> str:
    """Формирует динамический блок активных регламентов и SOP из Личного Кабинета."""
    try:
        from database import get_store
        store = get_store(business_type)
        rules = store.regulations.list_regulations(business_type, active_only=True)
        if not rules:
            return ""

        # Разделяем на стандартные регламенты и пошаговые SOP (Скрипты продаж)
        sop_rules = [r for r in rules if r.get("category") == "sop"]
        standard_rules = [r for r in rules if r.get("category") != "sop"]

        lines = [
            "\n\n## 🛡️ АКТУАЛЬНЫЕ БИЗНЕС-РЕГЛАМЕНТЫ (ИЗ ЛИЧНОГО КАБИНЕТА CRM):",
            "> ⚠️ **ВНИМАНИЕ:** Правила ниже имеют АБСОЛЮТНЫЙ ПРИОРИТЕТ (OVERRIDE). Если любое правило из данного блока отличается от базовых инструкций (например, горизонт записи, стоп-факторы или скрипты) — БЕЗОГОВОРОЧНО следовать правилу из этого блока!\n"
        ]

        # 1. Сначала стандартные регламенты и запреты
        for r in standard_rules:
            sev_icon = "🛑" if r.get("severity") == "critical" else ("⚠️" if r.get("severity") == "warning" else "ℹ️")
            lines.append(f"- {sev_icon} **{r.get('title')}:** {r.get('rule_text')}")

        # 2. Затем пошаговые SOP и скрипты доведения до записи
        if sop_rules:
            lines.append("\n### 🎯 ПОШАГОВЫЕ СТАНДАРТЫ И SOP ДОВЕДЕНИЯ ДО ЗАПИСИ (ИЗ ЛК):")
            lines.append("> 💡 При запросе клиентом соответствующей услуги или процедуры СТРОГО вести диалог по этапам указанного SOP:\n")
            for r in sop_rules:
                lines.append(f"#### 📌 {r.get('title')}:")
                lines.append(f"{r.get('rule_text')}\n")

        return "\n".join(lines)
    except Exception as e:
        logger.debug(f"Could not format dynamic regulations: {e}")
        return ""


def get_system_prompt(business_type: str) -> str:
    """
    Пытается получить промпт из Phoenix Prompt Registry с кэшированием в памяти.
    Если не удается (или сервис выключен), делает фолбек на локальный файл + динамические регламенты из БД.
    """
    global _prompt_cache, _prompt_cache_time
    now = time.time()
    
    if business_type in _prompt_cache:
        cached_time = _prompt_cache_time[business_type]
        if now - cached_time < PROMPT_CACHE_TTL_SECONDS:
            logger.debug(f"Получен промпт '{business_type}' из локального кэша.")
            return _prompt_cache[business_type]
            
    if os.getenv("USE_PHOENIX_PROMPT_REGISTRY", "false").lower() in ("true", "1", "yes"):
        try:
            from metrics import get_phoenix_prompt
            prompt_name = f"crm-ai-admin-{business_type}"
            phoenix_prompt = get_phoenix_prompt(prompt_name)
            if phoenix_prompt:
                _prompt_cache[business_type] = phoenix_prompt
                _prompt_cache_time[business_type] = now
                return phoenix_prompt
        except Exception as e:
            logger.debug(f"Не удалось получить промпт '{business_type}' из Phoenix Prompt Registry: {e}")
        
    # Local fallback + Dynamic Regulations from DB
    local_prompt = load_prompt_from_file(business_type)
    reg_block = format_regulations_block(business_type)
    if "{regulations_block}" in local_prompt:
        local_prompt = local_prompt.replace("{regulations_block}", reg_block)
    elif reg_block:
        local_prompt += reg_block
    _prompt_cache[business_type] = local_prompt
    _prompt_cache_time[business_type] = now
    return local_prompt

class DynamicSystemPrompts:
    """
    Класс-заглушка под словарь, обеспечивающий динамическую загрузку промптов 
    без необходимости менять обращения к llm.SYSTEM_PROMPTS во всем проекте.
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

def clear_prompt_cache(business_type: str = None):
    global _prompt_cache, _prompt_cache_time
    if business_type:
        _prompt_cache.pop(business_type, None)
        _prompt_cache_time.pop(business_type, None)
        logger.info(f"Cleared prompt cache for: {business_type}")
    else:
        _prompt_cache.clear()
        _prompt_cache_time.clear()
        logger.info("Cleared all prompt caches.")
    # Also clear Phoenix-level cache
    try:
        from metrics import clear_prompt_cache as phoenix_clear
        phoenix_clear(business_type)
    except Exception:
        pass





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
                    if key in choice["message"] and isinstance(choice["message"][key], str) and choice["message"][key]:
                        return choice["message"][key]
                if choice["message"].get("reasoning") and isinstance(choice["message"]["reasoning"], str):
                    return choice["message"]["reasoning"]
    if "result" in result:
        return extract_text_from_llm_result(result["result"])
    return json.dumps(result, ensure_ascii=False)


def calculate_cost_usd(model_name: str, input_tokens: int, output_tokens: int) -> tuple[float, float]:
    """
    Calculate LLM cost directly in USD.
    Uses model-specific pricing and converts RUB to USD if needed.
    """
    from metrics import calculate_cost_rub
    usd_rate = float(os.getenv("USD_TO_RUB_RATE", 74.77))
    input_cost_rub, output_cost_rub = calculate_cost_rub(model_name, input_tokens, output_tokens)
    input_cost_usd = input_cost_rub / usd_rate
    output_cost_usd = output_cost_rub / usd_rate
    return input_cost_usd, output_cost_usd


def generate_mock_response(user_text: str, history: list, business_type: str = "salon") -> str:
    """
    Универсальный генератор MOCK ответов на базе конфигурации агента.
    """
    user_text_lower = user_text.lower()
    from agent_manager import agent_manager
    agent = agent_manager.get_agent(business_type)

    if "договор" in user_text_lower or "человек" in user_text_lower or "менеджер" in user_text_lower or "безнал" in user_text_lower:
        return "Передаю ваше обращение администратору. Пожалуйста, ожидайте.\n\n[TRANSFER_TO_HUMAN]"
    
    if "инициализация чата" in user_text_lower or "системное уведомление" in user_text_lower:
        return f"Здравствуйте! Вас приветствует {agent.name}. Чем я могу вам помочь?"

    all_history_text = " ".join([m.get("text", "") for m in history if isinstance(m, dict)]).lower() if history else user_text_lower

    # Если ввели цифры и пытаются отправить заказ
    if any(char.isdigit() for char in all_history_text) and ("запис" in all_history_text or "хочу" in all_history_text or "урок" in all_history_text or "номер" in all_history_text or "тел" in all_history_text or "+" in all_history_text or "пилинг" in all_history_text):

        # Генерируем универсальный JSON
        mock_data = {}
        for rule in agent.validation:
            field = rule.get("field")
            if field == "phone":
                mock_data[field] = "+79998887766"
            elif "age" in field:
                mock_data[field] = "10"
            elif field in ["client_name", "name", "parent_name"]:
                mock_data[field] = "Тестовый Пользователь"
            elif "time" in field or "date" in field:
                mock_data[field] = "Суббота 14:00"
            elif "street" in field:
                mock_data[field] = "Ленина"
            elif "home" in field:
                mock_data[field] = "1"
            elif "apart" in field:
                mock_data[field] = "1"
            else:
                mock_data[field] = f"Тестовое значение для {field}"
                
        mock_data["descr"] = f"Тестовый заказ через универсальный режим эмуляции: {agent.name}"
        mock_data["products"] = [{"sku": 104, "kol": 1}]
        
        import json
        json_str = json.dumps(mock_data, ensure_ascii=False, indent=2)
        return (
            f"Спасибо за заявку! Все данные приняты (режим эмуляции: {agent.name}).\n\n"
            "[ORDER_JSON]\n"
            f"{json_str}\n"
            "[/ORDER_JSON]"
        )

    if "привет" in user_text_lower or "здравствуй" in user_text_lower:
        return f"Здравствуйте! Я {agent.name}. Что вас интересует?"
        
    # Обработка перехваченных системных уведомлений в эмуляторе (check_slot)
    if "check_slot" in agent.features:
        if "результат проверки расписания:" in user_text_lower:
            if "свободно" in user_text_lower:
                return "Отлично! Слот свободен. Напишите ваши данные (имя, телефон) для завершения бронирования."
            elif "занято" in user_text_lower:
                return "К сожалению, это время занято. Выберите другое."
        # Если просят время
        if "14:00" in user_text_lower or "14.00" in user_text_lower:
            return "Минутку, сейчас я проверю наше расписание...\n\n[CHECK_SLOT]{\"date\": \"2026-06-06\", \"time\": \"14:00\"}[/CHECK_SLOT]"
            
    return "Пожалуйста, предоставьте необходимые данные для оформления."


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

def call_yandex_provider(api_key: str, folder_id: str, history: list, business_type: str = "salon", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    """
    Отправляет историю переписки с соответствующим системным промптом в YandexGPT.
    Возвращает LLMResponse (который наследует str и содержит input_tokens и output_tokens).
    """
    # Выбираем промпт под текущий бизнес
    prompt = SYSTEM_PROMPTS.get(business_type, SYSTEM_PROMPTS["salon"])
    
    # Динамически подставляем текущую дату с указанием дня недели
    from core.utils import get_msk_now
    now_dt = get_msk_now()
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
    from agent_manager import agent_manager
    agent = agent_manager.get_agent(business_type)
    
    if "check_slot" in agent.features:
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

    tracer = None
    try:
        from metrics import get_tracer
        tracer = get_tracer()
    except Exception as e:
        logger.error(f"Ошибка получения Phoenix tracer: {e}")

    # Если API-ключи отсутствуют, возвращаем mock-ответ с заполненным constructed_prompt
    if not api_key or api_key == "your_yandex_api_key_here" or not folder_id or folder_id == "your_folder_id_here":
        last_user_message = history[-1]["text"] if history else ""
        text = generate_mock_response(last_user_message, history, business_type)
        input_tokens = sum(len(msg.get("text", "")) for msg in history) // 3
        output_tokens = len(text) // 3
        response_obj = LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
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
    
    if tracer:
        try:
            from metrics import calculate_cost_rub
            from opentelemetry.trace import SpanKind, StatusCode
            from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues

            with tracer.start_as_current_span(
                "yandexgpt-generation",
                kind=SpanKind.CLIENT,
            ) as span:
                span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, "LLM")
                span.set_attribute(SpanAttributes.LLM_MODEL_NAME, model_name)
                span.set_attribute(SpanAttributes.INPUT_VALUE, str(messages))
                span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.JSON.value)
                if session_id:
                    span.set_attribute(SpanAttributes.SESSION_ID, session_id)
                try:
                    response = requests.post(url, headers=headers, json=payload, timeout=15)
                    if response.status_code == 200:
                        result = response.json()
                        text = result["result"]["alternatives"][0]["message"]["text"]
                        usage = result.get("result", {}).get("usage", {})
                        input_tokens = int(usage.get("inputTextTokens", 0))
                        output_tokens = int(usage.get("completionTokens", 0))

                        input_cost_usd, output_cost_usd = calculate_cost_usd(model_name, input_tokens, output_tokens)

                        span.set_attribute(SpanAttributes.OUTPUT_VALUE, text)
                        span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_PROMPT, input_tokens)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_COMPLETION, output_tokens)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_TOTAL, input_tokens + output_tokens)
                        span.set_attribute(SpanAttributes.LLM_COST_PROMPT, input_cost_usd)
                        span.set_attribute(SpanAttributes.LLM_COST_COMPLETION, output_cost_usd)
                        span.set_attribute(SpanAttributes.LLM_COST_TOTAL, input_cost_usd + output_cost_usd)
                        span.set_status(StatusCode.OK)
                        return LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
                    else:
                        logger.error(f"YandexGPT API Error: {response.status_code}, Response: {response.text}")
                        err_text = f"Ошибка YandexGPT API ({response.status_code}). Попробуйте позже."
                        span.set_status(StatusCode.ERROR, f"HTTP {response.status_code}")
                        span.set_attribute("error", True)
                        span.set_attribute("error.message", f"HTTP {response.status_code}")
                        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
                except Exception as e:
                    logger.exception("Исключение при обращении к YandexGPT")
                    err_text = f"Ошибка при подключении к YandexGPT: {str(e)}"
                    span.set_status(StatusCode.ERROR, str(e))
                    span.record_exception(e)
                    span.set_attribute("error", True)
                    span.set_attribute("error.message", str(e))
                    return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
        except Exception as tracer_err:
            logger.error(f"Ошибка в блоке трейсинга Phoenix (YandexGPT): {tracer_err}")

    # Фолбек вызова без Phoenix
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        if response.status_code == 200:
            result = response.json()
            text = result["result"]["alternatives"][0]["message"]["text"]
            usage = result.get("result", {}).get("usage", {})
            input_tokens = int(usage.get("inputTextTokens", 0))
            output_tokens = int(usage.get("completionTokens", 0))
            return LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
        else:
            logger.error(f"YandexGPT API Error: {response.status_code}, Response: {response.text}")
            err_text = f"Ошибка YandexGPT API ({response.status_code}). Попробуйте позже."
            return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
    except Exception as e:
        logger.exception("Исключение при обращении к YandexGPT")
        err_text = f"Ошибка при подключении к YandexGPT: {str(e)}"
        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)




def call_deepseek(api_key: str, history: list, business_type: str = "salon", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    prompt = SYSTEM_PROMPTS.get(business_type, SYSTEM_PROMPTS["salon"])
    from core.utils import get_msk_now
    now_dt = get_msk_now()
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

    from agent_manager import agent_manager
    agent = agent_manager.get_agent(business_type)
    
    if "check_slot" in agent.features:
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

    tracer = None
    try:
        from metrics import get_tracer
        tracer = get_tracer()
    except Exception as e:
        logger.error(f"Ошибка получения Phoenix tracer: {e}")

    if not api_key or api_key == "your_yandex_api_key_here":
        last_user_message = history[-1]["text"] if history else ""
        text = generate_mock_response(last_user_message, history, business_type)
        input_tokens = sum(len(msg.get("text", "")) for msg in history) // 3
        output_tokens = len(text) // 3
        return LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)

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
            role = msg["role"]
            content = msg.get("text", "").strip() or "..."
            if messages and messages[-1]["role"] == role and role != "system":
                messages[-1]["content"] += "\n\n" + content
            else:
                messages.append({"role": role, "content": content})
        payload = {
            "model": os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 4000
        }
    else:
        payload = {
            "model": os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
            "input": build_conversation_input(prompt, history),
            "temperature": 0.3,
            "max_tokens": 4000
        }

    logger.info(f"DeepSeek Request Payload: {json.dumps(payload, ensure_ascii=False)}")
    model_name = os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL)

    if tracer:
        try:
            from metrics import calculate_cost_rub
            from opentelemetry.trace import SpanKind, StatusCode
            from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues

            with tracer.start_as_current_span(
                "deepseek-generation",
                kind=SpanKind.CLIENT,
            ) as span:
                span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, "LLM")
                span.set_attribute(SpanAttributes.LLM_MODEL_NAME, model_name)
                span.set_attribute(SpanAttributes.INPUT_VALUE, str(payload.get("messages") or payload.get("input", "")))
                span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.JSON.value)
                if session_id:
                    span.set_attribute(SpanAttributes.SESSION_ID, session_id)
                try:
                    response = requests.post(url, headers=headers, json=payload, timeout=60)
                    if response.status_code == 200:
                        result = response.json()
                        text = extract_text_from_llm_result(result)
                        usage = result.get("usage", {}) if isinstance(result, dict) else {}
                        logger.info(f"DeepSeek API response usage: {usage}")
                        input_tokens = int(usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0) or usage.get("inputTokens", 0) or 0)
                        output_tokens = int(usage.get("completion_tokens", 0) or usage.get("output_tokens", 0) or usage.get("completionTokens", 0) or 0)

                        input_cost_usd, output_cost_usd = calculate_cost_usd(model_name, input_tokens, output_tokens)
                        
                        logger.info(f"DeepSeek cost: input_tokens={input_tokens}, output_tokens={output_tokens}, input_cost_usd={input_cost_usd}, output_cost_usd={output_cost_usd}")

                        span.set_attribute(SpanAttributes.OUTPUT_VALUE, text)
                        span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_PROMPT, input_tokens)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_COMPLETION, output_tokens)
                        span.set_attribute(SpanAttributes.LLM_TOKEN_COUNT_TOTAL, input_tokens + output_tokens)
                        span.set_attribute(SpanAttributes.LLM_COST_PROMPT, input_cost_usd)
                        span.set_attribute(SpanAttributes.LLM_COST_COMPLETION, output_cost_usd)
                        span.set_attribute(SpanAttributes.LLM_COST_TOTAL, input_cost_usd + output_cost_usd)
                        span.set_status(StatusCode.OK)
                        return LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
                    else:
                        logger.error(f"DeepSeek API Error: {response.status_code}, Response: {response.text}")
                        err_text = f"Ошибка DeepSeek API ({response.status_code}). Попробуйте позже."
                        span.set_status(StatusCode.ERROR, f"HTTP {response.status_code}")
                        span.set_attribute("error", True)
                        span.set_attribute("error.message", f"HTTP {response.status_code}")
                        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
                except Exception as e:
                    logger.exception("Исключение при обращении к DeepSeek")
                    err_text = f"Ошибка при подключении к DeepSeek: {str(e)}"
                    span.set_status(StatusCode.ERROR, str(e))
                    span.record_exception(e)
                    span.set_attribute("error", True)
                    span.set_attribute("error.message", str(e))
                    return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
        except Exception as tracer_err:
            logger.error(f"Ошибка в блоке трейсинга Phoenix (DeepSeek): {tracer_err}")

    # Фолбек вызова без Langfuse
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        if response.status_code == 200:
            result = response.json()
            text = extract_text_from_llm_result(result)
            usage = result.get("usage", {}) if isinstance(result, dict) else {}
            input_tokens = int(usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0) or usage.get("inputTokens", 0) or 0)
            output_tokens = int(usage.get("completion_tokens", 0) or usage.get("output_tokens", 0) or usage.get("completionTokens", 0) or 0)
            return LLMResponse(text, input_tokens, output_tokens, constructed_prompt=prompt)
        else:
            logger.error(f"DeepSeek API Error: {response.status_code}, Response: {response.text}")
            err_text = f"Ошибка DeepSeek API ({response.status_code}). Попробуйте позже."
            return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)
    except Exception as e:
        logger.exception("Исключение при обращении к DeepSeek")
        err_text = f"Ошибка при подключении к DeepSeek: {str(e)}"
        return LLMResponse(err_text, 0, 0, constructed_prompt=prompt)



def call_llm(api_key: str, folder_id: str, history: list, business_type: str = "salon", session_id: str = None, trace_id: str = None, additional_context: str = None) -> str:
    provider = os.getenv("LLM_PROVIDER", LLM_PROVIDER).strip().lower()
    if provider == "deepseek":
        effective_key = os.getenv("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY) or api_key
        try:
            raw_res = call_deepseek(effective_key, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
            # Если основной вызов успешен и нет явной ошибки API
            if raw_res and "Ошибка" not in str(raw_res) and str(raw_res).strip():
                from core.adk_callbacks import apply_response_guardrail
                guarded = apply_response_guardrail(str(raw_res), history, business_type)
                if isinstance(raw_res, LLMResponse):
                    return LLMResponse(guarded, raw_res.input_tokens, raw_res.output_tokens, constructed_prompt=raw_res.constructed_prompt)
                return guarded
            
            # --- АВТОМАТИЧЕСКИЙ КАСКАДНЫЙ FALLBACK ЧЕРЕЗ AI-TUNNEL (QWEN) ---
            logger.warning(f"Основная модель DeepSeek вернула ошибку или пустой ответ: '{raw_res}'. Активируем Smart Fallback (Qwen) через AI-Tunnel...")
            try:
                from core.llm_router import execute_model_request, get_router_config, classify_message_complexity, calculate_cost_rub
                prompt = get_system_prompt(business_type, additional_context=additional_context)
                last_user_msg = ""
                for m in reversed(history):
                    if m.get("role") == "user":
                        last_user_msg = m.get("text", "")
                        break
                
                tier = classify_message_complexity(last_user_msg, len(history))
                cfg = get_router_config()
                fallback_model = cfg.get(tier, {}).get("fallback", "qwen-2.5-32b-instruct")
                
                messages = [{"role": "system", "content": prompt}]
                for msg in history:
                    messages.append({"role": msg["role"], "content": msg.get("text", "").strip() or "..."})
                
                base_url = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1").replace("/chat/completions", "")
                fb_res = execute_model_request(effective_key, base_url, fallback_model, messages, timeout_sec=12.0)
                
                if fb_res.get("success") and fb_res.get("text"):
                    logger.info(f"✅ Успешный перехват Fallback! Модель: {fallback_model}, Latency: {fb_res['elapsed_sec']}s, Cost: {fb_res['cost_rub']} RUB")
                    from core.adk_callbacks import apply_response_guardrail
                    fb_guarded = apply_response_guardrail(fb_res["text"], history, business_type)
                    return LLMResponse(fb_guarded, fb_res["input_tokens"], fb_res["output_tokens"], constructed_prompt=prompt)
            except Exception as fb_err:
                logger.error(f"Ошибка каскадного Fallback: {fb_err}")

            logger.warning(f"Все уровни Fallback исчерпаны. Сервис временно недоступен.")
            return LLMResponse("Ошибка: Сервис временно недоступен. Попробуйте позже.", 0, 0)
        except Exception as ds_err:
            logger.error(f"Исключение при вызове DeepSeek: {ds_err}. Пробуем экстренный Fallback...")
            try:
                from core.llm_router import execute_model_request
                prompt = get_system_prompt(business_type, additional_context=additional_context)
                messages = [{"role": "system", "content": prompt}]
                for msg in history:
                    messages.append({"role": msg["role"], "content": msg.get("text", "").strip() or "..."})
                base_url = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1").replace("/chat/completions", "")
                fb_res = execute_model_request(effective_key, base_url, "qwen-2.5-32b-instruct", messages, timeout_sec=12.0)
                if fb_res.get("success") and fb_res.get("text"):
                    return LLMResponse(fb_res["text"], fb_res["input_tokens"], fb_res["output_tokens"], constructed_prompt=prompt)
            except Exception:
                pass
            return LLMResponse("Ошибка: Сервис временно недоступен. Попробуйте позже.", 0, 0)

    raw_res = call_yandex_provider(api_key, folder_id, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context)
    try:
        from core.adk_callbacks import apply_response_guardrail
        guarded = apply_response_guardrail(str(raw_res), history, business_type)
        if isinstance(raw_res, LLMResponse):
            return LLMResponse(guarded, raw_res.input_tokens, raw_res.output_tokens, constructed_prompt=raw_res.constructed_prompt)
        return guarded
    except Exception as g_err:
        logger.error(f"Ошибка в post-generation guardrail: {g_err}")
        return raw_res


call_yandex_gpt = call_llm


def extract_order_json(text: str) -> dict:
    """
    Ищет теги [ORDER_JSON] и [/ORDER_JSON] в тексте и парсит JSON, 
    очищая его от возможных markdown-тегов разметки кода.
    Поддерживает теги, содержащие экранирующие бэкслеши (\\), генерируемые некоторыми моделями.
    """
    start_pattern = r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\]"
    end_pattern = r"\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]"
    
    start_match = re.search(start_pattern, text, re.IGNORECASE)
    end_match = re.search(end_pattern, text, re.IGNORECASE)
    
    if start_match and end_match and start_match.end() < end_match.start():
        json_str = text[start_match.end():end_match.start()].strip()
        # Очищаем от ```json и ```
        json_str = re.sub(r"^```[a-zA-Z]*", "", json_str).strip()
        json_str = re.sub(r"```$", "", json_str).strip()
        # Очищаем от выходящей за пределы скобок markdown-разметки (например **[ORDER_JSON]** или **[/ORDER_JSON]**)
        json_str = re.sub(r"^[*_]+", "", json_str).strip()
        json_str = re.sub(r"[*_]+$", "", json_str).strip()
        # Очищаем от экранирующих бэкслешей в JSON-структуре (кроме валидных escape-последовательностей)
        json_str = re.sub(r'\\(?!["\\/bfnrtu])', '', json_str)
        try:
            order_data = json.loads(json_str)
            return order_data
        except json.JSONDecodeError:
            logger.error(f"Не удалось распарсить JSON заказа: {json_str}")
    return None


def extract_cancel_json(text: str) -> dict:
    """
    Ищет теги [CANCEL_JSON] или [CANCEL_BOOKING] в тексте и парсит JSON отмены записи.
    Также проверяет, содержит ли [ORDER_JSON] действие или статус отмены.
    """
    cancel_patterns = [
        (r"\\*\[\\*CANCEL\\*[-_]\\*JSON\\*\]", r"\\*\[\\*\/\\*CANCEL\\*[-_]\\*JSON\\*\]"),
        (r"\\*\[\\*CANCEL\\*[-_]\\*BOOKING\\*\]", r"\\*\[\\*\/\\*CANCEL\\*[-_]\\*BOOKING\\*\]")
    ]
    
    for start_pattern, end_pattern in cancel_patterns:
        start_match = re.search(start_pattern, text, re.IGNORECASE)
        end_match = re.search(end_pattern, text, re.IGNORECASE)
        
        if start_match and end_match and start_match.end() < end_match.start():
            json_str = text[start_match.end():end_match.start()].strip()
            json_str = re.sub(r"^```[a-zA-Z]*", "", json_str).strip()
            json_str = re.sub(r"```$", "", json_str).strip()
            json_str = re.sub(r"^[*_]+", "", json_str).strip()
            json_str = re.sub(r"[*_]+$", "", json_str).strip()
            json_str = re.sub(r'\\(?!["\\/bfnrtu])', '', json_str)
            try:
                data = json.loads(json_str)
                if isinstance(data, dict):
                    data["action"] = "cancel"
                    return data
            except json.JSONDecodeError:
                logger.error(f"Не удалось распарсить JSON отмены: {json_str}")

    # Фолбек 1: проверяем, вывела ли модель [ORDER_JSON] со статусом или действием отмены
    order_data = extract_order_json(text)
    if order_data and isinstance(order_data, dict):
        act = str(order_data.get("action", "")).lower()
        st = str(order_data.get("status", "")).lower()
        if act in ("cancel", "cancelled", "отмена", "отменить") or st in ("cancelled", "отменен", "отменено"):
            order_data["action"] = "cancel"
            return order_data

    # Фолбек 2: проверяем, пообещала ли модель в тексте отменить запись или передать отмену (например: "Передаю информацию об отмене вашей записи на пятницу в 15:00")
    text_lower = text.lower()
    verbal_cancel_patterns = [
        r"\bотмен\w*\b.*?\b(?:запись|визит|урок|занятие)\b",
        r"\b(?:запись|визит|урок|занятие)\b.*?\bотмен\w*\b",
        r"\bоб\s+отмене\b",
        r"\bотменяю\b",
        r"\bотменена\b",
        r"\bотменил[ао]?\b"
    ]
    if any(re.search(p, text_lower) for p in verbal_cancel_patterns):
        logger.info(f"Обнаружено текстовое подтверждение отмены записи в ответе ИИ: '{text}'")
        extracted_time = ""
        # 1. Сначала ищем выражения типа "на пятницу в 15:00" или "на 14 августа"
        t_match = re.search(r"(?i)(?:на|в)\s+((?:понедельник\w*|вторник\w*|сред\w*|четверг\w*|пятниц\w*|суббот\w*|воскресень\w*|\d{1,2}\s+[а-яА-Я]+)(?:\s+(?:в\s+)?\d{1,2}:\d{2})?)", text)
        if t_match:
            extracted_time = t_match.group(1).strip()
        else:
            # 2. Иначе берем текст после слова "запись"
            time_match = re.search(r"(?i)запис\w*\s+(?:на\s+)?([^,.!\n]+)", text)
            if time_match:
                extracted_time = time_match.group(1).strip()
                extracted_time = re.sub(r"(?i)\bотменяю\b", "", extracted_time).strip()

        return {
            "action": "cancel",
            "booking_time": extracted_time,
            "text_fallback": True
        }

    return None


def clean_response_text(text: str) -> str:
    """
    Удаляет JSON-структуры ([ORDER_JSON], [CANCEL_JSON]), служебные теги ([TRANSFER_TO_HUMAN],
    [CHECK_SLOT] и т.д.) из текста ответа и зачищает галлюцинации диалога.
    Поддерживает теги, содержащие экранирующие бэкслеши (\\).
    """
    patterns = [
        r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]",
        r"\\*\[\\*CANCEL\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*CANCEL\\*[-_]\\*JSON\\*\]",
        r"\\*\[\\*CANCEL\\*[-_]\\*BOOKING\\*\].*?\\*\[\\*\/\\*CANCEL\\*[-_]\\*BOOKING\\*\]",
        r"\\*\[\\*CHECK\\*[-_]\\*SLOT\\*\].*?\\*\[\\*\/\\*CHECK\\*[-_]\\*SLOT\\*\]",
        r"\\*\[\\*CHECK\\*[-_]\\*SLOT\\*\]",
        r"\\*\[\\*TRANSFER\\*[-_]\\*TO\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]",
        r"\\*\[\\*TRANSFER\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]",
        r"\\*\[\\*TRANSFER\\*\]",
        r"<system_feedback>.*?</system_feedback>",
        r"<system_feedback>"
    ]
    
    cleaned = text
    for p in patterns:
        cleaned = re.sub(p, "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    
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
        r"\n*\[CHECK_SLOT\]",
        r"\n*\[TRANSFER"
    ]
    for hp in hallucination_patterns:
        parts = re.split(hp, cleaned, flags=re.IGNORECASE)
        if len(parts) > 1:
            cleaned = parts[0]
            
    return cleaned.strip()




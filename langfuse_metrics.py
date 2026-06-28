import os
import logging
import uuid
from typing import Dict, Any, List

logger = logging.getLogger(__name__)

# Инициализация Langfuse
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
LANGFUSE_HOST = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com"

_langfuse_client = None

def get_langfuse_client() -> Any:
    global _langfuse_client
    if _langfuse_client is None:
        if LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY:
            try:
                from langfuse import Langfuse
                _langfuse_client = Langfuse(
                    public_key=LANGFUSE_PUBLIC_KEY,
                    secret_key=LANGFUSE_SECRET_KEY,
                    host=LANGFUSE_HOST
                )
                logger.info(f"Langfuse успешно инициализирован. Хост: {LANGFUSE_HOST}")
            except Exception as e:
                logger.error(f"Не удалось инициализировать Langfuse: {e}")
        else:
            logger.warning("Langfuse credentials (PUBLIC/SECRET KEY) отсутствуют в .env. Логирование отключено.")
    return _langfuse_client

def calculate_cost_rub(model_name: str, input_tokens: int, output_tokens: int) -> tuple[float, float]:
    """
    Рассчитывает стоимость токенов в рублях (с НДС) для Yandex Cloud и DeepSeek (AITunnel).
    - YandexGPT Pro (по умолчанию): 1.2 ₽ за 1000 входящих, 1.2 ₽ за 1000 исходящих
    - YandexGPT Lite: 0.2 ₽ за 1000 входящих, 0.2 ₽ за 1000 исходящих
    - DeepSeek V4 Flash: 19.2 ₽ за 1 млн входящих (0.0192 ₽ / 1k), 38.4 ₽ за 1 млн исходящих (0.0384 ₽ / 1k)
    """
    model_name_lower = model_name.lower()
    if "lite" in model_name_lower:
        input_price = 0.2 / 1000
        output_price = 0.2 / 1000
    elif "deepseek" in model_name_lower:
        input_price = 19.2 / 1000000
        output_price = 38.4 / 1000000
    else:
        input_price = 1.2 / 1000
        output_price = 1.2 / 1000
        
    input_cost = input_tokens * input_price
    output_cost = output_tokens * output_price
    return round(input_cost, 6), round(output_cost, 6)

def log_session_generation(
    session_id: str,
    business_type: str,
    messages: List[Dict[str, str]],
    ai_raw_reply: str,
    model_name: str,
    input_tokens: int,
    output_tokens: int,
    trace_id: str = None,
    latency: float = None
) -> str | None:
    """
    Создает или обновляет trace и добавляет generation в Langfuse, рассчитывает стоимость в рублях и долларах,
    и передает данные в долларах в Langfuse для правильного отображения.
    Возвращает trace_id для последующего добавления оценок (evals).
    """
    lf = get_langfuse_client()
    if not lf:
        return None

    try:
        # Рассчитываем стоимость в рублях
        input_cost_rub, output_cost_rub = calculate_cost_rub(model_name, input_tokens, output_tokens)
        total_cost_rub = input_cost_rub + output_cost_rub
        
        # Переводим в USD для Langfuse
        usd_rate = float(os.getenv("USD_TO_RUB_RATE", 74.77))
        input_cost_usd = round(input_cost_rub / usd_rate, 6)
        output_cost_usd = round(output_cost_rub / usd_rate, 6)
        total_cost_usd = round(total_cost_rub / usd_rate, 6)
        
        # Если trace_id не передан, сгенерируем его
        if not trace_id:
            trace_id = uuid.uuid4().hex
            
        clean_trace_id = trace_id.replace("-", "")
        
        # SDK v4: сессия и глобальные метаданные пробрасываются через propagate_attributes
        import langfuse
        attr_ctx = langfuse.propagate_attributes(
            session_id=session_id,
            metadata={
                "business_type": business_type,
                "currency": "USD"  # Langfuse Dashboard expects USD for correct totals
            }
        )
        
        with attr_ctx:
            # Для установки кастомного trace_id и имени трейса используем start_as_current_observation
            with lf.start_as_current_observation(
                name="chat-session",
                trace_context={"trace_id": clean_trace_id},
                input=messages,
                output=ai_raw_reply
            ) as trace_obs:
                
                # Создаем generation внутри трейса с корректным именем провайдера
                provider = "deepseek" if "deepseek" in model_name.lower() else "yandexgpt"
                gen_name = f"{provider}-generation"
                
                with trace_obs.start_as_current_observation(
                    name=gen_name,
                    as_type="generation",
                    model=model_name,
                    input=messages,
                    output=ai_raw_reply,
                    usage_details={
                        "input": input_tokens,
                        "output": output_tokens,
                        "total": input_tokens + output_tokens
                    },
                    cost_details={
                        "input": input_cost_usd,
                        "output": output_cost_usd
                    }
                ) as gen:
                    if latency:
                        import time
                        time.sleep(latency)
                    
        # Принудительно отправляем данные на сервер Langfuse
        lf.flush()
        
        logger.info(f"Лог успешно отправлен в Langfuse. Trace ID: {clean_trace_id}, Стоимость: {total_cost_usd} USD (~{total_cost_rub} RUB) ({input_tokens} in / {output_tokens} out), Latency: {latency}s")
        return clean_trace_id

    except Exception as e:
        logger.error(f"Ошибка при логировании в Langfuse: {e}", exc_info=True)
        return None



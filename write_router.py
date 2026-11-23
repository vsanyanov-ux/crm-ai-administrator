content = '''\"\"\"Основной роутер вызовов LLM — точка входа для всех сервисов.\"\"\"

import os
import logging
from typing import Any, Optional

from core.llm.parsing import extract_order_json, extract_cancel_json, clean_response_text
from core.llm.tokens import estimate_tokens, trim_history_by_tokens
from core.llm.mock import generate_mock_response
from core.llm.cost import calculate_cost_usd
from core.llm.prompts import (
    get_system_prompt,
    construct_effective_system_prompt,
    SYSTEM_PROMPTS,
    DynamicSystemPrompts,
    clear_prompt_cache,
    load_prompt_from_file,
    format_regulations_block,
)
from core.pii_guard import PIIMaskingContext
from core.adk_callbacks import apply_response_guardrail

logger = logging.getLogger(__name__)

LLM_PROVIDER_DEFAULT = os.getenv(\"LLM_PROVIDER\", \"yandex\").strip().lower()
DEEPSEEK_API_KEY = os.getenv(\"DEEPSEEK_API_KEY\", \"\").strip()
DEEPSEEK_API_URL = os.getenv(\"DEEPSEEK_API_URL\", \"https://api.aitunnel.ru/v1/chat/completions\").strip()
DEEPSEEK_MODEL = os.getenv(\"DEEPSEEK_MODEL\", \"deepseek-v4-flash\").strip()
DEEPSEEK_USE_MESSAGES = os.getenv(\"DEEPSEEK_USE_MESSAGES\", \"true\").strip().lower() in (\"1\", \"true\", \"yes\")

YANDEX_API_KEY = os.getenv(\"YANDEX_API_KEY\", \"\").strip()
YANDEX_FOLDER_ID = os.getenv(\"YANDEX_FOLDER_ID\", \"\").strip()
YANDEX_MODEL = os.getenv(\"YANDEX_MODEL\", \"yandexgpt-5.1\").strip()


def call_llm(
    api_key: str,
    folder_id: str,
    history: list,
    business_type: str = \"salon\",
    session_id: str = None,
    trace_id: str = None,
    additional_context: str = None,
) -> str:
    provider = os.getenv(\"LLM_PROVIDER\", LLM_PROVIDER_DEFAULT).strip().lower()
    if provider == \"deepseek\":
        effective_key = os.getenv(\"DEEPSEEK_API_KEY\", DEEPSEEK_API_KEY) or api_key
        try:
            from core.llm.router import call_deepseek
            raw_res = call_deepseek(
                effective_key, history, business_type, session_id=session_id, trace_id=trace_id, additional_context=additional_context
            )
            if raw_res and \"Ошибка\" not in str(raw_res) and str(raw_res).strip():
                from core.adk_callbacks import apply_response_guardrail
                guarded = apply_response_guardrail(str(raw_res), history, business_type)
                from core.llm.mock import LLMResponse
                if isinstance(raw_res, LLMResponse):
                    return LLMResponse(guarded, raw_res.input_tokens, raw_res.output_tokens, constructed_prompt=raw_res.constructed_prompt)
                return guarded
            logger.warning(\"DeepSeek error, falling back\")
            from core.llm.mock import LLMResponse
            return LLMResponse(\"Ошибка: Сервис временно недоступен.\", 0, 0)
        except Exception as ds_err:
            logger.error(f\"DeepSeek exception: {ds_err}\")
            return LLMResponse(\"Ошибка: Сервис временно недоступен.\", 0, 0)

    raw_res = call_yandex_provider(api_key, folder_id, history, business_type, session_id=session_id, additional_context=additional_context)
    try:
        from core.adk_callbacks import apply_response_guardrail
        guarded = apply_response_guardrail(str(raw_res), history, business_type)
        from core.llm.mock import LLMResponse
        if isinstance(raw_res, LLMResponse):
            return LLMResponse(guarded, raw_res.input_tokens, raw_res.output_tokens, constructed_prompt=raw_res.constructed_prompt)
        return guarded
    except Exception as g_err:
        logger.error(f\"Guardrail error: {g_err}\")
        return raw_res


def call_yandex_provider(api_key: str, folder_id: str, history: list, business_type: str = \"salon\", session_id: str = None, additional_context: str = None) -> str:
    from core.llm.providers import call_yandex_http_request
    return call_yandex_http_request(api_key, folder_id, history, business_type, session_id, additional_context)


def async_call_llm(*args, **kwargs) -> str:
    import asyncio
    return asyncio.to_thread(call_llm, *args, **kwargs)


async def async_call_yandex_gpt(*args, **kwargs) -> str:
    return await async_call_llm(*args, **kwargs)


def LLM_PROVIDER() -> str:
    return LLM_PROVIDER_DEFAULT
'''

with open('core/llm/router.py', 'w', encoding='utf-8') as f:
    f.write(content)
print('router.py written successfully')
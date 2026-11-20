import os
import logging
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ── Phoenix configuration ────────────────────────────────────────────────────
PHOENIX_API_KEY = os.getenv("PHOENIX_API_KEY", "")
PHOENIX_PROJECT_NAME = os.getenv("PHOENIX_PROJECT_NAME", "Reactivator")
PHOENIX_BASE_URL = os.getenv("PHOENIX_BASE_URL", "https://app.phoenix.arize.com")

_tracer = None
_phoenix_client = None
_phoenix_initialized = False


def is_cloud_phoenix_url(base_url: str = "") -> bool:
    """Возвращает True, если URL указывает на облачный сервис Arize Phoenix (США)."""
    url = (base_url or os.getenv("PHOENIX_BASE_URL", PHOENIX_BASE_URL) or "").strip().lower()
    if not url:
        return False
    if "arize.com" in url:
        return True
    local_prefixes = ("http://localhost", "https://localhost", "http://127.0.0.1", "https://127.0.0.1", "http://phoenix", "http://arize-phoenix")
    return not url.startswith(local_prefixes)


def is_phoenix_tracing_allowed() -> bool:
    """
    Защита 152-ФЗ: по умолчанию блокирует отправку трейсов в зарубежное облако (app.phoenix.arize.com),
    если явно не задан PHOENIX_ALLOW_CLOUD=true. Локальный self-hosted Phoenix разрешён всегда.
    """
    base_url = os.getenv("PHOENIX_BASE_URL", PHOENIX_BASE_URL)
    if is_cloud_phoenix_url(base_url):
        allow_cloud = os.getenv("PHOENIX_ALLOW_CLOUD", "false").strip().lower() in ("1", "true", "yes")
        return allow_cloud
    return True


def _setup_phoenix_network_proxy() -> None:
    """Настраивает прокси для доступа к Arize Phoenix Cloud, если активен локальный SSH SOCKS туннель."""
    if not is_cloud_phoenix_url():
        return
    import socket
    proxy_url = os.getenv("PHOENIX_PROXY", "").strip()
    if not proxy_url:
        try:
            with socket.create_connection(("127.0.0.1", 1080), timeout=0.2):
                proxy_url = "socks5h://127.0.0.1:1080"
        except Exception as e:
            logger.debug(f"Локальный SOCKS-прокси 1080 недоступен ({e}), подключение напрямую.")
    if proxy_url:
        os.environ.setdefault("HTTPS_PROXY", proxy_url)
        os.environ.setdefault("HTTP_PROXY", proxy_url)
        os.environ.setdefault("ALL_PROXY", "socks5://127.0.0.1:1080" if "127.0.0.1:1080" in proxy_url else proxy_url)
        os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1,yandex.net,yandexcloud.net,api.aitunnel.ru,aitunnel.ru")


def _init_phoenix() -> None:
    """Initialise Arize Phoenix OTEL tracer provider (once)."""
    global _phoenix_initialized
    if _phoenix_initialized:
        return
    _phoenix_initialized = True

    if not is_phoenix_tracing_allowed():
        logger.info(
            "Arize Phoenix Cloud (США) отключён политикой 152-ФЗ "
            "(PHOENIX_ALLOW_CLOUD=false). Для трейсинга используйте self-hosted Phoenix в РФ."
        )
        return

    _setup_phoenix_network_proxy()

    base_url = os.getenv("PHOENIX_BASE_URL", PHOENIX_BASE_URL)
    if not PHOENIX_API_KEY and is_cloud_phoenix_url(base_url):
        logger.warning(
            "PHOENIX_API_KEY не задан в .env — трейсинг Phoenix отключён."
        )
        return

    try:
        from phoenix.otel import register

        otlp_endpoint = f"{base_url.rstrip('/')}/v1/traces"

        register_kwargs = {
            "project_name": PHOENIX_PROJECT_NAME,
            "endpoint": otlp_endpoint,
            "protocol": "http/protobuf",
        }
        if PHOENIX_API_KEY:
            register_kwargs["api_key"] = PHOENIX_API_KEY

        register(**register_kwargs)
        logger.info(
            f"Arize Phoenix успешно инициализирован. "
            f"Проект: {PHOENIX_PROJECT_NAME} | Endpoint: {otlp_endpoint}"
        )
    except Exception as e:
        logger.error(f"Не удалось инициализировать Arize Phoenix: {e}")


def get_tracer():
    """Return the OpenTelemetry tracer for this project (lazy init)."""
    global _tracer
    _init_phoenix()
    if _tracer is None and _phoenix_initialized and is_phoenix_tracing_allowed() and (PHOENIX_API_KEY or not is_cloud_phoenix_url()):
        try:
            from opentelemetry import trace

            _tracer = trace.get_tracer(PHOENIX_PROJECT_NAME)
        except Exception as e:
            logger.error(f"Ошибка создания OTEL tracer: {e}")
    return _tracer


def get_phoenix_client():
    """Return the Phoenix Client for Prompts / other REST operations (lazy init)."""
    global _phoenix_client
    if _phoenix_client is None:
        if not is_phoenix_tracing_allowed():
            return None
        base_url = os.getenv("PHOENIX_BASE_URL", PHOENIX_BASE_URL)
        if not PHOENIX_API_KEY and is_cloud_phoenix_url(base_url):
            return None
        _setup_phoenix_network_proxy()
        try:
            from phoenix.client import Client

            _phoenix_client = Client(
                base_url=base_url,
                api_key=PHOENIX_API_KEY or None,
            )
            logger.info("Phoenix Client (Prompts) успешно инициализирован.")
        except Exception as e:
            logger.error(f"Не удалось инициализировать Phoenix Client: {e}")
    return _phoenix_client


def observe(name: str):
    """
    Decorator to observe/trace a function using OpenTelemetry.
    Sets span status to OK on success and ERROR on exception so Phoenix
    populates the status column instead of showing '—'.
    """
    def decorator(func):
        import functools
        import asyncio
        from opentelemetry.trace import SpanKind, StatusCode

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            tracer = get_tracer()
            if tracer:
                with tracer.start_as_current_span(name, kind=SpanKind.SERVER) as span:
                    try:
                        result = await func(*args, **kwargs)
                        span.set_status(StatusCode.OK)
                        return result
                    except Exception as exc:
                        span.set_status(StatusCode.ERROR, str(exc))
                        span.record_exception(exc)
                        raise
            return await func(*args, **kwargs)

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            tracer = get_tracer()
            if tracer:
                with tracer.start_as_current_span(name, kind=SpanKind.SERVER) as span:
                    try:
                        result = func(*args, **kwargs)
                        span.set_status(StatusCode.OK)
                        return result
                    except Exception as exc:
                        span.set_status(StatusCode.ERROR, str(exc))
                        span.record_exception(exc)
                        raise
            return func(*args, **kwargs)

        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper
    return decorator


import contextlib

@contextlib.contextmanager
def propagate_attributes(session_id: str, metadata: dict = None):
    """
    Context manager to propagate session_id and metadata to all spans
    created within the block, and set them on the current active span.
    """
    from opentelemetry import trace
    from openinference.semconv.trace import SpanAttributes
    from phoenix.otel import using_attributes

    span = trace.get_current_span()
    if span and span.is_recording():
        if session_id:
            span.set_attribute(SpanAttributes.SESSION_ID, session_id)
        if metadata:
            for k, v in metadata.items():
                span.set_attribute(f"metadata.{k}", v)

    with using_attributes(session_id=session_id, metadata=metadata):
        yield


# ── Prompt Registry (replaces Langfuse prompt registry) ─────────────────────
_prompt_cache: dict = {}
_prompt_cache_time: dict = {}
PROMPT_CACHE_TTL_SECONDS = 300.0  # 5 minutes


def get_phoenix_prompt(prompt_name: str) -> Optional[str]:
    """
    Fetch the latest version of a prompt from the Phoenix Prompt Registry
    with in-memory caching (5-minute TTL).
    Returns the prompt text string, or None on failure.
    """
    global _prompt_cache, _prompt_cache_time
    now = time.time()

    cached_time = _prompt_cache_time.get(prompt_name)
    if cached_time and (now - cached_time) < PROMPT_CACHE_TTL_SECONDS:
        logger.debug(f"Промпт '{prompt_name}' получен из локального кэша.")
        return _prompt_cache.get(prompt_name)

    client = get_phoenix_client()
    if not client:
        return None

    try:
        prompt = client.prompts.get(prompt_identifier=prompt_name)
        if prompt:
            # Phoenix returns a prompt object; extract the text content using internal _dumps() or fields
            prompt_text = None
            try:
                prompt_data = prompt._dumps()
                template = prompt_data.get("template") or {}
                if template:
                    messages = template.get("messages") or []
                    if messages:
                        parts = []
                        for msg in messages:
                            content = msg.get("content")
                            if isinstance(content, str):
                                parts.append(content)
                            elif isinstance(content, list):
                                for part in content:
                                    if isinstance(part, dict) and part.get("type") == "text":
                                        parts.append(part.get("text", ""))
                        prompt_text = "\n".join(parts) if parts else None
                    elif "template" in template:
                        prompt_text = template.get("template")
            except Exception as ex:
                logger.debug(f"Failed to dump PromptVersion details: {ex}")

            if not prompt_text and hasattr(prompt, "text"):
                prompt_text = prompt.text

            if prompt_text:
                _prompt_cache[prompt_name] = prompt_text
                _prompt_cache_time[prompt_name] = now
                logger.info(
                    f"Промпт '{prompt_name}' успешно получен из Phoenix Prompt Registry."
                )
                return prompt_text

    except Exception as e:
        logger.debug(
            f"Не удалось получить промпт '{prompt_name}' из Phoenix: {e}"
        )
    return None


def clear_prompt_cache(prompt_name: str = None) -> None:
    """Clear the in-memory prompt cache (all or specific name)."""
    global _prompt_cache, _prompt_cache_time
    if prompt_name:
        _prompt_cache.pop(prompt_name, None)
        _prompt_cache_time.pop(prompt_name, None)
        logger.info(f"Кэш промпта очищен: {prompt_name}")
    else:
        _prompt_cache.clear()
        _prompt_cache_time.clear()
        logger.info("Весь кэш промптов очищен.")


# ── Cost calculation (in RUB, converted to USD for Phoenix) ─────────────────────
def calculate_cost_rub(
    model_name: str, input_tokens: int, output_tokens: int
) -> tuple[float, float]:
    """
    Calculate cost in RUB (to be converted to USD for Phoenix display).
    Pricing (per token):
    - YandexGPT Pro (default): 1.2 ₽ per 1000 input/output tokens
    - YandexGPT Lite: 0.2 ₽ per 1000 input/output tokens  
    - DeepSeek models: Pricing via AI Tunnel (converted to USD)
      DeepSeek-V4-Flash: ~$0.014 per 1K input, ~$0.028 per 1K output (USD)
      Converted to RUB equivalent for consistency: ~100 ₽ per 1K input/output
    """
    model_name_lower = model_name.lower()
    if "lite" in model_name_lower:
        input_price = 0.2 / 1000
        output_price = 0.2 / 1000
    elif "deepseek" in model_name_lower:
        # DeepSeek V4 Flash pricing (USD-based equivalent in RUB)
        # $0.014 / 1K input = ~1 ₽/K, $0.028 / 1K output = ~2 ₽/K at 75 RUB/USD
        # Using approximate pricing: 1 ₽ per 1K input, 2 ₽ per 1K output
        input_price = 1.0 / 1000
        output_price = 2.0 / 1000
    else:
        input_price = 1.2 / 1000
        output_price = 1.2 / 1000

    return input_tokens * input_price, output_tokens * output_price

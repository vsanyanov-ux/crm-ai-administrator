import os
import hmac
import logging
from fastapi import HTTPException, Header, Cookie, Request
from core.security import ADMIN_API_KEY, verify_session_token

logger = logging.getLogger("ai_admin.auth")


def is_production_env() -> bool:
    """Возвращает True, если приложение запущено в production-окружении."""
    env = (os.getenv("APP_ENV") or os.getenv("ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in ("prod", "production")


def _verify_shared_secret(
    provided: str | None,
    expected: str,
    service_name: str,
) -> None:
    """
    Универсальная проверка секрета вебхука через constant-time compare.
    - Если секрет задан: требует точного совпадения (иначе 401).
    - Если секрет не задан в production: fail-closed (503).
    - Если секрет не задан в dev/test: пропускает с предупреждением для совместимости с локальными тестами.
    """
    if expected:
        if not provided or not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=401, detail=f"Invalid {service_name} webhook signature.")
        return

    if is_production_env():
        logger.error(f"[Security] {service_name} webhook secret is not configured in production!")
        raise HTTPException(status_code=503, detail=f"{service_name} webhook secret is not configured.")

    logger.debug(f"[Security] {service_name} webhook secret is unset (non-production mode).")


def verify_telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(None),
) -> None:
    """Проверяет заголовок X-Telegram-Bot-Api-Secret-Token для входящих вебхуков Telegram."""
    business_type = (request.path_params.get("business_type") or "").strip().upper()
    expected = ""
    if business_type:
        expected = os.getenv(f"TELEGRAM_WEBHOOK_SECRET_{business_type}", "").strip()
    if not expected:
        expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    _verify_shared_secret(x_telegram_bot_api_secret_token, expected, "Telegram")


def verify_bridge_token(
    x_bridge_token: str | None = Header(None),
) -> None:
    """Проверяет заголовок X-Bridge-Token для вебхуков от WhatsApp и MAX Personal мостов."""
    expected = (
        os.getenv("BRIDGE_WEBHOOK_SECRET", "").strip()
        or os.getenv("X_BRIDGE_TOKEN", "").strip()
        or os.getenv("BRIDGE_TOKEN", "").strip()
    )
    _verify_shared_secret(x_bridge_token, expected, "Bridge")


def verify_maxbot_webhook(
    request: Request,
    x_max_bot_api_secret: str | None = Header(None),
) -> None:
    """Проверяет секрет вебхука MaxBot (заголовок X-Max-Bot-Api-Secret или query token)."""
    expected = os.getenv("MAXBOT_WEBHOOK_SECRET", "").strip()
    if not expected:
        # MaxBot API секрет опционален, если не задан MAXBOT_WEBHOOK_SECRET
        return
    provided = x_max_bot_api_secret or request.query_params.get("token")
    _verify_shared_secret(provided, expected, "MaxBot")


def verify_telephony_webhook(
    request: Request,
    x_telephony_token: str | None = Header(None),
) -> None:
    """Проверяет токен телефонии (query ?token=..., заголовок X-Telephony-Token или Bearer)."""
    expected = os.getenv("TELEPHONY_WEBHOOK_TOKEN", "").strip()
    provided = request.query_params.get("token") or x_telephony_token
    if not provided:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            provided = auth_header.split(" ", 1)[1].strip()
    _verify_shared_secret(provided, expected, "Telephony")


def verify_admin_key(x_admin_api_key: str | None = Header(None)):
    """Проверка административного API-ключа в заголовках запроса."""
    if not x_admin_api_key:
        raise HTTPException(status_code=401, detail="Требуется заголовок X-Admin-API-Key.")
    if not ADMIN_API_KEY:
        raise HTTPException(status_code=500, detail="Административный API-ключ не настроен на сервере.")
    if not hmac.compare_digest(x_admin_api_key, ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Неверный заголовок X-Admin-API-Key.")

def verify_crm_auth(
    request: Request,
    crm_session: str | None = Cookie(None),
    x_admin_api_key: str | None = Header(None)
) -> dict:
    """
    Универсальная зависимость авторизации для CRM.
    Возвращает dict с данными пользователя (user_id, username, role).
    """
    if ADMIN_API_KEY and x_admin_api_key == ADMIN_API_KEY:
        return {"user_id": 1, "username": "gladkaya", "role": "admin"}

    token = None
    if crm_session:
        token = crm_session
    else:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1]

    if token:
        payload = verify_session_token(token)
        if payload:
            return payload

    raise HTTPException(status_code=401, detail="Требуется авторизация в панели CRM.")

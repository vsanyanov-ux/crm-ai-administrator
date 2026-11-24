import hmac
from fastapi import HTTPException, Header, Cookie, Request
from core.security import ADMIN_API_KEY, verify_session_token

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

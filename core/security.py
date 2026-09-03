import os
import hmac
import hashlib
import time
import secrets
import logging
import base64
import json
from typing import Dict, List, Optional
from dotenv import load_dotenv
from fastapi import HTTPException, Header, Cookie, Request

load_dotenv()

logger = logging.getLogger("ai_admin")

ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
CRM_PASSWORD = os.getenv("CRM_PASSWORD", "gladkaya2026")
SESSION_SECRET_KEY = os.getenv("SESSION_SECRET_KEY", "")

if not SESSION_SECRET_KEY:
    # Инициализация секретного ключа для сессий (авто-генерация при перезапуске сервера если не задан)
    SESSION_SECRET_KEY = secrets.token_hex(32)
    logger.info("SESSION_SECRET_KEY не найден в .env, сгенерирован временный ключ сессий.")

# Ограничение попыток входа по IP (Rate Limiting)
_failed_login_attempts: Dict[str, List[float]] = {}

def is_rate_limited(ip: str, max_attempts: int = 5, window_seconds: int = 60) -> bool:
    """Проверяет, превысил ли IP лимит неудачных попыток входа."""
    now = time.time()
    attempts = _failed_login_attempts.get(ip, [])
    valid_attempts = [t for t in attempts if now - t < window_seconds]
    _failed_login_attempts[ip] = valid_attempts
    return len(valid_attempts) >= max_attempts

def record_failed_attempt(ip: str):
    """Регистрирует неудачную попытку входа для IP."""
    now = time.time()
    if ip not in _failed_login_attempts:
        _failed_login_attempts[ip] = []
    _failed_login_attempts[ip].append(now)

def hash_password(password: str, salt: bytes = None) -> str:
    """Хеширование паролей PBKDF2-SHA256."""
    if salt is None:
        salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
    return f"pbkdf2_sha256$100000${salt.hex()}${key.hex()}"

def verify_hashed_password(password: str, hashed_password: str) -> bool:
    """Проверяет соответствие пароля хешу или открытому паролю (для обратной совместимости)."""
    if not hashed_password:
        return False
    if not hashed_password.startswith("pbkdf2_sha256$"):
        return hmac.compare_digest(password, hashed_password)
    try:
        _, iterations_str, salt_hex, key_hex = hashed_password.split("$")
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
        expected_key = bytes.fromhex(key_hex)
        key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
        return hmac.compare_digest(key, expected_key)
    except Exception as e:
        logger.warning(f"Ошибка проверки хеша пароля: {e}")
        return False

def create_session_token(user_id: int, username: str, role: str = "master", ttl_seconds: int = 86400, business_type: Optional[str] = None) -> str:
    """Создает HMAC-подписанный токен сессии с информацией о пользователе."""
    expiry = int(time.time()) + ttl_seconds
    data = {"user_id": user_id, "username": username, "role": role, "exp": expiry}
    if business_type:
        data["business_type"] = business_type
    payload = json.dumps(data)
    b64_payload = base64.urlsafe_b64encode(payload.encode()).decode()
    signature = hmac.new(
        SESSION_SECRET_KEY.encode(),
        b64_payload.encode(),
        hashlib.sha256
    ).hexdigest()
    return f"{b64_payload}.{signature}"

def verify_session_token(token: str) -> Optional[dict]:
    """Проверяет токен сессии и возвращает payload пользователя при успехе."""
    if not token or "." not in token:
        return None
    try:
        b64_payload, signature = token.split(".", 1)
        expected_signature = hmac.new(
            SESSION_SECRET_KEY.encode(),
            b64_payload.encode(),
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(signature, expected_signature):
            return None
        
        payload_bytes = base64.urlsafe_b64decode(b64_payload.encode())
        payload = json.loads(payload_bytes.decode())
        
        if time.time() > payload.get("exp", 0):
            return None
            
        return payload
    except Exception as e:
        logger.warning(f"Ошибка проверки токена сессии: {e}")
        return None

def verify_password(password: str) -> bool:
    """Безопасная проверка глоабльного пароля CRM (legacy)."""
    if not CRM_PASSWORD:
        return False
    return hmac.compare_digest(password, CRM_PASSWORD)

def verify_admin_key(x_admin_api_key: str | None = Header(None)):
    if not ADMIN_API_KEY:
        raise HTTPException(status_code=500, detail="Административный API-ключ не настроен на сервере.")
    if x_admin_api_key != ADMIN_API_KEY:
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



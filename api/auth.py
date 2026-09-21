from fastapi import APIRouter, Response, Request, HTTPException, Cookie
from pydantic import BaseModel
import logging

from core.security import (
    verify_hashed_password,
    hash_password,
    create_session_token,
    verify_session_token,
    is_rate_limited,
    record_failed_attempt
)
from database import store, gladkaya_store, forma_store, it_school_store, get_store
import os

logger = logging.getLogger("ai_admin")
router = APIRouter()

ALIAS_MAP = {
    "forma": "olga_potapova",
    "форма": "olga_potapova",
    "olga": "olga_potapova",
    "potapova": "olga_potapova",
    "потапова": "olga_potapova",
    "school": "elena_cosmetologist",
    "школа": "elena_cosmetologist",
    "it_school": "elena_cosmetologist",
    "elena": "elena_cosmetologist",
    "gladkaya": "gladkaya",
    "гладкая": "gladkaya",
    "татьяна": "gladkaya",
    "tatiana": "gladkaya",
}

def find_user_by_username(username: str):
    """Ищет пользователя во всех изолированных базах данных с поддержкой синонимов и алиасов."""
    if not username:
        return None
    
    clean_u = username.strip()
    u_lower = clean_u.lower()
    
    candidates = [clean_u]
    if u_lower in ALIAS_MAP and ALIAS_MAP[u_lower] not in candidates:
        candidates.append(ALIAS_MAP[u_lower])
        
    stores = [gladkaya_store, forma_store, it_school_store]
    
    for cand in candidates:
        for s in stores:
            try:
                user = s.get_user_by_username(cand)
                if user:
                    return user
            except Exception:
                continue
                
    # Fallback на crm.db (если существует)
    if os.path.exists("crm.db"):
        try:
            from database import SQLiteStore
            legacy_store = SQLiteStore("crm.db")
            for cand in candidates:
                user = legacy_store.get_user_by_username(cand)
                if user:
                    return user
        except Exception as e:
            logger.debug(f"Ошибка поиска пользователя в legacy crm.db: {e}")
            
    return None

def find_user_by_id(user_id: int, username: str = None):
    """Ищет пользователя по ID или имени во всех базах данных."""
    if username:
        user = find_user_by_username(username)
        if user:
            return user
    stores = [gladkaya_store, forma_store, it_school_store]
    for s in stores:
        try:
            user = s.get_user_by_id(user_id)
            if user:
                return user
        except Exception:
            continue
    if os.path.exists("crm.db"):
        try:
            from database import SQLiteStore
            user = SQLiteStore("crm.db").get_user_by_id(user_id)
            if user:
                return user
        except Exception as e:
            logger.debug(f"Ошибка поиска пользователя по ID в legacy crm.db: {e}")
    return None

class LoginRequest(BaseModel):
    username: str = "gladkaya"
    password: str

class RegisterRequest(BaseModel):
    username: str
    password: str
    full_name: str = ""
    phone: str = ""
    salon_address: str = ""

@router.post("/auth/login")
async def login(req: LoginRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"

    if is_rate_limited(client_ip):
        logger.warning(f"Превышен лимит попыток входа с IP: {client_ip}")
        raise HTTPException(
            status_code=429,
            detail="Слишком много неверных попыток входа. Попробуйте повторить через 1 минуту."
        )

    # Поиск пользователя в БД по всем изолированным тенантам
    user = find_user_by_username(req.username)
    if not user or not verify_hashed_password(req.password, user.get("password_hash", "")):
        record_failed_attempt(client_ip)
        logger.warning(f"Неверный логин или пароль для пользователя {req.username} с IP: {client_ip}")
        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль.")

    # Успешный вход — генерируем токен сессии с привязкой к ID мастера и типу бизнеса
    user_id = user.get("id", 1)
    username = user.get("username", "gladkaya")
    role = user.get("role", "master")
    full_name = user.get("full_name") or username

    u_lower = username.lower()
    if "potapova" in u_lower or "forma" in u_lower or user_id == 3:
        business_type = "forma"
    elif "school" in u_lower or "generation" in u_lower or user_id == 2:
        business_type = "it_school"
    else:
        business_type = "gladkaya"

    token = create_session_token(user_id=user_id, username=username, role=role, ttl_seconds=86400, business_type=business_type)
    
    # Устанавливаем HttpOnly cookie
    response.set_cookie(
        key="crm_session",
        value=token,
        max_age=86400,
        httponly=True,
        samesite="lax",
        path="/"
    )
    logger.info(f"Успешный вход в CRM мастера '{username}' (ID: {user_id}, Biz: {business_type}) с IP: {client_ip}")
    return {
        "status": "success",
        "token": token,
        "user": {
            "id": user_id,
            "username": username,
            "full_name": full_name,
            "role": role,
            "business_type": business_type
        },
        "message": "Авторизация прошла успешно."
    }

@router.post("/auth/register")
async def register(req: RegisterRequest):
    if not req.username or not req.password:
        raise HTTPException(status_code=400, detail="Логин и пароль обязательны.")
    
    existing = find_user_by_username(req.username)
    if existing:
        raise HTTPException(status_code=400, detail="Пользователь с таким логином уже существует.")
    
    pwd_hash = hash_password(req.password)
    user_id = store.create_user(
        username=req.username,
        password_hash=pwd_hash,
        full_name=req.full_name,
        phone=req.phone,
        salon_address=req.salon_address,
        role="master"
    )
    logger.info(f"Зарегистрирован новый соло-мастер '{req.username}' (ID: {user_id})")
    return {
        "status": "success",
        "user_id": user_id,
        "message": f"Соло-мастер '{req.full_name or req.username}' успешно зарегистрирован!"
    }

@router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie(key="crm_session", path="/")
    return {"status": "success", "message": "Вы вышли из системы."}

@router.get("/auth/check")
async def check_auth(request: Request, crm_session: str | None = Cookie(None)):
    user_payload = None
    token = None
    if crm_session:
        token = crm_session
    else:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1]

    if token:
        user_payload = verify_session_token(token)

    if user_payload:
        full_name = user_payload.get("username")
        user_id = user_payload.get("user_id", 1)
        username = user_payload.get("username") or ""
        db_user = find_user_by_id(user_id, username)
        if db_user:
            full_name = db_user.get("full_name") or db_user.get("username")
            user_payload["full_name"] = full_name
        if "business_type" not in user_payload:
            u_lower = username.lower()
            if "potapova" in u_lower or "forma" in u_lower or user_id == 3:
                user_payload["business_type"] = "forma"
            elif "school" in u_lower or "generation" in u_lower or user_id == 2:
                user_payload["business_type"] = "it_school"
            else:
                user_payload["business_type"] = "gladkaya"
        return {"authenticated": True, "user": user_payload}

    return {"authenticated": False}


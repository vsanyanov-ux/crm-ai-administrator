import os
from fastapi import HTTPException, Header

ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")

def verify_admin_key(x_admin_api_key: str | None = Header(None)):
    if not ADMIN_API_KEY:
        raise HTTPException(status_code=500, detail="Административный API-ключ не настроен на сервере.")
    if x_admin_api_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Неверный заголовок X-Admin-API-Key.")

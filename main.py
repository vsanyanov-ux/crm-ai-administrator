import os
import logging
import sqlite3
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from core.utils import setup_ipv4_only
import llm
import metrics

# Force IPv4 only to prevent connection timeout delays due to IPv6 in YCloud Serverless
setup_ipv4_only()

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("ai_admin")
logger.info(f"LLM MODULE IMPORTED FROM: {llm.__file__}")

# Eagerly initialise Arize Phoenix so any connection error appears in startup logs
metrics.get_tracer()
logger.info("Arize Phoenix трейсер инициализирован при запуске.")

import asyncio
from services.reminder_service import reminder_loop
from services.cosmetic_reminder_service import cosmetic_reminder_loop
from services.whatsapp_service import whatsapp_session_monitor_loop

app = FastAPI(title="Reactivator")

@app.on_event("startup")
async def start_reminder_service():
    asyncio.create_task(reminder_loop(interval_seconds=900))
    logger.info("Фоновый сервис автоматических напоминаний за 24 часа запущен.")
    asyncio.create_task(cosmetic_reminder_loop(interval_seconds=3600))
    logger.info("Фоновый сервис автоматических напоминаний о пополнении косметики запущен.")
    asyncio.create_task(whatsapp_session_monitor_loop(interval_seconds=30))
    logger.info("Фоновый сервис мониторинга сессии WhatsApp запущен.")

from api import admin, orders, chat, telegram, maxbot, whatsapp, auth, telephony, feedback, rsi

app.include_router(auth.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(feedback.router, prefix="/api")
app.include_router(rsi.router, prefix="/api")
app.include_router(telegram.router, prefix="/api")
app.include_router(maxbot.router, prefix="/api")
app.include_router(whatsapp.router, prefix="/api")
app.include_router(telephony.router, prefix="/api")

# Подключаем статические файлы фронтенда
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir, html=True), name="static")

templates_dir = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=templates_dir) if os.path.exists(templates_dir) else None

media_dir = os.path.join(os.path.dirname(__file__), "media_29036565")
if os.path.exists(media_dir):
    app.mount("/media_29036565", StaticFiles(directory=media_dir), name="media_29036565")

@app.get("/")
@app.get("/aida")
async def root_aida():
    """Главная промо-страница платформы AIDA (AI Dynamic Administrator)."""
    aida_path = os.path.join(static_dir, "aida.html")
    if os.path.exists(aida_path):
        return FileResponse(
            aida_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    return {"message": "AIDA Platform: aida.html не найден в /static/"}

@app.get("/onboarding")
@app.get("/framework")
async def root_onboarding():
    """Интерактивный фреймворк и методология онбординга Киры."""
    onboarding_path = os.path.join(static_dir, "onboarding.html")
    if os.path.exists(onboarding_path):
        return FileResponse(
            onboarding_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    return {"message": "Onboarding Framework: onboarding.html не найден в /static/"}

@app.get("/reactivator")
async def root_reactivator():
    """Интерфейс реактиватора базы контактов."""
    final_index_path = os.path.join(static_dir, "final_index.html")
    if os.path.exists(final_index_path):
        return FileResponse(
            final_index_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(
            index_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    return {"message": "Reactivator: фронтенд не найден в /static/"}

@app.get("/whatsapp/qr")
async def root_whatsapp_qr(tenant: str = "gladkaya", business_type: str = None):
    from api.whatsapp import whatsapp_qr_page
    return await whatsapp_qr_page(tenant=tenant, business_type=business_type)

@app.get("/crm")
@app.get("/dashboard")
async def crm_dashboard(request: Request):
    if templates and os.path.exists(os.path.join(templates_dir, "crm", "layout.html")):
        return templates.TemplateResponse(
            "crm/layout.html",
            {"request": request},
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    crm_path = os.path.join(static_dir, "crm.html")
    if os.path.exists(crm_path):
        return FileResponse(
            crm_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    return {"message": "CRMDashboard: шаблоны не найдены в /templates/crm/"}

@app.get("/legal")
@app.get("/privacy")
@app.get("/offer")
async def legal_offer_page():
    """Публичная оферта и политика обработки персональных данных (152-ФЗ)."""
    legal_path = os.path.join(static_dir, "legal.html")
    if os.path.exists(legal_path):
        return FileResponse(
            legal_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    return {"message": "Legal page: legal.html не найден в /static/"}



@app.get("/healthz")
async def healthz():
    """
    Health-check эндпоинт с верификацией SQLite.
    """
    db_url = os.getenv("DATABASE_URL", "sqlite:///./crm.db")
    db_path = db_url.replace("sqlite:///", "") if db_url.startswith("sqlite:///") else "./crm.db"

    try:
        conn = sqlite3.connect(db_path, timeout=5.0)
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT 1;")
            cursor.fetchone()
        finally:
            conn.close()
        return {"status": "ok", "database": "sqlite", "db_status": "connected"}
    except Exception as e:
        logger.error(f"Healthz check failed for SQLite database at '{db_path}': {e}")
        return JSONResponse(
            status_code=500,
            content={"status": "error", "database": "sqlite", "detail": str(e)}
        )

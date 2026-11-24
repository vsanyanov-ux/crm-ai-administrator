import os
import logging
import sqlite3
from fastapi import FastAPI, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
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
    try:
        from database import ensure_test_tenant_user
        ensure_test_tenant_user()
    except Exception as seed_err:
        logger.warning(f"Не удалось инициализировать тестовый аккаунт 'test': {seed_err}")
    asyncio.create_task(reminder_loop(interval_seconds=900))
    logger.info("Фоновый сервис автоматических напоминаний за 24 часа запущен.")
    asyncio.create_task(cosmetic_reminder_loop(interval_seconds=3600))
    logger.info("Фоновый сервис автоматических напоминаний о пополнении косметики запущен.")
    asyncio.create_task(whatsapp_session_monitor_loop(interval_seconds=30))
    logger.info("Фоновый сервис мониторинга сессии WhatsApp запущен.")

from api import admin, orders, chat, telegram, maxbot, max_personal, whatsapp, auth, telephony, feedback, rsi
from api.dependencies import verify_crm_auth

app.include_router(auth.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(feedback.router, prefix="/api")
app.include_router(rsi.router, prefix="/api")
app.include_router(telegram.router, prefix="/api")
app.include_router(maxbot.router, prefix="/api")
app.include_router(max_personal.router, prefix="/api")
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
    """Интерактивный фреймворк и методология онбординга AI-Администратора."""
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
async def root_whatsapp_qr(
    tenant: str = "gladkaya",
    business_type: str = None,
    current_user: dict = Depends(verify_crm_auth),
):
    from api.whatsapp import whatsapp_qr_page
    return await whatsapp_qr_page(tenant=tenant, business_type=business_type, current_user=current_user)

@app.get("/crm")
@app.get("/dashboard")
async def crm_dashboard(request: Request):
    if templates and os.path.exists(os.path.join(templates_dir, "crm", "layout.html")):
        return templates.TemplateResponse(
            request=request,
            name="crm/layout.html",
            context={"request": request},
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
@app.get("/legal/{tenant_slug}")
@app.get("/privacy")
@app.get("/privacy/{tenant_slug}")
@app.get("/offer")
@app.get("/offer/{tenant_slug}")
async def legal_offer_page(request: Request, tenant: str = None, tenant_slug: str = None):
    """
    Публичная оферта и политика обработки персональных данных (152-ФЗ)
    с динамической поддержкой любого числа изолированных кабинетов/партнеров.
    """
    raw_tenant = tenant_slug or tenant or request.query_params.get("tenant") or "gladkaya"
    from core.tenant import resolve_business_type, get_tenant_config
    b_type = resolve_business_type(business_type=raw_tenant)
    cfg = get_tenant_config(b_type)

    # Пытаемся получить живые данные первого пользователя/мастера из изолированной БД тенанта
    partner_name = cfg.get("display_name") or b_type
    partner_address = "Адрес оказания услуг уточняйте у администратора студии"
    partner_phone = ""
    partner_specialty = "Услуги и консультации"

    try:
        from core.db.store import get_store
        t_store = get_store(b_type)
        users = t_store.users.get_all_users()
        if users:
            primary_user = users[0]
            if primary_user.get("full_name"):
                partner_name = primary_user["full_name"]
            if primary_user.get("salon_address"):
                partner_address = primary_user["salon_address"]
            if primary_user.get("phone"):
                partner_phone = primary_user["phone"]
    except Exception as e:
        logger.debug(f"[Legal] Не удалось подтянуть данные профиля из БД {b_type}: {e}")

    # Эвристика специализации и реквизитов
    b_low = b_type.lower()
    partner_inn = ""
    if any(k in b_low for k in ("gladkaya", "cosmetology", "гладкая")):
        partner_name = "ИП Гладкая Татьяна"
        partner_inn = ""  # Не публикуется в публичном документе по запросу заказчика
        partner_specialty = "Косметология и эстетический уход за кожей"
        partner_address = "г. Волгодонск, проспект Строителей, 8 (салон «Мята»)"
    elif any(k in b_low for k in ("forma", "potapova", "форма")):
        partner_name = "Салон красоты и подологии «Форма» (Ольга Потапова)"
        partner_specialty = "Подология, маникюр и эстетический уход"
        partner_address = "г. Волгодонск, ул. Молодёжная, 7 / ул. Ленина, 111"
    elif any(k in b_low for k in ("school", "generation", "школа")):
        partner_name = "IT-школа «Новое поколение»"
        partner_specialty = "Образовательные IT-курсы и программирование"
        partner_address = "г. Волгодонск, пр-т Строителей, 2Б"

    canonical_url = f"https://aidaplatform.ru/legal/{b_type}"

    no_cache_headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0"
    }

    if templates and os.path.exists(os.path.join(templates_dir, "legal.html")):
        return templates.TemplateResponse(
            "legal.html",
            {
                "request": request,
                "partner_name": partner_name,
                "partner_inn": partner_inn,
                "partner_address": partner_address,
                "partner_phone": partner_phone,
                "partner_specialty": partner_specialty,
                "canonical_url": canonical_url,
                "tenant_slug": b_type,
            },
            headers=no_cache_headers
        )

    legal_path = os.path.join(static_dir, "legal.html")
    if os.path.exists(legal_path):
        return FileResponse(legal_path, headers=no_cache_headers)
    return {"message": "Legal page: legal.html не найден"}

@app.get("/b2b-offer")
@app.get("/b2b")
@app.get("/legal/b2b")
@app.get("/partner-offer")
async def b2b_offer_page(request: Request):
    """
    Публичная B2B-оферта на предоставление доступа к платформе AIDA (SaaS)
    и Поручение на обработку персональных данных (ч. 3 ст. 6 152-ФЗ).
    Единая публичная оферта для всех партнеров, студий и мастеров.
    """
    no_cache_headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    if templates and os.path.exists(os.path.join(templates_dir, "b2b_offer.html")):
        return templates.TemplateResponse(request=request, name="b2b_offer.html", context={"request": request}, headers=no_cache_headers)

    b2b_path = os.path.join(static_dir, "b2b_offer.html")
    if os.path.exists(b2b_path):
        return FileResponse(b2b_path, headers=no_cache_headers)
    return {"message": "B2B offer page: b2b_offer.html не найден"}

@app.get("/strategy", include_in_schema=False)
async def strategy_dashboard_page(request: Request, pin: str = None, key: str = None, logout: int = None):
    """Закрытый пин-кодом дашборд стратегии (не отображается в /docs и закрыт от индексации)."""
    expected_pin = os.getenv("STRATEGY_PIN", "0304")
    no_index_headers = {
        "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
        "X-Robots-Tag": "noindex, nofollow, noarchive"
    }

    provided_pin = pin or key or request.cookies.get("strategy_pin")
    is_valid = (not logout) and (provided_pin == expected_pin)

    if not is_valid:
        wrong_attempt = bool((pin or key) and (pin or key) != expected_pin)
        login_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Доступ ограничен</title>
  <style>
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: #0b0f19; color: #e6edf7; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    .box {{
      background: #121826; border: 1px solid #263147; border-radius: 14px; padding: 28px 24px;
      width: 100%; max-width: 340px; text-align: center; box-shadow: 0 12px 32px rgba(0,0,0,0.35);
    }}
    h2 {{ margin: 0 0 8px; font-size: 1.2rem; }}
    p {{ margin: 0 0 18px; color: #8fa1c2; font-size: 0.88rem; }}
    input {{
      width: 100%; box-sizing: border-box; padding: 12px; font-size: 1.35rem; letter-spacing: 0.35em;
      text-align: center; border-radius: 10px; border: 1px solid #263147; background: #1a2234; color: #fff;
      margin-bottom: 14px;
    }}
    input:focus {{ outline: none; border-color: #6366f1; }}
    button {{
      width: 100%; padding: 11px; border-radius: 10px; border: none; background: #6366f1;
      color: #fff; font-size: 0.95rem; font-weight: 600; cursor: pointer;
    }}
    .err {{ color: #f87171; font-size: 0.82rem; margin-bottom: 10px; }}
  </style>
</head>
<body>
  <form class="box" method="GET" action="/strategy">
    <h2>🔒 Закрытый раздел</h2>
    <p>Введите PIN-код для доступа</p>
    {"<div class='err'>Неверный PIN-код</div>" if wrong_attempt else ""}
    <input type="password" name="pin" inputmode="numeric" maxlength="8" placeholder="••••" autofocus required />
    <button type="submit">Войти</button>
  </form>
</body>
</html>"""
        resp = HTMLResponse(content=login_html, status_code=401 if wrong_attempt else 200, headers=no_index_headers)
        if logout:
            resp.delete_cookie("strategy_pin")
        return resp

    strategy_path = os.path.join(templates_dir, "strategy.html")
    if os.path.exists(strategy_path):
        resp = FileResponse(strategy_path, headers=no_index_headers)
        resp.set_cookie(
            key="strategy_pin",
            value=expected_pin,
            max_age=365 * 24 * 3600,
            httponly=True,
            samesite="lax"
        )
        return resp
    return JSONResponse({"message": "Not found"}, status_code=404, headers=no_index_headers)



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

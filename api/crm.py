import logging
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
from pydantic import BaseModel
from database import store, get_store
from api.dependencies import verify_crm_auth
from core.audit import record_audit_event
from core.errors import safe_internal_error

logger = logging.getLogger("ai_admin")
router = APIRouter(dependencies=[Depends(verify_crm_auth)])


# Strict tenant pinning: non-admin masters cannot access foreign tenants via ?business_type=
from core.tenant import enforce_user_business_type as resolve_business_type, enforce_target_store as resolve_target_store


# ==========================================================================
# PYDANTIC SCHEMAS
# ==========================================================================

class BookingCreateRequest(BaseModel):
    client_name: str
    client_phone: str
    service_name: str
    booking_date: str
    booking_time: str
    notes: str = ""
    status: str = "new"
    amount: float = 0.0
    source: str = "manual"
    business_type: Optional[str] = None


class BookingStatusRequest(BaseModel):
    status: str
    amount: Optional[float] = None
    business_type: Optional[str] = None


class BookingAmountUpdateRequest(BaseModel):
    amount: float
    business_type: Optional[str] = None


class BookingUpdateRequest(BaseModel):
    client_name: Optional[str] = None
    client_phone: Optional[str] = None
    service_name: Optional[str] = None
    booking_date: Optional[str] = None
    booking_time: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    amount: Optional[float] = None
    source: Optional[str] = None
    business_type: Optional[str] = None


class ClientCreateRequest(BaseModel):
    name: str
    phone: str
    balance: str = "0.00"
    source: str = "direct"
    skin_profile: Optional[str] = ""
    home_care: Optional[str] = ""
    birth_date: Optional[str] = ""
    notes: Optional[str] = ""
    photos_json: Optional[str] = "[]"
    business_type: Optional[str] = None


class ClientUpdateRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    balance: Optional[str] = None
    source: Optional[str] = None
    skin_profile: Optional[str] = None
    home_care: Optional[str] = None
    birth_date: Optional[str] = None
    notes: Optional[str] = None
    photos_json: Optional[str] = None
    business_type: Optional[str] = None


class ServiceCreateRequest(BaseModel):
    name: str
    price: float
    price_max: Optional[float] = None
    category: str = "Услуги"
    duration_min: int = 60
    description: str = ""
    indications: str = ""
    contraindications: str = ""
    is_active: int = 1
    business_type: Optional[str] = None


class ServiceUpdateRequest(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = None
    price_max: Optional[float] = None
    category: Optional[str] = None
    duration_min: Optional[int] = None
    description: Optional[str] = None
    indications: Optional[str] = None
    contraindications: Optional[str] = None
    is_active: Optional[int] = None
    business_type: Optional[str] = None


class CosmeticItemCreateRequest(BaseModel):
    brand: str
    name: str
    price: float
    product_type: str = "cream"
    volume: str = ""
    skin_types: str = ""
    active_ingredients: str = ""
    description: str = ""
    usage_protocol: str = ""
    lifecycle_days: int = 45
    image_url: Optional[str] = ""
    in_stock: int = 1
    business_type: Optional[str] = None


class CosmeticItemUpdateRequest(BaseModel):
    brand: Optional[str] = None
    name: Optional[str] = None
    price: Optional[float] = None
    product_type: Optional[str] = None
    volume: Optional[str] = None
    skin_types: Optional[str] = None
    active_ingredients: Optional[str] = None
    description: Optional[str] = None
    usage_protocol: Optional[str] = None
    lifecycle_days: Optional[int] = None
    image_url: Optional[str] = None
    in_stock: Optional[int] = None
    business_type: Optional[str] = None


class CosmeticSaleRequest(BaseModel):
    client_id: Optional[int] = None
    client_name: str
    client_phone: str
    product_name: str
    product_type: str = "cream"
    price: float = 0.0
    purchase_date: Optional[str] = None
    lifecycle_days: int = 45
    notes: str = ""
    business_type: Optional[str] = None


# ==========================================================================
# ЭНДПОИНТЫ КЛИЕНТОВ И КАРТОЧЕК 360° (CLIENTS & 360 CARDS)
# ==========================================================================

@router.get("/clients")
async def get_clients_endpoint(
    request: Request,
    business_type: Optional[str] = Query(None, description="Тип бизнеса: forma, it_school или gladkaya"),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список клиентов из изолированной базы данных бизнеса."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    record_audit_event(b_type, current_user, "client.list", target_type="clients", request=request)
    return target_store.get_all_clients()


@router.post("/clients")
async def create_client_endpoint(
    req: ClientCreateRequest,
    request: Request,
    current_user: dict = Depends(verify_crm_auth)
):
    """Создает нового клиента в изолированной базе данных."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = resolve_target_store(current_user, req.business_type)
    client_id = target_store.clients.add_client(
        name=req.name,
        phone=req.phone,
        balance=req.balance,
        source=req.source,
        skin_profile=req.skin_profile or "",
        home_care=req.home_care or "",
        birth_date=req.birth_date or "",
        notes=req.notes or "",
        photos_json=req.photos_json or "[]"
    )
    record_audit_event(b_type, current_user, "client.create", target_type="client", target_id=client_id, request=request)
    return {"status": "success", "client_id": client_id}


@router.get("/clients/{client_id}/card")
@router.get("/clients/{client_id}")
async def get_client_card_endpoint(
    client_id: int,
    request: Request,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает полное 360° досье клиента (анамнез, историю визитов, косметику и LTV)."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    card_data = target_store.clients.get_client_360_card(client_id)
    if not card_data:
        raise HTTPException(status_code=404, detail="Клиент не найден")
    record_audit_event(b_type, current_user, "client.view", target_type="client", target_id=client_id, request=request)
    return card_data


@router.put("/clients/{client_id}")
@router.patch("/clients/{client_id}")
@router.put("/clients/{client_id}/card")
async def update_client_endpoint(
    client_id: int,
    req: ClientUpdateRequest,
    request: Request,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет данные клиента и его 360° карточку."""
    b_type = resolve_business_type(current_user, req.business_type or business_type)
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.clients.update_client(
        client_id=client_id,
        name=req.name,
        phone=req.phone,
        balance=req.balance,
        source=req.source,
        skin_profile=req.skin_profile,
        home_care=req.home_care,
        birth_date=req.birth_date,
        notes=req.notes,
        photos_json=req.photos_json
    )
    if res:
        record_audit_event(b_type, current_user, "client.update", target_type="client", target_id=client_id, request=request)
        return {"status": "success", "message": "Данные клиента успешно обновлены"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении данных клиента")


@router.get("/clients/search")
async def search_clients_endpoint(
    q: str = Query(..., description="Поисковый запрос (имя, телефон, тип кожи)"),
    request: Request = None,
    business_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: dict = Depends(verify_crm_auth)
):
    """Полнотекстовый поиск клиентов по имени, телефону или анамнезу кожи."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    record_audit_event(b_type, current_user, "client.search", target_type="clients", request=request)
    return target_store.clients.search_clients(query_str=q, limit=limit)


@router.post("/clients/sync-kb")
async def sync_clients_from_kb_endpoint(
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Принудительно синхронизирует и обогащает профили клиентов из оцифрованной базы знаний."""
    import os
    target_store = resolve_target_store(current_user, business_type)
    kb_file = os.path.join(os.path.dirname(__file__), "..", "knowledge_base", "gladkaya", "05_client_cards.txt")
    if os.path.exists(kb_file):
        count = target_store.clients.sync_from_knowledge_base(os.path.abspath(kb_file))
        return {"status": "success", "synced_count": count}
    raise HTTPException(status_code=404, detail="Файл базы знаний не найден")


@router.post("/clients/bulk-import")
async def bulk_import_clients_endpoint(
    items: list[dict],
    request: Request,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Массовый импорт клиентов со встроенной дедупликацией и валидацией."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    imported = target_store.clients.bulk_import(items)
    record_audit_event(b_type, current_user, "client.bulk_import", target_type="clients", details=f"count={imported}", request=request)
    return {"status": "success", "imported_count": imported}


@router.post("/clients/{client_id}/anonymize")
async def anonymize_client_endpoint(
    client_id: int,
    request: Request,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обезличивает персональные данные клиента по 152-ФЗ (ст. 21) и очищает историю переписки."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.clients.anonymize_client(client_id)
    if not res:
        raise HTTPException(status_code=404, detail="Клиент не найден")
    old_phone = res.get("old_phone") or ""
    if old_phone:
        try:
            target_store.clear_session_by_phone(old_phone)
        except Exception:
            pass
    record_audit_event(
        b_type,
        current_user,
        "client.anonymize",
        target_type="client",
        target_id=client_id,
        request=request,
        details="152-FZ anonymization",
    )
    return {
        "status": "success",
        "client_id": client_id,
        "anonymized_label": res["anonymized_label"],
    }


@router.delete("/clients/{client_id}")
async def delete_client_endpoint(
    client_id: int,
    request: Request,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет клиента из базы данных."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.delete_client(client_id)
    if res:
        record_audit_event(b_type, current_user, "client.delete", target_type="client", target_id=client_id, request=request)
        return {"status": "success", "message": "Клиент удален"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении клиента")


# ==========================================================================
# ЭНДПОИНТЫ КАТАЛОГА УСЛУГ (SERVICES CATALOG)
# ==========================================================================

@router.get("/services")
@router.get("/crm/services")
async def get_services_endpoint(
    category: Optional[str] = Query(None, description="Категория услуг"),
    search: Optional[str] = Query(None, description="Поиск по названию/описанию"),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает каталог услуг и процедур."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    return target_store.services.get_services(
        business_type=b_type,
        category=category,
        search=search
    )


@router.get("/services/categories")
@router.get("/crm/services/categories")
async def get_services_categories_endpoint(
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список категорий услуг."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    return target_store.services.get_categories(business_type=b_type)


@router.post("/services")
@router.post("/crm/services")
async def create_service_endpoint(
    req: ServiceCreateRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Добавляет новую услугу/процедуру в каталог."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    service_id = target_store.services.add_service(
        name=req.name,
        price=req.price,
        price_max=req.price_max,
        category=req.category,
        duration_min=req.duration_min,
        description=req.description,
        indications=req.indications,
        contraindications=req.contraindications,
        business_type=b_type,
        is_active=req.is_active
    )
    return {"status": "success", "service_id": service_id}


@router.put("/services/{service_id}")
@router.patch("/services/{service_id}")
@router.put("/crm/services/{service_id}")
async def update_service_endpoint(
    service_id: int,
    req: ServiceUpdateRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет параметры услуги."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    update_data = {k: v for k, v in req.dict().items() if v is not None}
    res = target_store.services.update_service(service_id, **update_data)
    if res:
        return {"status": "success", "message": "Услуга обновлена"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении услуги")


@router.delete("/services/{service_id}")
@router.delete("/crm/services/{service_id}")
async def delete_service_endpoint(
    service_id: int,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет услугу из каталога."""
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.services.delete_service(service_id)
    if res:
        return {"status": "success", "message": "Услуга удалена"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении услуги")


# ==========================================================================
# ЭНДПОИНТЫ ВИТРИНЫ КОСМЕТИКИ (COSMETICS CATALOG & SALES)
# ==========================================================================

@router.get("/cosmetics/catalog")
@router.get("/crm/cosmetics/catalog")
async def get_cosmetics_catalog_endpoint(
    brand: Optional[str] = Query(None, description="Бренд косметики"),
    product_type: Optional[str] = Query(None, description="Тип средства (cream, serum, toner, cleanser)"),
    skin_type: Optional[str] = Query(None, description="Тип кожи (розацеа, акне, антиэйдж)"),
    search: Optional[str] = Query(None, description="Поиск по названию или компонентам"),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает каталог профессиональной косметики с расширенной фильтрацией."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    return target_store.cosmetics.get_catalog(
        business_type=b_type,
        brand=brand,
        product_type=product_type,
        skin_type=skin_type,
        search=search
    )


@router.get("/cosmetics/brands")
@router.get("/crm/cosmetics/brands")
async def get_cosmetics_brands_endpoint(
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список брендов косметики."""
    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)
    return target_store.cosmetics.get_brands(business_type=b_type)


@router.post("/cosmetics/catalog")
@router.post("/crm/cosmetics/catalog")
async def create_cosmetics_item_endpoint(
    req: CosmeticItemCreateRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Добавляет косметическое средство в каталог."""
    b_type = resolve_business_type(current_user, req.business_type)
    target_store = get_store(b_type)
    item_id = target_store.cosmetics.add_catalog_item(
        brand=req.brand,
        name=req.name,
        price=req.price,
        product_type=req.product_type,
        volume=req.volume,
        skin_types=req.skin_types,
        active_ingredients=req.active_ingredients,
        description=req.description,
        usage_protocol=req.usage_protocol,
        lifecycle_days=req.lifecycle_days,
        image_url=req.image_url or "",
        in_stock=req.in_stock,
        business_type=b_type
    )
    return {"status": "success", "item_id": item_id}


@router.post("/cosmetics/upload-excel")
@router.post("/crm/cosmetics/upload-excel")
async def upload_cosmetics_excel_endpoint(
    file: UploadFile = File(...),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Импортирует каталог косметических средств из загруженного Excel файла (.xlsx)."""
    import io
    import openpyxl

    b_type = resolve_business_type(current_user, business_type)
    target_store = get_store(b_type)

    if not file.filename.lower().endswith(('.xlsx', '.xlsm')):
        raise HTTPException(status_code=400, detail="Поддерживаются только файлы Excel (.xlsx)")

    content = await file.read()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 2:
            raise HTTPException(status_code=400, detail="Таблица пуста или не содержит строк с данными")

        imported = 0
        updated = 0

        for r in rows[1:]:
            if not r or len(r) < 5:
                continue
            brand = str(r[2]).strip() if len(r) > 2 and r[2] else "Косметика"
            name = str(r[4]).strip() if len(r) > 4 and r[4] else ""
            if not name:
                continue
            p_type = str(r[6]).strip().lower() if len(r) > 6 and r[6] else "cream"
            volume = str(r[7]).strip() if len(r) > 7 and r[7] else ""
            try:
                price = float(r[8]) if len(r) > 8 and r[8] is not None else 0.0
            except (ValueError, TypeError):
                price = 0.0
            try:
                lifecycle = int(r[9]) if len(r) > 9 and r[9] is not None else 45
            except (ValueError, TypeError):
                lifecycle = 45
            actives = str(r[10]).strip() if len(r) > 10 and r[10] else ""
            skin = str(r[11]).strip() if len(r) > 11 and r[11] else ""
            desc = str(r[12]).strip() if len(r) > 12 and r[12] else ""
            usage = str(r[13]).strip() if len(r) > 13 and r[13] else ""
            img_url = str(r[14]).strip() if len(r) > 14 and r[14] else ""

            catalog = target_store.cosmetics.get_catalog(business_type=b_type, search=name)
            match = next((item for item in catalog if item.get("name") == name), None)

            if match:
                target_store.cosmetics.update_catalog_item(
                    match["id"],
                    brand=brand,
                    product_type=p_type,
                    volume=volume,
                    price=price,
                    skin_types=skin,
                    active_ingredients=actives,
                    description=desc,
                    usage_protocol=usage,
                    lifecycle_days=lifecycle,
                    image_url=img_url,
                    in_stock=1
                )
                updated += 1
            else:
                target_store.cosmetics.add_catalog_item(
                    brand=brand,
                    name=name,
                    price=price,
                    product_type=p_type,
                    volume=volume,
                    skin_types=skin,
                    active_ingredients=actives,
                    description=desc,
                    usage_protocol=usage,
                    lifecycle_days=lifecycle,
                    image_url=img_url,
                    in_stock=1,
                    business_type=b_type
                )
                imported += 1

        return {
            "status": "success",
            "message": f"Успешно обработано: {imported} добавлено, {updated} обновлено (всего {imported + updated} позиций)",
            "imported": imported,
            "updated": updated,
            "total": imported + updated
        }
    except Exception as e:
        raise safe_internal_error(logger, "Ошибка обработки Excel", e)


@router.put("/cosmetics/catalog/{item_id}")
@router.patch("/cosmetics/catalog/{item_id}")
@router.put("/crm/cosmetics/catalog/{item_id}")
async def update_cosmetics_item_endpoint(
    item_id: int,
    req: CosmeticItemUpdateRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет параметры товара в каталоге косметики."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    update_data = {k: v for k, v in req.dict().items() if v is not None}
    res = target_store.cosmetics.update_catalog_item(item_id, **update_data)
    if res:
        return {"status": "success", "message": "Товар обновлен"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении товара")


@router.delete("/cosmetics/catalog/{item_id}")
@router.delete("/crm/cosmetics/catalog/{item_id}")
async def delete_cosmetics_item_endpoint(
    item_id: int,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет товар из каталога косметики."""
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.cosmetics.delete_catalog_item(item_id)
    if res:
        return {"status": "success", "message": "Товар удален из каталога"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении товара")


@router.get("/cosmetics/purchases")
@router.get("/crm/cosmetics/purchases")
async def get_cosmetics_purchases_endpoint(
    client_phone: Optional[str] = Query(None),
    client_id: Optional[int] = Query(None),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает историю покупок косметики и статус расхода средств."""
    target_store = resolve_target_store(current_user, business_type)
    return target_store.cosmetics.get_all_cosmetic_purchases(
        client_phone=client_phone,
        client_id=client_id
    )


@router.post("/cosmetics/sell")
@router.post("/crm/cosmetics/sell")
@router.post("/clients/{client_id}/cosmetics")
async def record_cosmetics_sale_endpoint(
    req: CosmeticSaleRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """
    Оформляет продажу косметического средства клиенту и запускает автоматический
    трекинг цикла расхода баночки (30-45 дней) для своевременного напоминания.
    """
    target_store = resolve_target_store(current_user, req.business_type)
    purchase_id = target_store.cosmetics.add_cosmetic_purchase(
        client_id=req.client_id,
        client_name=req.client_name,
        client_phone=req.client_phone,
        product_name=req.product_name,
        product_type=req.product_type,
        price=req.price,
        purchase_date=req.purchase_date,
        lifecycle_days=req.lifecycle_days,
        notes=req.notes
    )
    return {"status": "success", "purchase_id": purchase_id, "message": "Продажа оформлена, трекер пополнения активирован"}


@router.delete("/cosmetics/purchases/{purchase_id}")
@router.delete("/crm/cosmetics/purchases/{purchase_id}")
async def delete_cosmetics_purchase_endpoint(
    purchase_id: int,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет запись о покупке косметики."""
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.cosmetics.delete_cosmetic_purchase(purchase_id)
    if res:
        return {"status": "success", "message": "Запись о покупке удалена"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении записи о покупке")


# ==========================================================================
# ЭНДПОИНТЫ ЗАПИСЕЙ (BOOKINGS)
# ==========================================================================

@router.get("/bookings")
async def get_bookings_endpoint(
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает все записи клиентов из изолированной базы данных."""
    target_store = resolve_target_store(current_user, business_type)
    return target_store.get_all_bookings()


@router.post("/bookings")
async def create_booking_endpoint(
    req: BookingCreateRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Создает новую запись на приём в целевой базе данных."""
    target_store = resolve_target_store(current_user, req.business_type)
    booking_id = target_store.add_booking(
        client_name=req.client_name,
        client_phone=req.client_phone,
        service_name=req.service_name,
        booking_date=req.booking_date,
        booking_time=req.booking_time,
        notes=req.notes,
        status=req.status,
        amount=req.amount,
        source=req.source
    )
    return {"status": "success", "booking_id": booking_id}


@router.patch("/bookings/{booking_id}/status")
async def update_booking_status_endpoint(
    booking_id: int,
    req: BookingStatusRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет статус и опционально сумму записи в изолированной базе данных."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.update_booking_status(booking_id, req.status, req.amount)
    if res:
        return {"status": "success", "message": "Статус записи обновлен"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении статуса")


@router.patch("/bookings/{booking_id}/amount")
async def update_booking_amount_endpoint(
    booking_id: int,
    req: BookingAmountUpdateRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет сумму чека записи в изолированной базе данных."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.update_booking_amount(booking_id, req.amount)
    if res:
        return {"status": "success", "message": "Сумма записи обновлена", "amount": req.amount}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении суммы")


@router.put("/bookings/{booking_id}")
@router.patch("/bookings/{booking_id}")
async def update_booking_endpoint(
    booking_id: int,
    req: BookingUpdateRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет любые поля записи (дата, время, услуга, сумма, статус, примечания и т.д.)."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.update_booking(
        booking_id=booking_id,
        client_name=req.client_name,
        client_phone=req.client_phone,
        service_name=req.service_name,
        booking_date=req.booking_date,
        booking_time=req.booking_time,
        status=req.status,
        notes=req.notes,
        amount=req.amount,
        source=req.source
    )
    if res:
        return {"status": "success", "message": "Запись успешно обновлена"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении записи")


@router.delete("/bookings/{booking_id}")
async def delete_booking_endpoint(
    booking_id: int,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет запись на приём."""
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.delete_booking(booking_id)
    if res:
        return {"status": "success", "message": "Запись удалена"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении записи")


@router.post("/bookings/check-reminders", dependencies=[Depends(verify_crm_auth)])
async def check_booking_reminders_endpoint(
    reminder_type: Optional[str] = Query(None, description="Тип напоминания: '24h', '2h' или 'all'")
):
    """Принудительно запускает сканирование записей и отправку напоминаний (24ч и/или 2ч)."""
    from services.reminder_service import (
        check_and_send_24h_reminders,
        check_and_send_2h_reminders,
        check_and_send_all_booking_reminders
    )
    try:
        if reminder_type == "24h":
            count = check_and_send_24h_reminders()
            return {"status": "success", "sent_count": count, "reminder_type": "24h"}
        elif reminder_type == "2h":
            count = check_and_send_2h_reminders()
            return {"status": "success", "sent_count": count, "reminder_type": "2h"}
        else:
            stats = check_and_send_all_booking_reminders()
            return {"status": "success", **stats}
    except Exception as e:
        raise safe_internal_error(logger, "Ошибка при проверке напоминаний о записях", e)


# ==========================================================================
# ЭНДПОИНТЫ СКВОЗНОЙ АНАЛИТИКИ И ЮНИТ-ЭКОНОМИКИ ROI
# ==========================================================================

@router.get("/analytics/roi")
async def get_roi_analytics_endpoint(
    month: Optional[str] = Query(None, description="Месяц в формате YYYY-MM (по умолчанию текущий)"),
    token_cost: float = Query(500.0, description="Затраты на токены LLM (руб)"),
    server_cost: float = Query(500.0, description="Затраты на сервер/VPS (руб)"),
    messenger_cost: float = Query(2500.0, description="Затраты на мессенджеры/WhatsApp (руб)"),
    margin_percent: float = Query(100.0, ge=0.0, le=100.0, description="Маржинальность бизнеса (%)"),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """
    Рассчитывает сквозную финансовую аналитику, окупаемость (ROI) и юнит-экономику
    ИИ-Администратора за указанный месяц с учётом маржинальности.
    """
    target_store = resolve_target_store(current_user, business_type)
    raw_data = target_store.get_roi_analytics(month=month)
    journey_data = target_store.get_journey_analytics(month=month, business_type=business_type) if hasattr(target_store, "get_journey_analytics") else {}
    
    total_expenses = float(token_cost + server_cost + messenger_cost)
    gross_revenue = float(raw_data.get("gross_revenue", 0.0))
    gross_margin_profit = round(gross_revenue * (float(margin_percent) / 100.0), 2)
    net_profit = round(gross_margin_profit - total_expenses, 2)
    
    roi_percent = round((net_profit / total_expenses * 100.0), 1) if total_expenses > 0 else 0.0
    completed_count = raw_data.get("completed_bookings_count", 0)
    cac = round(total_expenses / completed_count, 2) if completed_count > 0 else 0.0
    
    total_sessions = raw_data.get("total_sessions", 0)
    total_bookings = raw_data.get("total_bookings", 0)
    saved_minutes = (total_sessions * 20) + (total_bookings * 15)
    saved_hours = round(saved_minutes / 60.0, 1)

    return {
        "status": "success",
        "month": raw_data.get("month"),
        "funnel": {
            "total_dialogs": total_sessions,
            "total_new_clients": raw_data.get("total_clients", 0),
            "total_bookings": total_bookings,
            "completed_clients": completed_count,
            "conversion_dialog_to_booking": round((total_bookings / total_sessions * 100.0), 1) if total_sessions > 0 else 0.0,
            "conversion_booking_to_paid": round((completed_count / total_bookings * 100.0), 1) if total_bookings > 0 else 0.0,
        },
        "journey": journey_data,
        "financials": {
            "gross_revenue": gross_revenue,
            "margin_percent": float(margin_percent),
            "gross_margin_profit": gross_margin_profit,
            "revenue_split": journey_data.get("revenue_split", {"services": gross_revenue, "cosmetics": 0.0, "total": gross_revenue}),
            "expenses": {
                "token_cost": token_cost,
                "server_cost": server_cost,
                "messenger_cost": messenger_cost,
                "total_expenses": total_expenses
            },
            "net_profit": net_profit,
            "roi_percent": roi_percent,
            "average_order_value": raw_data.get("average_order_value", 0.0),
            "cac": cac,
            "saved_labor_hours": saved_hours
        },
        "attributed_bookings": raw_data.get("bookings", []),
        "new_clients": raw_data.get("new_clients", [])
    }


@router.get("/analytics/journey")
async def get_journey_analytics_endpoint(
    month: Optional[str] = Query(None, description="Месяц в формате YYYY-MM (по умолчанию текущий)"),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """
    Возвращает детальную карту пути клиента (Customer Journey Map),
    воронки по этапам для услуг и косметики, конверсии и узкие места.
    """
    target_store = resolve_target_store(current_user, business_type)
    if hasattr(target_store, "get_journey_analytics"):
        data = target_store.get_journey_analytics(month=month, business_type=business_type)
        return {"status": "success", "journey": data}
    return {"status": "success", "journey": {}}

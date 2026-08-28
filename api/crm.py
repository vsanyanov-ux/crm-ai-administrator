from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from database import store, get_store
from core.security import verify_crm_auth

router = APIRouter()


def resolve_target_store(current_user: dict, business_type: Optional[str] = None):
    """
    Определяет изолированную базу данных (ADK Bounded Context) для текущего запроса:
    1. По явному параметру business_type ('forma', 'it_school', 'gladkaya')
    2. По роли/логину авторизованного пользователя
    """
    if business_type:
        return get_store(business_type)
    
    username = (current_user.get("username") or "").lower()
    user_id = current_user.get("user_id")
    
    if "potapova" in username or "forma" in username or user_id == 3:
        return get_store("forma")
    elif "school" in username or "generation" in username or user_id == 2:
        return get_store("it_school")
    return get_store("gladkaya")


class BookingCreateRequest(BaseModel):
    client_name: str
    client_phone: str
    service_name: str
    booking_date: str
    booking_time: str
    notes: str = ""
    status: str = "new"
    amount: float = 0.0
    source: str = "ai_assistant"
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
    business_type: Optional[str] = None


class ClientUpdateRequest(BaseModel):
    name: str = None
    phone: str = None
    balance: str = None
    source: str = None
    business_type: Optional[str] = None


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ КЛИЕНТОВ (CLIENTS)
# --------------------------------------------------------------------------

@router.get("/clients")
async def get_clients_endpoint(
    business_type: Optional[str] = Query(None, description="Тип бизнеса: forma, it_school или gladkaya"),
    current_user: dict = Depends(verify_crm_auth)
):
    """Возвращает список клиентов из изолированной базы данных бизнеса."""
    target_store = resolve_target_store(current_user, business_type)
    return target_store.get_all_clients()


@router.post("/clients")
async def create_client_endpoint(
    req: ClientCreateRequest,
    current_user: dict = Depends(verify_crm_auth)
):
    """Создает нового клиента в изолированной базе данных."""
    target_store = resolve_target_store(current_user, req.business_type)
    client_id = target_store.add_client(
        name=req.name,
        phone=req.phone,
        balance=req.balance,
        source=req.source
    )
    return {"status": "success", "client_id": client_id}


@router.put("/clients/{client_id}")
@router.patch("/clients/{client_id}")
async def update_client_endpoint(
    client_id: int,
    req: ClientUpdateRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет данные клиента."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.update_client(client_id, name=req.name, phone=req.phone, balance=req.balance, source=req.source)
    if res:
        return {"status": "success", "message": "Данные клиента обновлены"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении данных клиента")


@router.get("/clients/search")
async def search_clients_endpoint(
    q: str = Query(..., description="Поисковый запрос (имя или телефон)"),
    business_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: dict = Depends(verify_crm_auth)
):
    """Полнотекстовый поиск клиентов по имени или номеру телефона."""
    target_store = resolve_target_store(current_user, business_type)
    return target_store.clients.search_clients(query_str=q, limit=limit)


@router.post("/clients/bulk-import")
async def bulk_import_clients_endpoint(
    items: list[dict],
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Массовый импорт клиентов со встроенной дедупликацией и валидацией."""
    target_store = resolve_target_store(current_user, business_type)
    imported = target_store.clients.bulk_import(items)
    return {"status": "success", "imported_count": imported}


@router.delete("/clients/{client_id}")
async def delete_client_endpoint(
    client_id: int,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Удаляет клиента из базы данных."""
    target_store = resolve_target_store(current_user, business_type)
    res = target_store.delete_client(client_id)
    if res:
        return {"status": "success", "message": "Клиент удален"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении клиента")


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ ЗАПИСЕЙ (BOOKINGS)
# --------------------------------------------------------------------------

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
    """
    Принудительно запускает сканирование записей и отправку напоминаний (24ч и/или 2ч).
    """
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
        logger.error(f"Ошибка при проверке напоминаний о записях: {e}")
        raise HTTPException(status_code=500, detail=str(e))



# --------------------------------------------------------------------------
# ЭНДПОИНТЫ СКВОЗНОЙ АНАЛИТИКИ И ЮНИТ-ЭКОНОМИКИ ROI
# --------------------------------------------------------------------------

@router.get("/analytics/roi")
async def get_roi_analytics_endpoint(
    month: Optional[str] = Query(None, description="Месяц в формате YYYY-MM (по умолчанию текущий)"),
    token_cost: float = Query(500.0, description="Затраты на токены LLM (руб)"),
    server_cost: float = Query(500.0, description="Затраты на сервер/VPS (руб)"),
    messenger_cost: float = Query(2500.0, description="Затраты на мессенджеры/WhatsApp (руб)"),
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """
    Рассчитывает сквозную финансовую аналитику, окупаемость (ROI) и юнит-экономику
    ИИ-Администратора за указанный месяц.
    """
    target_store = resolve_target_store(current_user, business_type)
    raw_data = target_store.get_roi_analytics(month=month)
    journey_data = target_store.get_journey_analytics(month=month, business_type=business_type) if hasattr(target_store, "get_journey_analytics") else {}
    
    total_expenses = float(token_cost + server_cost + messenger_cost)
    gross_revenue = float(raw_data.get("gross_revenue", 0.0))
    net_profit = gross_revenue - total_expenses
    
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


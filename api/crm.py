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
    business_type: Optional[str] = None


class BookingStatusRequest(BaseModel):
    status: str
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
        status=req.status
    )
    return {"status": "success", "booking_id": booking_id}


@router.patch("/bookings/{booking_id}/status")
async def update_booking_status_endpoint(
    booking_id: int,
    req: BookingStatusRequest,
    business_type: Optional[str] = Query(None),
    current_user: dict = Depends(verify_crm_auth)
):
    """Обновляет статус записи в изолированной базе данных."""
    target_store = resolve_target_store(current_user, req.business_type or business_type)
    res = target_store.update_booking_status(booking_id, req.status)
    if res:
        return {"status": "success", "message": "Статус записи обновлен"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении статуса")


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

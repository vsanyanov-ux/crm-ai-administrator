from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from database import store
from core.security import verify_crm_auth

router = APIRouter()


class BookingCreateRequest(BaseModel):
    client_name: str
    client_phone: str
    service_name: str
    booking_date: str
    booking_time: str
    notes: str = ""
    status: str = "new"


class BookingStatusRequest(BaseModel):
    status: str


class ClientCreateRequest(BaseModel):
    name: str
    phone: str
    balance: str = "0.00"
    source: str = "direct"


class ClientUpdateRequest(BaseModel):
    name: str = None
    phone: str = None
    balance: str = None
    source: str = None


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ КЛИЕНТОВ (CLIENTS)
# --------------------------------------------------------------------------

@router.get("/clients")
async def get_clients_endpoint(current_user: dict = Depends(verify_crm_auth)):
    """Возвращает список клиентов с фильтрацией по арендатору (tenant_id)."""
    tenant_id = current_user.get("user_id") if current_user.get("role") != "admin" else None
    return store.get_all_clients(tenant_id=tenant_id)


@router.post("/clients")
async def create_client_endpoint(req: ClientCreateRequest, current_user: dict = Depends(verify_crm_auth)):
    """Создает нового клиента в CRM."""
    tenant_id = current_user.get("user_id", 1)
    client_id = store.add_client(
        name=req.name,
        phone=req.phone,
        balance=req.balance,
        source=req.source,
        tenant_id=tenant_id
    )
    return {"status": "success", "client_id": client_id}


@router.put("/clients/{client_id}")
@router.patch("/clients/{client_id}")
async def update_client_endpoint(client_id: int, req: ClientUpdateRequest, current_user: dict = Depends(verify_crm_auth)):
    """Обновляет данные клиента."""
    res = store.update_client(client_id, name=req.name, phone=req.phone, balance=req.balance, source=req.source)
    if res:
        return {"status": "success", "message": "Данные клиента обновлены"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении данных клиента")


@router.delete("/clients/{client_id}")
async def delete_client_endpoint(client_id: int, current_user: dict = Depends(verify_crm_auth)):
    """Удаляет клиента из CRM."""
    res = store.delete_client(client_id)
    if res:
        return {"status": "success", "message": "Клиент удален"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении клиента")


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ ЗАПИСЕЙ (BOOKINGS)
# --------------------------------------------------------------------------

@router.get("/bookings")
async def get_bookings_endpoint(current_user: dict = Depends(verify_crm_auth)):
    """Возвращает все записи клиентов с фильтрацией по арендатору (tenant_id)."""
    tenant_id = current_user.get("user_id") if current_user.get("role") != "admin" else None
    return store.get_all_bookings(tenant_id=tenant_id)


@router.post("/bookings")
async def create_booking_endpoint(req: BookingCreateRequest, current_user: dict = Depends(verify_crm_auth)):
    """Создает новую запись на приём."""
    tenant_id = current_user.get("user_id", 1)
    booking_id = store.add_booking(
        client_name=req.client_name,
        client_phone=req.client_phone,
        service_name=req.service_name,
        booking_date=req.booking_date,
        booking_time=req.booking_time,
        notes=req.notes,
        status=req.status,
        tenant_id=tenant_id
    )
    return {"status": "success", "booking_id": booking_id}


@router.patch("/bookings/{booking_id}/status")
async def update_booking_status_endpoint(booking_id: int, req: BookingStatusRequest, current_user: dict = Depends(verify_crm_auth)):
    """Обновляет статус записи (new, confirmed, completed, cancelled)."""
    res = store.update_booking_status(booking_id, req.status)
    if res:
        return {"status": "success", "message": "Статус записи обновлен"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении статуса")


@router.delete("/bookings/{booking_id}")
async def delete_booking_endpoint(booking_id: int, current_user: dict = Depends(verify_crm_auth)):
    """Удаляет запись на приём."""
    res = store.delete_booking(booking_id)
    if res:
        return {"status": "success", "message": "Запись удалена"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении записи")

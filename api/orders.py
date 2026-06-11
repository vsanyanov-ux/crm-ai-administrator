import logging
from fastapi import APIRouter, Depends
from database import store
from core.security import verify_admin_key

logger = logging.getLogger("ai_admin")
router = APIRouter()

@router.get("/orders")
async def get_orders():
    return store.get_all_orders()

@router.post("/orders/clear", dependencies=[Depends(verify_admin_key)])
async def clear_orders():
    store.clear_orders()
    logger.info("База заказов FrontPad очищена.")
    return {"status": "success"}

import logging
from fastapi import APIRouter, Depends
from database import store
from api.dependencies import verify_admin_key, verify_crm_auth

logger = logging.getLogger("ai_admin")
router = APIRouter(dependencies=[Depends(verify_crm_auth)])

@router.get("/orders", dependencies=[Depends(verify_crm_auth)])
async def get_orders():
    return store.get_all_orders()

@router.post("/orders/clear", dependencies=[Depends(verify_admin_key)])
async def clear_orders():
    store.clear_orders()
    logger.info("База заказов FrontPad очищена.")
    return {"status": "success"}


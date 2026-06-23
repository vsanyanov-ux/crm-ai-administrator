from fastapi import APIRouter, Depends
import requests
from database import store
from core.security import verify_admin_key

router = APIRouter()

@router.get("/debug/sessions", dependencies=[Depends(verify_admin_key)])
async def debug_sessions():
    return store.get_all_sessions()

@router.get("/test-telegram")
def test_telegram(business_type: str = "cyberschool"):
    results = {}
    # Test google.com
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    # Test api.telegram.org and get webhook info
    try:
        from core.config import get_telegram_token
        token = get_telegram_token(business_type)
        res = requests.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=5)
        results["webhook_info"] = res.json()
    except Exception as e:
        results["webhook_info"] = {"status": "error", "error": str(e)}
        
    # Test YDB Connection
    try:
        import time
        t0 = time.time()
        # Attempt to read a test session from store
        msgs = store.get_session_messages("tg_869947280")
        results["ydb"] = {"status": "ok", "msg_count": len(msgs), "latency_sec": round(time.time() - t0, 3)}
    except Exception as e:
        results["ydb"] = {"status": "error", "error": str(e)}
        
    return results

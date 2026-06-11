from fastapi import APIRouter, Depends
import requests
from database import store
from core.security import verify_admin_key

router = APIRouter()

@router.get("/debug/sessions", dependencies=[Depends(verify_admin_key)])
async def debug_sessions():
    return store.get_all_sessions()

@router.get("/test-telegram")
def test_telegram():
    results = {}
    # Test google.com
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    # Test api.telegram.org
    try:
        res = requests.get("https://api.telegram.org", timeout=2)
        results["telegram"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["telegram"] = {"status": "error", "error": str(e)}
        
    return results

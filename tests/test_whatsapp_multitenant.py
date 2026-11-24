import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from core.security import create_session_token
import services.whatsapp_service as ws
from services.whatsapp_service import (
    get_bridge_url,
    get_whatsapp_bridge_status,
    reset_whatsapp_bridge_session,
)

client = TestClient(app)
client.cookies.set("crm_session", create_session_token(user_id=1, username="gladkaya", role="admin", business_type="gladkaya"))


@pytest.fixture(autouse=True)
def _allow_legacy_forma_tenant(monkeypatch):
    import core.tenant as ct
    orig = ct.get_all_tenants
    def _mock_tenants():
        data = dict(orig())
        data["forma"] = ct._normalize_tenant_entry("forma", {"db_file": "forma.db", "aliases": ["potapova"]})
        return data
    monkeypatch.setattr(ct, "get_all_tenants", _mock_tenants)


def test_bridge_urls_different_tenants(monkeypatch):
    """Проверяет корректное разделение URL мостов для Гладкой и Формы (Потаповой)."""
    monkeypatch.setenv("WHATSAPP_BRIDGE_URL_GLADKAYA", "http://whatsapp-bridge-gladkaya:3001")
    monkeypatch.setenv("WHATSAPP_BRIDGE_URL_FORMA", "http://whatsapp-bridge-forma:3001")

    url_gladkaya = get_bridge_url("gladkaya")
    url_forma = get_bridge_url("forma")
    url_potapova = get_bridge_url("potapova")

    assert url_gladkaya == "http://whatsapp-bridge-gladkaya:3001"
    assert url_forma == "http://whatsapp-bridge-forma:3001"
    assert url_potapova == "http://whatsapp-bridge-forma:3001"


def test_status_endpoint_multitenant():
    """Проверяет получение статуса для разных тенантов через API."""
    mock_gladkaya = {"status": "READY", "authenticated": True, "phone": "79890000000"}
    mock_forma = {"status": "QR_READY", "authenticated": False, "qr": "data:image/png;base64,mockforma"}

    def mock_get(url, timeout=None):
        resp = MagicMock()
        resp.status_code = 200
        if "3003" in url or "forma" in url:
            resp.json.return_value = mock_forma
        else:
            resp.json.return_value = mock_gladkaya
        return resp

    with patch("requests.get", side_effect=mock_get):
        res_glad = client.get("/api/whatsapp/status?business_type=gladkaya")
        assert res_glad.status_code == 200
        assert res_glad.json()["business_type"] == "gladkaya"

        res_forma = client.get("/api/whatsapp/status?business_type=forma")
        assert res_forma.status_code == 200
        assert res_forma.json()["business_type"] == "forma"


def test_tenant_webhook_routing():
    """Проверяет прием вебхуков на изолированные маршруты /whatsapp/forma/webhook."""
    with patch("services.whatsapp_service.handle_whatsapp_session_status_change") as mock_status:
        payload = {
            "typeWebhook": "sessionStatusChanged",
            "status": "QR_READY",
            "qr": "data:image/png;base64,mockqr"
        }
        res = client.post("/api/whatsapp/forma/webhook", json=payload)
        assert res.status_code == 200
        assert res.json()["business_type"] == "forma"
        mock_status.assert_called_once_with("QR_READY", payload, business_type="forma")


def test_qr_page_tenant_switch():
    """Проверяет, что HTML страница QR-кода поддерживает параметры ?tenant=forma и ?tenant=gladkaya."""
    res_glad = client.get("/whatsapp/qr?tenant=gladkaya")
    assert res_glad.status_code == 200
    assert "tenant-switcher" in res_glad.text
    assert "tenantFormaBtn" in res_glad.text

    res_forma = client.get("/whatsapp/qr?tenant=forma")
    assert res_forma.status_code == 200
    assert "tenant-switcher" in res_forma.text

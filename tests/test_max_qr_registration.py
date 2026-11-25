# -*- coding: utf-8 -*-
"""
tests/test_max_qr_registration.py — Тестирование регистрации и авторизации по QR-коду в личном MAX.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
from main import app
from core.tenant import get_all_tenants, get_tenant_config


@pytest.fixture
def client():
    return TestClient(app)


def test_tenants_configured_for_max_personal():
    """Проверяет, что test и alexandra_tmp зарегистрированы с primary_channel=max_personal."""
    tenants = get_all_tenants()
    assert "test" in tenants, "Тенант test должен быть в реестре"
    assert "alexandra_tmp" in tenants, "Тенант alexandra_tmp должен быть в реестре"

    test_cfg = get_tenant_config("test")
    assert test_cfg["primary_channel"] == "max_personal", f"Канал test должен быть max_personal, получено: {test_cfg['primary_channel']}"

    alex_cfg = get_tenant_config("alexandra_tmp")
    assert alex_cfg["primary_channel"] == "max_personal", f"Канал alexandra_tmp должен быть max_personal, получено: {alex_cfg['primary_channel']}"


def test_max_qr_html_page_rendering(client):
    """Проверяет отдачу HTML страницы /max/qr со всеми элементами интерфейса."""
    res = client.get("/max/qr?tenant=alexandra_tmp")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    html = res.text
    assert "Подключение MAX" in html
    assert "Александра" in html
    assert "Владимир" in html
    assert "10 секунд без кодов из СМС" in html
    assert "Привязать устройство" in html
    assert "statusBadge" in html
    assert "qrWrapper" in html
    assert "btnRefreshQr" in html
    assert "twoFaArea" in html
    assert "twoFaPasswordInput" in html
    assert "btnSubmit2Fa" in html


def test_public_submit_2fa_endpoint(client):
    """Проверяет публичный эндпоинт отправки облачного пароля 2FA."""
    with patch("api.max_personal.async_submit_max_sms_code", new_callable=AsyncMock) as mock_submit:
        mock_submit.return_value = {
            "status": "READY",
            "authenticated": True,
            "phone": "79001234567",
            "name": "Александра",
            "business_type": "test",
        }
        res = client.post("/api/max-personal/public-submit-2fa", json={"tenant": "test", "password": "mypassword123"})
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "READY"
        assert data["authenticated"] is True
        mock_submit.assert_called_once_with(code="", password="mypassword123", business_type="test")


def test_public_submit_2fa_invalid_tenant(client):
    """Проверяет отклонение 2FA при невалидном тенанте."""
    res = client.post("/api/max-personal/public-submit-2fa", json={"tenant": "unknown_xxx", "password": "123"})
    assert res.status_code in (400, 404)


def test_max_qr_html_page_for_test_tenant(client):
    """Проверяет страницу /max/qr для тенанта test."""
    res = client.get("/max/qr?tenant=test")
    assert res.status_code == 200
    assert "Подключение MAX" in res.text
    assert "Александра" in res.text


def test_public_status_endpoint(client):
    """Проверяет эндпоинт /api/max-personal/public-status."""
    with patch("api.max_personal.async_get_max_bridge_status", new_callable=AsyncMock) as mock_status:
        mock_status.return_value = {
            "status": "QR_READY",
            "authenticated": False,
            "qr": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAA...",
            "phone": None,
            "business_type": "test",
        }
        res = client.get("/api/max-personal/public-status?tenant=test")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "QR_READY"
        assert data["qr"].startswith("data:image/png;base64")


def test_public_status_invalid_tenant(client):
    """Проверяет отказ при невалидном тенанте."""
    res = client.get("/api/max-personal/public-status?tenant=non_existent_tenant_999")
    assert res.status_code in (400, 404)


def test_public_qr_start_endpoint(client):
    """Проверяет эндпоинт /api/max-personal/public-qr."""
    with patch("api.max_personal.async_start_max_qr_auth", new_callable=AsyncMock) as mock_qr:
        mock_qr.return_value = {
            "status": "QR_READY",
            "authenticated": False,
            "qr": "data:image/png;base64,mockqrdata",
            "business_type": "alexandra_tmp",
        }
        res = client.post("/api/max-personal/public-qr?tenant=alexandra_tmp")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "QR_READY"
        assert data["qr"] == "data:image/png;base64,mockqrdata"

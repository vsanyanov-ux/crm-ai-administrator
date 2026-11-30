# -*- coding: utf-8 -*-
"""
tests/test_max_personal_campaign_fix.py — Тест исправления рассылки личного MAX:
1. send_max_personal_message возвращает status="error", а не ложный mock, когда мост вернул ошибку в боевом режиме.
2. campaign_manager честно фиксирует ошибку (failed += 1), если получатель не найден в MAX и нет fallback.
3. campaign_manager выполняет fallback на WhatsApp, если клиент не найден в MAX, но WhatsApp подключен.
"""

from unittest.mock import MagicMock, patch
import pytest

from services.max_personal_service import send_max_personal_message
from services.campaign_manager import _run_campaign_thread, _campaign_state, _get_campaign_state_for_tenant


def test_send_max_personal_message_returns_error_on_bridge_failure():
    """Проверяет, что при ошибке моста (404) возвращается status='error', а не ложный mock."""
    mock_resp = MagicMock()
    mock_resp.status_code = 404
    mock_resp.text = '{"detail": "Пользователь не найден в MAX"}'

    with patch("requests.post", return_value=mock_resp), \
         patch.dict("os.environ", {"TEST_MODE": "0", "MAX_PERSONAL_BRIDGE_URL_TEST": "http://mock-bridge:3005"}, clear=False), \
         patch("services.max_personal_service.notify_undelivered_max_message"):
        # Принудительно отключаем флаг тестов внутри send_max_personal_message для проверки боевого режима
        with patch.dict("os.environ", {"PYTEST_CURRENT_TEST": ""}):
            res = send_max_personal_message("79001312982", "Тест", phone="79001312982", business_type="test")
            assert res.get("status") == "error"
            assert "404" in str(res.get("error"))


def test_campaign_manager_handles_max_error_honestly():
    """Проверяет, что рассылка увеличивает failed и пишет ошибку в лог, если абонент не найден в MAX."""
    mock_client = [{"name": "Владимир", "phone": "79001312982", "balance": "0"}]

    with patch("services.campaign_manager.load_salon_clients", return_value=mock_client), \
         patch("services.campaign_manager.resolve_campaign_channel", return_value="max_personal"), \
         patch("services.campaign_manager.get_tenant_daily_limit", return_value=50), \
         patch("services.campaign_manager.get_daily_campaign_sent", return_value=0), \
         patch("services.whatsapp_service.get_whatsapp_bridge_status", return_value={"authenticated": False}), \
         patch("services.max_personal_service.send_max_personal_message", return_value={"status": "error", "error": "Пользователь не найден в MAX"}), \
         patch("services.campaign_manager.increment_daily_campaign_sent") as mock_inc:

        _run_campaign_thread(
            prompt="Тестовая акция",
            delay_sec=0.01,
            limit=1,
            target_phones=["79001312982"],
            business_type="test",
            channel="max_personal",
        )

        c_state = _get_campaign_state_for_tenant("test")
        assert c_state["failed"] == 1
        assert c_state["sent"] == 0
        assert any("Ошибка" in line for line in c_state["logs"])
        mock_inc.assert_not_called()


def test_campaign_manager_max_to_whatsapp_fallback():
    """Проверяет, что при ошибке МАКС и активном WhatsApp происходит автоматический fallback."""
    mock_client = [{"name": "Владимир", "phone": "79001312982", "balance": "0"}]

    with patch("services.campaign_manager.load_salon_clients", return_value=mock_client), \
         patch("services.campaign_manager.resolve_campaign_channel", return_value="max_personal"), \
         patch("services.campaign_manager.get_tenant_daily_limit", return_value=50), \
         patch("services.campaign_manager.get_daily_campaign_sent", return_value=0), \
         patch("services.whatsapp_service.get_whatsapp_bridge_status", return_value={"authenticated": True}), \
         patch("services.max_personal_service.send_max_personal_message", return_value={"status": "error", "error": "not found"}), \
         patch("services.whatsapp_service.send_whatsapp_message", return_value={"status": "ok", "chatId": "79001312982@c.us"}) as mock_wa, \
         patch("services.campaign_manager.increment_daily_campaign_sent") as mock_inc:

        _run_campaign_thread(
            prompt="Тестовая акция",
            delay_sec=0.01,
            limit=1,
            target_phones=["79001312982"],
            business_type="test",
            channel="max_personal",
        )

        c_state = _get_campaign_state_for_tenant("test")
        assert c_state["sent"] == 1
        assert c_state["failed"] == 0
        mock_wa.assert_called_once()
        mock_inc.assert_called_once()

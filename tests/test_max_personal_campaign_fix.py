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


def test_send_max_personal_message_no_retry_on_restricted_error():
    """Проверяет, что при error.user.blocked.send (502) или 404 нет мгновенного повтора."""
    mock_resp = MagicMock()
    mock_resp.status_code = 502
    mock_resp.text = '{"detail": "User is restricted [error.user.blocked.send]"}'

    with patch("requests.post", return_value=mock_resp) as mock_post, \
         patch.dict("os.environ", {"TEST_MODE": "0", "PYTEST_CURRENT_TEST": "", "MAX_PERSONAL_BRIDGE_URL_TEST": "http://mock-bridge:3005"}, clear=False), \
         patch("services.max_personal_service.notify_undelivered_max_message") as mock_notify:
        res = send_max_personal_message("79001312982", "Тест", phone="79001312982", max_retries=2, business_type="test")
        assert res.get("status") == "error"
        assert mock_post.call_count == 1
        mock_notify.assert_called_once()


def test_campaign_delay_enforces_safe_minimum_for_max_personal():
    """Проверяет, что в боевом режиме задержка для max_personal не ниже 45 секунд (+ джиттер)."""
    from services.campaign_manager import _compute_campaign_delay

    delay = _compute_campaign_delay("max_personal", 5.0, is_test=False)
    assert delay >= 47.0

    maxbot_delay = _compute_campaign_delay("maxbot", 5.0, is_test=False)
    assert 7.0 <= maxbot_delay <= 23.0

    for bot_ch in ("telegram_bot", "vk_bot"):
        assert 7.0 <= _compute_campaign_delay(bot_ch, 5.0, is_test=False) <= 23.0
    for personal_ch in ("telegram_personal", "vk_personal", "whatsapp"):
        assert _compute_campaign_delay(personal_ch, 5.0, is_test=False) >= 47.0


def test_campaign_stops_immediately_on_account_restriction_error():
    """Проверяет, что при error.user.blocked.send рассылка останавливается на первом же контакте и шлёт TG-алерт."""
    mock_clients = [
        {"name": "Клиент 1", "phone": "79001112233", "balance": "0"},
        {"name": "Клиент 2", "phone": "79004445566", "balance": "0"},
        {"name": "Клиент 3", "phone": "79007778899", "balance": "0"},
    ]

    with patch("services.campaign_manager.load_salon_clients", return_value=mock_clients), \
         patch("services.campaign_manager.resolve_campaign_channel", return_value="max_personal"), \
         patch("services.campaign_manager.get_tenant_daily_limit", return_value=50), \
         patch("services.campaign_manager.get_daily_campaign_sent", return_value=0), \
         patch("services.whatsapp_service.get_whatsapp_bridge_status", return_value={"authenticated": False}), \
         patch(
             "services.max_personal_service.send_max_personal_message",
             return_value={"status": "error", "error": "Код 502: User is restricted [error.user.blocked.send]"},
         ) as mock_send, \
         patch("services.telegram_service.broadcast_telegram_alert") as mock_tg_alert, \
         patch("services.maxbot_service.notify_admins_max") as mock_max_alert, \
         patch("services.campaign_manager.increment_daily_campaign_sent"):

        _run_campaign_thread(
            prompt="Тестовая акция",
            delay_sec=0.01,
            limit=3,
            target_phones=["79001112233", "79004445566", "79007778899"],
            business_type="test",
            channel="max_personal",
        )

        c_state = _get_campaign_state_for_tenant("test")
        assert mock_send.call_count == 1
        assert c_state["processed"] == 1
        assert c_state["failed"] == 1
        assert c_state["sent"] == 0
        assert any("Стоп" in line or "остановлена" in line for line in c_state["logs"])
        mock_tg_alert.assert_called_once()
        mock_max_alert.assert_called_once()


def test_campaign_stops_on_max_restriction_even_when_whatsapp_connected():
    """Проверяет, что при error.user.blocked.send стоп-кран срабатывает ДО fallback на WhatsApp."""
    mock_clients = [
        {"name": "Клиент 1", "phone": "79001112233", "balance": "0"},
        {"name": "Клиент 2", "phone": "79004445566", "balance": "0"},
    ]

    with patch("services.campaign_manager.load_salon_clients", return_value=mock_clients), \
         patch("services.campaign_manager.resolve_campaign_channel", return_value="max_personal"), \
         patch("services.campaign_manager.get_tenant_daily_limit", return_value=50), \
         patch("services.campaign_manager.get_daily_campaign_sent", return_value=0), \
         patch("services.whatsapp_service.get_whatsapp_bridge_status", return_value={"authenticated": True}), \
         patch(
             "services.max_personal_service.send_max_personal_message",
             return_value={"status": "error", "error": "Код 502: User is restricted [error.user.blocked.send]"},
         ) as mock_send, \
         patch("services.whatsapp_service.send_whatsapp_message") as mock_wa, \
         patch("services.telegram_service.broadcast_telegram_alert") as mock_tg_alert, \
         patch("services.maxbot_service.notify_admins_max") as mock_max_alert, \
         patch("services.campaign_manager.increment_daily_campaign_sent"):

        _run_campaign_thread(
            prompt="Тестовая акция",
            delay_sec=0.01,
            limit=2,
            target_phones=["79001112233", "79004445566"],
            business_type="test",
            channel="max_personal",
        )

        c_state = _get_campaign_state_for_tenant("test")
        assert mock_send.call_count == 1
        mock_wa.assert_not_called()
        assert c_state["processed"] == 1
        assert c_state["failed"] == 1
        mock_tg_alert.assert_called_once()
        mock_max_alert.assert_called_once()


def test_max_bridge_circuit_breaker_opens_on_repeated_connection_failures():
    """Проверяет, что после 3 сетевых сбоев моста Circuit Breaker размыкается и не шлёт запросы."""
    from services.max_personal_service import _max_bridge_breakers

    _max_bridge_breakers.pop("test", None)

    with patch("requests.post", side_effect=ConnectionError("bridge down")) as mock_post, \
         patch.dict(
             "os.environ",
             {
                 "TEST_MODE": "0",
                 "PYTEST_CURRENT_TEST": "",
                 "MAX_PERSONAL_BRIDGE_URL_TEST": "http://mock-bridge:3005",
                 "MAX_PERSONAL_MIN_SEND_INTERVAL_SEC": "0",
             },
             clear=False,
         ), \
         patch("services.max_personal_service.notify_undelivered_max_message"):
        # 2 вызова с max_retries=2 => 4 сетевые ошибки >= threshold(3) => Circuit OPEN
        res1 = send_max_personal_message("79001312982", "Тест 1", phone="79001312982", max_retries=2, business_type="test")
        assert res1["status"] == "error"
        calls_before_open = mock_post.call_count
        assert calls_before_open == 2

        res2 = send_max_personal_message("79001312982", "Тест 2", phone="79001312982", max_retries=2, business_type="test")
        assert res2["status"] == "error"
        assert mock_post.call_count == 4

        # Следующий вызов должен отбиться мгновенно без HTTP-запроса
        res3 = send_max_personal_message("79001312982", "Тест 3", phone="79001312982", max_retries=2, business_type="test")
        assert res3["status"] == "error"
        assert "Circuit OPEN" in res3["error"]
        assert mock_post.call_count == 4

    _max_bridge_breakers.pop("test", None)


def test_max_personal_rate_limiter_enforces_min_interval():
    """Проверяет, что _reserve_max_send_delay резервирует последовательные слоты с интервалом."""
    from services.max_personal_service import _reserve_max_send_delay, _max_send_next_ts

    _max_send_next_ts.pop("test", None)
    with patch.dict("os.environ", {"MAX_PERSONAL_MIN_SEND_INTERVAL_SEC": "2.0"}, clear=False):
        d1 = _reserve_max_send_delay("test")
        d2 = _reserve_max_send_delay("test")
        assert d1 == 0.0
        assert 1.5 <= d2 <= 2.1
    _max_send_next_ts.pop("test", None)

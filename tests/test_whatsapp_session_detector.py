import pytest
import os
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from core.security import create_session_token
import services.whatsapp_service as ws
from services.telegram_service import broadcast_telegram_alert


@pytest.fixture(autouse=True)
def _allow_legacy_forma_tenant(monkeypatch):
    import core.tenant as ct
    orig = ct.get_all_tenants
    def _mock_tenants():
        data = dict(orig())
        data["forma"] = ct._normalize_tenant_entry("forma", {"db_file": "forma.db", "aliases": ["potapova"]})
        return data
    monkeypatch.setattr(ct, "get_all_tenants", _mock_tenants)


@pytest.fixture
def client():
    c = TestClient(app)
    c.cookies.set("crm_session", create_session_token(user_id=1, username="gladkaya", role="admin", business_type="gladkaya"))
    return c


class TestWhatsAppSessionDetector:
    """
    Тесты для комплексного детектора отвала сессии WhatsApp Web и алертов в Telegram.
    """

    def test_alert_chat_ids_discovery(self, monkeypatch):
        """Проверяет корректное извлечение нескольких ID администраторов и разработчиков."""
        from core.config import get_alert_telegram_chat_ids
        
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449, 123456789")
        monkeypatch.setenv("TELEGRAM_DEV_CHAT_ID", "987654321")
        
        ids = get_alert_telegram_chat_ids()
        assert 504826449 in ids
        assert 123456789 in ids
        assert 987654321 in ids

    def test_session_disconnect_alert_content(self, monkeypatch):
        """Проверяет формулировку и структуру алерта об отвале сессии WhatsApp."""
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449")
        monkeypatch.setenv("APP_PUBLIC_URL", "https://156-67-63-13.nip.io")

        captured_alerts = []

        def mock_send(chat_id, text, max_retries=3, business_type="salon", reply_markup=None):
            captured_alerts.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})

        with patch("services.telegram_service.send_telegram_message", side_effect=mock_send):
            ws.send_whatsapp_session_disconnect_alert(
                status="QR_READY",
                details="Требуется сканирование QR-кода"
            )

        assert len(captured_alerts) >= 1
        alert = captured_alerts[0]
        # Проверяем ключевые фразы из требований ТЗ
        assert "Внимание, WhatsApp отключен" in alert["text"]
        assert "перейдите по ссылке для повторного сканирования QR" in alert["text"].lower() or "сканирования QR" in alert["text"]
        assert "https://156-67-63-13.nip.io/whatsapp/qr" in alert["text"]
        assert alert["reply_markup"] is not None
        assert "inline_keyboard" in alert["reply_markup"]

    def test_status_transition_and_recovery(self, monkeypatch):
        """Проверяет цикл смены статусов: READY -> QR_READY (алерт) -> READY (восстановление)."""
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449")
        
        # Сбрасываем внутреннее состояние
        ws._current_session_status = "INITIALIZING"
        ws._last_alert_status = None
        ws._last_disconnect_alert_ts = 0.0
        ws._was_authenticated = True

        alerts = []
        with patch("services.whatsapp_service.send_whatsapp_session_disconnect_alert") as mock_disc, \
             patch("services.whatsapp_service.send_whatsapp_session_recovered_alert") as mock_rec:
            
            # 1. Сессия отвалилась -> переход в QR_READY
            res1 = ws.handle_whatsapp_session_status_change("QR_READY", {"message": "session dropped"})
            assert res1 is True
            mock_disc.assert_called_once()

            # 2. Повторный QR_READY сразу -> не должен слать повторный алерт (дедупликация)
            mock_disc.reset_mock()
            res2 = ws.handle_whatsapp_session_status_change("QR_READY", {"message": "session dropped"})
            assert res2 is False
            mock_disc.assert_not_called()

            # 3. Пользователь отсканировал QR -> переход в READY
            res3 = ws.handle_whatsapp_session_status_change("READY", {"phone": "79001234567"})
            assert res3 is True
            mock_rec.assert_called_once_with(phone="79001234567")

    def test_webhook_session_status_changed_event(self, client):
        """Проверяет прием вебхука sessionStatusChanged от WhatsApp Bridge."""
        with patch("services.whatsapp_service.handle_whatsapp_session_status_change") as mock_handle:
            mock_handle.return_value = True
            
            payload = {
                "typeWebhook": "sessionStatusChanged",
                "source": "whatsapp-web",
                "status": "QR_READY",
                "qr": "data:image/png;base64,mockqrdata",
                "message": "QR ready for scan"
            }
            
            response = client.post("/api/whatsapp/webhook", json=payload)
            assert response.status_code == 200
            assert response.json()["status"] == "ok"
            assert response.json()["session_status"] == "QR_READY"
            mock_handle.assert_called_once_with("QR_READY", payload)

    def test_qr_page_rendering(self, client):
        """Проверяет отдачу HTML страницы сканирования QR-кода /whatsapp/qr."""
        response = client.get("/whatsapp/qr")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "WhatsApp Bridge" in response.text
        assert "Связанные устройства" in response.text
        assert "Перезапустить мост" in response.text

    def test_undelivered_message_notification(self, monkeypatch):
        """Проверяет отправку оповещения администратору при невозможности отправить сообщение в WhatsApp."""
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449")
        
        captured = []
        def mock_broadcast(text, reply_markup=None, business_type="salon"):
            captured.append(text)
            return ["504826449"]

        with patch("services.telegram_service.broadcast_telegram_alert", side_effect=mock_broadcast):
            ws.notify_undelivered_whatsapp_message(
                chat_id="79001234567@c.us",
                text="Здравствуйте, ваша запись подтверждена!",
                reason="Мост WhatsApp отключен"
            )

        assert len(captured) == 1
        assert "Не удалось отправить сообщение клиенту в WhatsApp" in captured[0]
        assert "79001234567" in captured[0]
        assert "Здравствуйте, ваша запись подтверждена!" in captured[0]

    def test_notify_admins_multiple_recipients(self, monkeypatch):
        """Проверяет, что notify_admins_telegram рассылает уведомления всем администраторам из списка."""
        from services.telegram_service import notify_admins_telegram
        from core.config import get_admin_telegram_chat_ids
        
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449, 987654321")
        monkeypatch.setenv("TELEGRAM_ALERT_CHAT_IDS", "")
        
        admin_ids = get_admin_telegram_chat_ids()
        assert 504826449 in admin_ids
        assert 987654321 in admin_ids
        
        sent_messages = []
        def mock_send(chat_id, text, max_retries=3, business_type="salon", reply_markup=None):
            sent_messages.append({"chat_id": chat_id, "text": text})
            return True

        with patch("services.telegram_service.send_telegram_message", side_effect=mock_send):
            sent = notify_admins_telegram(
                text="🛍 Новый заказ #100",
                business_type="gladkaya"
            )

        assert len(sent) == 2
        assert 504826449 in sent
        assert 987654321 in sent
        assert len(sent_messages) == 2
        assert sent_messages[0]["chat_id"] == 504826449
        assert sent_messages[1]["chat_id"] == 987654321

    def test_alerts_settings_api_and_suppression(self, client, monkeypatch):
        """Проверяет отключение/включение оповещений о неподключенном WhatsApp через API и подавление алертов."""
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "504826449")

        try:
            # 1. Проверяем чтение настроек по умолчанию
            res_get = client.get("/api/whatsapp/alerts-settings?business_type=forma")
            assert res_get.status_code == 200
            assert res_get.json()["business_type"] == "forma"
            assert res_get.json()["alerts_enabled"] is True

            # 2. Отключаем оповещения для forma
            res_disable = client.post(
                "/api/whatsapp/alerts-settings",
                json={"business_type": "forma", "alerts_enabled": False}
            )
            assert res_disable.status_code == 200
            assert res_disable.json()["alerts_enabled"] is False
            assert ws.is_whatsapp_disconnect_alerts_enabled("forma") is False
            # Для gladkaya оповещения должны оставаться включенными
            assert ws.is_whatsapp_disconnect_alerts_enabled("gladkaya") is True

            # 3. Проверяем, что /api/whatsapp/status отдает alerts_enabled=False
            status_res = client.get("/api/whatsapp/status?business_type=forma")
            assert status_res.status_code == 200
            assert status_res.json()["alerts_enabled"] is False

            # 4. Проверяем подавление send_whatsapp_session_disconnect_alert и handle_whatsapp_session_status_change
            ws._tenant_session_states["forma"] = {
                "current_status": "INITIALIZING",
                "last_disconnect_alert_ts": 0.0,
                "last_alert_status": None,
                "was_authenticated": False,
            }
            with patch("services.telegram_service.broadcast_telegram_alert") as mock_bcast:
                sent_list = ws.send_whatsapp_session_disconnect_alert(status="QR_READY", business_type="forma")
                assert sent_list == []
                mock_bcast.assert_not_called()

                changed = ws.handle_whatsapp_session_status_change("QR_READY", {"message": "qr"}, business_type="forma")
                assert changed is False
                mock_bcast.assert_not_called()

                ws.notify_undelivered_whatsapp_message(
                    chat_id="79001234567@c.us",
                    text="Тест",
                    reason="Мост отключен",
                    business_type="forma"
                )
                mock_bcast.assert_not_called()

            # 5. Повторное включение (toggle без передачи alerts_enabled)
            res_enable = client.post("/api/whatsapp/alerts-settings", json={"business_type": "forma"})
            assert res_enable.status_code == 200
            assert res_enable.json()["alerts_enabled"] is True
            assert ws.is_whatsapp_disconnect_alerts_enabled("forma") is True

            # 6. Проверяем, что алерт снова отправляется и содержит кнопку отключения
            with patch("services.telegram_service.broadcast_telegram_alert", return_value=["504826449"]) as mock_bcast:
                changed_back = ws.handle_whatsapp_session_status_change("QR_READY", {"message": "qr"}, business_type="forma")
                assert changed_back is True
                mock_bcast.assert_called_once()
                _, kwargs = mock_bcast.call_args
                flat_callbacks = [
                    btn.get("callback_data")
                    for row in kwargs["reply_markup"]["inline_keyboard"]
                    for btn in row
                ]
                assert "wa_mute_alerts_forma" in flat_callbacks
        finally:
            ws.set_whatsapp_disconnect_alerts_enabled(True, business_type="forma")
            ws.set_whatsapp_disconnect_alerts_enabled(True, business_type="gladkaya")

    def test_telegram_callback_mute_unmute_alerts(self, monkeypatch):
        """Проверяет переключение оповещений через inline-кнопки Telegram."""
        from api.telegram import process_telegram_callback_bg

        try:
            ws.set_whatsapp_disconnect_alerts_enabled(True, business_type="forma")
            with patch("api.telegram.answer_callback_query") as mock_ans, \
                 patch("api.telegram.edit_telegram_message_text") as mock_edit:
                process_telegram_callback_bg("forma", {
                    "id": "cb_1",
                    "data": "wa_mute_alerts_forma",
                    "message": {"chat": {"id": 504826449}, "message_id": 10, "text": "Внимание, WhatsApp отключен!"}
                })
                assert ws.is_whatsapp_disconnect_alerts_enabled("forma") is False
                mock_ans.assert_called_once()
                mock_edit.assert_called_once()

                mock_ans.reset_mock()
                mock_edit.reset_mock()
                process_telegram_callback_bg("forma", {
                    "id": "cb_2",
                    "data": "wa_unmute_alerts_forma",
                    "message": {"chat": {"id": 504826449}, "message_id": 10, "text": "Внимание, WhatsApp отключен!"}
                })
                assert ws.is_whatsapp_disconnect_alerts_enabled("forma") is True
                mock_ans.assert_called_once()
                mock_edit.assert_called_once()
        finally:
            ws.set_whatsapp_disconnect_alerts_enabled(True, business_type="forma")

    def test_crm_and_qr_pages_have_alerts_toggle_button(self, client):
        """Проверяет наличие кнопки отключения оповещений в ЛК CRM и на странице QR."""
        crm_res = client.get("/crm")
        assert crm_res.status_code == 200
        assert 'id="wa-alerts-pill"' in crm_res.text
        assert 'id="waAlertsToggleBtn"' in crm_res.text
        assert "handleToggleWhatsAppAlerts" in crm_res.text

        qr_res = client.get("/whatsapp/qr?tenant=forma")
        assert qr_res.status_code == 200
        assert 'id="toggleAlertsBtn"' in qr_res.text
        assert "toggleAlerts()" in qr_res.text



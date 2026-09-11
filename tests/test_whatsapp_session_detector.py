import pytest
import os
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
import services.whatsapp_service as ws
from services.telegram_service import broadcast_telegram_alert


@pytest.fixture
def client():
    return TestClient(app)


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


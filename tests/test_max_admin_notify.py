# -*- coding: utf-8 -*-
"""
Tests for MAX Shared Admin Notification Bot (se15084870_1_bot):
- get_admin_max_chat_ids and notify_admins_max routing
- notify_admins_telegram omni-channel dispatch to MAX
- /api/maxbot/notify/webhook:
  - /start [tenant] automatic master binding
  - /unpause automatic unpause & reply triggering
"""

import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from main import app
from core.config import get_admin_max_chat_ids, get_max_notify_token
from core.db.store import get_store
from services.maxbot_service import notify_admins_max, send_max_notify_message
from services.telegram_service import notify_admins_telegram


def test_get_admin_max_chat_ids():
    store = get_store("test")
    prev_ids = store.get_setting("max_admin_chat_ids", "")
    try:
        store.set_setting("max_admin_chat_ids", "123456, 789012")
        ids = get_admin_max_chat_ids("test")
        assert "123456" in ids
        assert "789012" in ids
    finally:
        store.set_setting("max_admin_chat_ids", prev_ids)


def test_notify_admins_max_and_telegram_omnichannel():
    store = get_store("test")
    prev_ids = store.get_setting("max_admin_chat_ids", "")
    store.set_setting("max_admin_chat_ids", "555111")
    try:
        with patch("services.maxbot_service.send_max_notify_message", return_value={"status": "sent", "chat_id": "555111"}) as mock_send:
            sent = notify_admins_max("Тестовый алерт", business_type="test")
            assert sent == ["555111"]
            assert mock_send.call_count == 1
            assert mock_send.call_args.kwargs["chat_id"] == "555111"

        # notify_admins_telegram should also dispatch to MAX
        with patch("services.maxbot_service.send_max_notify_message", return_value={"status": "sent", "chat_id": "555111"}) as mock_send_tg:
            sent_all = notify_admins_telegram("Алерт через обертку", business_type="test")
            assert "555111" in sent_all
            assert mock_send_tg.call_count == 1
    finally:
        store.set_setting("max_admin_chat_ids", prev_ids)


def test_max_notify_webhook_start_and_unpause():
    client = TestClient(app)
    store = get_store("test")

    # 1. /start test binds user_id to test tenant
    with patch("services.maxbot_service.send_max_notify_message") as mock_welcome:
        payload_start = {
            "chat": {"id": "999888"},
            "from": {"id": "999888", "display_name": "Александра"},
            "text": "/start test",
        }
        res_start = client.post("/api/maxbot/notify/webhook", json=payload_start)
        assert res_start.status_code == 200
        data_start = res_start.json()
        assert data_start["action"] == "bound_tenant"
        assert data_start["tenant"] == "test"
        assert "999888" in store.get_setting("max_admin_chat_ids", "")
        assert mock_welcome.call_count == 1

    # 2. Prepare a paused session in test tenant
    session_id = "tg_test_112233"
    store.save_session_state(session_id, {"ai_paused": True, "session_active": True})
    assert store.get_session_state(session_id).get("ai_paused") is True

    # 3. /unpause unpauses the session and triggers reply
    with patch("services.maxbot_service.send_max_notify_message") as mock_confirm, \
         patch("api.telegram.trigger_telegram_reply", new=AsyncMock()) as mock_trigger:
        payload_unpause = {
            "chat": {"id": "999888"},
            "from": {"id": "999888", "display_name": "Александра"},
            "text": "/unpause",
        }
        res_unpause = client.post("/api/maxbot/notify/webhook", json=payload_unpause)
        assert res_unpause.status_code == 200
        data_unpause = res_unpause.json()
        assert data_unpause["action"] == "unpaused"
        assert store.get_session_state(session_id).get("ai_paused") is False
        assert mock_confirm.call_count == 1
        assert mock_trigger.await_count == 1


def test_max_notify_webhook_message_callback_with_message_body_text():
    client = TestClient(app)
    store = get_store("test")
    session_id = "maxbot_13649703"
    store.save_session_state(session_id, {"ai_paused": True, "session_active": True})
    assert store.get_session_state(session_id).get("ai_paused") is True

    # Имитируем реальный webhook от MAX Bot API при клике по инлайн-кнопке:
    # update_type=message_callback, есть message.body.text (исходный текст алерта)
    # и callback.payload с unpause_max_13649703
    payload_callback = {
        "update_type": "message_callback",
        "timestamp": 1795616947000,
        "callback": {
            "callback_id": "cb_test_99",
            "payload": "unpause_max_13649703",
            "user": {
                "user_id": 13649703,
                "name": "Владимир"
            }
        },
        "message": {
            "body": {
                "text": "🔔 ВНИМАНИЕ! ИИ передал диалог администратору (MAXBOT)!\n\nКонтекст диалога..."
            }
        }
    }

    with patch("services.maxbot_service.send_max_notify_message") as mock_confirm, \
         patch("api.maxbot.trigger_maxbot_reply", new=AsyncMock()) as mock_trigger, \
         patch("requests.post") as mock_ans:
        mock_ans.return_value = MagicMock(status_code=200)

        res = client.post("/api/maxbot/notify/webhook", json=payload_callback)
        assert res.status_code == 200
        data = res.json()
        assert data["action"] == "unpaused"
        # Проверяем, что сессия успешно снята с паузы!
        assert store.get_session_state(session_id).get("ai_paused") is False
        assert mock_confirm.call_count == 1
        assert mock_trigger.await_count == 1


@pytest.mark.asyncio
async def test_trigger_maxbot_reply_returns_unpaused_idle_after_handover():
    from api.maxbot import trigger_maxbot_reply
    store = get_store("test")
    session_id = "maxbot_test_unpause_idle"
    # Диалог, где бот перевел на человека
    history = [
        {"role": "user", "text": "Позови Александру"},
        {"role": "assistant", "text": "Конечно, передаю ваш диалог Александре. Она свяжется с вами в ближайшее время!"}
    ]
    store.save_session_messages(session_id, history)
    store.save_session_state(session_id, {"ai_paused": False, "client_name": "Анна"})

    with patch("api.maxbot.maxbot_webhook_inner") as mock_webhook:
        res = await trigger_maxbot_reply(chat_id="test_unpause_idle", business_type="test")
        assert res == {"status": "ok", "action": "unpaused_idle"}
        # Убеждаемся, что бот НЕ отправлял клиенту повторное дублирующее сообщение!
        assert mock_webhook.call_count == 0

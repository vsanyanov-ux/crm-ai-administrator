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
    from core.security import create_max_notify_bind_token

    client = TestClient(app)
    store = get_store("test")
    prev_ids = store.get_setting("max_admin_chat_ids", "")
    session_id = "tg_test_112233"

    try:
        # 1. /start <signed_bind_token> binds user_id to test tenant
        bind_token = create_max_notify_bind_token("test")
        with patch("services.maxbot_service.send_max_notify_message") as mock_welcome:
            payload_start = {
                "chat": {"id": "999888"},
                "from": {"id": "999888", "display_name": "Александра"},
                "text": f"/start {bind_token}",
            }
            res_start = client.post("/api/maxbot/notify/webhook", json=payload_start)
            assert res_start.status_code == 200
            data_start = res_start.json()
            assert data_start["action"] == "bound_tenant"
            assert data_start["tenant"] == "test"
            assert "999888" in store.get_setting("max_admin_chat_ids", "")
            assert mock_welcome.call_count == 1

        # 2. Prepare a paused session in test tenant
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
    finally:
        store.set_setting("max_admin_chat_ids", prev_ids)


def test_max_notify_webhook_message_callback_with_message_body_text():
    client = TestClient(app)
    store = get_store("test")
    prev_ids = store.get_setting("max_admin_chat_ids", "")
    session_id = "maxbot_13649703"
    try:
        store.set_setting("max_admin_chat_ids", "13649703")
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
    finally:
        store.set_setting("max_admin_chat_ids", prev_ids)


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


def test_max_notify_webhook_booking_done_and_noshow():
    client = TestClient(app)
    store = get_store("test")
    b_id = None
    b_id2 = None

    try:
        # 1. Создаем тестовую запись (синтетические данные, без реальных ПДн)
        b_id = store.add_booking(
            client_name="Тест Клиент В",
            client_phone="79990005566",
            service_name="Желтый (ретиноевый) пилинг",
            booking_date="2026-11-25",
            booking_time="17:30",
            status="new",
            tenant_id=1
        )

        # Привязываем мастера 13649703 к тенанту test
        store.set_setting("max_admin_chat_ids", "13649703")

        # 2. Клик мастера по кнопке [✅ Визит состоялся]: callback booking_done_{b_id}
        payload_done = {
            "update_type": "message_callback",
            "callback": {
                "callback_id": "cb_done_1",
                "payload": f"booking_done_{b_id}",
                "user": {"id": 13649703, "name": "Татьяна"}
            }
        }

        with patch("services.maxbot_service.send_max_notify_message") as mock_notify, \
             patch("requests.post") as mock_ans:
            mock_ans.return_value = MagicMock(status_code=200)

            res_done = client.post("/api/maxbot/notify/webhook", json=payload_done)
            assert res_done.status_code == 200
            data_done = res_done.json()
            assert data_done["action"] == "booking_completed"
            assert data_done["booking_id"] == b_id

            # Проверяем, что в БД статус записи изменился на completed!
            booking = store.get_booking_by_id(b_id)
            assert booking["status"] == "completed"
            assert mock_notify.call_count == 1
            assert "Визит подтвержден" in mock_notify.call_args[0][1]

            # Идемпотентность: повторный клик booking_done не должен слать повторных уведомлений
            payload_done_dup = {
                "update_type": "message_callback",
                "callback": {
                    "callback_id": "cb_done_2",
                    "payload": f"booking_done_{b_id}",
                    "user": {"id": 13649703, "name": "Татьяна"}
                }
            }
            res_done_dup = client.post("/api/maxbot/notify/webhook", json=payload_done_dup)
            assert res_done_dup.status_code == 200
            assert res_done_dup.json()["action"] == "already_completed"
            assert mock_notify.call_count == 1

        # 3. Тестируем клик по кнопке [❌ Не пришел]: callback booking_noshow_{b_id2}
        b_id2 = store.add_booking(
            client_name="Марина",
            client_phone="79991112233",
            service_name="Уход",
            booking_date="2026-11-25",
            booking_time="18:00",
            status="new",
            tenant_id=1
        )

        payload_noshow = {
            "update_type": "message_callback",
            "callback": {
                "callback_id": "cb_noshow_1",
                "payload": f"booking_noshow_{b_id2}",
                "user": {"id": 13649703, "name": "Татьяна"}
            }
        }

        with patch("services.maxbot_service.send_max_notify_message") as mock_notify, \
             patch("services.reminder_service.send_noshow_client_message", return_value=True) as mock_client_msg, \
             patch("requests.post") as mock_ans:
            mock_ans.return_value = MagicMock(status_code=200)

            res_noshow = client.post("/api/maxbot/notify/webhook", json=payload_noshow)
            assert res_noshow.status_code == 200
            data_noshow = res_noshow.json()
            assert data_noshow["action"] == "booking_noshow"
            assert data_noshow["booking_id"] == b_id2

            # Проверяем, что в БД статус записи изменился на no_show и отправлено сообщение клиенту
            booking2 = store.get_booking_by_id(b_id2)
            assert booking2["status"] == "no_show"
            assert booking2["reminder_sent_noshow"] == 1
            assert mock_client_msg.call_count == 1
            assert mock_notify.call_count == 1
            assert "Неявка зафиксирована" in mock_notify.call_args[0][1]

            # 4. Проверяем полную идемпотентность: повторный клик или ретрай вебхука НЕ должен
            # слать повторные сообщения ни клиенту, ни мастеру в notifier!
            payload_noshow_dup = {
                "update_type": "message_callback",
                "callback": {
                    "callback_id": "cb_noshow_2",
                    "payload": f"booking_noshow_{b_id2}",
                    "user": {"id": 13649703, "name": "Татьяна"}
                }
            }
            res_noshow_dup = client.post("/api/maxbot/notify/webhook", json=payload_noshow_dup)
            assert res_noshow_dup.status_code == 200
            data_dup = res_noshow_dup.json()
            assert data_dup["action"] == "already_noshow"
            # call_count по-прежнему строго 1 (никаких дубликатов клиенту и в notifier)!
            assert mock_client_msg.call_count == 1
            assert mock_notify.call_count == 1

            # 5. Проверяем, что в answers передается text, а не message (не создается лишний пузырь сообщения в чате)
            ans_calls = [c for c in mock_ans.call_args_list if len(c.args) > 0 and "answers?callback_id=" in str(c.args[0])]
            for c in ans_calls:
                kwargs = c.kwargs or {}
                json_body = kwargs.get("json") or {}
                assert "message" not in json_body, "Ответ на callback_id не должен содержать поле message, иначе дублируется сообщение в чате"
                assert "text" in json_body
    finally:
        if b_id is not None:
            store.bookings.delete_booking(b_id)
        if b_id2 is not None:
            store.bookings.delete_booking(b_id2)

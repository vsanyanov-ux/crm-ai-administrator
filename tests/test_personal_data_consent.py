"""
Тесты соответствия 152-ФЗ: Гарантированное наличие ссылки на согласие на обработку персональных данных при записи.
"""
import pytest
from unittest.mock import MagicMock, patch
from services.dialog_engine import _apply_order_and_cancel_tools, process_dialog_turn


def test_order_created_appends_personal_data_consent_gladkaya():
    """Проверяет, что при успешном создании бронирования в салон Gladkaya гарантированно добавляется сноска 152-ФЗ."""
    mock_store = MagicMock()
    mock_store.get_user_by_id.return_value = {"salon_address": "пр. Строителей, 8"}
    
    order_data = {
        "client_name": "Ирина",
        "phone": "+79891122333",
        "service": "Комбинированная чистка лица",
        "booking_time": "24 ноября в 14:00"
    }
    raw_ai_reply = "Записываю вас на завтра, 24 ноября в 14:00 на Комбинированную чистку лица. Ждём вас! [ORDER_JSON]{}[/ORDER_JSON]"
    cleaned_reply = "Записываю вас на завтра, 24 ноября в 14:00 на Комбинированную чистку лица. Ждём вас!"

    with patch("core.tools.execute_tool_call", return_value={"result": "success", "booking_id": 123}):
        order_created, final_reply = _apply_order_and_cancel_tools(
            session_id="test_sess_1",
            ai_raw_reply=raw_ai_reply,
            order_data=order_data,
            cleaned_reply=cleaned_reply,
            business_type="gladkaya",
            sender_phone="+79891122333",
            chat_id="chat_1",
            client_name="Ирина",
            session_state={},
            active_store=mock_store
        )

    assert order_created is True
    assert "персональных данных" in final_reply.lower()
    assert "https://aidaplatform.ru/legal" in final_reply
    assert "Записываясь, вы даёте согласие на обработку персональных данных:" in final_reply


def test_order_created_appends_personal_data_consent_tenant_test():
    """Проверяет, что для изолированного тенанта 'test' формируется корректная ссылка со слагом."""
    mock_store = MagicMock()
    mock_store.get_user_by_id.return_value = {"salon_address": "Тестовый кабинет косметолога"}
    
    order_data = {
        "client_name": "Ирина",
        "phone": "+79891122333",
        "service": "Комбинированная чистка лица",
        "booking_time": "24 ноября в 14:00"
    }
    cleaned_reply = "Записываю вас на завтра, 24 ноября в 14:00 на Комбинированную чистку лица. Ждём вас!"

    with patch("core.tools.execute_tool_call", return_value={"result": "success", "booking_id": 456}):
        order_created, final_reply = _apply_order_and_cancel_tools(
            session_id="test_sess_2",
            ai_raw_reply="[ORDER_JSON]{}[/ORDER_JSON]",
            order_data=order_data,
            cleaned_reply=cleaned_reply,
            business_type="test",
            sender_phone="+79891122333",
            chat_id="chat_2",
            client_name="Ирина",
            session_state={},
            active_store=mock_store
        )

    assert order_created is True
    assert "персональных данных" in final_reply.lower()
    assert "https://aidaplatform.ru/legal/test" in final_reply


def test_cosmetic_order_consent_wording():
    """Проверяет корректность формулировки при заказе косметики ('Оформляя заказ...')."""
    mock_store = MagicMock()
    
    order_data = {
        "client_name": "Елена",
        "phone": "+79998887766",
        "service": "Крем для лица",
        "items": [{"name": "Крем", "count": 1}]
    }
    cleaned_reply = "Ваш заказ оформлен!"

    with patch("core.tools.execute_tool_call", return_value={"result": "success", "order_id": 789}):
        order_created, final_reply = _apply_order_and_cancel_tools(
            session_id="test_sess_3",
            ai_raw_reply="[ORDER_JSON]{}[/ORDER_JSON]",
            order_data=order_data,
            cleaned_reply=cleaned_reply,
            business_type="gladkaya",
            sender_phone="+79998887766",
            chat_id="chat_3",
            client_name="Елена",
            session_state={},
            active_store=mock_store
        )

    assert order_created is True
    assert "Оформляя заказ, вы даёте согласие на обработку персональных данных:" in final_reply
    assert "https://aidaplatform.ru/legal" in final_reply


def test_no_duplicate_when_already_present():
    """Проверяет, что если согласие уже есть в тексте, оно не дублируется."""
    mock_store = MagicMock()
    mock_store.get_user_by_id.return_value = {"salon_address": "пр. Строителей, 8"}
    
    order_data = {
        "client_name": "Ирина",
        "phone": "+79891122333",
        "service": "Комбинированная чистка лица",
        "booking_time": "24 ноября в 14:00"
    }
    cleaned_reply = (
        "Записываю вас! 💡 Памятка перед визитом: приходите вовремя. "
        "📄 Записываясь, вы даёте согласие на обработку персональных данных: https://aidaplatform.ru/legal"
    )

    with patch("core.tools.execute_tool_call", return_value={"result": "success", "booking_id": 111}):
        order_created, final_reply = _apply_order_and_cancel_tools(
            session_id="test_sess_4",
            ai_raw_reply="[ORDER_JSON]{}[/ORDER_JSON]",
            order_data=order_data,
            cleaned_reply=cleaned_reply,
            business_type="gladkaya",
            sender_phone="+79891122333",
            chat_id="chat_4",
            client_name="Ирина",
            session_state={},
            active_store=mock_store
        )

    assert order_created is True
    assert final_reply.count("персональных данных") == 1
    assert final_reply.count("https://aidaplatform.ru/legal") == 1


def test_replaces_old_legacy_conditions_link():
    """Проверяет, что старая ссылка 'Условия записи: ...' заменяется на юридически точную с персональными данными."""
    mock_store = MagicMock()
    mock_store.get_user_by_id.return_value = {"salon_address": "пр. Строителей, 8"}
    
    order_data = {
        "client_name": "Ирина",
        "phone": "+79891122333",
        "service": "Консультация косметолога",
        "booking_time": "25 ноября в 12:00"
    }
    cleaned_reply = (
        "Ждём вас на консультацию! 💡 Памятка: возьмите фото баночек.\n\n"
        "📄 Условия записи: https://aidaplatform.ru/legal"
    )

    with patch("core.tools.execute_tool_call", return_value={"result": "success", "booking_id": 222}):
        order_created, final_reply = _apply_order_and_cancel_tools(
            session_id="test_sess_5",
            ai_raw_reply="[ORDER_JSON]{}[/ORDER_JSON]",
            order_data=order_data,
            cleaned_reply=cleaned_reply,
            business_type="gladkaya",
            sender_phone="+79891122333",
            chat_id="chat_5",
            client_name="Ирина",
            session_state={},
            active_store=mock_store
        )

    assert order_created is True
    assert "условия записи:" not in final_reply.lower()
    assert "Записываясь, вы даёте согласие на обработку персональных данных: https://aidaplatform.ru/legal" in final_reply

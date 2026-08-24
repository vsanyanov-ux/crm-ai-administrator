import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from core.tools import (
    execute_tool_call,
    get_agent_tool_declarations,
    CosmeticOrderInput,
    AppointmentBookingInput,
    SlotCheckInput,
    CancelBookingInput,
    HumanHandoverInput
)
from core.adk_callbacks import before_tool_callback, after_tool_callback, ADKCallbackResult


def test_tool_declarations():
    """Verify tool schemas export valid JSON schemas for ADK/LLM."""
    decls = get_agent_tool_declarations("gladkaya")
    names = [d["name"] for d in decls]
    assert "create_cosmetic_order" in names
    assert "book_cabinet_appointment" in names
    assert "request_human_handover" in names
    assert "cancel_appointment" in names
    
    for d in decls:
        assert "parameters" in d
        assert "properties" in d["parameters"]


def test_before_tool_callback_valid_phone():
    """Verify phone normalization in before_tool_callback."""
    args = {
        "client_name": "Анна Смирнова",
        "phone": "8 (920) 123-45-67",
        "items": ["AIVA Redness Serum"]
    }
    res = before_tool_callback("create_cosmetic_order", args, session_id="test_sess", business_type="gladkaya")
    assert res.proceed is True
    assert res.modified_args["phone"] == "79201234567"


def test_before_tool_callback_invalid_phone():
    """Verify invalid phone rejection in before_tool_callback."""
    args = {
        "client_name": "Анна Смирнова",
        "phone": "12345",
        "items": ["AIVA Redness Serum"]
    }
    res = before_tool_callback("create_cosmetic_order", args, session_id="test_sess", business_type="gladkaya")
    assert res.proceed is False
    assert "Некорректный номер телефона" in res.error_message


def test_execute_tool_call_handover():
    """Verify human handover tool execution."""
    res = execute_tool_call("request_human_handover", {"reason": "Сложный медицинский вопрос"}, session_id="test_sess")
    assert res["status"] == "handover"
    assert res["tag"] == "[TRANSFER_TO_HUMAN]"


def test_execute_tool_call_invalid_phone_blocked():
    """Verify execute_tool_call blocks execution on invalid phone via guardrail."""
    res = execute_tool_call("book_cabinet_appointment", {
        "client_name": "Мария",
        "phone": "abc",
        "service": "Пилинг",
        "appointment_time": "2026-08-25 14:00"
    }, session_id="test_sess")
    assert res["status"] == "error"
    assert "Некорректный номер телефона" in res["message"]


def test_after_tool_callback_formatting():
    """Verify output formatting in after_tool_callback."""
    raw = {"result": "success", "order_id": 123}
    res = after_tool_callback("test_tool", {}, raw, session_id="test_sess")
    assert res["status"] == "success"
    assert "timestamp" in res


def test_tool_aliases_support():
    """Verify AppointmentBookingInput and CosmeticOrderInput accept aliases seamlessly."""
    b_input = AppointmentBookingInput(
        client_name="Владимир",
        phone="+7 (999) 111-22-33",
        service="Atopalm MLE Cream",
        booking_time="пятница в 15:00"
    )
    assert b_input.booking_time == "пятница в 15:00"
    
    c_input = CosmeticOrderInput(
        client_name="Владимир",
        phone="79991112233",
        service="Atopalm MLE Cream",
        booking_time="пятница в 15:00"
    )
    assert c_input.service == "Atopalm MLE Cream"
    assert c_input.booking_time == "пятница в 15:00"


def test_is_hallucinated_booking_confirmation():
    """Verify is_hallucinated_booking_confirmation detects confirmation claims."""
    from services.dialog_engine import is_hallucinated_booking_confirmation
    
    assert is_hallucinated_booking_confirmation("Отлично, записал вас на сегодня (пятница) в 15:00. Ждём вас в кабинете на Строителей, 8! 🌿") is True
    assert is_hallucinated_booking_confirmation("Отлично, оформила для вас заказ! Ждем вас в кабинете.") is True
    assert is_hallucinated_booking_confirmation("Вы записаны на процедуру в субботу в 12:00.") is True
    
    # Non-confirming responses
    assert is_hallucinated_booking_confirmation("Для глубокого питания отлично подойдет крем Atopalm MLE Cream. На какое время вам удобно?") is False
    assert is_hallucinated_booking_confirmation("Отлично, пятница в 15:00 подходит! Подскажите ваш контактный номер телефона?") is False


if __name__ == "__main__":
    test_tool_declarations()
    test_before_tool_callback_valid_phone()
    test_before_tool_callback_invalid_phone()
    test_execute_tool_call_handover()
    test_execute_tool_call_invalid_phone_blocked()
    test_after_tool_callback_formatting()
    test_tool_aliases_support()
    test_is_hallucinated_booking_confirmation()
    print("ALL ADK Unit Tests Passed Successfully!")

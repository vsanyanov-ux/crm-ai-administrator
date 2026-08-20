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


if __name__ == "__main__":
    test_tool_declarations()
    test_before_tool_callback_valid_phone()
    test_before_tool_callback_invalid_phone()
    test_execute_tool_call_handover()
    test_execute_tool_call_invalid_phone_blocked()
    test_after_tool_callback_formatting()
    print("ALL ADK Unit Tests Passed Successfully!")

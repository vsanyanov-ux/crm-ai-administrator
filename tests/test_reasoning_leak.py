from unittest.mock import MagicMock, patch

from core.llm_router import execute_model_request
from llm import clean_response_text, extract_text_from_llm_result


def test_extract_text_rejects_reasoning_when_content_empty():
    payload = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "reasoning": "Мы сейчас находимся в процессе диалога. Клиент просит записать...",
                }
            }
        ]
    }
    assert extract_text_from_llm_result(payload) == ""


def test_extract_text_rejects_reasoning_content_when_content_none():
    payload = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "reasoning_content": "Внутренние размышления модели...",
                }
            }
        ]
    }
    assert extract_text_from_llm_result(payload) == ""


def test_extract_text_returns_content_when_both_present():
    payload = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Владимир, записала вас на жёлтый пилинг завтра в 11:00.",
                    "reasoning": "Внутренние размышления...",
                }
            }
        ]
    }
    assert (
        extract_text_from_llm_result(payload)
        == "Владимир, записала вас на жёлтый пилинг завтра в 11:00."
    )


def test_clean_response_text_strips_think_and_thought_tags():
    raw = "<think>Нужно проверить свободные окна.\n11:00 свободно.</think>\n\nЗаписала вас на 11:00!"
    assert clean_response_text(raw) == "Записала вас на 11:00!"

    raw_thought = "<thought>Размышления</thought>Добрый день!"
    assert clean_response_text(raw_thought) == "Добрый день!"

    raw_unclosed = "Добрый день!\n<think>Незакрытый блок мыслей"
    assert clean_response_text(raw_unclosed) == "Добрый день!"


def test_llm_router_rejects_reasoning_only_response():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "reasoning": "Секретные размышления модели",
                }
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }

    with patch("core.llm_router.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_resp

        res = execute_model_request(
            api_key="test-key",
            base_url="https://api.aitunnel.ru/v1",
            model_name="deepseek-v4-flash",
            payload_messages=[{"role": "user", "content": "Привет"}],
        )

    assert res["success"] is False
    assert res["text"] == ""
    assert "reasoning" in res["error"].lower()

# -*- coding: utf-8 -*-
"""Unit tests for combined 1-call online evaluations and PII masking in services/eval_service.py."""

import json
from unittest.mock import MagicMock, patch

from services import eval_service


def test_evaluate_all_metrics_single_llm_call_and_pii_masking(monkeypatch):
    """Оценка по 3 метрикам должна выполняться за 1 запрос к LLM и маскировать PII."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "hallucination": {
                                "score": 1.0,
                                "label": "grounded",
                                "explanation": "Факты корректны.",
                            },
                            "qa_correctness": {
                                "score": 1.0,
                                "label": "correct",
                                "explanation": "Ответ по существу.",
                            },
                            "style_and_brevity": {
                                "score": 1.0,
                                "label": "compliant",
                                "explanation": "Кратко и вежливо.",
                            },
                        }
                    )
                }
            }
        ]
    }

    with patch("services.eval_service.requests.post", return_value=mock_response) as mock_post, patch(
        "services.eval_service.time.sleep"
    ):
        res = eval_service.evaluate_all_metrics(
            query="Привет! Мой номер +79991234567",
            response="Здравствуйте! Записала вас.",
            context="Контекст для +79990001122",
            dialog_history=[{"role": "user", "text": "Телефон 89997654321"}],
        )

    assert mock_post.call_count == 1
    sent_prompt = mock_post.call_args.kwargs["json"]["messages"][0]["content"]
    assert "79991234567" not in sent_prompt
    assert "79990001122" not in sent_prompt
    assert "89997654321" not in sent_prompt

    assert res["hallucination"]["score"] == 1.0
    assert res["hallucination"]["label"] == "grounded"
    assert res["qa_correctness"]["score"] == 1.0
    assert res["style_and_brevity"]["score"] == 1.0


def test_run_online_evals_sync_skips_empty_response():
    """Пустые ответы не должны вызывать LLM-судью."""
    with patch("services.eval_service.evaluate_all_metrics") as mock_eval, patch(
        "services.eval_service.log_evaluations_to_phoenix"
    ) as mock_log:
        eval_service.run_online_evals_sync(
            span_id="0123456789abcdef",
            query="Привет!",
            response="   ",
        )

    mock_eval.assert_not_called()
    mock_log.assert_not_called()


def test_run_online_evals_sync_logs_all_three_annotations():
    """run_online_evals_sync должен отправлять в Phoenix все 3 аннотации на span_id."""
    fake_evals = {
        "hallucination": {"score": 1.0, "label": "grounded", "explanation": "ok"},
        "qa_correctness": {"score": 0.5, "label": "partially_correct", "explanation": "partial"},
        "style_and_brevity": {"score": 1.0, "label": "compliant", "explanation": "short"},
    }
    mock_client = MagicMock()

    with patch("services.eval_service.evaluate_all_metrics", return_value=fake_evals) as mock_eval, patch(
        "services.eval_service.get_phoenix_client", return_value=mock_client
    ):
        eval_service.run_online_evals_sync(
            span_id="0123456789abcdef",
            query="Сколько стоит крем?",
            response="Крем стоит 2500 руб.",
            dialog_history=[{"role": "user", "text": "Здравствуйте"}],
        )

    mock_eval.assert_called_once()
    assert mock_client.spans.add_span_annotation.call_count == 3
    names = [c.kwargs["annotation_name"] for c in mock_client.spans.add_span_annotation.call_args_list]
    assert names == ["hallucination", "qa_correctness", "style_and_brevity"]

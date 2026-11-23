# -*- coding: utf-8 -*-
"""Регрессия: спаны Phoenix должны нести OpenInference-атрибуты, чтобы диалоги были видны.

Баг: корневые спаны вебхуков (`maxbot-webhook`, `whatsapp-webhook`, `telegram-webhook`)
и `process-dialog-turn` экспортировались с kind="unknown" и пустыми input/output.
В итоге в Arize Phoenix вкладки Spans/Sessions показывали пустые строки без диалога.
"""
import asyncio

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from openinference.semconv.trace import SpanAttributes

import metrics


@pytest.fixture()
def span_exporter(monkeypatch):
    """Изолированный in-memory OTel exporter вместо реального Phoenix."""
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test-tracer")

    monkeypatch.setattr(metrics, "_tracer", tracer)
    monkeypatch.setattr(metrics, "_phoenix_initialized", True)
    monkeypatch.setattr(metrics, "is_phoenix_tracing_allowed", lambda: True)
    return exporter


def _attrs(exporter, name):
    spans = [s for s in exporter.get_finished_spans() if s.name == name]
    assert spans, f"span '{name}' не был экспортирован"
    return spans[-1].attributes


def test_observe_sets_openinference_kind_and_io(span_exporter):
    """@observe должен ставить span.kind=CHAIN, input/output и session.id."""

    class _DialogResult:
        reply_text = "Здравствуйте! Запишу вас на чистку."

    @metrics.observe(name="process-dialog-turn")
    async def fake_turn(session_id, user_message):
        return _DialogResult()

    asyncio.run(fake_turn(session_id="maxbot_42", user_message="Хочу на чистку"))

    attrs = _attrs(span_exporter, "process-dialog-turn")
    assert attrs.get(SpanAttributes.OPENINFERENCE_SPAN_KIND) == "CHAIN"
    assert attrs.get(SpanAttributes.INPUT_VALUE) == "Хочу на чистку"
    assert attrs.get(SpanAttributes.OUTPUT_VALUE) == "Здравствуйте! Запишу вас на чистку."
    assert attrs.get(SpanAttributes.SESSION_ID) == "maxbot_42"


def test_annotate_current_span_sets_io(span_exporter):
    """annotate_current_span должен заполнять input/output/session у активного спана."""
    tracer = metrics.get_tracer()

    with tracer.start_as_current_span("maxbot-webhook"):
        annotated = metrics.annotate_current_span(
            input_value="Хочу на чистку",
            output_value="Записала вас на 14:00",
            session_id="maxbot_42",
        )
        assert annotated is True

    attrs = _attrs(span_exporter, "maxbot-webhook")
    assert attrs.get(SpanAttributes.INPUT_VALUE) == "Хочу на чистку"
    assert attrs.get(SpanAttributes.OUTPUT_VALUE) == "Записала вас на 14:00"
    assert attrs.get(SpanAttributes.SESSION_ID) == "maxbot_42"


def test_annotate_current_span_is_safe_without_active_span():
    """Без активного спана (трейсинг выключен) annotate не должен падать."""
    assert metrics.annotate_current_span(input_value="x") is False

# -*- coding: utf-8 -*-
"""Регрессионный тест актуальности акций и персоны тестового кабинета (test)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_PATH = ROOT / "prompts" / "test.md"
KB_PATH = ROOT / "knowledge_base" / "test" / "01_cosmetologist_template.txt"


def test_test_tenant_prompt_has_no_expired_promos():
    text = PROMPT_PATH.read_text(encoding="utf-8")
    low = text.lower()
    assert "до конца ноября" not in low
    assert "дню матери" not in low
    assert "3 800" not in low
    assert "владимир" in low
    assert "виртуальн" in low
    assert "6 000" in low
    assert "2 500" in low
    assert "сияние" in low


def test_test_tenant_kb_has_no_expired_promos():
    text = KB_PATH.read_text(encoding="utf-8")
    low = text.lower()
    assert "акция ноября" not in low
    assert "до 30 ноября" not in low
    assert "дню матери" not in low
    assert "3 800" not in low
    assert "6 000" in low
    assert "2 500" in low
    assert "сияние" in low

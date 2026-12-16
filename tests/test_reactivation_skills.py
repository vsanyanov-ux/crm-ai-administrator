# -*- coding: utf-8 -*-
"""Тесты для навыков холодной реактивации (Skill Injection) и фильтра Этапа 2."""

from services.campaign_manager import _has_client_replied_since_broadcast
from services.reactivation.skills import (
    build_active_skill_feedback,
    list_reactivation_skills,
    load_reactivation_skill_prompt,
    normalize_skill_id,
)


class _DummyStore:
    def __init__(self, messages):
        self._messages = messages

    def get_session_messages(self, _session_id):
        return list(self._messages)


def test_normalize_and_load_reactivation_skills():
    assert normalize_skill_id("reactivation-choice") == "reactivation_choice"
    assert normalize_skill_id("reactivation_checkin") == "reactivation_checkin"

    choice_text = load_reactivation_skill_prompt("reactivation_choice")
    assert "reactivation_choice" in choice_text
    assert "2 500" in choice_text
    assert "6 000" in choice_text

    checkin_text = load_reactivation_skill_prompt("reactivation-checkin")
    assert "reactivation_checkin" in checkin_text
    assert "на паузе" in checkin_text

    assert load_reactivation_skill_prompt("non_existent_skill") == ""


def test_build_active_skill_feedback_requires_reactivation_target():
    assert build_active_skill_feedback({}) == ""
    assert build_active_skill_feedback({"active_skill": "reactivation_choice", "is_reactivation_target": False}) == ""

    fb = build_active_skill_feedback(
        {
            "active_skill": "reactivation_choice",
            "is_reactivation_target": True,
            "campaign_stage": 1,
        }
    )
    assert "<system_feedback>" in fb
    assert "reactivation_choice" in fb
    assert "Этап кампании: 1" in fb


def test_has_client_replied_since_broadcast():
    old_history = [
        {"role": "user", "text": "Старый вопрос год назад"},
        {"role": "assistant", "text": "Старый ответ"},
        {"role": "assistant", "text": "Сообщение Этапа 1"},
    ]
    store_no_reply = _DummyStore(old_history)
    assert not _has_client_replied_since_broadcast(store_no_reply, "s1", {"broadcast_reset_index": 2})

    replied_history = old_history + [{"role": "user", "text": "2"}]
    store_replied = _DummyStore(replied_history)
    assert _has_client_replied_since_broadcast(store_replied, "s1", {"broadcast_reset_index": 2})


def test_list_reactivation_skills_catalog():
    skills = list_reactivation_skills()
    ids = {s["id"] for s in skills}
    assert ids == {"reactivation_choice", "reactivation_checkin"}
    for s in skills:
        assert s["title"]
        assert s["stage1_template"]
        assert s["stage2_template"]
        assert s["content"]

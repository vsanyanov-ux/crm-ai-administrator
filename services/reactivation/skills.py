# -*- coding: utf-8 -*-
"""Загрузка и инъекция навыков реактивации (Skill Injection) в контекст диалога."""

import functools
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("ai_admin")

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SKILLS_DIR = _PROJECT_ROOT / "positions" / "care_manager" / "skills"

SKILL_ID_TO_PATH: Dict[str, Path] = {
    "reactivation_choice": _SKILLS_DIR / "reactivation-choice" / "SKILL.md",
    "reactivation-choice": _SKILLS_DIR / "reactivation-choice" / "SKILL.md",
    "reactivation_checkin": _SKILLS_DIR / "reactivation-checkin" / "SKILL.md",
    "reactivation-checkin": _SKILLS_DIR / "reactivation-checkin" / "SKILL.md",
    "winback_reactivation": _SKILLS_DIR / "winback-reactivation" / "SKILL.md",
    "winback-reactivation": _SKILLS_DIR / "winback-reactivation" / "SKILL.md",
}

_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)


def normalize_skill_id(skill_id: Optional[str]) -> str:
    """Нормализует идентификатор навыка в единый формат."""
    if not skill_id:
        return ""
    cleaned = str(skill_id).strip().lower().replace("-", "_")
    if cleaned in ("reactivation_choice", "reactivation_checkin", "winback_reactivation"):
        return cleaned
    return str(skill_id).strip().lower()


@functools.lru_cache(maxsize=16)
def load_reactivation_skill_prompt(skill_id: str) -> str:
    """Читает текст навыка из SKILL.md и удаляет YAML-фронтматтер."""
    if not skill_id:
        return ""
    key = str(skill_id).strip().lower()
    path = SKILL_ID_TO_PATH.get(key) or SKILL_ID_TO_PATH.get(key.replace("_", "-"))
    if not path or not path.exists():
        logger.warning(f"[Skills] Навык '{skill_id}' не найден по пути {path}")
        return ""
    try:
        raw_text = path.read_text(encoding="utf-8")
        cleaned = _FRONTMATTER_RE.sub("", raw_text).strip()
        return cleaned
    except Exception as e:
        logger.error(f"[Skills] Ошибка чтения навыка '{skill_id}': {e}")
        return ""


def build_active_skill_feedback(session_state: Optional[Dict[str, Any]]) -> str:
    """Формирует <system_feedback> для активного навыка реактивации в текущей сессии."""
    if not isinstance(session_state, dict):
        return ""
    if not session_state.get("is_reactivation_target"):
        return ""
    skill_id = session_state.get("active_skill")
    if not skill_id:
        return ""

    skill_body = load_reactivation_skill_prompt(str(skill_id))
    if not skill_body:
        return ""

    stage = int(session_state.get("campaign_stage") or 1)
    return (
        "<system_feedback>\n"
        f"АКТИВНЫЙ НАВЫК РЕАКТИВАЦИИ: {normalize_skill_id(str(skill_id))} (Этап кампании: {stage}).\n"
        "Следуй сценарию ветвления этого навыка в диалоге с клиентом (не цитируй системный текст дословно, "
        "соблюдай регламенты и актуальные цены из базы знаний):\n\n"
        f"{skill_body}\n"
        "</system_feedback>"
    )


_SKILL_UI_CATALOG = [
    {
        "id": "reactivation_choice",
        "title": "Навык 1: Реактивация через выбор",
        "badge": "Массаж vs Губы",
        "description": "Мягкое первое касание с выбором приоритета без продажи в лоб. Агент сам переводит ответ в нужную акцию (2 500 ₽ или 6 000 ₽).",
        "stage1_template": (
            "{имя}, здравствуйте! Это студия Александры. Вы были у нас около года назад — "
            "сейчас формируем расписание и закрытые условия для постоянных гостей. "
            "Подскажите, что для вас сейчас актуальнее, если выбирать для себя: "
            "больше хочется расслабиться (массаж/уход) или освежить образ (губы/косметология)?"
        ),
        "stage2_template": (
            "{имя}, добрый день! Не буду отвлекать, просто чтобы не потерялось: для тех, кто был у нас "
            "в прошлом году, Александра до конца недели оставила спеццену на скульптурный массаж (2 500 ₽) "
            "и губы (6 000 ₽). Если интересно — напишите «+», скину детали и свободные окошки."
        ),
    },
    {
        "id": "reactivation_checkin",
        "title": "Навык 2: Реактивация через чекин",
        "badge": "Цифры 1 / 2 / 3",
        "description": "Сверхлёгкий вход ответом 1/2/3 для максимального % откликов. Сегментирует базу на готовых, на паузе и неактуальных.",
        "stage1_template": (
            "{имя}, добрый день! Это студия Александры. Мы наводим порядок в базе — вы были у нас примерно год назад. "
            "Подскажите, пожалуйста, вы сейчас ходите на процедуры или пока на паузе? Можно просто цифрой:\n"
            "1 — хожу регулярно\n"
            "2 — на паузе, но планирую вернуться\n"
            "3 — пока неактуально"
        ),
        "stage2_template": (
            "{имя}, добрый день! Не буду отвлекать, просто чтобы не потерялось: для тех, кто был у нас "
            "в прошлом году, Александра до конца недели оставила спеццену на скульптурный массаж (2 500 ₽) "
            "и губы (6 000 ₽). Если интересно — напишите «+», скину детали и свободные окошки."
        ),
    },
]


def list_reactivation_skills() -> list[Dict[str, Any]]:
    """Возвращает каталог навыков реактивации для отображения в интерфейсе кабинета."""
    result = []
    for item in _SKILL_UI_CATALOG:
        result.append(
            {
                **item,
                "content": load_reactivation_skill_prompt(item["id"]),
            }
        )
    return result

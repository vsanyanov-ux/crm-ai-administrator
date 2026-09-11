# -*- coding: utf-8 -*-
"""
core/tenant.py — Единый модуль управления мультитенантностью и контекстом бизнеса (ADK Bounded Contexts).

Определяет:
- Нормализацию и определение типа бизнеса (gladkaya, forma, it_school)
- Резолвинг изолированного хранилища SQLiteStore для текущего запроса/пользователя
"""

from typing import Optional, Dict, Any
from core.db.store import get_store

DEFAULT_TENANT = "gladkaya"
SUPPORTED_TENANTS = ("gladkaya", "forma", "it_school")


def resolve_business_type(
    current_user: Optional[Dict[str, Any]] = None,
    business_type: Optional[str] = None
) -> str:
    """
    Определяет изолированный бизнес-контекст:
    - forma: салон красоты и подологии «Форма» Ольги Потаповой
    - it_school: IT-школа KIBERone / Новое поколение
    - gladkaya: косметология ИП Гладкая
    """
    if business_type and business_type not in ("salon", "default", "", "all"):
        b_lower = business_type.lower().strip()
        if b_lower in ("forma", "potapova", "forma_potapova"):
            return "forma"
        elif b_lower in ("it_school", "school", "new_generation", "cyberschool"):
            return "it_school"
        elif b_lower in ("gladkaya", "cosmetology"):
            return "gladkaya"
        return b_lower

    if current_user:
        b_type = current_user.get("business_type")
        if b_type:
            return b_type
        username = (current_user.get("username") or "").lower()
        user_id = current_user.get("user_id")
        if "potapova" in username or "forma" in username or user_id == 3:
            return "forma"
        elif "school" in username or "generation" in username or user_id == 2:
            return "it_school"
        elif "gladkaya" in username or user_id == 1:
            return "gladkaya"

    return DEFAULT_TENANT


def resolve_target_store(
    current_user: Optional[Dict[str, Any]] = None,
    business_type: Optional[str] = None
):
    """
    Определяет изолированную базу данных (ADK Bounded Context) для текущего запроса:
    1. По явному параметру business_type ('forma', 'it_school', 'gladkaya')
    2. По роли/логину авторизованного пользователя
    """
    b_type = resolve_business_type(current_user, business_type)
    return get_store(b_type)

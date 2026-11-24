"""
Модуль api/admin.py — фасадный роутер администрирования.
Объединяет специализированные суб-роутеры:
- api/system.py (системный мониторинг VPS, Uptime Kuma, дебаг)
- api/kb.py (управление базой знаний и системными промптами)
- api/crm.py (CRUD клиентов и записей на приём)
- api/reactivation.py (кампании реактивации, чат оператора, пауза ИИ)
"""

from fastapi import APIRouter, Depends
from api.dependencies import verify_crm_auth

# Импорт специализированных суб-роутеров
from api.system import router as system_router
from api.kb import router as kb_router, SaveFileRequest
from api.crm import (
    router as crm_router,
    BookingCreateRequest,
    BookingStatusRequest,
    BookingAmountUpdateRequest,
    ClientCreateRequest,
    ClientUpdateRequest
)
from api.reactivation import (
    router as reactivation_router,
    StartReactivationRequest,
    SendMessageRequest,
    ExportRequest,
    RecordReactivationOrderRequest,
    LaunchCampaignRequest,
    load_salon_clients,
    has_deposit,
    get_client_cosmetic_data,
    generate_personalized_message_salon,
    find_matching_sessions,
    find_target_session,
    determine_client_status,
    get_reactivated_phones,
    DEFAULT_RETENTION_DAYS
)
from api.models import router as models_router

# Главный роутер админки, объединяющий все разделы
router = APIRouter(dependencies=[Depends(verify_crm_auth)])

router.include_router(system_router)
router.include_router(kb_router)
router.include_router(crm_router)
router.include_router(reactivation_router)
router.include_router(models_router)

__all__ = [
    "router",
    "system_router",
    "kb_router",
    "crm_router",
    "reactivation_router",
    "SaveFileRequest",
    "StartReactivationRequest",
    "SendMessageRequest",
    "ExportRequest",
    "RecordReactivationOrderRequest",
    "LaunchCampaignRequest",
    "BookingCreateRequest",
    "BookingStatusRequest",
    "ClientCreateRequest",
    "ClientUpdateRequest",
    "load_salon_clients",
    "has_deposit",
    "get_client_cosmetic_data",
    "generate_personalized_message_salon",
    "find_matching_sessions",
    "find_target_session",
    "determine_client_status",
    "get_reactivated_phones",
    "DEFAULT_RETENTION_DAYS"
]
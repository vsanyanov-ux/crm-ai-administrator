import logging
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.db.store import get_store

logger = logging.getLogger("ai_admin.api.feedback")
router = APIRouter()


class FeedbackCreateRequest(BaseModel):
    session_id: str = Field(..., description="Идентификатор диалоговой сессии")
    user_query: str = Field(..., description="Вопрос или реплика клиента")
    bot_response: str = Field(..., description="Ответ ассистента, к которому оставляется фидбек")
    feedback_type: str = Field("positive", description="Тип фидбека: 'positive', 'negative', 'correction'")
    score: Optional[float] = Field(None, description="Числовая оценка от 0.0 до 1.0")
    correction_text: Optional[str] = Field(None, description="Исправленный эталонный текст ответа от оператора")
    comment: Optional[str] = Field(None, description="Текстовый комментарий оператора")
    operator_id: Optional[str] = Field(None, description="Имя или ID оператора")
    business_type: str = Field("gladkaya", description="Тип бизнеса: gladkaya / forma / it_school")
    channel: str = Field("web", description="Канал коммуникации: web / whatsapp / telegram / maxbot / telephony")
    message_id: Optional[str] = Field(None, description="Идентификатор конкретного сообщения")
    promote_to_few_shot: bool = Field(True, description="Автоматически добавить эталон в базу динамических Few-Shot примеров")


class FewShotCreateRequest(BaseModel):
    business_type: str = Field("gladkaya", description="Тип бизнеса: gladkaya / forma / it_school")
    category: str = Field("general", description="Категория диалога")
    user_query: str = Field(..., description="Вопрос клиента")
    ideal_response: str = Field(..., description="Эталонный ответ")
    tool_calls_json: str = Field("[]", description="JSON вызовов инструментов")
    quality_score: float = Field(1.0, description="Оценка качества эталона")
    is_verified: int = Field(1, description="Флаг верификации")


@router.post("/feedback")
async def create_feedback_endpoint(payload: FeedbackCreateRequest):
    """
    Принимает оценку качества, комментарий или эталонное исправление ответа.
    При наличии правки или высокой оценке автоматически продвигает пример в Dynamic Few-Shot базу.
    """
    store = get_store(payload.business_type)

    # Авто-вычисление score, если не передан явно
    score = payload.score
    if score is None:
        if payload.feedback_type == "positive":
            score = 1.0
        elif payload.feedback_type == "negative":
            score = 0.0
        elif payload.feedback_type == "correction":
            score = 1.0
        else:
            score = 0.5

    feedback_id = store.feedback.save_feedback(
        session_id=payload.session_id,
        user_query=payload.user_query,
        bot_response=payload.bot_response,
        feedback_type=payload.feedback_type,
        score=score,
        correction_text=payload.correction_text,
        comment=payload.comment,
        operator_id=payload.operator_id,
        business_type=payload.business_type,
        channel=payload.channel,
        message_id=payload.message_id
    )

    promoted = False
    # Авто-продвижение в Dynamic Few-Shot
    if payload.promote_to_few_shot:
        ideal_text = (payload.correction_text or "").strip()
        if not ideal_text and payload.feedback_type == "positive" and score >= 0.9:
            ideal_text = (payload.bot_response or "").strip()

        if ideal_text and payload.user_query.strip():
            try:
                category = "operator_correction" if payload.correction_text else "verified_positive"
                store.few_shot.add_example(
                    business_type=payload.business_type,
                    category=category,
                    user_query=payload.user_query,
                    ideal_response=ideal_text,
                    quality_score=1.0,
                    is_verified=1,
                    source=f"feedback_{feedback_id}"
                )
                store.feedback.mark_promoted(feedback_id)
                promoted = True
                logger.info(f"[QualityFlywheel] Фидбек #{feedback_id} успешно продвинут в Few-Shot базу!")
            except Exception as e:
                logger.warning(f"[QualityFlywheel] Не удалось продвинуть фидбек #{feedback_id} в Few-Shot: {e}")

    return {
        "status": "success",
        "feedback_id": feedback_id,
        "promoted_to_few_shot": promoted,
        "message": "Обратная связь успешно сохранена и применена в маховике качества."
    }


@router.get("/feedback")
async def list_feedback_endpoint(
    business_type: Optional[str] = Query(None),
    feedback_type: Optional[str] = Query(None),
    min_score: Optional[float] = Query(None),
    max_score: Optional[float] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    """Возвращает историю собранного фидбека."""
    store = get_store(business_type or "gladkaya")
    items = store.feedback.list_feedback(
        business_type=business_type,
        feedback_type=feedback_type,
        min_score=min_score,
        max_score=max_score,
        limit=limit,
        offset=offset
    )
    return {"status": "success", "count": len(items), "items": items}


@router.post("/feedback/{feedback_id}/promote")
async def promote_feedback_endpoint(feedback_id: int, business_type: str = "gladkaya"):
    """Вручную продвигает существующий фидбек в базу эталонных примеров Few-Shot."""
    store = get_store(business_type)
    fb = store.feedback.get_feedback(feedback_id)
    if not fb:
        raise HTTPException(status_code=404, detail="Фидбек с указанным ID не найден")

    ideal_text = (fb.get("correction_text") or fb.get("bot_response") or "").strip()
    user_q = (fb.get("user_query") or "").strip()

    if not ideal_text or not user_q:
        raise HTTPException(status_code=400, detail="Недостаточно данных для создания Few-Shot эталона")

    ex_id = store.few_shot.add_example(
        business_type=fb.get("business_type") or business_type,
        category="manual_promoted",
        user_query=user_q,
        ideal_response=ideal_text,
        quality_score=1.0,
        is_verified=1,
        source=f"manual_promote_fb_{feedback_id}"
    )
    store.feedback.mark_promoted(feedback_id)

    return {
        "status": "success",
        "few_shot_id": ex_id,
        "message": f"Фидбек #{feedback_id} успешно продвинут в Few-Shot пример #{ex_id}"
    }


@router.get("/few-shot")
async def list_few_shot_endpoint(
    business_type: Optional[str] = Query("gladkaya"),
    category: Optional[str] = Query(None),
    is_verified: Optional[int] = Query(1),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    """Возвращает список активных Few-Shot эталонов."""
    store = get_store(business_type or "gladkaya")
    items = store.few_shot.list_examples(
        business_type=business_type,
        category=category,
        is_verified=is_verified,
        limit=limit,
        offset=offset
    )
    return {"status": "success", "count": len(items), "items": items}


@router.post("/few-shot")
async def create_few_shot_endpoint(payload: FewShotCreateRequest):
    """Создает новый Few-Shot эталон напрямую."""
    store = get_store(payload.business_type)
    ex_id = store.few_shot.add_example(
        business_type=payload.business_type,
        category=payload.category,
        user_query=payload.user_query,
        ideal_response=payload.ideal_response,
        tool_calls_json=payload.tool_calls_json,
        quality_score=payload.quality_score,
        is_verified=payload.is_verified,
        source="api_manual"
    )
    return {"status": "success", "few_shot_id": ex_id, "message": "Few-Shot эталон успешно сохранен"}


@router.delete("/few-shot/{example_id}")
async def delete_few_shot_endpoint(example_id: int, business_type: str = "gladkaya"):
    """Удаляет Few-Shot эталон."""
    store = get_store(business_type)
    deleted = store.few_shot.delete_example(example_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Few-Shot пример не найден")
    return {"status": "success", "message": f"Few-Shot #{example_id} удален"}

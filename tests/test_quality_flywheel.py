import os
import sys
import json
import uuid
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from main import app
from core.db.store import get_store
from services.few_shot_service import find_relevant_few_shots, get_dynamic_few_shot_prompt
from evals.harvest_failures import harvest_failures_from_store, save_harvested_dataset


@pytest.fixture
def client():
    return TestClient(app)


def test_few_shot_repository_seeding_and_crud():
    """Проверка авто-загрузки seed-данных и CRUD операций Few-Shot репозитория."""
    store = get_store("gladkaya")
    
    # 1. Проверяем, что базовые примеры инициализированы
    examples = store.few_shot.list_examples(business_type="gladkaya")
    assert len(examples) > 0, "Базовые Few-Shot примеры должны быть загружены"

    # 2. Добавляем кастомный пример
    ex_id = store.few_shot.add_example(
        business_type="gladkaya",
        category="custom_test",
        user_query="Какая стоимость пилинга Джесснера?",
        ideal_response="Пилинг Джесснера стоит 2800 ₽. Он отлично обновляет кожу. Записать вас на консультацию?",
        quality_score=1.0,
        is_verified=1,
        source="unit_test"
    )
    assert ex_id > 0

    fetched = store.few_shot.get_example(ex_id)
    assert fetched is not None
    assert fetched["category"] == "custom_test"
    assert "2800" in fetched["ideal_response"]

    # 3. Обновляем эталон
    updated = store.few_shot.update_example(
        example_id=ex_id,
        ideal_response="Пилинг Джесснера стоит 3000 ₽ со скидкой."
    )
    assert updated is True
    refetched = store.few_shot.get_example(ex_id)
    assert "3000" in refetched["ideal_response"]

    # 4. Удаляем тестовый пример
    deleted = store.few_shot.delete_example(ex_id)
    assert deleted is True
    assert store.few_shot.get_example(ex_id) is None


def test_feedback_repository_and_auto_promotion():
    """Проверка сохранения фидбека и авто-продвижения в Few-Shot."""
    store = get_store("gladkaya")

    # 1. Сохранение отрицательного отзыва
    neg_id = store.feedback.save_feedback(
        session_id="test_session_neg",
        user_query="Запишите меня на 32 мая",
        bot_response="Вы записаны на 32 мая в 15:00",
        feedback_type="negative",
        score=0.0,
        comment="Бот записал на несуществующую дату",
        business_type="gladkaya"
    )
    assert neg_id > 0

    neg_record = store.feedback.get_feedback(neg_id)
    assert neg_record["score"] == 0.0
    assert neg_record["feedback_type"] == "negative"

    # 2. Сохранение коррекции от оператора
    corr_id = store.feedback.save_feedback(
        session_id="test_session_corr",
        user_query="Сколько длится сеанс лазерной эпиляции ног полностью?",
        bot_response="Примерно 2 часа",
        feedback_type="correction",
        score=1.0,
        correction_text="Сеанс лазерной эпиляции ног полностью длится около 40–50 минут.",
        operator_id="admin_tatyana",
        business_type="gladkaya"
    )
    assert corr_id > 0
    corr_record = store.feedback.get_feedback(corr_id)
    assert corr_record["correction_text"] is not None

    # 3. Удаление фидбека из репозитория
    del_res = store.feedback.delete_feedback(neg_id)
    assert del_res is True
    assert store.feedback.get_feedback(neg_id) is None


def test_few_shot_service_search_and_prompt():
    """Проверка поиска релевантных Few-Shot эталонов и генерации промпта."""
    # Поиск эталона по лазерной эпиляции бикини
    matches = find_relevant_few_shots(
        user_query="Сколько стоит лазерное бикини и есть ли свободные места?",
        business_type="gladkaya",
        top_k=1
    )
    assert len(matches) > 0
    assert "бикини" in matches[0]["user_query"].lower()

    # Генерация промпта
    prompt_block = get_dynamic_few_shot_prompt(
        user_query="Сколько стоит лазерная эпиляция глубокого бикини?",
        business_type="gladkaya",
        top_k=1
    )
    assert "[ПРОВЕРЕННЫЕ ЭТАЛОННЫЕ ПРИМЕРЫ (DYNAMIC FEW-SHOT)]" in prompt_block
    assert "Эталонный ответ ассистента" in prompt_block


def test_api_feedback_endpoints(client):
    """Интеграционный тест FastAPI эндпоинтов /api/feedback и /api/few-shot."""
    # 1. Отправка фидбека с правкой оператора и авто-продвижением
    payload = {
        "session_id": "api_test_session_1",
        "user_query": "Какие противопоказания к лазерной эпиляции?",
        "bot_response": "Противопоказаний нет",
        "feedback_type": "correction",
        "score": 1.0,
        "correction_text": "Основные противопоказания: свежий загар (до 2 недель), беременность, онкология и острые воспаления кожи.",
        "comment": "Исправлен ответ по медицинским противопоказаниям",
        "operator_id": "operator_1",
        "business_type": "gladkaya",
        "channel": "web",
        "promote_to_few_shot": True
    }
    response = client.post("/api/feedback", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["promoted_to_few_shot"] is True
    feedback_id = data["feedback_id"]

    # 2. Получение списка фидбека
    list_res = client.get("/api/feedback?business_type=gladkaya")
    assert list_res.status_code == 200
    fb_list = list_res.json()["items"]
    assert any(item["id"] == feedback_id for item in fb_list)

    # 3. Проверка попадания в /api/few-shot
    fs_res = client.get("/api/few-shot?business_type=gladkaya")
    assert fs_res.status_code == 200
    fs_items = fs_res.json()["items"]
    target_fs = next((item for item in fs_items if "противопоказания" in item["user_query"].lower()), None)
    assert target_fs is not None

    # 4. Обновление эталона через PUT /api/few-shot/{id}
    put_res = client.put(
        f"/api/few-shot/{target_fs['id']}",
        json={
            "business_type": "gladkaya",
            "ideal_response": "Уточненный эталонный ответ для теста"
        }
    )
    assert put_res.status_code == 200
    assert put_res.json()["status"] == "success"

    fs_res2 = client.get("/api/few-shot?business_type=gladkaya")
    target_fs2 = next(item for item in fs_res2.json()["items"] if item["id"] == target_fs["id"])
    assert target_fs2["ideal_response"] == "Уточненный эталонный ответ для теста"

    # 5. Удаление фидбека через DELETE /api/feedback/{id}
    del_fb_res = client.delete(f"/api/feedback/{feedback_id}?business_type=gladkaya")
    assert del_fb_res.status_code == 200
    assert del_fb_res.json()["status"] == "success"

    # Проверяем, что удаленный фидбек больше не возвращается
    list_res2 = client.get("/api/feedback?business_type=gladkaya")
    assert not any(item["id"] == feedback_id for item in list_res2.json()["items"])


def test_harvest_failures_to_golden_dataset(tmp_path):
    """Проверка сбора ошибок из базы в ADK JSON датасет."""
    store = get_store("gladkaya")
    
    # Добавляем тестовый негативный фидбек
    store.feedback.save_feedback(
        session_id="harvest_test_session",
        user_query="Сколько стоит покраска волос?",
        bot_response="Покраска волос стоит 3000 рублей",
        feedback_type="negative",
        score=0.0,
        comment="Мы не красим волосы, у нас только косметология и лазер",
        business_type="gladkaya"
    )

    harvested = harvest_failures_from_store(business_type="gladkaya", max_score=0.6)
    assert len(harvested) > 0
    assert any("волос" in c["conversation_turns"][0]["user_input"] for c in harvested)

    # Сохраняем во временный файл
    out_file = tmp_path / "test_harvested.json"
    saved_path = save_harvested_dataset(harvested, out_file)
    assert saved_path.exists()

    with open(saved_path, "r", encoding="utf-8") as f:
        ds = json.load(f)
    assert "eval_cases" in ds
    assert len(ds["eval_cases"]) == len(harvested)


def test_api_quality_trends_endpoint(client):
    """Проверка эндпоинта динамики /api/quality/trends (Handover, Quality Gates, Dataset size)."""
    response = client.get("/api/quality/trends?business_type=gladkaya")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    
    summary = data["summary"]
    assert "current_handover_rate" in summary
    assert "current_quality_gate_score" in summary
    assert "current_dataset_size" in summary
    assert "ready_for_co_pilot" in summary
    assert "quality_gate_badge" in summary
    assert "regression_cases_count" in summary

    # Проверка декомпозиции Composite Quality Score
    assert "composite_score" in summary
    assert "evals_score" in summary
    assert "evals_total_cases" in summary
    assert "operator_score" in summary
    assert "autonomy_score" in summary

    # Проверяем, что эвалов теперь существенно больше 6 (расширенная батарея тестов 40+)
    assert summary["evals_total_cases"] >= 20, f"Expected >= 20 evals, got {summary['evals_total_cases']}"
    
    # Проверяем формулу композитного индекса
    expected_composite = round(
        (0.40 * summary["evals_score"]) + (0.40 * summary["operator_score"]) + (0.20 * summary["autonomy_score"]),
        1
    )
    assert abs(summary["composite_score"] - expected_composite) <= 0.2
    assert summary["current_quality_gate_score"] == summary["composite_score"]
    
    # Если датасет меньше 500, полный Quality Gate не может быть пройден (ready_for_co_pilot = False)
    if summary["current_dataset_size"] < 500:
        assert summary["ready_for_co_pilot"] is False
        assert summary["quality_gate_ok"] is False
        assert "Калибровка" in summary["quality_gate_badge"]
    
    weeks = data["weeks"]
    assert len(weeks) >= 5
    for w in weeks:
        assert "week_id" in w
        assert "handover_rate" in w
        assert "quality_gate_score" in w
        assert "dataset_size" in w
        assert "stage" in w
        assert "evals_score" in w
        assert "operator_score" in w
        assert "autonomy_score" in w
        assert "milestone" in w
        assert "phase" in w

    assert "thresholds" in data
    assert "maturity_phases" in data["thresholds"]
    assert len(data["thresholds"]["maturity_phases"]) == 4


def test_dataset_size_increments_by_one_on_correct_answer(client):
    """
    Проверка бага удвоения: при добавлении правильного ответа (correction_text + promote_to_few_shot=True)
    размер золотого датасета (current_dataset_size) должен увеличиваться ровно на 1, а не на 2.
    """
    res_before = client.get("/api/quality/trends?business_type=gladkaya")
    assert res_before.status_code == 200
    size_before = res_before.json()["summary"]["current_dataset_size"]

    payload = {
        "session_id": "test_correct_answer_exact_inc_1",
        "user_query": "Какая стоимость ультразвуковой чистки лица?",
        "bot_response": "Чистка лица стоит 1500 рублей",
        "feedback_type": "correction",
        "score": 1.0,
        "correction_text": "Ультразвуковая чистка лица у Татьяны стоит 2500 ₽.",
        "comment": "Проверка инкремента золотого датасета на 1",
        "operator_id": "admin_test",
        "business_type": "gladkaya",
        "channel": "whatsapp",
        "promote_to_few_shot": True
    }
    fb_res = client.post("/api/feedback", json=payload)
    assert fb_res.status_code == 200
    assert fb_res.json()["promoted_to_few_shot"] is True

    res_after = client.get("/api/quality/trends?business_type=gladkaya")
    assert res_after.status_code == 200
    size_after = res_after.json()["summary"]["current_dataset_size"]

    diff = size_after - size_before
    assert diff == 1, f"Ожидался рост датасета ровно на 1 (с {size_before} до {size_before + 1}), но получено {size_after} (рост на {diff})"


def test_multi_turn_feedback_and_few_shot_enrichment(client):
    """Проверяет мульти-тёрн фиксацию фидбека и обогащение эталонов контекстом диалога."""
    store = get_store("gladkaya")
    session_id = f"test_mt_session_{uuid.uuid4().hex[:8]}"
    store.save_session_messages(session_id, [
        {"role": "user", "text": "Хочу записаться на чистку лица"},
        {"role": "assistant", "text": "Добрый день! Есть ли у вас аллергии или особенности кожи?"},
        {"role": "user", "text": "ничего особенного"}
    ])

    payload = {
        "session_id": session_id,
        "user_query": "ничего особенного",
        "dialog_context": "Кира: Добрый день! Есть ли у вас аллергии или особенности кожи?",
        "bot_response": "Отлично, противопоказаний нет! Записываю на четверг в 15:00.",
        "correction_text": "Отлично, противопоказаний нет! Записываю на четверг в 15:00.",
        "feedback_type": "correction",
        "score": 1.0,
        "business_type": "gladkaya",
        "channel": "whatsapp",
        "promote_to_few_shot": True
    }

    res = client.post("/api/feedback", json=payload)
    assert res.status_code == 200
    fb_data = res.json()
    assert fb_data["promoted_to_few_shot"] is True
    fb_id = fb_data["feedback_id"]

    # Проверяем, что в БД фидбека сохранился dialog_context
    fb_row = store.feedback.get_feedback(fb_id)
    assert fb_row is not None
    assert fb_row.get("dialog_context") == "Кира: Добрый день! Есть ли у вас аллергии или особенности кожи?"

    # Проверяем, что в Few-Shot базу эталон попал с контекстом
    fs_list = store.few_shot.list_examples(business_type="gladkaya", limit=10)
    matching_fs = next((fs for fs in fs_list if "ничего особенного" in fs["user_query"]), None)
    assert matching_fs is not None
    assert "[Контекст: Кира: Добрый день! Есть ли у вас аллергии или особенности кожи?]" in matching_fs["user_query"]
    assert matching_fs["user_query"].endswith("Клиент: ничего особенного")

    # Проверяем эндпоинт получения переписки сессии
    sess_res = client.get(f"/api/feedback/session/{session_id}/messages?business_type=gladkaya")
    assert sess_res.status_code == 200
    sess_json = sess_res.json()
    assert sess_json["status"] == "success"
    assert len(sess_json["messages"]) == 3


def test_dynamic_handover_rate_calculation(client):
    """Проверяет динамический расчет Handover Rate из реальной базы данных."""
    res = client.get("/api/quality/trends?business_type=gladkaya")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"

    summary = data["summary"]
    assert "current_handover_rate" in summary
    assert "all_time_handover_rate" in summary
    assert "current_handovers_count" in summary
    assert "current_total_dialogs" in summary

    # Handover rate должен быть в диапазоне [0, 100]
    assert 0.0 <= summary["current_handover_rate"] <= 100.0
    assert 0.0 <= summary["all_time_handover_rate"] <= 100.0
    assert summary["current_handovers_count"] <= summary["current_total_dialogs"]

    # Проверяем структуру недель
    for w in data["weeks"]:
        assert w["handovers_count"] <= w["total_dialogs"]
        expected_rate = round(w["handovers_count"] / w["total_dialogs"] * 100.0, 1) if w["total_dialogs"] > 0 else 0.0
        assert abs(w["handover_rate"] - expected_rate) <= 0.1




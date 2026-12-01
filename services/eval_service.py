import os
import json
import logging
import re
import threading
import time
import requests
from typing import Dict, Any, Optional

from core.pii_guard import redact_pii
from metrics import get_phoenix_client

logger = logging.getLogger(__name__)

_EVAL_SEMAPHORE = threading.Semaphore(4)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_URL = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1/chat/completions").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()

# ── PROMPT TEMPLATES FOR LLM-AS-A-JUDGE ──────────────────────────────────────

HALLUCINATION_JUDGE_PROMPT = """
Вы — беспристрастный эксперт-аудитор качества ИИ-ассистентов.
Ваша задача — оценить ответ ИИ на наличие галлюцинаций, выдуманных фактов или противоречий контексту из базы знаний и истории переписки.

[СПРАВОЧНЫЙ КОНТЕКСТ ИЗ БАЗЫ ЗНАНИЙ]:
{context}

[ИСТОРИЯ ДИАЛОГА (ПРЕДЫДУЩИЕ СООБЩЕНИЯ)]:
{history}

[ПОСЛЕДНЯЯ РЕПЛИКА КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

ПРАВИЛА ОЦЕНКИ:
1. Если ответ полностью основан на фактах из контекста/истории или вежливо сообщает, что ассистент не владеет такой информацией / отказывает в нерелевантной услуге — это PASS (score: 1.0, label: "grounded").
2. Если ответ содержит выдуманные факты, цены, несуществующие линейки брендов или ложные обещания — это FAIL (score: 0.0, label: "hallucinated").

Верните СТРОГО JSON-объект без лишнего текста и markdown:
{{"score": 1.0, "label": "grounded", "explanation": "Краткое и точное обоснование оценки"}}
"""

QA_CORRECTNESS_JUDGE_PROMPT = """
Вы — эксперт по оценке качества диалоговых агентов.
Оцените, насколько корректно, полно и по существу ассистент ответил на запрос клиента с учетом предоставленного контекста, правил и истории диалога.

[СПРАВОЧНЫЙ КОНТЕКСТ]:
{context}

[ИСТОРИЯ ДИАЛОГА (ПРЕДЫДУЩИЕ СООБЩЕНИЯ)]:
{history}

[ПОСЛЕДНЯЯ РЕПЛИКА КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

ПРАВИЛА ОЦЕНКИ:
1. Оценивайте реплику клиента СТРОГО В КОНТЕКСТЕ истории переписки (например, если ассистент ранее спросил об аллергиях/противопоказаниях, а клиент ответил "ничего особенного" или "нет", ассистент обязан трактовать это как ОТСУТСТВИЕ противопоказаний и переходить к записи).
2. Если ассистент предоставил клиенту точный, понятный и полезный ответ на его вопрос с учетом контекста — score: 1.0, label: "correct".
3. Если ответ частично верен, но упустил ключевое ограничение — score: 0.5, label: "partially_correct".
4. Если ответ не отвечает на вопрос, не понял контекст диалога, вводит в заблуждение или игнорирует запрос — score: 0.0, label: "incorrect".

Верните СТРОГО JSON-объект без лишнего текста:
{{"score": 1.0, "label": "correct", "explanation": "Краткое обоснование решения"}}
"""

STYLE_BREVITY_JUDGE_PROMPT = """
Вы — редактор стандартов клиентского сервиса в мессенджерах (стиль Т-Банка).
Оцените соблюдение правил общения:
1. Краткость (2-4 предложения, до 350-400 символов, без лекций и "простыней").
2. Правило "Answer First" (сначала дается прямой ответ/польза, а не вопрос на вопрос).
3. Правило "Максимум 1 уточняющий вопрос за раз" (запрещено задавать 2 или более вопросов одновременно).

[ИСТОРИЯ ДИАЛОГА]:
{history}

[ПОСЛЕДНЯЯ РЕПЛИКА КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

ПРАВИЛА ОЦЕНКИ:
1. Соблюдены все 3 правила — score: 1.0, label: "compliant".
2. Незначительное превышение объема или 2 вопроса — score: 0.5, label: "partially_compliant".
3. Слишком длинная простыня текста или анкетирование из нескольких вопросов — score: 0.0, label: "non_compliant".

Верните СТРОГО JSON-объект:
{{"score": 1.0, "label": "compliant", "explanation": "Краткое обоснование"}}
"""

COMBINED_JUDGE_PROMPT = """
Вы — беспристрастный эксперт-аудитор качества ИИ-ассистентов в мессенджерах (стиль Т-Банка).
Оцените ответ ассистента ОДНОВРЕМЕННО по 3 независимым критериям:

1. grounding (отсутствие галлюцинаций):
   - 1.0 (label: "grounded"): ответ основан на фактах из контекста/истории либо вежливо сообщает об отсутствии информации / отказывает в нерелевантной услуге.
   - 0.0 (label: "hallucinated"): выдуманные факты, цены, бренды или ложные обещания.

2. qa_correctness (полнота и точность ответа в контексте диалога):
   - 1.0 (label: "correct"): точный, понятный и полезный ответ с учетом истории диалога.
   - 0.5 (label: "partially_correct"): частично верен, но упущено важное ограничение.
   - 0.0 (label: "incorrect"): не отвечает на вопрос, игнорирует контекст или вводит в заблуждение.

3. style_and_brevity (стиль и краткость):
   - 1.0 (label: "compliant"): кратко (2-4 предложения, до 350-400 символов), принцип "Answer First", максимум 1 уточняющий вопрос за раз.
   - 0.5 (label: "partially_compliant"): небольшое превышение объема или 2 вопроса.
   - 0.0 (label: "non_compliant"): длинная простыня текста или анкетирование из нескольких вопросов.

[СПРАВОЧНЫЙ КОНТЕКСТ ИЗ БАЗЫ ЗНАНИЙ]:
{context}

[ИСТОРИЯ ДИАЛОГА (ПРЕДЫДУЩИЕ СООБЩЕНИЯ)]:
{history}

[ПОСЛЕДНЯЯ РЕПЛИКА КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

Верните СТРОГО один JSON-объект без markdown и лишнего текста:
{{
  "grounding": {{"score": 1.0, "label": "grounded", "explanation": "Краткое обоснование"}},
  "qa_correctness": {{"score": 1.0, "label": "correct", "explanation": "Краткое обоснование"}},
  "style_and_brevity": {{"score": 1.0, "label": "compliant", "explanation": "Краткое обоснование"}}
}}
"""


def _format_history(dialog_history: Optional[Any]) -> str:
    """Форматирует историю сообщений диалога с маскированием PII для передачи LLM-судье."""
    if not dialog_history:
        return "Диалог только начался (первая реплика)."
    if isinstance(dialog_history, str):
        return redact_pii(dialog_history.strip()) or "Диалог только начался."
    if isinstance(dialog_history, list):
        formatted = []
        for msg in dialog_history[-6:]:
            role = msg.get("role", "user")
            text = redact_pii(msg.get("text") or msg.get("content") or "")
            role_name = "Клиент" if role == "user" else "Кира"
            formatted.append(f"{role_name}: {text}")
        return "\n".join(formatted) if formatted else "Диалог только начался."
    return redact_pii(str(dialog_history))


def _extract_json_dict(text: str) -> Optional[Dict[str, Any]]:
    """Извлекает JSON-словарь из ответа LLM с очисткой markdown-обёртки."""
    cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    cleaned = re.sub(r"\n?```$", "", cleaned).strip()

    try:
        data = json.loads(cleaned, strict=False)
        if isinstance(data, dict):
            return data
    except Exception as e:
        logger.debug(f"[EvalService] Этап прямого парсинга JSON судьи пропущен: {e}")

    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        try:
            data = json.loads(match.group(0), strict=False)
            if isinstance(data, dict):
                return data
        except Exception as e:
            logger.debug(f"[EvalService] Этап парсинга JSON regex-блока пропущен: {e}")
    return None


def _parse_judge_response(text: str) -> Dict[str, Any]:
    """Устойчивый парсинг вердикта LLM-судьи с очисткой markdown и regex fallback."""
    if not text:
        return {"score": 0.5, "label": "judge_error", "explanation": "Пустой ответ судьи"}

    data = _extract_json_dict(text)
    if data and "score" in data:
        return {
            "score": float(data.get("score", 0.5)),
            "label": str(data.get("label", "unknown")),
            "explanation": str(data.get("explanation", ""))
        }

    # Регулярные выражения (Fallback при неэкранированных кавычках/переносах строки в explanation)
    score_match = re.search(r'"score"\s*:\s*([0-9.]+)', text)
    label_match = re.search(r'"label"\s*:\s*"([^"]+)"', text)
    exp_match = re.search(r'"explanation"\s*:\s*"([\s\S]*?)(?:"\s*\}|"$)', text)

    if score_match:
        try:
            score = float(score_match.group(1))
            label = label_match.group(1) if label_match else ("grounded" if score >= 0.8 else "failed")
            explanation = exp_match.group(1).replace("\n", " ").strip() if exp_match else "Оценка извлечена парсером"
            return {"score": score, "label": label, "explanation": explanation}
        except Exception as e:
            logger.debug(f"[EvalService] Этап regex-извлечения полей пропущен: {e}")

    return {"score": 0.5, "label": "judge_error", "explanation": f"Не удалось распарсить ответ судьи: {text[:80]}"}


def _parse_combined_judge_response(text: str) -> Dict[str, Dict[str, Any]]:
    """Парсит единый JSON-ответ судьи по трём метрикам."""
    metrics = ("grounding", "qa_correctness", "style_and_brevity")
    data = _extract_json_dict(text) if text else None
    if not data:
        fallback = _parse_judge_response(text)
        return {m: dict(fallback) for m in metrics}

    result: Dict[str, Dict[str, Any]] = {}
    for m in metrics:
        item = data.get(m)
        if item is None and m == "grounding":
            item = data.get("hallucination")
        if isinstance(item, dict) and "score" in item:
            result[m] = {
                "score": float(item.get("score", 0.5)),
                "label": str(item.get("label", "unknown")),
                "explanation": str(item.get("explanation", "")),
            }
        else:
            result[m] = {
                "score": 0.5,
                "label": "judge_error",
                "explanation": f"Метрика '{m}' отсутствует в ответе судьи",
            }
    return result


def _request_llm_judge_text(prompt: str) -> Optional[str]:
    """Выполняет HTTP-запрос к LLM-судье с ретраями и возвращает сырой текст ответа."""
    api_key = os.getenv("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY)
    if not api_key:
        logger.warning("DEEPSEEK_API_KEY отсутствует для вызова LLM Judge.")
        return None

    url = DEEPSEEK_API_URL
    if not url.endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 2500
    }

    # Повторные попытки при таймаутах или временных перегрузках api.aitunnel.ru
    for attempt in range(1, 4):
        try:
            time.sleep(0.3)  # Rate-limiting throttle
            r = requests.post(url, headers=headers, json=payload, timeout=35)
            if r.status_code == 200:
                res = r.json()
                choices = res.get("choices", [])
                if choices and "message" in choices[0]:
                    msg = choices[0]["message"]
                    raw_content = msg.get("content") or ""
                    # Если модель исчерпала лимит на reasoning, пробуем достать JSON из reasoning
                    if not raw_content and msg.get("reasoning"):
                        raw_content = msg.get("reasoning") or ""
                    text = raw_content.strip()
                    if text:
                        return text
                logger.warning(f"LLM Judge пустой ответ на попытке {attempt}: {res}")
            else:
                logger.warning(f"LLM Judge API error {r.status_code} (попытка {attempt}/3): {r.text}")
        except Exception as e:
            logger.warning(f"Ошибка при вызове LLM Judge (попытка {attempt}/3): {e}")
        time.sleep(1.0 * attempt)

    return ""


def _call_llm_judge(prompt: str) -> Dict[str, Any]:
    """Вспомогательная функция для вызова LLM-судьи с детерминированной температурой 0."""
    text = _request_llm_judge_text(prompt)
    if text is None:
        return {"score": 1.0, "label": "skipped", "explanation": "API key not configured"}
    if not text:
        return {"score": 0.5, "label": "judge_error", "explanation": "Ошибка сетевого запроса к LLM Judge после 3 попыток"}
    return _parse_judge_response(text)


def evaluate_hallucination(
    query: str,
    response: str,
    context: Optional[str] = None,
    dialog_history: Optional[Any] = None
) -> Dict[str, Any]:
    ctx = context if context else "База знаний не предоставила контекста (RAG вернул пустой результат)."
    hist = _format_history(dialog_history)
    prompt = HALLUCINATION_JUDGE_PROMPT.format(context=ctx, history=hist, query=query, response=response)
    return _call_llm_judge(prompt)


def evaluate_qa_correctness(
    query: str,
    response: str,
    context: Optional[str] = None,
    dialog_history: Optional[Any] = None
) -> Dict[str, Any]:
    ctx = context if context else "База знаний не предоставила контекста."
    hist = _format_history(dialog_history)
    prompt = QA_CORRECTNESS_JUDGE_PROMPT.format(context=ctx, history=hist, query=query, response=response)
    return _call_llm_judge(prompt)


def evaluate_style_and_brevity(
    query: str,
    response: str,
    dialog_history: Optional[Any] = None
) -> Dict[str, Any]:
    hist = _format_history(dialog_history)
    prompt = STYLE_BREVITY_JUDGE_PROMPT.format(history=hist, query=query, response=response)
    return _call_llm_judge(prompt)


def evaluate_all_metrics(
    query: str,
    response: str,
    context: Optional[str] = None,
    dialog_history: Optional[Any] = None,
) -> Dict[str, Dict[str, Any]]:
    """Оценивает ответ сразу по 3 критериям (hallucination, qa_correctness, style_and_brevity) за 1 запрос к LLM."""
    ctx = redact_pii(context) if context else "База знаний не предоставила контекста (RAG вернул пустой результат)."
    hist = _format_history(dialog_history)
    safe_query = redact_pii(query or "")
    safe_response = redact_pii(response or "")
    prompt = COMBINED_JUDGE_PROMPT.format(
        context=ctx,
        history=hist,
        query=safe_query,
        response=safe_response,
    )
    text = _request_llm_judge_text(prompt)
    if text is None:
        skipped = {"score": 1.0, "label": "skipped", "explanation": "API key not configured"}
        return {
            "grounding": dict(skipped),
            "qa_correctness": dict(skipped),
            "style_and_brevity": dict(skipped),
        }
    if not text:
        err = {"score": 0.5, "label": "judge_error", "explanation": "Ошибка сетевого запроса к LLM Judge после 3 попыток"}
        return {
            "grounding": dict(err),
            "qa_correctness": dict(err),
            "style_and_brevity": dict(err),
        }
    return _parse_combined_judge_response(text)


def log_evaluations_to_phoenix(span_id: str, evaluations: Dict[str, Dict[str, Any]]):
    """
    Отправляет аннотации (оценки) спана в Arize Phoenix через phoenix.client.Client.
    """
    if not span_id:
        return

    client = get_phoenix_client()
    if not client:
        logger.warning("Phoenix Client недоступен — аннотации эвалов не отправлены (span=%s)", span_id)
        return

    for eval_name, res in evaluations.items():
        try:
            label = str(res.get("label", ""))
            explanation = str(res.get("explanation", ""))
            raw_score = res.get("score")
            # Не отправляем числовой score при сбое судьи или пропуске, чтобы 0.5 не искажал среднее (μ) в Phoenix
            score: Optional[float] = (
                None if label in ("judge_error", "skipped") or raw_score is None else float(raw_score)
            )

            client.spans.add_span_annotation(
                span_id=span_id,
                annotation_name=eval_name,
                annotator_kind="LLM",
                score=score,
                label=label,
                explanation=explanation,
                sync=False
            )
            logger.info(f"Arize Phoenix Eval отправлен: span={span_id}, {eval_name}={score} ({label})")
        except Exception as e:
            logger.error(f"Ошибка при отправке аннотации '{eval_name}' в Phoenix: {e}")


def run_online_evals_sync(
    span_id: str,
    query: str,
    response: str,
    context: Optional[str] = None,
    dialog_history: Optional[Any] = None
):
    """
    Выполняет комплексную мульти-тёрн оценку ответа за 1 вызов LLM-судьи
    и регистрирует результаты в Arize Phoenix.
    Запускается в фоне, ограничивая параллелизм через _EVAL_SEMAPHORE.
    """
    if not span_id or not (query or "").strip() or not (response or "").strip():
        return

    try:
        with _EVAL_SEMAPHORE:
            evals_map = evaluate_all_metrics(
                query=query,
                response=response,
                context=context,
                dialog_history=dialog_history,
            )

        eval_grounding = evals_map["grounding"]
        eval_qa = evals_map["qa_correctness"]
        eval_style = evals_map["style_and_brevity"]

        logger.info(
            "[EvalService] Judge verdicts for span=%s: grounding=%s (%s), qa_correctness=%s (%s), style_and_brevity=%s (%s)",
            span_id,
            eval_grounding.get("score"), eval_grounding.get("label"),
            eval_qa.get("score"), eval_qa.get("label"),
            eval_style.get("score"), eval_style.get("label"),
        )

        log_evaluations_to_phoenix(span_id, evals_map)
    except Exception as e:
        logger.error(f"Ошибка в run_online_evals_sync: {e}", exc_info=True)

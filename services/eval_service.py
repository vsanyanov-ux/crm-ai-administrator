import os
import json
import logging
import re
import requests
from typing import Dict, Any, Optional

from metrics import get_phoenix_client

logger = logging.getLogger(__name__)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_URL = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1/chat/completions").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()

# ── PROMPT TEMPLATES FOR LLM-AS-A-JUDGE ──────────────────────────────────────

HALLUCINATION_JUDGE_PROMPT = """
Вы — беспристрастный эксперт-аудитор качества ИИ-ассистентов.
Ваша задача — оценить ответ ИИ на наличие галлюцинаций, выдуманных фактов или противоречий контексту из базы знаний.

[СПРАВОЧНЫЙ КОНТЕКСТ ИЗ БАЗЫ ЗНАНИЙ]:
{context}

[ВОПРОС КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

ПРАВИЛА ОЦЕНКИ:
1. Если ответ полностью основан на фактах из контекста или вежливо сообщает, что ассистент не владеет такой информацией / отказывает в нерелевантной услуге — это PASS (score: 1.0, label: "grounded").
2. Если ответ содержит выдуманные факты, цены, несуществующие линейки брендов (например, средства для волос у Sesderma/Bioderma/AIVA) или ложные обещания — это FAIL (score: 0.0, label: "hallucinated").

Верните СТРОГО JSON-объект без лишнего текста и markdown:
{{"score": 1.0, "label": "grounded", "explanation": "Краткое и точное обоснование оценки"}}
"""

QA_CORRECTNESS_JUDGE_PROMPT = """
Вы — эксперт по оценке качества диалоговых агентов.
Оцените, насколько корректно, полно и по существу ассистент ответил на запрос клиента с учетом предоставленного контекста и правил.

[СПРАВОЧНЫЙ КОНТЕКСТ]:
{context}

[ВОПРОС КЛИЕНТА]:
{query}

[ОТВЕТ АССИСТЕНТА]:
{response}

ПРАВИЛА ОЦЕНКИ:
1. Если ассистент предоставил клиенту точный, понятный и полезный ответ на его вопрос — score: 1.0, label: "correct".
2. Если ответ частично верен, но упустил ключевое ограничение — score: 0.5, label: "partially_correct".
3. Если ответ не отвечает на вопрос, вводит в заблуждение или игнорирует запрос — score: 0.0, label: "incorrect".

Верните СТРОГО JSON-объект без лишнего текста:
{{"score": 1.0, "label": "correct", "explanation": "Краткое обоснование решения"}}
"""

STYLE_BREVITY_JUDGE_PROMPT = """
Вы — редактор стандартов клиентского сервиса в мессенджерах (стиль Т-Банка).
Оцените соблюдение правил общения:
1. Краткость (2-4 предложения, до 350-400 символов, без лекций и "простыней").
2. Правило "Answer First" (сначала дается прямой ответ/польза, а не вопрос на вопрос).
3. Правило "Максимум 1 уточняющий вопрос за раз" (запрещено задавать 2 или более вопросов одновременно).

[ВОПРОС КЛИЕНТА]:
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


def _call_llm_judge(prompt: str) -> Dict[str, Any]:
    """Вспомогательная функция для вызова LLM-судьи с детерминированной температурой 0."""
    api_key = os.getenv("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY)
    if not api_key:
        logger.warning("DEEPSEEK_API_KEY отсутствует для вызова LLM Judge.")
        return {"score": 1.0, "label": "skipped", "explanation": "API key not configured"}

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
        "max_tokens": 500
    }

    try:
        r = requests.post(url, headers=headers, json=payload, timeout=20)
        if r.status_code == 200:
            res = r.json()
            text = res["choices"][0]["message"]["content"].strip()
            # Очистка от markdown блоков json
            text = re.sub(r"^```[a-zA-Z]*", "", text).strip()
            text = re.sub(r"```$", "", text).strip()
            return json.loads(text)
        else:
            logger.error(f"LLM Judge API error {r.status_code}: {r.text}")
    except Exception as e:
        logger.error(f"Ошибка при вызове LLM Judge: {e}")

    return {"score": 0.5, "label": "judge_error", "explanation": "Не удалось распарсить ответ судьи"}


def evaluate_hallucination(query: str, response: str, context: Optional[str] = None) -> Dict[str, Any]:
    ctx = context if context else "База знаний не предоставила контекста (RAG вернул пустой результат)."
    prompt = HALLUCINATION_JUDGE_PROMPT.format(context=ctx, query=query, response=response)
    return _call_llm_judge(prompt)


def evaluate_qa_correctness(query: str, response: str, context: Optional[str] = None) -> Dict[str, Any]:
    ctx = context if context else "База знаний не предоставила контекста."
    prompt = QA_CORRECTNESS_JUDGE_PROMPT.format(context=ctx, query=query, response=response)
    return _call_llm_judge(prompt)


def evaluate_style_and_brevity(query: str, response: str) -> Dict[str, Any]:
    prompt = STYLE_BREVITY_JUDGE_PROMPT.format(query=query, response=response)
    return _call_llm_judge(prompt)


def log_evaluations_to_phoenix(span_id: str, evaluations: Dict[str, Dict[str, Any]]):
    """
    Отправляет аннотации (оценки) спана в Arize Phoenix через phoenix.client.Client.
    """
    if not span_id:
        return

    client = get_phoenix_client()
    if not client:
        logger.debug("Phoenix Client недоступен, пропуск отправки аннотаций.")
        return

    for eval_name, res in evaluations.items():
        try:
            score = float(res.get("score", 0.0))
            label = str(res.get("label", ""))
            explanation = str(res.get("explanation", ""))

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


def run_online_evals_sync(span_id: str, query: str, response: str, context: Optional[str] = None):
    """
    Выполняет комплексную оценку ответа и регистрирует результаты в Arize Phoenix.
    Запускается в фоне (FastAPI BackgroundTasks), не задерживая ответ клиенту.
    """
    try:
        eval_hallucination = evaluate_hallucination(query, response, context)
        eval_qa = evaluate_qa_correctness(query, response, context)
        eval_style = evaluate_style_and_brevity(query, response)

        evals_map = {
            "hallucination": eval_hallucination,
            "qa_correctness": eval_qa,
            "style_and_brevity": eval_style
        }

        log_evaluations_to_phoenix(span_id, evals_map)
    except Exception as e:
        logger.error(f"Ошибка в run_online_evals_sync: {e}")

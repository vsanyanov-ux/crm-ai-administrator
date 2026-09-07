import os
import sys
import json
import time
from typing import List, Dict, Any

# Ensure UTF-8 console output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv
load_dotenv()

from opentelemetry import trace as otel_trace
from openinference.semconv.trace import SpanAttributes, OpenInferenceMimeTypeValues

import metrics
from rag_search import get_kb_context, search_kb
from llm import call_llm, clean_response_text
from services.eval_service import (
    evaluate_hallucination,
    evaluate_qa_correctness,
    evaluate_style_and_brevity,
    log_evaluations_to_phoenix
)

# Test cases for Phoenix evaluation run
from eval_test_suite_gladkaya import TEST_SCENARIOS_GLADKAYA

def run_phoenix_dataset_eval(limit: int = 10):
    print("=" * 80, flush=True)
    print("🚀 RUNNING ARIZE PHOENIX EVALUATIONS & LOGGING ANNOTATIONS", flush=True)
    print(f"Project: {os.getenv('PHOENIX_PROJECT_NAME', 'Reactivator')} | Base URL: {os.getenv('PHOENIX_BASE_URL')}", flush=True)
    print("=" * 80, flush=True)

    tracer = metrics.get_tracer()
    scenarios_to_run = TEST_SCENARIOS_GLADKAYA[:limit]

    results = []

    for idx, tc in enumerate(scenarios_to_run, 1):
        print(f"\n[{idx}/{len(scenarios_to_run)}] Evaluating {tc['id']}: {tc['title']}...", flush=True)

        query = tc["query"]
        b_type = tc["business_type"]

        # 1. RAG Retrieval
        kb_context = get_kb_context(query, b_type, top_n=4)

        # 2. Trace Span Generation in Phoenix
        span_id_hex = None
        response_text = ""

        if tracer:
            with tracer.start_as_current_span(
                f"eval-{tc['id']}",
                kind=otel_trace.SpanKind.SERVER
            ) as span:
                span_ctx = span.get_span_context()
                span_id_hex = format(span_ctx.span_id, "016x")

                span.set_attribute(SpanAttributes.INPUT_VALUE, query)
                span.set_attribute(SpanAttributes.INPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                span.set_attribute("eval.scenario_id", tc["id"])
                span.set_attribute("eval.category", tc["category"])
                span.set_attribute("metadata.business_type", b_type)

                history = [{"role": "user", "text": query}]
                raw_response = call_llm(
                    api_key=os.getenv("YANDEX_API_KEY", ""),
                    folder_id=os.getenv("YANDEX_FOLDER_ID", ""),
                    history=history,
                    business_type=b_type,
                    session_id=f"phoenix_eval_{tc['id']}",
                    additional_context=kb_context
                )
                response_text = clean_response_text(str(raw_response))

                span.set_attribute(SpanAttributes.OUTPUT_VALUE, response_text)
                span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, OpenInferenceMimeTypeValues.TEXT.value)
                span.set_status(otel_trace.StatusCode.OK)
        else:
            history = [{"role": "user", "text": query}]
            raw_response = call_llm(
                api_key=os.getenv("YANDEX_API_KEY", ""),
                folder_id=os.getenv("YANDEX_FOLDER_ID", ""),
                history=history,
                business_type=b_type,
                session_id=f"phoenix_eval_{tc['id']}",
                additional_context=kb_context
            )
            response_text = clean_response_text(str(raw_response))

        print(f"      Agent: {response_text[:90]}...", flush=True)

        # 3. Run LLM-as-a-Judge Evaluators
        eval_hallucination = evaluate_hallucination(query, response_text, kb_context)
        eval_qa = evaluate_qa_correctness(query, response_text, kb_context)
        eval_style = evaluate_style_and_brevity(query, response_text)

        evals_map = {
            "hallucination": eval_hallucination,
            "qa_correctness": eval_qa,
            "style_and_brevity": eval_style
        }

        print(f"      Judge Verdicts:", flush=True)
        print(f"        - Hallucination     : score={eval_hallucination['score']} ({eval_hallucination['label']}) | {eval_hallucination.get('explanation', '')[:60]}...", flush=True)
        print(f"        - QA Correctness    : score={eval_qa['score']} ({eval_qa['label']}) | {eval_qa.get('explanation', '')[:60]}...", flush=True)
        print(f"        - Style & Brevity   : score={eval_style['score']} ({eval_style['label']}) | {eval_style.get('explanation', '')[:60]}...", flush=True)

        # 4. Attach Span Annotations in Arize Phoenix
        if span_id_hex:
            log_evaluations_to_phoenix(span_id_hex, evals_map)

        passed = (
            eval_hallucination.get("score", 0.0) >= 0.8 and
            eval_qa.get("score", 0.0) >= 0.7 and
            eval_style.get("score", 0.0) >= 0.5
        )

        results.append({
            "scenario": tc,
            "span_id": span_id_hex,
            "response": response_text,
            "evals": evals_map,
            "passed": passed
        })

    total_count = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    accuracy_pct = round((passed_count / total_count * 100.0), 2) if total_count > 0 else 100.0

    # Сохраняем результаты для Маховика качества (GET /api/quality/trends)
    eval_file_path = Path(__file__).resolve().parent / "eval_results_gladkaya.json"
    try:
        saved_data = {
            "agent": "gladkaya",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_cases": total_count,
            "passed_cases": passed_count,
            "accuracy_pct": accuracy_pct,
            "results": [
                {
                    "test_case": r["scenario"],
                    "actual_response": r["response"],
                    "passed": r["passed"],
                    "evals": r["evals"],
                    "phoenix_span_id": r["span_id"]
                }
                for r in results
            ]
        }
        with open(eval_file_path, "w", encoding="utf-8") as f:
            json.dump(saved_data, f, ensure_ascii=False, indent=2)
        print(f"\n💾 Результаты сохранены в Маховик качества: {eval_file_path} (Pass rate: {accuracy_pct}%)", flush=True)
    except Exception as e:
        print(f"\n⚠️ Не удалось сохранить {eval_file_path}: {e}", flush=True)

    print("\n" + "=" * 80, flush=True)
    print("🎯 PHOENIX EVALUATION COMPLETED", flush=True)
    print(f"Total Scenarios Evaluated: {total_count} | Passed: {passed_count} ({accuracy_pct}%)")
    print(f"Annotated Spans: {len(results)}")
    print(f"View live in Phoenix Dashboard: https://app.phoenix.arize.com/s/v-s-anyanov/projects/UHJvamVjdDoz/spans")
    print("=" * 80, flush=True)

    return results

if __name__ == "__main__":
    run_phoenix_dataset_eval(limit=5)

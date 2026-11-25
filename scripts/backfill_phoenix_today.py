import sqlite3
import datetime
import os
import sys
from phoenix.otel import register
from opentelemetry import trace
from openinference.semconv.trace import SpanAttributes, OpenInferenceSpanKindValues

def backfill():
    endpoint = "http://phoenix:6006/v1/traces"
    project_name = os.getenv("PHOENIX_PROJECT_NAME", "Reactivator")
    api_key = os.getenv("PHOENIX_ADMIN_SECRET") or os.getenv("PHOENIX_API_KEY")

    tp = register(
        endpoint=endpoint,
        project_name=project_name,
        api_key=api_key,
        batch=False,
        verbose=False,
    )
    tracer = tp.get_tracer(project_name)

    total_exported = 0
    for db_name in ["/app/test.db", "/app/gladkaya.db"]:
        if not os.path.exists(db_name):
            continue
        conn = sqlite3.connect(db_name)
        cur = conn.cursor()
        cur.execute("""
            SELECT id, session_id, role, text, channel, business_type, created_at 
            FROM dialog_logs 
            WHERE created_at LIKE '2026-11-25%' 
            ORDER BY id ASC
        """)
        rows = cur.fetchall()
        print(f"[{db_name}] Found {len(rows)} messages from today")

        current_user_msg = None
        current_session = None
        current_user_time = None
        turns = []

        for r in rows:
            msg_id, session_id, role, text, channel, b_type, created_at = r
            if role == "user":
                current_user_msg = text
                current_session = session_id
                current_user_time = created_at
            elif role == "assistant":
                turns.append({
                    "user_message": current_user_msg or "",
                    "bot_response": text,
                    "session_id": session_id,
                    "created_at": current_user_time or created_at,
                    "end_time": created_at,
                    "channel": channel or "maxbot",
                    "business_type": b_type or ("test" if "test" in db_name else "gladkaya"),
                })
                current_user_msg = None

        print(f"[{db_name}] Paired {len(turns)} dialog turns")
        for t in turns:
            try:
                dt_start = datetime.datetime.fromisoformat(t["created_at"])
                start_ns = int(dt_start.timestamp() * 1e9)
            except Exception:
                start_ns = None

            try:
                dt_end = datetime.datetime.fromisoformat(t["end_time"])
                end_ns = int(dt_end.timestamp() * 1e9)
            except Exception:
                end_ns = start_ns + int(3e9) if start_ns else None

            span = tracer.start_span(
                name=f"{t['channel']}-webhook",
                start_time=start_ns,
            )
            span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, OpenInferenceSpanKindValues.CHAIN.value)
            span.set_attribute(SpanAttributes.INPUT_VALUE, t["user_message"])
            span.set_attribute(SpanAttributes.OUTPUT_VALUE, t["bot_response"])
            span.set_attribute(SpanAttributes.SESSION_ID, t["session_id"])
            span.set_attribute("metadata.business_type", t["business_type"])
            span.set_attribute("metadata.channel", t["channel"])
            span.end(end_time=end_ns)
            total_exported += 1

    tp.force_flush()
    print(f"Successfully backfilled {total_exported} turns to Phoenix project '{project_name}'!")

if __name__ == "__main__":
    backfill()

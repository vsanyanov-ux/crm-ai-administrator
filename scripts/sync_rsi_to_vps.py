#!/usr/bin/env python3
"""
Sync RSI prompt iterations and backup files from local repository to VPS.
========================================================================
Transfers version history from local SQLite (gladkaya.db, forma.db, it_school.db)
to the remote VPS SQLite database without touching any other tables
(clients, bookings, orders, telephony, etc. are completely untouched).
"""

import os
import sys
import sqlite3
import subprocess
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VPS_HOST = os.getenv("VPS_HOST", "156-67-63-13.nip.io")
VPS_USER = os.getenv("VPS_USER", "root")
VPS_DIR = os.getenv("VPS_DIR", "/app/crm-backend")

SSH_CMD = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", f"{VPS_USER}@{VPS_HOST}"]


def escape_sql(val):
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val).replace("'", "''")
    return f"'{s}'"


def sync_db_iterations(db_name: str):
    db_path = PROJECT_ROOT / db_name
    if not db_path.exists():
        print(f"ℹ️ Файл {db_name} не найден локально.")
        return

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM rsi_iterations ORDER BY id ASC").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()

    if not rows:
        print(f"ℹ️ В локальной базе {db_name} нет записей rsi_iterations.")
        return

    print(f"\n🔄 Синхронизация {len(rows)} итераций из {db_name} на VPS...")

    sql_statements = [
        "BEGIN TRANSACTION;",
        """CREATE TABLE IF NOT EXISTS rsi_iterations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_type TEXT NOT NULL,
            iteration_number INTEGER DEFAULT 1,
            status TEXT DEFAULT 'pending',
            baseline_score REAL DEFAULT 0.0,
            candidate_score REAL DEFAULT 0.0,
            regressions_count INTEGER DEFAULT 0,
            hypothesis TEXT DEFAULT '',
            mutation_summary TEXT DEFAULT '',
            prompt_diff TEXT DEFAULT '',
            previous_prompt_path TEXT DEFAULT '',
            active_prompt_path TEXT DEFAULT '',
            eval_results_json TEXT DEFAULT '{}',
            tenant_id INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );"""
    ]

    for r in rows:
        prev_path = r["previous_prompt_path"] or ""
        if prev_path:
            prev_path = f"{VPS_DIR}/prompts/history/{Path(prev_path).name}"
        act_path = r["active_prompt_path"] or ""
        if act_path:
            act_path = f"{VPS_DIR}/prompts/{Path(act_path).name}"

        stmt = f"""INSERT OR REPLACE INTO rsi_iterations (
            id, business_type, iteration_number, status, baseline_score,
            candidate_score, regressions_count, hypothesis, mutation_summary,
            prompt_diff, previous_prompt_path, active_prompt_path,
            eval_results_json, tenant_id, created_at
        ) VALUES (
            {escape_sql(r['id'])}, {escape_sql(r['business_type'])}, {escape_sql(r['iteration_number'])},
            {escape_sql(r['status'])}, {escape_sql(r['baseline_score'])}, {escape_sql(r['candidate_score'])},
            {escape_sql(r['regressions_count'])}, {escape_sql(r['hypothesis'])}, {escape_sql(r['mutation_summary'])},
            {escape_sql(r['prompt_diff'])}, {escape_sql(prev_path)}, {escape_sql(act_path)},
            {escape_sql(r['eval_results_json'])}, {escape_sql(r['tenant_id'])}, {escape_sql(r['created_at'])}
        );"""
        sql_statements.append(stmt)

    sql_statements.append("COMMIT;")
    sql_script = "\n".join(sql_statements)

    remote_db = f"{VPS_DIR}/{db_name}"
    # Параметризованный вызов без shell=True — защита от shell-инъекции через remote_db
    cmd = SSH_CMD + ["sqlite3", remote_db]

    p = subprocess.run(cmd, input=sql_script, capture_output=True, text=True, encoding="utf-8")
    if p.returncode == 0:
        # Check count on VPS
        check_p = subprocess.run(SSH_CMD + ["sqlite3", remote_db, "SELECT count(*) FROM rsi_iterations;"], capture_output=True, text=True, encoding="utf-8")
        total = check_p.stdout.strip()
        print(f"  ✅ {db_name}: Успешно синхронизировано {len(rows)} итераций. Всего в БД на VPS: {total}")
    else:
        print(f"  ❌ Ошибка выполнения SQL на VPS: {p.stderr.strip()}")


def main():
    print("=" * 60)
    print("🚀 СИНХРОНИЗАЦИЯ ИСТОРИИ ВЕРСИЙ RSI НА VPS")
    print(f"Хост: {VPS_USER}@{VPS_HOST}:{VPS_DIR}")
    print("=" * 60)

    sync_db_iterations("gladkaya.db")
    sync_db_iterations("forma.db")
    sync_db_iterations("it_school.db")

    print("\n🎉 Готово! Проверьте вкладку «Версии & 1-Click Rollback» в CRM.")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""
Идемпотентная инициализация изолированной БД test.db для тестового ЛК
(логин/пароль: test / test2026, личный MAX + отдельный Telegram-бот).
"""

import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.db.store import ensure_test_tenant_user, get_store
from core.db.repositories.regulations import DEFAULT_REGULATIONS_SEEDS


def init_test_tenant() -> dict:
    user_id = ensure_test_tenant_user()
    test_store = get_store("test")

    existing_regs = test_store.regulations.list_regulations("test")
    if not existing_regs:
        for seed in DEFAULT_REGULATIONS_SEEDS:
            if seed.get("business_type") == "test":
                test_store.regulations.create_regulation(
                    business_type="test",
                    category=seed.get("category", "critical"),
                    title=seed["title"],
                    rule_text=seed["rule_text"],
                    severity=seed.get("severity", "warning"),
                    is_active=int(seed.get("is_active", 1)),
                )
        existing_regs = test_store.regulations.list_regulations("test")

    current_chat_ids = (test_store.get_setting("telegram_admin_chat_ids", "") or "").strip()
    if not current_chat_ids:
        test_store.set_setting("telegram_admin_chat_ids", "504826449")

    with test_store.db.connect() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]

    clients = test_store.get_all_clients()
    db_path = getattr(getattr(test_store, "db", None), "db_path", "test.db")

    summary = {
        "db_path": os.path.abspath(str(db_path)),
        "journal_mode": str(journal_mode),
        "user_id": int(user_id),
        "regulations_count": len(existing_regs),
        "clients_count": len(clients),
    }
    return summary


if __name__ == "__main__":
    info = init_test_tenant()
    print(
        f"[init_test_tenant] db={info['db_path']} journal={info['journal_mode']} "
        f"user_id={info['user_id']} regulations={info['regulations_count']} "
        f"clients={info['clients_count']}"
    )

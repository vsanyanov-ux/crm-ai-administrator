#!/usr/bin/env python3
"""
Скрипт применения Alembic миграций ко всем tenant-базам AIDA Platform.

Использование:
    python scripts/upgrade_dbs.py              # применить ко всем найденным tenant-базам
    python scripts/upgrade_dbs.py crm.db       # применить только к указанной базе
    python scripts/upgrade_dbs.py --list       # показать найденные базы без миграции

Исключаются: backups/, deploy_staging/, whatsapp_bridge/, __pycache__
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

logger = logging.getLogger("upgrade_dbs")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"

# Директории, которые игнорируем при поиске tenant-баз
EXCLUDE_DIRS = {"backups", "deploy_staging", "whatsapp_bridge", "__pycache__", ".git"}

# Базы, которые не являются tenant-базами (системные, кэш и т.п.)
EXCLUDE_DB_NAMES = {"cache.db", "first_party_sets.db", "heavy_ad_intervention_opt_out.db"}


def find_tenant_dbs(limit_to: str | None = None) -> List[Path]:
    """Находит все tenant-базы .db в проекте, исключая бэкапы и системные файлы."""
    found: list[Path] = []
    for db_path in PROJECT_ROOT.rglob("*.db"):
        # Проверяем исключённые директории
        parts = db_path.relative_to(PROJECT_ROOT).parts
        if any(part in EXCLUDE_DIRS for part in parts):
            continue
        # Исключаем системные базы
        if db_path.name in EXCLUDE_DB_NAMES:
            continue
        # Если указан конкретный файл — ищем только его
        if limit_to and db_path.name != limit_to:
            continue
        found.append(db_path)
    return sorted(found)


def backup_db(db_path: Path) -> Path | None:
    """Создаёт резервную копию базы перед миграцией. Возвращает путь к бэкапу или None."""
    backup_path = db_path.with_suffix(db_path.suffix + ".alembic_backup")
    try:
        shutil.copy2(db_path, backup_path)
        logger.info("Бэкап создан: %s", backup_path)
        return backup_path
    except Exception as exc:
        logger.error("Не удалось создать бэкап %s: %s", db_path, exc)
        return None


def run_migration(db_path: Path) -> bool:
    """Запускает alembic upgrade head для указанной базы данных."""
    db_url = f"sqlite:///{db_path}"
    env = os.environ.copy()
    env["ALEMBIC_DB_URL"] = db_url

    logger.info("Применяю миграцию к %s ...", db_path)

    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            logger.info("✅ Миграция успешна: %s", db_path)
            if result.stdout.strip():
                logger.debug(result.stdout.strip())
            return True
        else:
            logger.error("❌ Миграция не удалась: %s", db_path)
            if result.stdout.strip():
                logger.error("STDOUT: %s", result.stdout.strip())
            if result.stderr.strip():
                logger.error("STDERR: %s", result.stderr.strip())
            return False
    except Exception as exc:
        logger.error("❌ Исключение при миграции %s: %s", db_path, exc)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Применение Alembic миграций к tenant-базам")
    parser.add_argument(
        "db_name",
        nargs="?",
        help="Имя конкретной базы для миграции (например, crm.db). Если не указано — все.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Показать найденные базы без применения миграций",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Не создавать резервные копии перед миграцией",
    )
    args = parser.parse_args()

    dbs = find_tenant_dbs(limit_to=args.db_name)

    if not dbs:
        logger.warning("Не найдено подходящих tenant-баз .db")
        sys.exit(1)

    logger.info("Найдено tenant-баз: %d", len(dbs))
    for db in dbs:
        logger.info("  - %s", db.relative_to(PROJECT_ROOT))

    if args.list:
        return

    if not args.no_backup:
        confirm = input("\nСоздать бэкапы перед миграцией? (y/N): ").strip().lower()
        if confirm not in ("y", "yes", "да"):
            logger.warning("Бэкапы пропущены пользователем")

    success_count = 0
    fail_count = 0

    for db_path in dbs:
        if not args.no_backup:
            backup_db(db_path)

        if run_migration(db_path):
            success_count += 1
        else:
            fail_count += 1

    logger.info(
        "Итого: %d успешно, %d ошибок из %d",
        success_count,
        fail_count,
        len(dbs),
    )

    if fail_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
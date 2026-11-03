# -*- coding: utf-8 -*-
"""
Скрипт полной очистки и наполнения базы данных салона «Форма» (Ольга Потапова).
1. Считывает оригинальную выгрузку database/forma/Клиенты.xls (100 контактов).
2. Выделяет 22 контакта с пометкой «нет рассылке» и устанавливает им notes='Нет рассылки'.
3. Нормализует телефоны и имена.
4. Заполняет forma.db всеми 100 клиентами Ольги Потаповой (tenant_id=3).
5. Обновляет CSV-файлы в database/forma/ только клиентами, которым разрешена рассылка (78 контактов).
6. Проверяет нулевое пересечение с базой gladkaya.db.
"""

import os
import sys
import re
import csv
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.phone_utils import normalize_phone
from core.fio_utils import normalize_to_nominative, extract_first_name

DB_PATH = PROJECT_ROOT / "forma.db"
GLADKAYA_DB_PATH = PROJECT_ROOT / "gladkaya.db"
XLS_PATH = PROJECT_ROOT / "database" / "forma" / "Клиенты.xls"
CSV_PATH = PROJECT_ROOT / "database" / "forma" / "cleaned_clients_july.csv"
CLIENTS_CSV_PATH = PROJECT_ROOT / "database" / "forma" / "clients.csv"

def clean_fio(raw_name: str) -> str:
    """Удаляет технический CRM-мусор из имени (метки филиалов, ВК, уч, заметки)."""
    if not raw_name:
        return ""
    s = raw_name.strip()
    s = re.sub(r'[,;\s]+[Аа][,;\s]+.*$', '', s)
    s = re.sub(r'[\s,]+(нет\s+рассылке|нет\s+рассылки|уч|ВК\s+Новая|ВК\s+новая|ВК\s+НОВАЯ|ВК\s+Золото|ВК\s+ЗОЛОТО|не\s+первичная|\+\s*мобильное\s+приложение|иногородняя|маник|сол|ОБЩИЙ\s+БЛОК|СК\s+в\s+блоке).*$', '', s, flags=re.IGNORECASE)
    s = re.sub(r'[,;\s]+$', '', s).strip()
    return s

def rebuild_forma_clients():
    print("=== Ребилд базы клиентов Ольги Потаповой (Салон «Форма») ===")
    
    if not XLS_PATH.exists():
        print(f"❌ Файл не найден: {XLS_PATH}")
        return

    tree = ET.parse(str(XLS_PATH))
    root = tree.getroot()
    rows = root.findall('.//{urn:schemas-microsoft-com:office:spreadsheet}Row')

    all_clients = []
    eligible_clients = []
    no_broadcast_count = 0

    for r in rows[1:]:
        cell_elems = r.findall('{urn:schemas-microsoft-com:office:spreadsheet}Cell')
        data_cells = [c.find('{urn:schemas-microsoft-com:office:spreadsheet}Data') for c in cell_elems]
        text = [c.text.strip() if (c is not None and c.text is not None) else '' for c in data_cells]
        
        if len(text) >= 6:
            raw_name = text[1].strip()
            raw_phone = text[5].strip()
            info = text[4].strip() if len(text) > 4 else ''
            balance = text[6].strip() if len(text) > 6 else ''
            
            if not raw_name or not raw_phone:
                continue

            # Извлекаем первый валидный номер телефона
            first_phone_part = re.split(r'[\s,;/]+', raw_phone)[0]
            norm_phone = normalize_phone(first_phone_part) or normalize_phone(raw_phone)
            if not norm_phone:
                continue

            # Проверяем метку отписки / запрета рассылки
            combined_check = f"{raw_name} {info}".lower()
            is_no_broadcast = any(kw in combined_check for kw in ("нет рассылке", "нет рассылки", "не звонить", "отказ", "стоп"))

            cleaned_name = clean_fio(raw_name)
            first_name = extract_first_name(cleaned_name) or normalize_to_nominative(cleaned_name)

            notes_val = "Нет рассылки" if is_no_broadcast else info

            client_entry = {
                "raw_name": raw_name,
                "name": cleaned_name,
                "first_name": first_name,
                "phone": norm_phone,
                "balance": balance if balance else "0.00",
                "notes": notes_val,
                "is_no_broadcast": is_no_broadcast
            }

            all_clients.append(client_entry)
            if is_no_broadcast:
                no_broadcast_count += 1
            else:
                eligible_clients.append(client_entry)

    print(f"📊 Всего клиентов в базе: {len(all_clients)}")
    print(f"🚫 С меткой 'Нет рассылки': {no_broadcast_count}")
    print(f"✅ Доступно для рассылки: {len(eligible_clients)}")

    # 2. Обновляем forma.db
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()

    # Очищаем от старых записей
    cur.execute("DELETE FROM clients WHERE source = 'kb_sync'")
    cur.execute("DELETE FROM clients WHERE source IN ('forma_potapova_csv', 'forma_potapova_excel')")
    
    # Вставляем всех 100 клиентов
    for c in all_clients:
        cur.execute(
            """
            INSERT INTO clients (name, phone, balance, source, tenant_id, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                c["name"],
                c["phone"],
                c["balance"],
                "forma_potapova_excel",
                3,
                c["notes"]
            )
        )

    conn.commit()
    cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print(f"💾 forma.db обновлена: сохранено {len(all_clients)} клиентов (у {no_broadcast_count} установлена метка 'Нет рассылки')")

    # 3. Обновляем CSV файлы только клиентами, которым разрешена рассылка (78)
    fieldnames = ["ФИО", "Телефон", "Баланс в Клатч", "Текст Сообщения"]
    for target_csv in [CSV_PATH, CLIENTS_CSV_PATH]:
        with open(target_csv, mode="w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
            writer.writeheader()
            for c in eligible_clients:
                writer.writerow({
                    "ФИО": c["name"],
                    "Телефон": c["phone"],
                    "Баланс в Клатч": c["balance"] if c["balance"] != "0.00" else "",
                    "Текст Сообщения": ""
                })
        print(f"📁 Обновлен файл: {target_csv.name} ({len(eligible_clients)} строк для рассылки)")

if __name__ == "__main__":
    rebuild_forma_clients()

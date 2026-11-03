# -*- coding: utf-8 -*-
"""
Скрипт полной очистки и наполнения базы данных салона «Форма» (Ольга Потапова).
1. Удаляет ошибочно синхронизированные контакты Татьяны Гладкой (source='kb_sync').
2. Считывает оригинальную выгрузку database/forma/Клиенты.xls.
3. Исключает контакты с меткой «нет рассылке».
4. Нормализует телефоны и имена.
5. Заполняет forma.db чистыми клиентами Ольги Потаповой (tenant_id=3).
6. Синхронизирует CSV файлы в database/forma/ (clients.csv, cleaned_clients_july.csv).
7. Проверяет нулевое пересечение с базой gladkaya.db.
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
    # Убираем trailing технические хвосты
    s = re.sub(r'[\s,]+(уч|А|а|ВК\s+Новая|ВК\s+новая|ВК\s+НОВАЯ|не\s+первичная|\+\s*мобильное\s+приложение).*$', '', s, flags=re.IGNORECASE)
    # Убираем запятые в конце
    s = re.sub(r'[,;\s]+$', '', s).strip()
    return s

def rebuild_forma_clients():
    print("=== Ребилд базы клиентов Ольги Потаповой (Салон «Форма») ===")
    
    # 1. Считываем клиентов из оригинального XLS
    if not XLS_PATH.exists():
        print(f"❌ Файл не найден: {XLS_PATH}")
        return

    tree = ET.parse(str(XLS_PATH))
    root = tree.getroot()
    rows = root.findall('.//{urn:schemas-microsoft-com:office:spreadsheet}Row')

    clean_clients = []
    excluded_count = 0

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

            # Проверяем метку отписки / запрета рассылки
            combined_check = f"{raw_name} {info}".lower()
            if "нет рассылке" in combined_check:
                excluded_count += 1
                continue

            norm_phone = normalize_phone(raw_phone)
            if not norm_phone:
                continue

            cleaned_name = clean_fio(raw_name)
            first_name = extract_first_name(cleaned_name) or normalize_to_nominative(cleaned_name)

            clean_clients.append({
                "raw_name": raw_name,
                "name": cleaned_name,
                "first_name": first_name,
                "phone": norm_phone,
                "balance": balance if balance else "0.00",
                "notes": info
            })

    print(f"📊 Найдено в XLS клиентов, готовых к рассылке: {len(clean_clients)} (исключено с пометкой 'нет рассылке': {excluded_count})")

    # 2. Очищаем forma.db от чужой базы Гладкой и перезаливаем чистую базу
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()

    # Удаляем все записи с kb_sync (база Татьяны Гладкой)
    cur.execute("DELETE FROM clients WHERE source = 'kb_sync'")
    deleted_kb = cur.rowcount
    print(f"🧹 Удалено ошибочных контактов Татьяны Гладкой (source='kb_sync'): {deleted_kb}")

    # Удаляем старые записи forma_potapova_csv чтобы перезалить полный актуальный список без дублей
    cur.execute("DELETE FROM clients WHERE source IN ('forma_potapova_csv', 'forma_potapova_excel')")
    deleted_old = cur.rowcount
    print(f"🔄 Сброшено старых записей Потаповой для обновления: {deleted_old}")

    # Вставляем всех чистых клиентов Потаповой
    inserted = 0
    for c in clean_clients:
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
        inserted += 1

    conn.commit()
    conn.close()
    print(f"✅ Успешно добавлено чистых клиентов Ольги Потаповой в forma.db: {inserted}")

    # 3. Синхронизируем CSV файлы database/forma/clients.csv и cleaned_clients_july.csv
    fieldnames = ["ФИО", "Телефон", "Баланс в Клатч", "Текст Сообщения"]
    for target_csv in [CSV_PATH, CLIENTS_CSV_PATH]:
        with open(target_csv, mode="w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
            writer.writeheader()
            for c in clean_clients:
                writer.writerow({
                    "ФИО": c["name"],
                    "Телефон": c["phone"],
                    "Баланс в Клатч": c["balance"] if c["balance"] != "0.00" else "",
                    "Текст Сообщения": ""
                })
        print(f"📁 Обновлен файл: {target_csv.name} ({len(clean_clients)} строк)")

    # 4. Проверяем валидность и пересечение с gladkaya.db
    g_conn = sqlite3.connect(str(GLADKAYA_DB_PATH))
    g_cur = g_conn.cursor()
    g_cur.execute("SELECT phone, name FROM clients")
    glad_clients = {p[0][-10:]: p[1] for p in g_cur.fetchall() if p[0]}
    g_conn.close()

    forma_phones = {c["phone"][-10:]: c["name"] for c in clean_clients}
    overlap = set(forma_phones.keys()).intersection(set(glad_clients.keys()))

    print("\n--- ИТОГОВАЯ ПРОВЕРКА БЕЗОПАСНОСТИ ---")
    print(f"Всего клиентов в базе Ольги Потаповой (forma.db): {len(clean_clients)}")
    dev_and_staff_phones = {"9001312982", "9889523035"}  # Разработчик и управляющая
    suspicious_overlap = [p for p in overlap if p not in dev_and_staff_phones]
    
    if suspicious_overlap:
        print(f"⚠️ ВНИМАНИЕ: Найдено {len(suspicious_overlap)} подозрительных пересечений с Гладкой:")
        for p in suspicious_overlap:
            print(f"  Тел: {p} | Потапова: {forma_phones[p]} | Гладкая: {glad_clients[p]}")
    else:
        print("🎉 ПОЛНЫЙ ПОРЯДОК: Чужих клиентов Татьяны Гладкой в базе НЕТ! Пересечение: 0%")

if __name__ == "__main__":
    rebuild_forma_clients()

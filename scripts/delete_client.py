import sqlite3
import json
import re
import csv
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

def normalize_phone(phone: str) -> str:
    """Нормализует телефон в формат 7XXXXXXXXXX (11 цифр, начинается с 7)."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", str(phone).strip())
    if len(digits) == 11:
        if digits.startswith("8"):
            return "7" + digits[1:]
        if digits.startswith("7"):
            return digits
    elif len(digits) == 10:
        return "7" + digits
    return digits

# Телефон клиента для удаления
phone = "79281518795"
norm = normalize_phone(phone)

# =============================================
# 1. Удаляем из SQLite базы (crm.db)
# =============================================
print("=" * 50)
print("Поиск заказов в SQLite базе...")
print("=" * 50)

db_path = "/app/crm.db" if os.path.exists("/app/crm.db") else str(PROJECT_ROOT / "crm.db")
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row

variants = {phone, norm, f"+{norm}", f"8{norm[1:]}" if len(norm) > 1 else norm, norm[1:] if len(norm) > 1 else norm}

phone_placeholders = ",".join("?" for _ in variants)
rows = conn.execute(f'SELECT * FROM orders WHERE phone IN ({phone_placeholders})', tuple(variants)).fetchall()

print(f"Найдено заказов в SQLite: {len(rows)}")
for r in rows:
    print(f"  ID: {r['id']}, Имя: {r['name']}, Телефон: {r['phone']}")

if rows:
    conn.execute(f'DELETE FROM orders WHERE phone IN ({phone_placeholders})', tuple(variants))
    conn.commit()
    print(f"Удалено заказов из SQLite: {len(rows)}")

# Поиск сессий
sessions = conn.execute('SELECT session_id, session_state_json FROM sessions').fetchall()
sessions_to_delete = []
for sess in sessions:
    state_json = sess["session_state_json"]
    if state_json:
        try:
            state = json.loads(state_json)
            s_phone = state.get("phone", "")
            if normalize_phone(s_phone) == norm:
                sessions_to_delete.append(sess["session_id"])
        except Exception as e:
            print(f"Предупреждение: ошибка чтения state_json сессии {sess.get('session_id')}: {e}")

print(f"Найдено сессий для удаления в SQLite: {len(sessions_to_delete)}")
for sid in sessions_to_delete:
    conn.execute('DELETE FROM sessions WHERE session_id = ?', (sid,))
if sessions_to_delete:
    conn.commit()
    print(f"Удалено сессий из SQLite: {len(sessions_to_delete)}")

conn.close()

# =============================================
# 2. Удаляем из CSV файла (cleaned_clients_july.csv)
# =============================================
print("\n" + "=" * 50)
print("Поиск в CSV файле клиентов...")
print("=" * 50)

csv_path = str(PROJECT_ROOT / 'database' / 'forma' / 'cleaned_clients_july.csv')
if not os.path.exists(csv_path):
    csv_path = str(PROJECT_ROOT / 'Forma Customers DB' / 'cleaned_clients_july.csv')
rows_before = []
rows_after = []
deleted_count = 0

with open(csv_path, 'r', encoding='utf-8') as f:
    reader = csv.reader(f, delimiter=';')
    header = next(reader)
    for row in reader:
        if row and len(row) > 1:
            rows_before.append(row)
            if row[1] not in variants:
                rows_after.append(row)
            else:
                print(f"  Найден и удаляется: {row[0]} (телефон: {row[1]})")
                deleted_count += 1

with open(csv_path, 'w', encoding='utf-8', newline='') as f:
    writer = csv.writer(f, delimiter=';')
    writer.writerow(header)
    for row in rows_after:
        writer.writerow(row)

print(f"Удалено из CSV: {deleted_count}")
print(f"Всего строк до: {len(rows_before)}, после: {len(rows_after)}")

print("\nГотово!")

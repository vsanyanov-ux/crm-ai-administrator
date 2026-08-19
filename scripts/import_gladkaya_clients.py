import csv
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database import SQLiteStore

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

CSV_PATH = str(PROJECT_ROOT / "database" / "gladkaya" / "clients.csv")
DB_PATH = str(PROJECT_ROOT / "crm.db")

def import_clients():
    if not os.path.exists(CSV_PATH):
        print(f"❌ Файл не найден: {CSV_PATH}")
        sys.exit(1)

    store = SQLiteStore(DB_PATH)
    imported_count = 0

    # Пробуем открыть файл в utf-8
    try:
        with open(CSV_PATH, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                name = row.get("ФИО", "").strip()
                phone = row.get("Телефон", "").strip()
                balance = row.get("Баланс", "").strip()

                if phone and name:
                    store.add_client(name=name, phone=phone, balance=balance, source="gladkaya_csv")
                    imported_count += 1
    except UnicodeDecodeError:
        with open(CSV_PATH, mode="r", encoding="cp1251") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                name = row.get("ФИО", "").strip()
                phone = row.get("Телефон", "").strip()
                balance = row.get("Баланс", "").strip()

                if phone and name:
                    store.add_client(name=name, phone=phone, balance=balance, source="gladkaya_csv")
                    imported_count += 1

    print(f"[OK] Uspeshno importirovano klientov: {imported_count}")
    
    clients = store.get_all_clients()
    print("\n--- Vse klienty v baze dannyh (crm.db) ---")
    print("-" * 65)
    for c in clients:
        name = c['name']
        phone = c['phone']
        balance = c['balance']
        print(f"ID: {c['id']:<2} | FIO: {name:<22} | Phone: {phone:<12} | Balance: {balance}")
    print("-" * 65)

if __name__ == "__main__":
    import_clients()

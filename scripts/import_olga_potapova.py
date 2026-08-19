import os
import sys
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database import store
from core.security import hash_password

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

CSV_PATH = str(PROJECT_ROOT / "database" / "forma" / "cleaned_clients_july.csv")

def setup_olga_potapova():
    print("=== Добавление косметолога Ольги Потаповой и её базы клиентов ===")
    
    # 1. Проверяем или создаем пользователя
    user = store.get_user_by_username("olga_potapova")
    if not user:
        pwd_hash = hash_password("forma2026")
        user_id = store.create_user(
            username="olga_potapova",
            password_hash=pwd_hash,
            full_name="Ольга Потапова",
            phone="+79889523035",
            salon_address="Салон красоты и подологии 'Форма'",
            role="master"
        )
        print(f"✅ Создан новый аккаунт косметолога 'Ольга Потапова' (ID/Tenant ID: {user_id})")
    else:
        user_id = user["id"]
        print(f"ℹ️ Аккаунт Ольги Потаповой уже существует (ID/Tenant ID: {user_id})")

    # 2. Импортируем базу клиентов
    if not os.path.exists(CSV_PATH):
        print(f"❌ Файл базы клиентов не найден: {CSV_PATH}")
        return

    imported_count = 0
    raw_lines = None
    try:
        with open(CSV_PATH, mode="r", encoding="utf-8-sig") as f:
            raw_lines = f.read()
    except UnicodeDecodeError:
        with open(CSV_PATH, mode="r", encoding="cp1251") as f:
            raw_lines = f.read()

    import io
    f = io.StringIO(raw_lines)
    content = raw_lines[:100]
    delimiter = ";" if ";" in content else ","
    reader = csv.DictReader(f, delimiter=delimiter)

    for row in reader:
        clean_row = {k.lstrip('\ufeff').replace('"', '').strip(): v.replace('"', '').strip() for k, v in row.items() if k}
        name = clean_row.get("ФИО", "").strip() or clean_row.get("Имя", "").strip()
        phone = clean_row.get("Телефон", "").strip()
        balance = clean_row.get("Баланс в Клатч", "").strip() or clean_row.get("Баланс", "0.00").strip()

        if phone and name:
            store.add_client(
                name=name,
                phone=phone,
                balance=balance,
                source="forma_potapova_csv",
                tenant_id=user_id
            )
            imported_count += 1

    print(f"🎉 Успешно привязано клиентов к Ольге Потаповой (tenant_id={user_id}): {imported_count}")
    
    clients = store.get_all_clients(tenant_id=user_id)
    print(f"\n--- База клиентов Ольги Потаповой в CRM (Всего: {len(clients)}) ---")
    for c in clients[:10]:
        print(f"ID: {c['id']:<3} | Имя: {c['name']:<25} | Тел: {c['phone']:<13} | Баланс: {c['balance']}")
    if len(clients) > 10:
        print(f"... и еще {len(clients) - 10} клиентов.")

if __name__ == "__main__":
    setup_olga_potapova()

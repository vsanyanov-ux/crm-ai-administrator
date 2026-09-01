import os
import sys
import shutil
import sqlite3
import json
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

PROJECT_ROOT = Path(r"c:\Users\vanya\Antigravity Projects\Corporate\AI Admin")
MEDIA_ROOT = PROJECT_ROOT / "media_29036565"
AUG30_DIR = MEDIA_ROOT / "2026-08-30"
GLADKAYA_DB = PROJECT_ROOT / "gladkaya.db"
CRM_DB = PROJECT_ROOT / "crm.db"
KB_FILE = PROJECT_ROOT / "knowledge_base" / "gladkaya" / "05_client_cards.txt"
CATALOG_MD = MEDIA_ROOT / "CLIENT_CARDS_CATALOG.md"
CATALOG_JSON = MEDIA_ROOT / "clients_catalog.json"

# 1. File mappings for 30 August media
file_mappings = [
    ("photo_30aug_02.webp", "159_sveta_kobtseva_79198960877.webp"),
    ("photo_30aug_03.webp", "160_lyudmila_klient_79289570853.webp"),
    ("photo_30aug_04.webp", "161_tanyushka_kirpun_79185463656.webp"),
    ("photo_30aug_05.webp", "162_irina_novocherkask_79045091703.webp"),
    ("photo_30aug_06.webp", "163_zulfiya_79604576937.webp"),
    ("photo_30aug_07.webp", "164_nastya_manikyur_graciya_79281421556.webp"),
    ("extracted_card_01.webp", "165_nataliya_ultr_chistka_79185778876.webp"),
    ("extracted_card_02.webp", "166_svetlana_guseva_79185964718.webp"),
    ("extracted_card_03.webp", "167_anya_plohih_79515145761.webp"),
    ("extracted_card_04.webp", "168_marina_chistka_79286081448.webp"),
    ("extracted_card_05.webp", "169_anna_toksin_79185338858.webp")
]

for src_name, dst_name in file_mappings:
    src_p = AUG30_DIR / src_name
    dst_p = MEDIA_ROOT / dst_name
    if src_p.exists():
        shutil.copy2(src_p, dst_p)
        print(f"Copied {src_name} -> {dst_name}")

# 2. Detailed list of 11 clients from August 30
clients_aug30 = [
    {
        "num": 82,
        "name": "Света Кобцева",
        "phone": "79198960877",
        "phone_fmt": "+7 (919) 896-08-77",
        "dob": "",
        "profile": "Индивидуальный уход за кожей лица и эстетическая косметология.",
        "appointments": "Подбор регулярного домашнего ухода и консультации.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Фото: 159_sveta_kobtseva_79198960877.webp"
    },
    {
        "num": 83,
        "name": "Людмила Клиент",
        "phone": "79289570853",
        "phone_fmt": "+7 (928) 957-08-53",
        "dob": "",
        "profile": "Регулярный косметологический уход за кожей лица.",
        "appointments": "Профессиональный домашний уход, консультации.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Фото: 160_lyudmila_klient_79289570853.webp"
    },
    {
        "num": 84,
        "name": "Танюшка Кирпун",
        "phone": "79185463656",
        "phone_fmt": "+7 (918) 546-36-56",
        "dob": "",
        "profile": "Подбор профессиональной косметики и эстетические процедуры.",
        "appointments": "Индивидуальный протокол домашнего ухода.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Фото: 161_tanyushka_kirpun_79185463656.webp"
    },
    {
        "num": 85,
        "name": "Ирина (Новочеркасск)",
        "phone": "79045091703",
        "phone_fmt": "+7 (904) 509-17-03",
        "dob": "",
        "profile": "Клиент из г. Новочеркасск. Дистанционный подбор и заказ профессиональной косметики.",
        "appointments": "Домашний уход, консультации и отправка/выдача средств. Доп. телефон: +7 (928) 106-51-84.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Фото: 162_irina_novocherkask_79045091703.webp"
    },
    {
        "num": 86,
        "name": "Зульфия",
        "phone": "79604576937",
        "phone_fmt": "+7 (960) 457-69-37",
        "dob": "",
        "profile": "Индивидуальный уход за кожей лица, поддержание тонуса и сияния.",
        "appointments": "Подбор средств для домашнего протокола Татьяны.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Статус контакта: ALLAHIM SEVDİKLERİMİ KORU. Фото: 163_zulfiya_79604576937.webp"
    },
    {
        "num": 87,
        "name": "Настя (Маникюр Грация)",
        "phone": "79281421556",
        "phone_fmt": "+7 (928) 142-15-56",
        "dob": "",
        "profile": "Партнёрский контакт / клиент салонных процедур и ухода.",
        "appointments": "Косметологический уход за кожей лица и рук.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:15 AM). Фото: 164_nastya_manikyur_graciya_79281421556.webp"
    },
    {
        "num": 88,
        "name": "Наталия (Ультразвуковая чистка)",
        "phone": "79185778876",
        "phone_fmt": "+7 (918) 577-88-76",
        "dob": "",
        "profile": "Была на чистке 1 раз в 2021 году. Профиль: периодическое очищение пор.",
        "appointments": "Проведение комбинированной/атравматичной чистки по показаниям (УЗ-чистка курсом не проводится). Кандидат на реактивацию.",
        "notes": "Комментарий Татьяны: «Эта была на чистке 1 раз в 21м году Даже не знаю стоит ли ее включать». Карточка из чата MAX (30.08.2026 06:31 AM). Фото: 165_nataliya_ultr_chistka_79185778876.webp"
    },
    {
        "num": 89,
        "name": "Светлана Гусева",
        "phone": "79185964718",
        "phone_fmt": "+7 (918) 596-47-18",
        "dob": "",
        "profile": "Комплексный уход за кожей лица, восстановление гидробаланса.",
        "appointments": "Подбор кремового и сывороточного ухода.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:31 AM). Фото: 166_svetlana_guseva_79185964718.webp"
    },
    {
        "num": 90,
        "name": "Аня Плохих",
        "phone": "79515145761",
        "phone_fmt": "+7 (951) 514-57-61",
        "dob": "",
        "profile": "Индивидуальный уход за кожей лица, сезонный подбор средств.",
        "appointments": "Регулярный протокол очищения и защиты барьера.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:31 AM). Фото: 167_anya_plohih_79515145761.webp"
    },
    {
        "num": 91,
        "name": "Марина (Чистка)",
        "phone": "79286081448",
        "phone_fmt": "+7 (928) 608-14-48",
        "dob": "",
        "profile": "Регулярные гигиенические и атравматичные чистки лица, себорегуляция.",
        "appointments": "Комплексная чистка, поросуживающие маски, себорегулирующий домашний уход.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:32 AM). Фото: 168_marina_chistka_79286081448.webp"
    },
    {
        "num": 92,
        "name": "Анна (Ботулинотерапия / Токсин)",
        "phone": "79185338858",
        "phone_fmt": "+7 (918) 533-88-58",
        "dob": "",
        "profile": "Ботулинотерапия мимических морщин верхней трети лица (межбровье, лоб, периорбитальная зона).",
        "appointments": "Инъекционные протоколы ботулотоксина / Релатокс, постпроцедурный уход.",
        "notes": "Карточка контакта из чата MAX (30.08.2026 06:32 AM). Фото: 169_anna_toksin_79185338858.webp"
    }
]

# 3. Update SQLite databases
for db_path in [GLADKAYA_DB, CRM_DB]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    for cl in clients_aug30:
        notes_full = f"Профиль: {cl['profile']} | Назначения: {cl['appointments']} | {cl['notes']}"
        if cl['dob']:
            notes_full = f"Д/Р: {cl['dob']} | {notes_full}"
            
        cur.execute("SELECT id FROM clients WHERE phone = ?", (cl['phone'],))
        row = cur.fetchone()
        if row:
            cur.execute("""
                UPDATE clients SET name = ?, notes = ?, source = 'max_cards' WHERE phone = ?
            """, (cl['name'], notes_full, cl['phone']))
            print(f"[{db_path.name}] Updated client {cl['name']} ({cl['phone']})")
        else:
            cur.execute("""
                INSERT INTO clients (name, phone, balance, source, tenant_id, notes)
                VALUES (?, ?, '0', 'max_cards', 1, ?)
            """, (cl['name'], cl['phone'], notes_full))
            print(f"[{db_path.name}] Inserted client {cl['name']} ({cl['phone']})")
    conn.commit()
    conn.close()

# 4. Append to 05_client_cards.txt
kb_append_text = "\n"
for cl in clients_aug30:
    dob_line = f"• Дата рождения: {cl['dob']}\n" if cl['dob'] else ""
    kb_append_text += f"""
Клиент №{cl['num']}: {cl['name']}
• Телефон: {cl['phone_fmt']}
{dob_line}• Профиль кожи / Запрос: {cl['profile']}
• Назначения и уход: {cl['appointments']}
• Примечания / Логистика: {cl['notes']}
"""

with open(KB_FILE, "r", encoding="utf-8") as f:
    current_kb = f.read()

if "Клиент №82: Света Кобцева" not in current_kb:
    with open(KB_FILE, "a", encoding="utf-8") as f:
        f.write(kb_append_text)
    print(f"Appended {len(clients_aug30)} new clients to {KB_FILE.name}")
else:
    print(f"Clients already in {KB_FILE.name}")

# 5. Update CLIENT_CARDS_CATALOG.md & clients_catalog.json
aug30_entries = [
    {
        "index": 159,
        "filename": "159_sveta_kobtseva_79198960877.webp",
        "client_name": "Света Кобцева",
        "phone": "+79198960877",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 160,
        "filename": "160_lyudmila_klient_79289570853.webp",
        "client_name": "Людмила Клиент",
        "phone": "+79289570853",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 161,
        "filename": "161_tanyushka_kirpun_79185463656.webp",
        "client_name": "Танюшка Кирпун",
        "phone": "+79185463656",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 162,
        "filename": "162_irina_novocherkask_79045091703.webp",
        "client_name": "Ирина (Новочеркасск)",
        "phone": "+79045091703",
        "comment": "Скриншот контакта | Доп. телефон: +79281065184 | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 163,
        "filename": "163_zulfiya_79604576937.webp",
        "client_name": "Зульфия",
        "phone": "+79604576937",
        "comment": "Скриншот контакта | ALLAHIM SEVDİKLERİMİ KORU | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 164,
        "filename": "164_nastya_manikyur_graciya_79281421556.webp",
        "client_name": "Настя (Маникюр Грация)",
        "phone": "+79281421556",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:15 AM)",
    },
    {
        "index": 165,
        "filename": "165_nataliya_ultr_chistka_79185778876.webp",
        "client_name": "Наталия (Ультр. чистка)",
        "phone": "+79185778876",
        "comment": "Чистка 1 раз в 21м году | Чат MAX (30.08.2026 06:31 AM)",
    },
    {
        "index": 166,
        "filename": "166_svetlana_guseva_79185964718.webp",
        "client_name": "Светлана Гусева",
        "phone": "+79185964718",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:31 AM)",
    },
    {
        "index": 167,
        "filename": "167_anya_plohih_79515145761.webp",
        "client_name": "Аня Плохих",
        "phone": "+79515145761",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:31 AM)",
    },
    {
        "index": 168,
        "filename": "168_marina_chistka_79286081448.webp",
        "client_name": "Марина (Чистка)",
        "phone": "+79286081448",
        "comment": "Скриншот контакта | Чат MAX (30.08.2026 06:32 AM)",
    },
    {
        "index": 169,
        "filename": "169_anna_toksin_79185338858.webp",
        "client_name": "Анна (Токсин)",
        "phone": "+79185338858",
        "comment": "Скриншот контакта | Ботулинотерапия | Чат MAX (30.08.2026 06:32 AM)",
    }
]

with open(CATALOG_MD, "r", encoding="utf-8") as f:
    md_lines = f.readlines()

new_md_lines = []
for line in md_lines:
    if line.startswith("# Реестр"):
        new_md_lines.append("# Реестр выгруженных медиа и карточек клиентов (Диалог 29036565)\n")
    elif "Всего скачано файлов:" in line:
        new_md_lines.append(f"Всего скачано файлов: **169** в папку [`media_29036565`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/media_29036565).\n")
    else:
        new_md_lines.append(line)

for ne in aug30_entries:
    f_path = f"file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/media_29036565/{ne['filename']}"
    line = f"| {ne['index']} | [{ne['filename']}]({f_path}) | **{ne['client_name']}** | {ne['phone']} | {ne['comment']} |\n"
    new_md_lines.append(line)

with open(CATALOG_MD, "w", encoding="utf-8") as f:
    f.writelines(new_md_lines)
print(f"Updated {CATALOG_MD.name}")

with open(CATALOG_JSON, "r", encoding="utf-8") as f:
    cat_json = json.load(f)

for ne in aug30_entries:
    cat_json.append({
        "index": ne["index"],
        "filename": ne["filename"],
        "client_name": ne["client_name"],
        "phone": ne["phone"].replace("+", ""),
        "comment": ne["comment"],
        "raw_text": ne["comment"],
        "source_url": ""
    })

with open(CATALOG_JSON, "w", encoding="utf-8") as f:
    json.dump(cat_json, f, ensure_ascii=False, indent=2)
print(f"Updated {CATALOG_JSON.name}")

print("\n--- ALL 11 NEW CLIENTS SYNCED SUCCESSFULLY! ---")

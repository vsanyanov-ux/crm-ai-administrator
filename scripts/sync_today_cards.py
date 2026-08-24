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
TODAY_DIR = MEDIA_ROOT / "2026-08-24"
GLADKAYA_DB = PROJECT_ROOT / "gladkaya.db"
CRM_DB = PROJECT_ROOT / "crm.db"
KB_FILE = PROJECT_ROOT / "knowledge_base" / "gladkaya" / "05_client_cards.txt"
CATALOG_MD = MEDIA_ROOT / "CLIENT_CARDS_CATALOG.md"
CATALOG_JSON = MEDIA_ROOT / "clients_catalog.json"

# 1. Map files to standard naming
file_mappings = [
    ("raw_photo_01.webp", "104_isaeva_mariya_79282708877.webp"),
    ("raw_photo_02.webp", "105_kirilikhina_anna_79888946661_anketa.webp"),
    ("raw_photo_03.webp", "106_kirilikhina_anna_79888946661_pamyatka.webp"),
    ("raw_photo_04.webp", "107_kondomasova_yuliya_79508402038_anketa.webp"),
    ("raw_photo_05.webp", "108_kondomasova_yuliya_79508402038_pamyatka.webp"),
    ("raw_photo_06.webp", "109_krutova_nadezhda_79185657618_anketa.webp"),
    ("raw_photo_09.webp", "110_krutova_nadezhda_79185657618_pamyatka.webp"),
    ("raw_photo_07.webp", "111_kurbatova_tatyana_79897125605_anketa.webp"),
    ("raw_photo_08.webp", "112_kurbatova_tatyana_79897125605_pamyatka.webp"),
    ("raw_photo_10.webp", "113_morozova_irina_79044412173_anketa.webp"),
    ("raw_photo_11.webp", "114_morozova_irina_79044412173_pamyatka.webp"),
    ("raw_photo_12.webp", "115_novikova_yuliya_79381686203_anketa.webp"),
    ("raw_photo_13.webp", "116_novikova_yuliya_79381686203_pamyatka.webp"),
    ("raw_photo_14.webp", "117_nikiforova_yuliya_79614138662_anketa.webp"),
    ("raw_photo_15.webp", "118_nikiforova_yuliya_79614138662_pamyatka.webp"),
    ("raw_photo_16.webp", "119_varenye_yagody.webp"),
]

for src_name, dst_name in file_mappings:
    src_p = TODAY_DIR / src_name
    dst_p = MEDIA_ROOT / dst_name
    if src_p.exists():
        shutil.copy2(src_p, dst_p)
        print(f"Copied {src_name} -> {dst_name}")

# 2. Detailed new clients data
new_clients = [
    {
        "num": 45,
        "name": "Исаева Мария",
        "phone": "79282708877",
        "phone_fmt": "+7 (928) 270-88-77",
        "dob": "15.05.1985",
        "profile": "Светло-русые волосы, голубые глаза. Аллергия на лекарственные средства/витамины: на мёд. Препараты: 5 лет (на 2018 г.) принимала «Джес плюс».",
        "appointments": "Ботулинотерапия: 2023 г. осень (сентябрь) ботулотоксин (лоб, межбровье).",
        "notes": "Анкета о здоровье от 24.08.2026. Фото: 104_isaeva_mariya_79282708877.webp"
    },
    {
        "num": 46,
        "name": "Кирилихина Анна",
        "phone": "79888946661",
        "phone_fmt": "+7 (988) 894-66-61",
        "dob": "23.04.1989",
        "profile": "Кожа тонкая, не загорает.",
        "appointments": "Азелаиновый пилинг (Net F HA* 3-4 слоя, 08.01.23, 25.01.23). Плазмолифтинг + Иалрипаир (07.03.23, 01.04.23). Комплекс + оранж (22.07.23). РФ-лифтинг лица и шеи (23.05.26, 08.07.26) — после первого РФ «кожа стала не такая дряблая». Ботулинотерапия: Диспорт (в марте, а также 2 года назад).",
        "notes": "Анкета и памятка процедур. Фото: 105_kirilikhina_anna_79888946661_anketa.webp, 106_kirilikhina_anna_79888946661_pamyatka.webp"
    },
    {
        "num": 47,
        "name": "Кондомасова Юлия",
        "phone": "79508402038",
        "phone_fmt": "+7 (950) 840-20-38",
        "dob": "",
        "profile": "Подготовка к лазерной шлифовке и антивозрастная терапия.",
        "appointments": "Курс из 2 азелаиновых пилингов (подготовка к шлифовке). Биоревитализация Hyaluform / Иалрипаер 1.0 (18.11, 21.10), NCTF 135 HA (21.04.23). Курс мезотерапии кожи головы Apriline (31.05.23, 16.06.23, 30.06.23).",
        "notes": "Домашний уход: Sesderma C-Vit флюид, Secretions крем-гель, Sebum Hidraven, крем для век Retises, маска Lotus. Фото: 107_kondomasova_yuliya_79508402038_anketa.webp, 108_kondomasova_yuliya_79508402038_pamyatka.webp"
    },
    {
        "num": 48,
        "name": "Крутова Надежда",
        "phone": "79185657618",
        "phone_fmt": "+7 (918) 565-76-18",
        "dob": "23.10",
        "profile": "Курсовые инъекционные протоколы биорепарации и омоложения (36 лет).",
        "appointments": "Иалрипаер 1.0 (27.06.22, 23.07.22). Гиалуформ 1% (26.05.24). Биоревитализация NCTF 135 HA (08.06.24). Инъекции полинуклеотидов PLINEST 2ml (12.10.24).",
        "notes": "Анкета и памятка процедур. Фото: 109_krutova_nadezhda_79185657618_anketa.webp, 110_krutova_nadezhda_79185657618_pamyatka.webp"
    },
    {
        "num": 49,
        "name": "Курбатова Татьяна",
        "phone": "79897125605",
        "phone_fmt": "+7 (989) 712-56-05",
        "dob": "12.09.1990",
        "profile": "Чувствительная кожа, сосудистый рисунок, реакция на крем La Roche-Posay (краснота и папулы на щеках).",
        "appointments": "Курс пилингов Азелак М (2-3 слоя + оранж, 21.10, 04.11.22, 18.11.22, 14.12.22, 25.02.23, 21.09.23, 02.11.23, 26.01.24). Результат: стойкая краснота и папулы ушли, выраженный лифтинг, лицо посветлело, сосудистая сетка уменьшилась.",
        "notes": "Домашний уход: Крем с церамидами, Антикуперозная сыворотка, мягкий пилинг д/чувствительной кожи. Фото: 111_kurbatova_tatyana_79897125605_anketa.webp, 112_kurbatova_tatyana_79897125605_pamyatka.webp"
    },
    {
        "num": 50,
        "name": "Морозова Ирина",
        "phone": "79044412173",
        "phone_fmt": "+7 (904) 441-21-73",
        "dob": "",
        "profile": "Склонность к закрытым комедонам (правая щека), воспалениям.",
        "appointments": "Комплексная чистка (мыло Lipacid, энзимный пилинг, липосомальный гель холодного гидрирования 20 мин, механическая чистка, миндальный гелевый пилинг 15 мин, маска Aknon 20 мин, 15.08.23). Mandelac M gel (01.12.23). Азелак М 2 сл. сухая чистка (20.12.23). Пребиотики, пробиотики, крем Азелик.",
        "notes": "Домашний уход: Hidraven, Биоматрикс гель, Розокс, Азелик. Фото: 113_morozova_irina_79044412173_anketa.webp, 114_morozova_irina_79044412173_pamyatka.webp"
    },
    {
        "num": 51,
        "name": "Новикова Юлия",
        "phone": "79381686203",
        "phone_fmt": "+7 (938) 168-62-03",
        "dob": "29.06.2007",
        "profile": "Молодая кожа (16-17 лет), коррекция высыпаний и себорегуляция.",
        "appointments": "Салициловый пилинг 40 мин + Розокс 15 мин (01.02.25).",
        "notes": "Домашний уход: Розовый гель Bioderma Sensibio, защитный восстанавливающий крем Real Barrier, тоник Bielenda, тоник с салициловой кислотой Акио, сыворотка Skinthropy 15% витамин C. Фото: 115_novikova_yuliya_79381686203_anketa.webp, 116_novikova_yuliya_79381686203_pamyatka.webp"
    },
    {
        "num": 52,
        "name": "Никулина Елена",
        "phone": "79885396177",
        "phone_fmt": "+7 (988) 539-61-77",
        "dob": "",
        "profile": "Индивидуальный подбор профессиональной косметики и уход за лицом.",
        "appointments": "Подбор регулярного домашнего протокола.",
        "notes": "Карточка клиента из чата MAX (24.08.2026 07:10 AM)."
    },
    {
        "num": 53,
        "name": "Никифорова Юлия",
        "phone": "79614138662",
        "phone_fmt": "+7 (961) 413-86-62",
        "dob": "02.10.1980",
        "profile": "Аллергоанамнез: отек на местную анестезию 20 лет назад (кололи цефтриаксон). Антивозрастной уход и упругость кожи.",
        "appointments": "Биорепарация Hyalrepair 04 (08.06.23, 23.06.23). Пилинг C-Peel (09.02.24, 22.03.25). Ламеллярный крем (28.12.24). Аппаратный РФ-лифтинг лица и шеи (18.08.26, параметры: лоб 2.5/120, глаза 2.0/120, щеки 2.5-3.0/120, н/з 3.5-4.0/130).",
        "notes": "Анкета и памятка процедур. Фото: 117_nikiforova_yuliya_79614138662_anketa.webp, 118_nikiforova_yuliya_79614138662_pamyatka.webp"
    }
]

# 3. Insert into SQLite databases
for db_path in [GLADKAYA_DB, CRM_DB]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    for cl in new_clients:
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
for cl in new_clients:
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

# Only append if not already present
if "Клиент №45: Исаева Мария" not in current_kb:
    with open(KB_FILE, "a", encoding="utf-8") as f:
        f.write(kb_append_text)
    print(f"Appended {len(new_clients)} new clients to {KB_FILE.name}")
else:
    print(f"Clients already in {KB_FILE.name}")

print("\n--- ALL DATABASES & KNOWLEDGE BASE SYNCED SUCCESSFULLY! ---")

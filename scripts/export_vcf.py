import sqlite3
import re
import pathlib

# Подключение к локальной и боевой базе
db_path = pathlib.Path("gladkaya.db")
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute("SELECT id, name, phone, notes FROM clients WHERE phone IS NOT NULL ORDER BY id ASC")
rows = cur.fetchall()

def clean_phone(p: str) -> str:
    digits = re.sub(r"\D", "", str(p or ""))
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    if len(digits) == 11 and digits.startswith("7"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""

vcard_entries = []
seen_phones = set()
count = 0

for r in rows:
    name = (r["name"] or "").strip()
    raw_phone = (r["phone"] or "").strip()
    phone = clean_phone(raw_phone)
    if not phone or len(phone) < 11:
        continue
    if phone in seen_phones:
        continue
    seen_phones.add(phone)
    
    parts = name.split(maxsplit=1)
    if len(parts) == 2:
        last_name, first_name = parts[0], parts[1]
    else:
        last_name, first_name = name, ""
        
    vcard = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"FN:{name}",
        f"N:{last_name};{first_name};;;",
        f"TEL;TYPE=CELL,VOICE:{phone}",
        "CATEGORIES:Клиенты Татьяны Гладкой",
        "NOTE:Клиент студии косметологии Татьяны Гладкой",
        "END:VCARD"
    ]
    vcard_entries.append("\n".join(vcard))
    count += 1

content = "\n".join(vcard_entries) + "\n"

# Сохраняем в изолированную папку exports/ (в .gitignore и .dockerignore)
out_dir = pathlib.Path("exports")
out_dir.mkdir(parents=True, exist_ok=True)
out_path = out_dir / "tatiana_gladkaya_clients.vcf"
out_path.write_text(content, encoding="utf-8")

# Сохраняем в артефакты чата
artifact_dir = pathlib.Path("C:/Users/vanya/.gemini/antigravity/brain/50cbf15c-0fa0-4c75-82d2-0655d8604cfe")
if artifact_dir.exists():
    (artifact_dir / "tatiana_gladkaya_clients.vcf").write_text(content, encoding="utf-8")

print(f"Экспортировано {count} уникальных контактов в {out_path.absolute()}")

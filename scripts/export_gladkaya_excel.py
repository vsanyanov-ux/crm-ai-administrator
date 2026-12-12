"""Экспорт текущей базы клиентов Гладкой (gladkaya.db) в Excel для аудита и дозаполнения."""

import re
import sqlite3
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "gladkaya.db"
OUT_XLSX = PROJECT_ROOT / "gladkaya_clients_audit.xlsx"


def normalize_phone(phone_raw: str) -> str:
    if not phone_raw:
        return ""
    digits = re.sub(r"\D", "", str(phone_raw))
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    return digits


def check_phone(phone_raw: str) -> tuple[bool, str]:
    digits = normalize_phone(phone_raw)
    if not digits:
        return False, "Нет телефона"
    if len(digits) != 11 or not digits.startswith("79"):
        return False, f"Битый ({digits})"
    return True, "OK"


def has_date_in_text(text: str) -> bool:
    if not text:
        return False
    return bool(re.search(r"\b\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b", text))


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"База не найдена: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    clients = cur.execute(
        """
        SELECT id, name, phone, balance, source, created_at,
               notes, skin_profile, home_care, birth_date
        FROM clients
        ORDER BY id ASC
        """
    ).fetchall()

    # Индексируем последний визит из bookings по телефону
    last_bookings: dict[str, str] = {}
    for b in cur.execute(
        """
        SELECT client_phone, service_name, booking_date, status
        FROM bookings
        WHERE booking_date IS NOT NULL AND TRIM(booking_date) != ''
        ORDER BY booking_date DESC, id DESC
        """
    ):
        p = normalize_phone(b["client_phone"] or "")
        if p and p not in last_bookings:
            last_bookings[p] = f"{b['booking_date']} — {b['service_name'] or 'визит'} ({b['status'] or ''})"

    # Индексируем косметику из cosmetic_purchases по телефону
    cosmetics_by_phone: dict[str, list[str]] = {}
    for c in cur.execute(
        """
        SELECT client_phone, product_name, purchase_date, reminder_date, reminder_sent, status
        FROM cosmetic_purchases
        ORDER BY id DESC
        """
    ):
        p = normalize_phone(c["client_phone"] or "")
        if not p:
            continue
        sent_flag = "отправлено" if c["reminder_sent"] else f"напомн. {c['reminder_date'] or '?'}"
        entry = f"{c['product_name'] or 'средство'} (покупка: {c['purchase_date'] or '?'}, {sent_flag})"
        cosmetics_by_phone.setdefault(p, []).append(entry)

    conn.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "Клиенты (база Гладкой)"

    headers = [
        "ID",
        "ФИО",
        "Телефон",
        "Статус тел.",
        "День рождения",
        "Последний визит (записи)",
        "Профиль кожи / Процедуры",
        "Домашний уход (карточка)",
        "Косметика (автонапоминания)",
        "Заметки",
        "Готовность к автопилоту",
    ]

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    thin_border = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )

    fill_ok = PatternFill("solid", fgColor="E2EFDA")
    fill_warn = PatternFill("solid", fgColor="FFF2CC")
    fill_bad = PatternFill("solid", fgColor="FCE4D6")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
    ws.row_dimensions[1].height = 28

    stats = {
        "total": 0,
        "valid_phone": 0,
        "has_birth_date": 0,
        "has_visit": 0,
        "has_cosmetic": 0,
        "fully_ready": 0,
    }

    for row_idx, r in enumerate(clients, start=2):
        stats["total"] += 1
        phone_raw = r["phone"] or ""
        norm_p = normalize_phone(phone_raw)
        phone_ok, phone_status = check_phone(phone_raw)
        if phone_ok:
            stats["valid_phone"] += 1

        birth_date = (r["birth_date"] or "").strip()
        if birth_date:
            stats["has_birth_date"] += 1

        booking_info = last_bookings.get(norm_p, "")
        skin_profile = (r["skin_profile"] or "").strip()
        home_care = (r["home_care"] or "").strip()
        cosmetics_list = cosmetics_by_phone.get(norm_p, [])
        cosmetics_info = "; ".join(cosmetics_list[:3])
        if len(cosmetics_list) > 3:
            cosmetics_info += f" (+ ещё {len(cosmetics_list) - 3})"

        has_visit = bool(booking_info) or has_date_in_text(skin_profile) or has_date_in_text(home_care)
        has_cosm = bool(cosmetics_list) or (bool(home_care) and has_date_in_text(home_care))

        if has_visit:
            stats["has_visit"] += 1
        if has_cosm:
            stats["has_cosmetic"] += 1

        missing = []
        if not phone_ok:
            missing.append("телефон")
        if not has_visit:
            missing.append("дата визита")
        if not has_cosm:
            missing.append("крем/дата")
        if not birth_date:
            missing.append("ДР")

        if not missing:
            readiness = "Готов полностью"
            row_fill = fill_ok
            stats["fully_ready"] += 1
        elif phone_ok and (has_visit or has_cosm):
            readiness = "Частично (нет: " + ", ".join(missing) + ")"
            row_fill = fill_warn
        else:
            readiness = "Не готов (нет: " + ", ".join(missing) + ")"
            row_fill = fill_bad

        values = [
            r["id"],
            r["name"] or "",
            phone_raw,
            phone_status,
            birth_date,
            booking_info,
            skin_profile,
            home_care,
            cosmetics_info,
            (r["notes"] or "").strip(),
            readiness,
        ]
        ws.append(values)

        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = thin_border
            if col_idx in (4, 11):
                cell.fill = row_fill

    widths = [6, 24, 15, 14, 14, 28, 34, 34, 38, 26, 28]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(clients) + 1}"

    # Лист 2: Сводка
    ws_sum = wb.create_sheet("Сводка")
    summary_rows = [
        ("Показатель", "Значение", "Комментарий"),
        ("Всего клиентов в gladkaya.db", stats["total"], "Общее количество записей в таблице clients"),
        ("С валидным мобильным телефоном (79...)", stats["valid_phone"], "Можно писать в MAX / WhatsApp"),
        ("Есть дата последнего визита", stats["has_visit"], "Из записей (bookings) или дат в карточке"),
        ("Есть данные по косметике (крем + дата)", stats["has_cosmetic"], "Из cosmetic_purchases или поля home_care"),
        ("Заполнен День рождения (birth_date)", stats["has_birth_date"], "Нужно дозаполнить для поздравлений"),
        ("Полностью готовы ко всем сценариям", stats["fully_ready"], "Есть телефон, визит, косметика и ДР"),
    ]
    for r_idx, row_vals in enumerate(summary_rows, start=1):
        ws_sum.append(list(row_vals))
        for c_idx in range(1, 4):
            cell = ws_sum.cell(row=r_idx, column=c_idx)
            cell.border = thin_border
            if r_idx == 1:
                cell.fill = header_fill
                cell.font = header_font
            else:
                cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws_sum.column_dimensions["A"].width = 42
    ws_sum.column_dimensions["B"].width = 14
    ws_sum.column_dimensions["C"].width = 48

    wb.save(OUT_XLSX)
    print(f"OK: {OUT_XLSX}")
    print(f"Stats: {stats}")


if __name__ == "__main__":
    main()

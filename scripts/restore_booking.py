"""
Восстановление записи клиента, потерянной из-за бага «вторая запись перезаписала первую».

Баг: OrdersRepository._sync_order_to_booking() перезаписывал активную бронь клиента
новой датой/услугой, поэтому предыдущая запись «исчезала» из расписания (строка не
удалялась — менялись её поля). Скрипт создаёт потерянную запись заново.

По умолчанию работает в режиме DRY-RUN: только показывает, что будет сделано.
Для реального создания записи добавьте флаг --apply.

Примеры:
    # 1. Найти клиента по имени и посмотреть его записи (ничего не меняет)
    python scripts/restore_booking.py --business-type test --name "Алла"

    # 2. Проверить, что будет создано
    python scripts/restore_booking.py --business-type test --name "Алла" \
        --date 2026-11-28 --time 12:00 --service "Пилинг Джесснера срединный"

    # 3. Создать запись
    python scripts/restore_booking.py --business-type test --name "Алла" \
        --date 2026-11-28 --time 12:00 --service "Пилинг Джесснера срединный" --apply
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import get_store  # noqa: E402


def _fmt(bookings):
    if not bookings:
        return "  (записей нет)"
    lines = []
    for b in bookings:
        lines.append(
            f"  #{b.get('id')} | {b.get('booking_date')} {b.get('booking_time')} | "
            f"{b.get('service_name')} | статус: {b.get('status')} | {b.get('client_phone')}"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Восстановление потерянной записи клиента")
    parser.add_argument("--business-type", default="test", help="Тенант (test, gladkaya, forma, ...)")
    parser.add_argument("--name", required=True, help="Имя клиента (или его часть)")
    parser.add_argument("--phone", default="", help="Телефон клиента (если известен)")
    parser.add_argument("--date", help="Дата потерянной записи, YYYY-MM-DD")
    parser.add_argument("--time", default="12:00", help="Время записи, HH:MM")
    parser.add_argument("--service", default="", help="Название процедуры")
    parser.add_argument("--notes", default="", help="Доп. заметка к записи")
    parser.add_argument("--apply", action="store_true", help="Реально создать запись (по умолчанию dry-run)")
    args = parser.parse_args()

    store = get_store(args.business_type)
    print(f"База тенанта '{args.business_type}': {getattr(store.db, 'db_path', 'n/a')}")

    # 1. Поиск клиента
    matches = store.clients.search_clients(args.name, limit=20) if hasattr(store.clients, "search_clients") else []
    if not matches and args.phone:
        found = store.get_client_by_phone(args.phone)
        matches = [found] if found else []

    if matches:
        print(f"\nНайденные клиенты по '{args.name}':")
        for c in matches:
            print(f"  id={c.get('id')} | {c.get('name')} | {c.get('phone')}")
    else:
        print(f"\n⚠ Клиент по '{args.name}' в таблице clients не найден — ищу по записям в расписании.")

    phone = args.phone or (matches[0].get("phone") if matches else "")
    if not phone:
        # Клиента может не быть в справочнике, но его записи уже существуют в расписании
        name_bookings = store.get_client_bookings(name=args.name)
        phones = sorted({str(b.get("client_phone")) for b in name_bookings if b.get("client_phone")})
        if len(phones) == 1:
            phone = phones[0]
            print(f"Телефон определён по расписанию: {phone}")
        elif phones:
            print("⚠ По имени найдено несколько телефонов — уточните через --phone:")
            for p in phones:
                print(f"  {p}")
            return 2

    if not phone:
        print("⚠ Телефон не определён. Укажите его через --phone, иначе запись создать нельзя.")
        return 2

    name = args.name
    if matches:
        for c in matches:
            if str(c.get("phone") or "") == str(phone):
                name = c.get("name") or name
                break

    # 2. Текущее состояние расписания клиента
    bookings = store.get_client_bookings(phone=phone)
    print(f"\nТекущие записи клиента {name} ({phone}):\n{_fmt(bookings)}")

    if not args.date:
        print("\nДата не указана — режим просмотра. Укажите --date, чтобы проверить/создать запись.")
        return 0

    # 3. Проверка идемпотентности: дублем считается только не-отмененная запись на то же время
    duplicate = [
        b for b in bookings
        if str(b.get("booking_date")) == args.date
        and b.get("booking_time") == args.time
        and b.get("status") not in ("cancelled", "отменен", "отменено")
    ]
    if duplicate:
        print(f"\n✓ На {args.date} в {args.time} у клиента уже есть активная запись — восстанавливать нечего:")
        print(_fmt(duplicate))
        return 0

    service = args.service or "Запись / Консультация"
    if args.notes:
        notes = args.notes
    else:
        try:
            from core.tenant import get_tenant_cabinet_address
            cabinet = get_tenant_cabinet_address(args.business_type)
        except Exception:
            cabinet = "Кабинет"
        notes = f"🏢 Кабинет: {cabinet} | Восстановлено вручную после сбоя синхронизации"

    print("\nБудет создана запись:")
    print(f"  Клиент:  {name} ({phone})")
    print(f"  Дата:    {args.date} в {args.time}")
    print(f"  Услуга:  {service}")
    print(f"  Заметка: {notes}")

    if not args.apply:
        print("\nDRY-RUN: ничего не изменено. Добавьте --apply для создания записи.")
        return 0

    booking_id = store.add_booking(
        client_name=name,
        client_phone=phone,
        service_name=service,
        booking_date=args.date,
        booking_time=args.time,
        status="new",
        notes=notes,
        tenant_id=1,
        source="manual_restore",
    )
    print(f"\n✅ Запись создана: #{booking_id}")
    print(f"\nРасписание клиента после восстановления:\n{_fmt(store.get_client_bookings(phone=phone))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import sys
import pytest
import asyncio
from datetime import datetime

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from services.dialog_engine import process_dialog_turn, build_client_crm_context
from database import get_store


def test_build_client_crm_context_separates_active_and_completed():
    gladkaya_store = get_store('gladkaya')
    test_phone = '79001312999'
    test_name = 'Владимир Тестовый'

    with gladkaya_store._get_conn() as conn:
        conn.execute('DELETE FROM bookings WHERE client_phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.execute('DELETE FROM orders WHERE phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.commit()

    gladkaya_store.add_booking(
        client_name=test_name,
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Крем для век AIVA',
        booking_date='2026-09-01',
        booking_time='11:00',
        status='completed',
        notes='🏢 Кабинет: пр. Строителей, 8 | Выдача товара: Крем для век AIVA'
    )

    gladkaya_store.add_booking(
        client_name=test_name,
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Sesderma Hidraderm (крем для век)',
        booking_date='2026-08-31',
        booking_time='11:00',
        status='confirmed',
        notes='🏢 Кабинет: пр. Строителей, 8 | Выдача товара: Sesderma Hidraderm (крем для век)'
    )

    crm_ctx = build_client_crm_context(
        store=gladkaya_store,
        sender_phone=test_phone,
        client_name=test_name,
        business_type='gladkaya'
    )

    print(f'\n[CRM Context Generated]:\n{crm_ctx}')

    assert 'АКТИВНЫЕ (ПРЕДСТОЯЩИЕ) ЗАПИСИ' in crm_ctx
    assert '31 августа' in crm_ctx
    assert 'Sesderma' in crm_ctx
    assert 'ПОДТВЕРЖДЕНА (АКТИВНА)' in crm_ctx

    assert 'АРХИВ ЗАВЕРШЕННЫХ ПРОЦЕДУР' in crm_ctx
    assert '1 сентября' in crm_ctx
    assert 'УЖЕ ПРОВЕДЕНА' in crm_ctx
    assert 'КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО' in crm_ctx


def test_sync_order_to_booking_reschedules_active_booking():
    gladkaya_store = get_store('gladkaya')
    test_phone = '79001312998'
    test_name = 'Владимир Рескедьюл'

    with gladkaya_store._get_conn() as conn:
        conn.execute('DELETE FROM bookings WHERE client_phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.execute('DELETE FROM orders WHERE phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.commit()

    comp_id = gladkaya_store.add_booking(
        client_name=test_name,
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Крем для век AIVA',
        booking_date='2026-09-01',
        booking_time='11:00',
        status='completed',
        notes='🏢 Кабинет: пр. Строителей, 8'
    )

    active_id = gladkaya_store.add_booking(
        client_name=test_name,
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Sesderma Hidraderm (крем для век)',
        booking_date='2026-08-31',
        booking_time='11:00',
        status='confirmed',
        notes='🏢 Кабинет: пр. Строителей, 8'
    )

    rescheduled_order = {
        'client_name': test_name,
        'phone': test_phone,
        'service': 'Чистка лица + Товар: Sesderma Hidraderm (крем для век)',
        'booking_time': '1 сентября в 16:00',
        'address': '🏢 Кабинет: пр. Строителей, 8',
        'descr': 'Перенос записи на вторник в 16:00',
        'status': 'confirmed',
        'amount': 3500.0,
        'business_type': 'gladkaya'
    }

    gladkaya_store.orders._sync_order_to_booking(rescheduled_order, tenant_id=1)

    bookings = gladkaya_store.get_client_bookings(phone=test_phone)
    assert len(bookings) == 2, f'Expected 2 bookings, got {len(bookings)}: {bookings}'

    comp_booking = next(b for b in bookings if b['id'] == comp_id)
    assert comp_booking['status'] == 'completed'
    assert comp_booking['booking_time'] == '11:00'

    active_booking = next(b for b in bookings if b['id'] == active_id)
    assert active_booking['booking_date'] == '2026-09-01', f'Date was not updated! {active_booking}'
    assert active_booking['booking_time'] == '16:00', f'Time was not updated! {active_booking}'
    assert active_booking['status'] == 'confirmed'


@pytest.mark.asyncio
async def test_vladimir_reschedule_dialog_flow():
    gladkaya_store = get_store('gladkaya')
    test_phone = '79001312982'
    session_id = f'whatsapp_{test_phone}@c.us'
    gladkaya_store.clear_session(session_id)

    with gladkaya_store._get_conn() as conn:
        conn.execute('DELETE FROM bookings WHERE client_phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.execute('DELETE FROM orders WHERE phone LIKE ?', (f'%{test_phone[-10:]}%',))
        conn.commit()

    gladkaya_store.add_booking(
        client_name='Владимир',
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Крем для век AIVA',
        booking_date='2026-09-01',
        booking_time='11:00',
        status='completed',
        notes='🏢 Кабинет: пр. Строителей, 8 | Выдача товара: Крем для век AIVA'
    )

    active_id = gladkaya_store.add_booking(
        client_name='Владимир',
        client_phone=test_phone,
        service_name='Чистка лица + Товар: Sesderma Hidraderm (крем для век)',
        booking_date='2026-08-31',
        booking_time='11:00',
        status='confirmed',
        notes='🏢 Кабинет: пр. Строителей, 8 | Выдача товара: Sesderma Hidraderm (крем для век)'
    )

    res = await process_dialog_turn(
        session_id=session_id,
        user_message='Здравствуйте, я записан на 31 августа на 11:00, но у меня изменились планы. Можно перенести запись на вторник в 16:00?',
        business_type='gladkaya',
        channel='whatsapp',
        chat_id=f'{test_phone}@c.us',
        sender_phone=test_phone,
        client_name='Владимир'
    )

    assert res.status == 'ok'
    print(f'\n[E2E Bot Reply]: {res.reply_text}')

    assert 'записаны на 1 сентября (вторник) в 11:00' not in res.reply_text.lower()
    assert any(kw in res.reply_text.lower() for kw in ('16:00', '16-00', 'перенес', 'перенесла', 'переписал', 'перезаписал', 'вторник', '1 сентября'))

    updated_active = gladkaya_store.bookings.get_booking_by_id(active_id)
    print(f'[E2E Updated Booking]: {updated_active}')
    assert updated_active['booking_time'] == '16:00'
    assert updated_active['booking_date'] == '2026-09-01'

    gladkaya_store.clear_session(session_id)

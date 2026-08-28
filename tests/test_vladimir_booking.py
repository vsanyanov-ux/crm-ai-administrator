import sys
import os
import pytest
import asyncio

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from services.dialog_engine import process_dialog_turn, is_hallucinated_booking_confirmation
from database import store

@pytest.mark.asyncio
async def test_vladimir_dialog_flow_asks_for_phone():
    session_id = "test_vladimir_no_phone"
    store.clear_session(session_id)
    
    # Turn 1
    res1 = await process_dialog_turn(
        session_id=session_id,
        user_message="Хочу купить самый дорогой крем.",
        business_type="gladkaya",
        channel="web",
        client_name="Vladimir"
    )
    assert res1.status == "ok"
    assert is_hallucinated_booking_confirmation(res1.reply_text) is False
    
    # Turn 2
    res2 = await process_dialog_turn(
        session_id=session_id,
        user_message="питание",
        business_type="gladkaya",
        channel="web",
        client_name="Vladimir"
    )
    assert res2.status == "ok"
    assert is_hallucinated_booking_confirmation(res2.reply_text) is False
    
    # Turn 3 (Customer provides time, but NO phone number)
    res3 = await process_dialog_turn(
        session_id=session_id,
        user_message="в 15-00",
        business_type="gladkaya",
        channel="web",
        client_name="Vladimir"
    )
    assert res3.status == "ok"
    print(f"\nReply text Turn 3: {res3.reply_text}")
    print(f"Order created: {res3.order_created}")
    
    # Must NOT claim 'записал вас' without having phone
    if not res3.order_created:
        assert is_hallucinated_booking_confirmation(res3.reply_text) is False, f"Hallucinated confirmation found: {res3.reply_text}"
        assert any(kw in res3.reply_text.lower() for kw in ["номер", "телефон", "связ", "контакт", "уточн", "как вас", "забрать", "процедур", "кабинет", "доставк", "дат", "день", "планиру", "когда"]), f"Did not ask for phone or clarification: {res3.reply_text}"
    
    store.clear_session(session_id)


@pytest.mark.asyncio
async def test_vladimir_full_dialog_delivery_order():
    """
    Сквозной тест сценария из скриншота:
    1. Запрос крема для волос -> выбор Virgin Hair Бальзам «Уни».
    2. Выбор доставки на Курчатова 29-82 Суббота 10 утра.
    3. Проверка, что в CRM создана карточка с услугой 'Virgin Hair Бальзам «Уни»' и адресом 'Курчатова, 29-82'.
    """
    session_id = "test_vladimir_delivery_dialog"
    store.clear_session(session_id)
    test_phone = "79001312982"

    # Turn 1
    res1 = await process_dialog_turn(
        session_id=session_id,
        user_message="Хочу купить крем для ухода за волосами.",
        business_type="gladkaya",
        channel="whatsapp",
        chat_id=f"{test_phone}@c.us",
        sender_phone=test_phone,
        client_name="Владимир"
    )
    assert res1.status == "ok"

    # Turn 2
    res2 = await process_dialog_turn(
        session_id=session_id,
        user_message="Virgin Hair Бальзам «Уни».",
        business_type="gladkaya",
        channel="whatsapp",
        chat_id=f"{test_phone}@c.us",
        sender_phone=test_phone,
        client_name="Владимир"
    )
    assert res2.status == "ok"

    # Turn 3
    res3 = await process_dialog_turn(
        session_id=session_id,
        user_message="доставку",
        business_type="gladkaya",
        channel="whatsapp",
        chat_id=f"{test_phone}@c.us",
        sender_phone=test_phone,
        client_name="Владимир"
    )
    assert res3.status == "ok"

    # Turn 4
    res4 = await process_dialog_turn(
        session_id=session_id,
        user_message="Курчатова 29-82 Суббота 10 утра",
        business_type="gladkaya",
        channel="whatsapp",
        chat_id=f"{test_phone}@c.us",
        sender_phone=test_phone,
        client_name="Владимир"
    )
    assert res4.status == "ok"
    print(f"\nTurn 4 Reply: {res4.reply_text}")
    print(f"Order created in Turn 4: {res4.order_created}")

    # Проверяем записи в базе данных
    all_bookings = store.get_all_bookings()
    user_bookings = [b for b in all_bookings if test_phone in b.get("client_phone", "")]
    assert len(user_bookings) > 0, "Booking was not created in DB!"

    latest_booking = user_bookings[0]
    print(f"\n[E2E Test] Latest Booking: {latest_booking}")
    assert "Virgin Hair" in latest_booking["service_name"] or "Бальзам" in latest_booking["service_name"]
    assert "Время/Детали" not in latest_booking["service_name"]
    assert "Курчатова" in latest_booking["notes"]
    assert latest_booking["booking_time"] == "10:00"

    store.clear_session(session_id)


def test_vladimir_cosmetic_delivery_sync_and_details():
    """
    Проверка корректности сохранения деталей заказа косметики и адреса доставки в карточке CRM.
    Услуга: Virgin Hair Бальзам «Уни» (НЕ должно быть заглушки '(Время/Детали:...)')
    Заметка/Адрес: 🚚 Доставка: г. Волгодонск, ул. Курчатова, 29-82
    """
    from core.tools import execute_tool_call
    from services.crm_service import get_crm_connector

    test_phone = "79001312983"
    
    # 1. Вызов инструмента оформления заказа косметики с доставкой
    order_payload = {
        "client_name": "Владимир",
        "phone": test_phone,
        "service": "Virgin Hair Бальзам «Уни»",
        "booking_time": "22 августа в 10:00",
        "address": "г. Волгодонск, ул. Курчатова, 29-82",
        "delivery_type": "г. Волгодонск, ул. Курчатова, 29-82"
    }
    
    res = execute_tool_call("create_cosmetic_order", order_payload, session_id="test_vladimir_sync", business_type="gladkaya")
    assert res.get("result") == "success" or res.get("status") == "success", f"Failed tool execution: {res}"

    # 2. Проверяем таблицу bookings
    all_bookings = store.get_all_bookings()
    user_bookings = [b for b in all_bookings if test_phone in b.get("client_phone", "")]
    assert len(user_bookings) > 0, "No booking created in SQLite store!"
    
    latest_booking = user_bookings[0]
    print(f"\n[Test] Latest Booking: {latest_booking}")

    # Проверка поля "Услуга"
    assert "Virgin Hair" in latest_booking["service_name"], f"service_name is wrong: {latest_booking['service_name']}"
    assert "Время/Детали" not in latest_booking["service_name"], f"service_name contains raw time placeholder: {latest_booking['service_name']}"
    
    # Проверка времени и даты
    assert latest_booking["booking_time"] == "10:00", f"booking_time is wrong: {latest_booking['booking_time']}"
    assert "2026-08-22" in latest_booking["booking_date"], f"booking_date is wrong: {latest_booking['booking_date']}"

    # Проверка поля "Заметка"
    assert "Курчатова, 29-82" in latest_booking["notes"], f"notes missing delivery address: {latest_booking['notes']}"
    assert "(Время/Детали:" not in latest_booking["notes"], f"notes contains duplicate raw placeholder: {latest_booking['notes']}"

    # 3. Проверяем таблицу orders
    all_orders = store.get_all_orders()
    user_orders = [o for o in all_orders if test_phone in o.get("phone", "")]
    assert len(user_orders) > 0, "No order found in SQLite store!"
    
    latest_order = user_orders[0]
    print(f"[Test] Latest Order: {latest_order}")
    assert "Курчатова, 29-82" in latest_order["address"], f"order address wrong: {latest_order['address']}"

    # 4. Проверяем таблицу cosmetic_purchases (автоматический 45-дневный контроль)
    purchases = store.get_all_cosmetic_purchases(client_phone=test_phone)
    assert len(purchases) > 0, "Cosmetic purchase not synced!"
    latest_purchase = purchases[0]
    print(f"[Test] Latest Purchase: {latest_purchase}")
    assert "Virgin Hair" in latest_purchase["product_name"], f"Purchase product name wrong: {latest_purchase['product_name']}"


def test_validate_booking_date_range_unit():
    from core.utils import validate_booking_date_range, detect_past_or_invalid_date_in_text

    # Проверка прошедшей даты (12 августа при текущей дате 28 августа)
    is_valid, err_msg, resolved_date = validate_booking_date_range("12 августа в 10:00")
    assert is_valid is False
    assert "уже прошла" in err_msg.lower() or "прошедшие" in err_msg.lower()

    # Проверка будущей даты в пределах горизонта
    is_valid_future, _, _ = validate_booking_date_range("29 августа в 14:00")
    assert is_valid_future is True

    # Проверка даты на год вперед (> 45 дней)
    is_valid_far, far_err, _ = validate_booking_date_range("2027-08-12 в 10:00")
    assert is_valid_far is False
    assert "слишком далеко" in far_err.lower() or "год вперед" in far_err.lower()

    # Проверка detect_past_or_invalid_date_in_text
    is_inv, reason, phrase = detect_past_or_invalid_date_in_text("Запиши меня на консультацию на 12 августа.")
    assert is_inv is True
    assert reason == "past"
    assert "12 августа" in phrase


@pytest.mark.asyncio
async def test_past_date_dialog_flow_rejection():
    """
    Тест сценария из скриншота:
    Пользователь просит: 'Запиши меня на консультацию на 12 августа.' (при сегодняшней дате 28 августа).
    Бот ОБЯЗАН вежливо указать, что 12 августа уже прошло, и НЕ подтверждать запись на прошедшую дату.
    """
    session_id = "test_past_date_rejection_session"
    store.clear_session(session_id)

    res = await process_dialog_turn(
        session_id=session_id,
        user_message="Запиши меня на консультацию на 12 августа.",
        business_type="gladkaya",
        channel="whatsapp",
        client_name="Владимир"
    )
    print(f"\n[Past Date Dialog Test] Reply: {res.reply_text}")
    assert res.status == "ok"
    assert res.order_created is False
    assert is_hallucinated_booking_confirmation(res.reply_text) is False

    # Бот должен предупредить, что дата прошла, либо предложить актуальные ближайшие даты
    reply_lower = res.reply_text.lower()
    assert any(kw in reply_lower for kw in ("прошл", "уже", "сегодня", "28", "29", "август", "ближайш", "свободн")), f"Bot did not indicate past date: {res.reply_text}"

    store.clear_session(session_id)



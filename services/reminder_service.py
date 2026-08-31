import asyncio
import logging
from datetime import datetime, timedelta
from database import store
from services.whatsapp_service import send_whatsapp_message
from services.telegram_service import send_telegram_message
from core.phone_utils import normalize_phone, is_valid_phone

logger = logging.getLogger("ai_admin")


def get_booking_place_name(booking: dict) -> str:
    """
    Определяет динамическое название салона, мастера или направления бизнеса для напоминания
    на основе tenant_id и профиля пользователя в БД.
    """
    tenant_id = booking.get("tenant_id", 1) or 1
    try:
        user = store.get_user_by_id(tenant_id)
        if user:
            salon_addr = (user.get("salon_address") or "").strip()
            full_name = (user.get("full_name") or "").strip()
            
            if "форма" in salon_addr.lower() or "форма" in full_name.lower():
                return "в салон «Форма»"
            if "гладкая" in full_name.lower() or "гладкая" in salon_addr.lower():
                return "к косметологу Татьяне Гладкой"
            if salon_addr and not salon_addr.startswith("г.") and not salon_addr.startswith("ул."):
                return f"в «{salon_addr}»"
            if full_name:
                return f"к мастеру {full_name}"
    except Exception:
        pass
        
    return "на процедуру"


def get_booking_address(booking: dict) -> str:
    """
    Определяет точный физический адрес для 2-часового напоминания о визите.
    Динамически берет адрес из профиля пользователя/мастера в БД, либо
    использует официальный адрес соответствующего филиала/кабинета.
    """
    tenant_id = booking.get("tenant_id", 1) or 1
    try:
        user = store.get_user_by_id(tenant_id)
        if user:
            salon_addr = (user.get("salon_address") or "").strip()
            full_name = (user.get("full_name") or "").strip()

            if salon_addr and len(salon_addr) > 5:
                return salon_addr
            if "форма" in full_name.lower():
                return "г. Волгодонск, ул. Молодёжная, 7 / ул. Ленина, 111 (салон «Форма»)"
            if "ит" in full_name.lower() or "school" in full_name.lower():
                return "г. Волгодонск, пр-т Строителей, 2Б (IT-Центр)"
    except Exception:
        pass

    if tenant_id == 2:
        return "г. Волгодонск, ул. Молодёжная, 7 / ул. Ленина, 111 (салон «Форма»)"
    elif tenant_id == 3:
        return "г. Волгодонск, пр-т Строителей, 2Б (IT-Центр)"

    # По умолчанию для флагманского кабинета косметологии Татьяны Гладкой
    return "г. Волгодонск, проспект Строителей, 8 (салон «Мята»)"


def parse_booking_datetime(booking: dict) -> datetime | None:
    """Безопасно парсит дату и время записи из базы данных."""
    b_date_str = booking.get("booking_date")
    b_time_str = booking.get("booking_time") or "12:00"

    if not b_date_str:
        return None

    clean_time = b_time_str.strip()
    if len(clean_time) > 5:
        clean_time = clean_time[:5]

    dt_str = f"{b_date_str.strip()} {clean_time}"

    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            continue

    logger.debug(f"[AutoReminder] Не удалось распарсить дату/время записи ID {booking.get('id')}: {dt_str}")
    return None


def _send_booking_message(booking: dict, message_text: str, reminder_tag: str) -> bool:
    """
    Универсальная отправка напоминания в WhatsApp или Telegram с сохранением в историю диалога.
    """
    raw_phone = booking.get("client_phone", "")
    booking_id = booking.get("id")
    sent = False

    # 1. Отправка через WhatsApp
    if raw_phone and is_valid_phone(raw_phone, allow_dummy=True):
        phone = normalize_phone(raw_phone)
        whatsapp_chat_id = f"{phone}@c.us"
        try:
            send_whatsapp_message(whatsapp_chat_id, message_text)
            sent = True
            logger.info(f"[AutoReminder] WhatsApp напоминание ({reminder_tag}) отправлено клиенту {phone} (Запись ID {booking_id})")
        except Exception as we:
            logger.error(f"[AutoReminder] Ошибка отправки WhatsApp ({reminder_tag}) клиенту {phone}: {we}")

    # 2. Если указан цифровой telegram_chat_id
    elif raw_phone and str(raw_phone).isdigit() and len(str(raw_phone)) > 5:
        try:
            send_telegram_message(int(raw_phone), message_text)
            sent = True
            logger.info(f"[AutoReminder] Telegram напоминание ({reminder_tag}) отправлено в chat_id {raw_phone} (Запись ID {booking_id})")
        except Exception as te:
            logger.error(f"[AutoReminder] Ошибка отправки Telegram ({reminder_tag}) в chat_id {raw_phone}: {te}")

    if sent:
        # Сохраняем в контекст сессии ИИ
        try:
            phone_key = normalize_phone(raw_phone) if is_valid_phone(raw_phone, allow_dummy=True) else str(raw_phone)
            session_id = f"whatsapp_{phone_key}@c.us" if is_valid_phone(raw_phone, allow_dummy=True) else str(raw_phone)
            store.append_session_message(session_id, "assistant", message_text)
        except Exception as se:
            logger.debug(f"[AutoReminder] Не удалось записать в сессию: {se}")

    return sent


def check_and_send_24h_reminders() -> int:
    """
    Проверяет все записи клиентов в БД и отправляет напоминание за 24 часа
    (для записей, до которых осталось от 18 до 28 часов), если напоминание ещё не отправлялось.
    Возвращает количество отправленных напоминаний.
    """
    now = datetime.now()
    sent_count = 0

    try:
        bookings = store.get_all_bookings()
    except Exception as e:
        logger.error(f"[AutoReminder] Ошибка при получении списка записей из БД: {e}")
        return 0

    for booking in bookings:
        try:
            status = str(booking.get("status", "")).lower()
            if status in ("cancelled", "completed", "отменен", "выполнен"):
                continue

            if booking.get("reminder_sent_24h"):
                continue

            booking_dt = parse_booking_datetime(booking)
            if not booking_dt:
                continue

            time_diff = booking_dt - now

            # Окно отправки: от 18 до 28 часов до приёма
            if timedelta(hours=18) <= time_diff <= timedelta(hours=28):
                client_name = booking.get("client_name") or "уважаемый клиент"
                service_name = booking.get("service_name") or "приём"
                formatted_date = booking_dt.strftime("%d.%m.%Y")
                formatted_time = booking_dt.strftime("%H:%M")
                place_text = get_booking_place_name(booking)

                message_text = (
                    f"Здравствуйте, {client_name}! 👋\n\n"
                    f"Напоминаем, что вы записаны {place_text}:\n"
                    f"🗓 Дата: завтра ({formatted_date})\n"
                    f"⏰ Время: {formatted_time}\n"
                    f"💆‍♀️ Услуга: {service_name}\n\n"
                    f"Пожалуйста, подтвердите ваш визит ответным сообщением или предупредите, если планируете перенести запись. До встречи! ❤️"
                )

                if _send_booking_message(booking, message_text, reminder_tag="24h"):
                    booking_id = booking.get("id")
                    if booking_id:
                        store.mark_booking_reminder_sent(booking_id, reminder_type="24h")
                    sent_count += 1

        except Exception as item_err:
            logger.error(f"[AutoReminder] Ошибка при обработке записи ID {booking.get('id')} (24h): {item_err}")

    return sent_count


def check_and_send_2h_reminders() -> int:
    """
    Проверяет все записи клиентов в БД и отправляет экспресс-напоминание за 2 часа до визита
    (для записей, до которых осталось от 30 минут до 2.5 часов) с указанием адреса кабинета/салона.
    Возвращает количество отправленных напоминаний.
    """
    now = datetime.now()
    sent_count = 0

    try:
        bookings = store.get_all_bookings()
    except Exception as e:
        logger.error(f"[AutoReminder] Ошибка при получении списка записей из БД: {e}")
        return 0

    for booking in bookings:
        try:
            status = str(booking.get("status", "")).lower()
            if status in ("cancelled", "completed", "отменен", "выполнен"):
                continue

            if booking.get("reminder_sent_2h"):
                continue

            booking_dt = parse_booking_datetime(booking)
            if not booking_dt:
                continue

            time_diff = booking_dt - now

            # Окно отправки: от 30 минут до 2 часов 30 минут до приёма
            if timedelta(minutes=30) <= time_diff <= timedelta(hours=2, minutes=30):
                client_name = booking.get("client_name") or "уважаемый клиент"
                service_name = booking.get("service_name") or "приём"
                formatted_time = booking_dt.strftime("%H:%M")
                place_text = get_booking_place_name(booking)
                address_text = get_booking_address(booking)

                message_text = (
                    f"Здравствуйте, {client_name}! 👋\n\n"
                    f"Ждём вас сегодня {place_text} через 2 часа:\n"
                    f"⏰ Время: {formatted_time}\n"
                    f"💆‍♀️ Услуга: {service_name}\n"
                    f"📍 Адрес: {address_text}\n\n"
                    f"Если у вас возникнут сложности с поиском входа или вы задерживаетесь, пожалуйста, напишите нам! До скорой встречи! ❤️"
                )

                if _send_booking_message(booking, message_text, reminder_tag="2h"):
                    booking_id = booking.get("id")
                    if booking_id:
                        store.mark_booking_reminder_sent(booking_id, reminder_type="2h")
                    sent_count += 1

        except Exception as item_err:
            logger.error(f"[AutoReminder] Ошибка при обработке записи ID {booking.get('id')} (2h): {item_err}")

    return sent_count


def check_and_send_all_booking_reminders() -> dict:
    """
    Запускает комплексную проверку всех типов напоминаний о визитах (за 24 часа и за 2 часа).
    Возвращает статистику отправки.
    """
    sent_24h = check_and_send_24h_reminders()
    sent_2h = check_and_send_2h_reminders()
    return {
        "sent_24h": sent_24h,
        "sent_2h": sent_2h,
        "total": sent_24h + sent_2h
    }


async def reminder_loop(interval_seconds: int = 900):
    """
    Фоновый бесконечный цикл проверки и отправки напоминаний о визитах (24h и 2h).
    По умолчанию запускается каждые 15 минут (900 сек).
    """
    logger.info("[AutoReminder] Фоновый сервис автонапоминаний о записях (24ч и 2ч) запущен.")
    while True:
        try:
            loop = asyncio.get_event_loop()
            res = await loop.run_in_executor(None, check_and_send_all_booking_reminders)
            if res.get("total", 0) > 0:
                logger.info(f"[AutoReminder] Успешно отправлено напоминаний: 24h={res.get('sent_24h')}, 2h={res.get('sent_2h')}")
        except Exception as e:
            logger.error(f"[AutoReminder] Исключение в фоновом цикле автонапоминаний: {e}")
        
        await asyncio.sleep(interval_seconds)


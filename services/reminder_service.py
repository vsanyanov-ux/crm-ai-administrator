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


def check_and_send_24h_reminders() -> int:
    """
    Проверяет все записи клиентов в БД и отправляет напоминание за 24 часа
    (для записей, до которых осталось от 23 до 25 часов), если напоминание ещё не отправлялось.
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

            # Пропускаем, если уже отправляли
            if booking.get("reminder_sent_24h"):
                continue

            b_date_str = booking.get("booking_date")
            b_time_str = booking.get("booking_time") or "12:00"

            if not b_date_str:
                continue

            # Очищаем время от секунд при необходимости (например, 14:00:00 -> 14:00)
            clean_time = b_time_str.strip()
            if len(clean_time) > 5:
                clean_time = clean_time[:5]

            dt_str = f"{b_date_str.strip()} {clean_time}"
            
            try:
                booking_dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M")
            except ValueError:
                # Оценка альтернативного формата DD.MM.YYYY
                try:
                    booking_dt = datetime.strptime(dt_str, "%d.%m.%Y %H:%M")
                except ValueError:
                    logger.debug(f"[AutoReminder] Не удалось распарсить дату/время записи ID {booking.get('id')}: {dt_str}")
                    continue

            time_diff = booking_dt - now

            # Окно отправки: от 2 до 26 часов до приёма (гарантирует отправку накануне, даже если запись создана поздно или сервис проверил позже)
            if timedelta(hours=2) <= time_diff <= timedelta(hours=26):
                client_name = booking.get("client_name") or "уважаемый клиент"
                service_name = booking.get("service_name") or "приём"
                raw_phone = booking.get("client_phone", "")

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

                sent = False

                # 1. Отправка через WhatsApp
                if raw_phone and is_valid_phone(raw_phone):
                    phone = normalize_phone(raw_phone)
                    whatsapp_chat_id = f"{phone}@c.us"
                    try:
                        send_whatsapp_message(whatsapp_chat_id, message_text)
                        sent = True
                        logger.info(f"[AutoReminder] WhatsApp напоминание за 24ч отправлено клиенту {phone} (Запись ID {booking.get('id')})")
                    except Exception as we:
                        logger.error(f"[AutoReminder] Ошибка отправки WhatsApp клиенту {phone}: {we}")

                # 2. Если телефон не валиден, но есть telegram_chat_id (если хранится в notes/client_phone)
                elif raw_phone and str(raw_phone).isdigit() and len(str(raw_phone)) > 5:
                    try:
                        send_telegram_message(int(raw_phone), message_text)
                        sent = True
                        logger.info(f"[AutoReminder] Telegram напоминание за 24ч отправлено в chat_id {raw_phone} (Запись ID {booking.get('id')})")
                    except Exception as te:
                        logger.error(f"[AutoReminder] Ошибка отправки Telegram в chat_id {raw_phone}: {te}")

                if sent:
                    booking_id = booking.get("id")
                    if booking_id:
                        store.mark_booking_reminder_sent(booking_id, reminder_type="24h")
                    sent_count += 1

        except Exception as item_err:
            logger.error(f"[AutoReminder] Ошибка при обработке записи ID {booking.get('id')}: {item_err}")

    return sent_count


async def reminder_loop(interval_seconds: int = 900):
    """
    Фоновый бесконечный цикл проверки и отправки напоминаний.
    По умолчанию запускается каждые 15 минут (900 сек).
    """
    logger.info("[AutoReminder] Фоновый сервис автонапоминаний запущен.")
    while True:
        try:
            loop = asyncio.get_event_loop()
            count = await loop.run_in_executor(None, check_and_send_24h_reminders)
            if count > 0:
                logger.info(f"[AutoReminder] Успешно обработано и отправлено напоминаний: {count}")
        except Exception as e:
            logger.error(f"[AutoReminder] Исключение в фоновом цикле автонапоминаний: {e}")
        
        await asyncio.sleep(interval_seconds)

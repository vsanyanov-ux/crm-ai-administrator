import asyncio
import logging
from datetime import datetime, timedelta
from database import store
from services.whatsapp_service import send_whatsapp_message
from services.telegram_service import send_telegram_message
from core.phone_utils import normalize_phone, is_valid_phone
from core.utils import get_msk_now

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
    except Exception as e:
        logger.debug(f"[Reminder] Ошибка определения локации процедуры: {e}")
        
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
    except Exception as e:
        logger.debug(f"[AutoReminder] Ошибка получения адреса филиала {tenant_id}: {e}")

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

    from services.campaign_manager import is_client_opted_out
    if raw_phone and is_client_opted_out(store=store, phone=raw_phone):
        logger.info(f"[AutoReminder] Клиент {raw_phone} в стоп-листе. Напоминание ({reminder_tag}, Запись ID {booking_id}) пропущено.")
        return False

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
    (для записей, до которых осталось от 18 до 28 часов по местному времени МСК), если напоминание ещё не отправлялось.
    Возвращает количество отправленных напоминаний.
    """
    now = get_msk_now()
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

            # Защита: не отправлять напоминания для уже наступивших/прошедших записей
            if time_diff.total_seconds() <= 0:
                continue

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
    (для записей, до которых осталось от 30 минут до 2.5 часов по местному времени МСК) с указанием адреса кабинета/салона.
    Возвращает количество отправленных напоминаний.
    """
    now = get_msk_now()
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

            # Защита: ни в коем случае не отправлять 2-часовое напоминание для уже наступивших/прошедших записей
            if time_diff.total_seconds() <= 0:
                continue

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


def check_and_send_noshow_followups() -> int:
    """
    Проверяет записи, время которых уже прошло (от 1 часа до 6 часов назад),
    но клиент не пришел (статус не 'completed'/'выполнен'/'отменен'),
    и отправляет мягкое заботливое сообщение с предложением перенести визит.
    """
    now = datetime.now()
    sent_count = 0

    try:
        bookings = store.get_all_bookings()
    except Exception as e:
        logger.error(f"[AutoReminder] Ошибка при получении списка записей из БД для No-Show: {e}")
        return 0

    for booking in bookings:
        try:
            status = str(booking.get("status", "")).strip().lower()
            if status in ("completed", "выполнен", "выполнено", "проведено", "завершен", "оплачено", "cancelled", "отменен", "отменено", "отменена"):
                continue

            if booking.get("reminder_sent_noshow"):
                continue

            booking_dt = parse_booking_datetime(booking)
            if not booking_dt:
                continue

            # Окно отправки: прошло от 1 часа до 6 часов после запланированного времени визита
            time_passed = now - booking_dt
            if timedelta(hours=1) <= time_passed <= timedelta(hours=6):
                client_name = booking.get("client_name") or "уважаемый клиент"
                service_name = booking.get("service_name") or "приём"
                place_text = get_booking_place_name(booking)

                message_text = (
                    f"Здравствуйте, {client_name}! 👋\n\n"
                    f"Мы ждали вас сегодня {place_text} на процедуру {service_name}, но вы не смогли подойти.\n"
                    f"Очень надеемся, что у вас всё в порядке! ❤️\n\n"
                    f"Подскажите, пожалуйста, перенести вашу запись на другой удобный день на этой или следующей неделе? "
                    f"Я с удовольствием помогу подобрать удобное свободное окошко!"
                )

                if _send_booking_message(booking, message_text, reminder_tag="noshow"):
                    booking_id = booking.get("id")
                    if booking_id:
                        store.mark_booking_reminder_sent(booking_id, reminder_type="noshow")
                        # Мягко обновляем статус записи на no_show, если он еще стоял как new/pending/confirmed
                        if status in ("new", "pending", "confirmed", "ожидает", "подтверждена"):
                            try:
                                store.update_booking_status(booking_id, "no_show")
                            except Exception as e:
                                logger.debug(f"[AutoReminder] Не удалось перевести статус записи {booking_id} в no_show: {e}")
                    sent_count += 1

        except Exception as item_err:
            logger.error(f"[AutoReminder] Ошибка при обработке записи ID {booking.get('id')} (noshow): {item_err}")

    return sent_count


def check_and_send_all_booking_reminders() -> dict:
    """
    Запускает комплексную проверку всех типов напоминаний о визитах (за 24 часа, за 2 часа и No-Show фоллоу-апы).
    Возвращает статистику отправки.
    """
    sent_24h = check_and_send_24h_reminders()
    sent_2h = check_and_send_2h_reminders()
    sent_noshow = check_and_send_noshow_followups()
    return {
        "sent_24h": sent_24h,
        "sent_2h": sent_2h,
        "sent_noshow": sent_noshow,
        "total": sent_24h + sent_2h + sent_noshow
    }


async def reminder_loop(interval_seconds: int = 900):
    """
    Фоновый бесконечный цикл проверки и отправки напоминаний о визитах (24h, 2h и No-Show).
    По умолчанию запускается каждые 15 минут (900 сек).
    """
    logger.info("[AutoReminder] Фоновый сервис автонапоминаний о записях (24ч, 2ч и No-Show) запущен.")
    while True:
        try:
            loop = asyncio.get_event_loop()
            res = await loop.run_in_executor(None, check_and_send_all_booking_reminders)
            if res.get("total", 0) > 0:
                logger.info(f"[AutoReminder] Успешно отправлено уведомлений: 24h={res.get('sent_24h')}, 2h={res.get('sent_2h')}, noshow={res.get('sent_noshow')}")
        except Exception as e:
            logger.error(f"[AutoReminder] Исключение в фоновом цикле автонапоминаний: {e}")
        
        await asyncio.sleep(interval_seconds)


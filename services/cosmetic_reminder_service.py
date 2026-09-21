import asyncio
import logging
from datetime import datetime, timedelta
from database import store
from services.whatsapp_service import send_whatsapp_message
from services.telegram_service import send_telegram_message
from core.phone_utils import normalize_phone, is_valid_phone
from core.fio_utils import extract_first_name

logger = logging.getLogger("ai_admin")


def get_personalized_cosmetic_reminder_text(client_name: str, product_name: str, product_type: str = "cream") -> str:
    """
    Генерирует бережное, заботливое сообщение с напоминанием о том,
    что средство домашнего ухода (крем, сыворотка, уход за волосами) подходит к концу.
    """
    name = extract_first_name(client_name or "") or "клиент"
    product = (product_name or "уходовое средство").strip()

    if product_type == "hair" or any(w in product.lower() for w in ("шампун", "бальзам", "волос", "ute", "myrica")):
        return (
            f"Здравствуйте, {name}! 🌸\n\n"
            f"Примерно полтора месяца назад мы подбирали вам {product}. "
            f"Подскажите, как ощущения волос и кожи головы? Флакончик, скорее всего, уже подходит к концу — "
            f"подсказать, повторяем уход или скорректируем средства под текущее состояние? 🌿"
        )
    else:
        return (
            f"Здравствуйте, {name}! 🌸\n\n"
            f"Примерно полтора месяца назад мы подбирали вам {product}. "
            f"Подскажите, как ощущения вашей кожи? Баночка, скорее всего, уже подходит к концу — "
            f"подсказать, повторяем его или скорректируем уход под новый сезон? 🌿"
        )


def check_and_send_cosmetic_reminders(target_date: str = None) -> int:
    """
    Проверяет все покупки косметики в БД, по которым наступил срок напоминания (через 45-60 дней),
    и отправляет персональное заботливое сообщение клиенту в WhatsApp / Telegram.
    Возвращает количество успешно отправленных напоминаний.
    """
    sent_count = 0

    try:
        due_purchases = store.get_due_cosmetic_purchases(target_date=target_date)
    except Exception as e:
        logger.error(f"[CosmeticReminder] Ошибка при получении покупок из БД: {e}")
        return 0

    if not due_purchases:
        return 0

    for purchase in due_purchases:
        purchase_id = purchase.get("id")
        client_name = purchase.get("client_name") or ""
        raw_phone = purchase.get("client_phone") or ""
        product_name = purchase.get("product_name") or "крем"
        product_type = purchase.get("product_type") or "cream"
        tenant_id = purchase.get("tenant_id", 1) or 1

        if not raw_phone:
            continue

        # Проверяем безопасность: не стоит ли пауза ИИ на диалоге с оператором
        norm_phone = normalize_phone(raw_phone)
        session_id = f"whatsapp_{norm_phone}@c.us" if norm_phone else str(raw_phone)
        try:
            state = store.get_session_state(session_id)
            if state and state.get("ai_paused"):
                logger.info(f"[CosmeticReminder] Пропуск {raw_phone}: диалог на паузе у оператора")
                continue
        except Exception as e:
            logger.warning(f"[CosmeticReminder] Ошибка проверки состояния сессии {session_id}: {e}")

        message_text = get_personalized_cosmetic_reminder_text(
            client_name=client_name,
            product_name=product_name,
            product_type=product_type
        )

        sent = False

        # 1. Отправка через WhatsApp
        if is_valid_phone(raw_phone):
            whatsapp_chat_id = f"{norm_phone}@c.us"
            try:
                send_whatsapp_message(whatsapp_chat_id, message_text)
                sent = True
                logger.info(f"[CosmeticReminder] WhatsApp напоминание о {product_name} отправлено клиенту {norm_phone} (Покупка ID {purchase_id})")
            except Exception as we:
                logger.error(f"[CosmeticReminder] Ошибка отправки WhatsApp клиенту {norm_phone}: {we}")

        # 2. Если телефон числовой chat_id Telegram
        elif str(raw_phone).isdigit() and len(str(raw_phone)) > 5:
            try:
                send_telegram_message(int(raw_phone), message_text)
                sent = True
                logger.info(f"[CosmeticReminder] Telegram напоминание о {product_name} отправлено в chat_id {raw_phone} (Покупка ID {purchase_id})")
            except Exception as te:
                logger.error(f"[CosmeticReminder] Ошибка отправки Telegram в chat_id {raw_phone}: {te}")

        if sent:
            # Сохраняем сообщение в историю сессии, чтобы ИИ видел контекст при ответе клиента
            try:
                store.append_session_message(session_id, "assistant", message_text)
                cur_state = store.get_session_state(session_id) or {}
                cur_state["reactivation_message"] = message_text
                cur_state["last_cosmetic_product"] = product_name
                store.save_session_state(session_id, cur_state)
            except Exception as se:
                logger.warning(f"[CosmeticReminder] Не удалось сохранить контекст сессии {session_id}: {se}")

            if purchase_id:
                store.mark_cosmetic_reminder_sent(purchase_id)
            sent_count += 1

    return sent_count


async def cosmetic_reminder_loop(interval_seconds: int = 3600):
    """
    Фоновый бесконечный цикл проверки и отправки напоминаний о косметике (каждый час по умолчанию).
    """
    logger.info("[CosmeticReminder] Фоновый сервис автонапоминаний о косметике запущен.")
    while True:
        try:
            loop = asyncio.get_event_loop()
            count = await loop.run_in_executor(None, check_and_send_cosmetic_reminders)
            if count > 0:
                logger.info(f"[CosmeticReminder] Успешно обработано и отправлено напоминаний: {count}")
        except Exception as e:
            logger.error(f"[CosmeticReminder] Исключение в фоновом цикле напоминаний о косметике: {e}")

        await asyncio.sleep(interval_seconds)

import logging
import urllib.parse
from datetime import datetime
from typing import Dict, Any, Optional

from core.phone_utils import normalize_phone, is_valid_phone, format_display_phone
from database import get_store
from services.whatsapp_service import send_whatsapp_message, get_whatsapp_provider
from services.sms_service import send_sms
from services.journey_service import STAGE_GREETING

logger = logging.getLogger("ai_admin.call_bridge")


def format_bridge_message(
    template: str,
    caller_phone: str,
    telegram_bot_username: str = "GladkayaBeautyBot",
    whatsapp_phone: str = "79001312982",
    business_type: str = "gladkaya"
) -> str:
    """
    Формирует персонализированный текст сообщения с прямыми ссылками на Telegram/WhatsApp бота.
    """
    # Формируем deep-ссылку на Telegram бота
    tg_username = telegram_bot_username.lstrip("@").strip()
    if tg_username:
        tg_link = f"https://t.me/{tg_username}?start=call_{caller_phone}"
    else:
        tg_link = ""

    # Ссылка на WhatsApp
    wa_clean = normalize_phone(whatsapp_phone)
    if wa_clean:
        prefill = urllib.parse.quote("Здравствуйте! Я звонила, хочу записаться.")
        wa_link = f"https://wa.me/{wa_clean}?text={prefill}"
    else:
        wa_link = ""

    # Основная ссылка по умолчанию (Telegram или WhatsApp)
    primary_link = tg_link or wa_link

    # Подстановка переменных
    text = template
    text = text.replace("{link}", primary_link)
    text = text.replace("{tg_link}", tg_link)
    text = text.replace("{telegram_link}", tg_link)
    text = text.replace("{wa_link}", wa_link)
    text = text.replace("{whatsapp_link}", wa_link)
    text = text.replace("{phone}", format_display_phone(caller_phone))
    
    return text.strip()


def handle_incoming_call(
    raw_phone: str,
    provider: str = "generic",
    call_type: str = "missed",
    business_type: str = "gladkaya",
    caller_name: str = "",
    force: bool = False
) -> Dict[str, Any]:
    """
    Основная точка входа для обработки звонка (пропущенный/занято/входящий).
    Переводит звонящего клиента в мессенджер к ИИ-администратору.
    """
    biz = (business_type or "gladkaya").lower().strip()
    store = get_store(biz)

    # 1. Нормализация номера телефона
    caller_phone = normalize_phone(raw_phone)
    if not caller_phone or not is_valid_phone(caller_phone):
        logger.warning(f"[Call Bridge] Невалидный номер телефона: {raw_phone}")
        store.log_call_bridge_event(
            caller_phone=caller_phone or "invalid",
            raw_phone=str(raw_phone),
            provider=provider,
            call_type=call_type,
            status="invalid_phone",
            business_type=biz
        )
        return {
            "success": False,
            "error": f"Невалидный номер телефона: '{raw_phone}'. Требуется 11 цифр (например, +79991234567).",
            "phone": raw_phone
        }

    # 2. Загрузка настроек моста
    settings = store.get_call_bridge_settings(biz)
    if not settings.get("enabled", True) and not force:
        logger.info(f"[Call Bridge] Мост звонков отключен в настройках для бизнеса '{biz}'. Пропускаем.")
        store.log_call_bridge_event(
            caller_phone=caller_phone,
            raw_phone=str(raw_phone),
            provider=provider,
            call_type=call_type,
            status="disabled",
            business_type=biz
        )
        return {
            "success": False,
            "status": "disabled",
            "message": "Мост звонков выключен в настройках бизнеса."
        }

    # 3. Защита от дублей / спама (Rate-limiting)
    rate_limit_minutes = int(settings.get("rate_limit_minutes", 15))
    if not force:
        recent_call = store.get_recent_call_event_by_phone(caller_phone, minutes=rate_limit_minutes, business_type=biz)
        if recent_call and recent_call.get("status") in ("sent", "rate_limited"):
            logger.info(f"[Call Bridge] Номер {caller_phone} уже получил сообщение за последние {rate_limit_minutes} мин. Пропускаем.")
            store.log_call_bridge_event(
                caller_phone=caller_phone,
                raw_phone=str(raw_phone),
                provider=provider,
                call_type=call_type,
                status="rate_limited",
                business_type=biz
            )
            return {
                "success": True,
                "status": "rate_limited",
                "phone": caller_phone,
                "message": f"Сообщение уже отправлялось этому клиенту менее {rate_limit_minutes} минут назад."
            }

    # 4. Формирование текста сообщения
    template = settings.get("message_template") or (
        "Здравствуйте! Не успела ответить на звонок — сейчас на процедуре. "
        "Наш ИИ-администратор на связи 24/7, готов ответить на любые вопросы и записать вас онлайн: {link}"
    )
    telegram_bot = settings.get("telegram_bot_username") or "GladkayaBeautyBot"
    whatsapp_num = settings.get("whatsapp_phone") or "79001312982"

    message_text = format_bridge_message(
        template=template,
        caller_phone=caller_phone,
        telegram_bot_username=telegram_bot,
        whatsapp_phone=whatsapp_num,
        business_type=biz
    )

    preferred_channel = settings.get("preferred_channel", "whatsapp_first")
    channel_used = []
    delivery_results = {}

    # 5. Отправка в WhatsApp (если включено)
    if preferred_channel in ("whatsapp_first", "whatsapp_only", "both"):
        try:
            wa_chat_id = f"{caller_phone}@c.us"
            wa_res = send_whatsapp_message(wa_chat_id, message_text)
            delivery_results["whatsapp"] = wa_res
            channel_used.append("whatsapp")
            logger.info(f"[Call Bridge] WhatsApp отправлен на {caller_phone}: {wa_res}")
        except Exception as e:
            logger.error(f"[Call Bridge] Ошибка отправки WhatsApp на {caller_phone}: {e}")
            delivery_results["whatsapp_error"] = str(e)

    # 6. Отправка в SMS (если sms_only, both, или fallback при отсутствии WhatsApp)
    sms_needed = (preferred_channel in ("sms_only", "both")) or (
        preferred_channel == "whatsapp_first" and (
            get_whatsapp_provider() == "mock" or "whatsapp_error" in delivery_results
        )
    )

    if sms_needed:
        sms_provider = settings.get("sms_provider", "mock")
        sms_key = settings.get("sms_api_key", "")
        try:
            sms_res = send_sms(caller_phone, message_text, provider=sms_provider, api_key=sms_key)
            delivery_results["sms"] = sms_res
            channel_used.append("sms")
            logger.info(f"[Call Bridge] SMS ({sms_provider}) отправлено на {caller_phone}: {sms_res}")
        except Exception as e:
            logger.error(f"[Call Bridge] Ошибка отправки SMS на {caller_phone}: {e}")
            delivery_results["sms_error"] = str(e)

    # 7. Фиксация клиента и лида в CRM
    existing_clients = store.get_all_clients()
    client_exists = any(normalize_phone(c.get("phone", "")) == caller_phone for c in existing_clients)
    
    if not client_exists:
        client_name = caller_name or f"Лид со звонка ({caller_phone[-4:]})"
        try:
            store.add_client(
                name=client_name,
                phone=caller_phone,
                balance="0.00",
                source="call_bridge"
            )
            logger.info(f"[Call Bridge] Создан новый клиент в CRM: {client_name} ({caller_phone})")
        except Exception as e:
            logger.error(f"[Call Bridge] Не удалось сохранить клиента в CRM: {e}")

    # 8. Логирование касания Customer Journey (CJM)
    try:
        session_id = f"phone_{caller_phone}"
        store.log_journey_event(
            session_id=session_id,
            stage=STAGE_GREETING,
            previous_stage=None,
            business_type=biz,
            client_phone=caller_phone,
            turn_count=1
        )
    except Exception as e:
        logger.debug(f"[Call Bridge] Ошибка фиксации JourneyEvent: {e}")

    # 9. Запись в журнал событий моста звонков
    channels_str = "+".join(channel_used) if channel_used else "none"
    event_id = store.log_call_bridge_event(
        caller_phone=caller_phone,
        raw_phone=str(raw_phone),
        provider=provider,
        call_type=call_type,
        status="sent",
        channel_used=channels_str,
        message_sent=message_text,
        business_type=biz
    )

    return {
        "success": True,
        "event_id": event_id,
        "phone": caller_phone,
        "formatted_phone": format_display_phone(caller_phone),
        "status": "sent",
        "channels": channel_used,
        "message": message_text,
        "delivery": delivery_results
    }

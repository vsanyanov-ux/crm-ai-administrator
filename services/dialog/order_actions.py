# -*- coding: utf-8 -*-
"""Выполнение инструментов CRM (отмена и создание записей/заказов), памятки и 152-ФЗ."""

import logging
import re

from llm import clean_response_text, extract_cancel_json
from services.order_service import resolve_real_phone, validate_order_data

logger = logging.getLogger("ai_admin")


def _apply_order_and_cancel_tools(
    session_id: str,
    ai_raw_reply: str,
    order_data: dict,
    cleaned_reply: str,
    business_type: str,
    sender_phone: str,
    chat_id: str,
    client_name: str,
    session_state: dict,
    active_store,
) -> tuple[bool, str]:
    """Выполняет отмену записи или создание лида/заказа в CRM через ADK Tool Dispatcher."""
    cancel_data = extract_cancel_json(ai_raw_reply)
    if cancel_data:
        logger.info(f"[DialogEngine] Сессия {session_id}. Отмена записи от ИИ: {cancel_data}")
        resolved_cancel_phone = (
            cancel_data.get("phone")
            or sender_phone
            or (order_data.get("phone") if order_data else None)
            or session_state.get("real_phone")
            or session_state.get("phone")
            or resolve_real_phone(
                order_phone=cancel_data.get("phone"),
                sender_phone=sender_phone,
                chat_id=chat_id,
                client_name=client_name or cancel_data.get("client_name"),
                store=active_store,
                session_id=session_id,
            )
        )
        resolved_client_name = (
            cancel_data.get("client_name")
            or client_name
            or session_state.get("client_name")
            or session_state.get("name")
            or "Клиент"
        )
        from core.tools import execute_tool_call

        execute_tool_call(
            "cancel_appointment",
            {
                "phone": resolved_cancel_phone or "",
                "client_name": resolved_client_name,
                "booking_time": cancel_data.get("booking_time", ""),
                "business_type": business_type,
                "reason": cancel_data.get("reason", "Отмена по запросу клиента"),
                "confirmed": True,
            },
            session_id=session_id,
            business_type=business_type,
        )
        if order_data and isinstance(order_data, dict):
            act_low = str(order_data.get("action", "")).lower()
            st_low = str(order_data.get("status", "")).lower()
            if act_low in ("cancel", "cancelled", "отмена", "отменить") or st_low in ("cancelled", "отменен", "отменено"):
                order_data = {}

    order_created = False
    if order_data:
        is_valid, _ = validate_order_data(order_data, business_type)
        if is_valid:
            logger.info(f"[DialogEngine] Сессия {session_id}. Валидный заказ: {order_data}. Отправка в CRM через ADK...")
            from core.tools import execute_tool_call

            srv_name_lower = str(order_data.get("service", "")).lower()
            is_proc = any(
                kw in srv_name_lower
                for kw in ("чистк", "пилинг", "карбокси", "консультац", "диагностик", "разбор", "урок", "стрижк", "массаж", "прием")
            )
            biz_check = (business_type or "gladkaya").lower().strip()
            cosm_kw = (
                "крем", "сыворотк", "бальзам", "шампунь", "маск", "тоник", "лосьон", "флюид",
                "ute", "myrica", "virgin", "aiva", "celimax", "sesderma", "angio", "bioderma", "доставка", "покупк", "товар",
            )
            is_cosmetic = (
                not is_proc
                and biz_check not in ("it_school", "school", "cyberschool", "new_generation")
                and any(kw in srv_name_lower for kw in cosm_kw)
            )
            tool_name = "create_cosmetic_order" if is_cosmetic else "book_cabinet_appointment"
            crm_result = execute_tool_call(tool_name, order_data, session_id=session_id, business_type=business_type)

            if crm_result.get("result") == "success" or crm_result.get("status") == "success":
                order_created = True
                logger.info(f"[DialogEngine] Сессия {session_id}. Запись успешно создана в CRM через ADK Tool '{tool_name}'!")
                if session_state.pop("checked_date", None) is not None or session_state.pop("checked_time", None) is not None:
                    active_store.save_session_state(session_id, session_state)

                from core.tenant import get_tenant_cabinet_address, resolve_business_type

                biz_slug = resolve_business_type(business_type=business_type)
                if biz_slug not in ("it_school", "school") and not is_cosmetic:
                    srv_str = str(order_data.get("service", "")).lower()
                    rep_low = cleaned_reply.lower()

                    cabinet_address = get_tenant_cabinet_address(biz_slug)
                    try:
                        u = active_store.get_user_by_id(1)
                        if not u:
                            all_u = active_store.get_all_users()
                            if all_u:
                                u = all_u[0]
                        if u and (u.get("salon_address") or "").strip():
                            cabinet_address = u.get("salon_address").strip()
                    except Exception as e:
                        logger.debug(f"[DialogEngine] Ошибка получения salon_address: {e}")

                    addr_keyword = cabinet_address.lower().split(",")[0].strip() if cabinet_address and cabinet_address != "Кабинет" else ""
                    keywords_to_check = ["памятк", "рекомендац", "макияж", "скраб", "кислот"]
                    if addr_keyword and len(addr_keyword) > 3:
                        keywords_to_check.append(addr_keyword)

                    if not any(kw in rep_low for kw in keywords_to_check):
                        if any(kw in srv_str for kw in ("чистк", "комбинированн")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: в день процедуры не наносите плотный макияж, за 2–3 дня воздержитесь от скрабов и кислот. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("желт", "жёлт", "ретино")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: за 4–5 дней до процедуры отмените средства с ретинолом и кислотами. После пилинга обязательна защита SPF 50. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("пилинг", "карбокси", "biorepeel", "prx")):
                            cleaned_reply += f"\n\n💡 Памятка перед визитом: за 2–3 дня исключите кислоты, скрабы и активы. После процедуры потребуется SPF-защита. Ждём вас в кабинете: {cabinet_address}! ✨"
                        elif any(kw in srv_str for kw in ("консультац", "диагностик", "разбор")):
                            cleaned_reply += f"\n\n💡 Памятка: можете взять с собой фото баночек вашего текущего домашнего ухода. Ждём вас в кабинете: {cabinet_address}! ✨"
                        else:
                            cleaned_reply += f"\n\nЖдём вас по адресу: {cabinet_address}! ✨"

                legal_url = f"https://aidaplatform.ru/legal/{biz_slug}" if biz_slug and biz_slug != "gladkaya" else "https://aidaplatform.ru/legal"
                rep_low = cleaned_reply.lower()
                has_pdn_notice = any(kw in rep_low for kw in ("согласие на обработку", "обработку персональных данных", "персональных данных", "152-фз"))
                if not has_pdn_notice:
                    if "условия записи:" in rep_low:
                        cleaned_reply = re.sub(
                            r"📄?\s*Условия записи:\s*https?://\S+",
                            f"📄 Записываясь, вы даёте согласие на обработку персональных данных: {legal_url}",
                            cleaned_reply,
                            flags=re.IGNORECASE,
                        )
                    else:
                        consent_action = "Оформляя заказ" if is_cosmetic else "Записываясь"
                        cleaned_reply += f"\n\n📄 {consent_action}, вы даёте согласие на обработку персональных данных: {legal_url}"
            else:
                from services.dialog.guardrails import is_hallucinated_booking_confirmation

                err_detail = clean_response_text(str(crm_result.get("message") or ""))
                logger.warning(f"[DialogEngine] Сессия {session_id}. Запись отклонена ADK Tool '{tool_name}': {err_detail}")
                if is_hallucinated_booking_confirmation(cleaned_reply):
                    cleaned_reply = (
                        err_detail
                        if err_detail and "system_feedback" not in err_detail.lower()
                        else "К сожалению, выбранное время только что оказалось занято или требует уточнения контактных данных. Подскажите, какое другое время вам подойдёт?"
                    )

    return order_created, cleaned_reply

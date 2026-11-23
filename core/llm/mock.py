"""Генератор MOCK-ответов для режима эмуляции LLM."""

import json
import logging

from agent_manager import agent_manager

logger = logging.getLogger(__name__)


def generate_mock_response(user_text: str, history: list, business_type: str = "salon") -> str:
    """
    Универсальный генератор MOCK ответов на базе конфигурации агента.
    """
    user_text_lower = user_text.lower()
    agent = agent_manager.get_agent(business_type)

    if "договор" in user_text_lower or "человек" in user_text_lower or "менеджер" in user_text_lower or "безнал" in user_text_lower:
        return "Передаю ваше обращение администратору. Пожалуйста, ожидайте.\n\n[TRANSFER_TO_HUMAN]"

    if "инициализация чата" in user_text_lower or "системное уведомление" in user_text_lower:
        return f"Здравствуйте! Вас приветствует {agent.name}. Чем я могу вам помочь?"

    all_history_text = " ".join([m.get("text", "") for m in history if isinstance(m, dict)]).lower() if history else user_text_lower

    # Если ввели цифры и пытаются отправить заказ
    if any(char.isdigit() for char in all_history_text) and (
        "запис" in all_history_text or "хочу" in all_history_text or "урок" in all_history_text
        or "номер" in all_history_text or "тел" in all_history_text or "+" in all_history_text
        or "пилинг" in all_history_text
    ):
        # Генерируем универсальный JSON
        mock_data = {}
        for rule in agent.validation:
            field = rule.get("field")
            if field == "phone":
                mock_data[field] = "+79998887766"
            elif "age" in field:
                mock_data[field] = "10"
            elif field in ["client_name", "name", "parent_name"]:
                mock_data[field] = "Тестовый Пользователь"
            elif "time" in field or "date" in field:
                mock_data[field] = "Суббота 14:00"
            elif "street" in field:
                mock_data[field] = "Ленина"
            elif "home" in field:
                mock_data[field] = "1"
            elif "apart" in field:
                mock_data[field] = "1"
            else:
                mock_data[field] = f"Тестовое значение для {field}"

        mock_data["descr"] = f"Тестовый заказ через универсальный режим эмуляции: {agent.name}"
        mock_data["products"] = [{"sku": 104, "kol": 1}]

        json_str = json.dumps(mock_data, ensure_ascii=False, indent=2)
        return (
            f"Спасибо за заявку! Все данные приняты (режим эмуляции: {agent.name}).\n\n"
            "[ORDER_JSON]\n"
            f"{json_str}\n"
            "[/ORDER_JSON]"
        )

    if "привет" in user_text_lower or "здравствуй" in user_text_lower:
        return f"Здравствуйте! Я {agent.name}. Что вас интересует?"

    # Обработка перехваченных системных уведомлений в эмуляторе (check_slot)
    if "check_slot" in agent.features:
        if "результат проверки расписания:" in user_text_lower:
            if "свободно" in user_text_lower:
                return "Отлично! Слот свободен. Напишите ваши данные (имя, телефон) для завершения бронирования."
            elif "занято" in user_text_lower:
                return "К сожалению, это время занято. Выберите другое."
        # Если просят время
        if "14:00" in user_text_lower or "14.00" in user_text_lower:
            return "Минутку, сейчас я проверю наше расписание...\n\n[CHECK_SLOT]{\"date\": \"2026-06-06\", \"time\": \"14:00\"}[/CHECK_SLOT]"

    return "Пожалуйста, предоставьте необходимые данные для оформления."
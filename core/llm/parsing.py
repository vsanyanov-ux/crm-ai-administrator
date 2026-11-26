"""Парсинг ответов LLM: извлечение JSON-заказов, отмен, очистка текста."""

import json
import logging
import re

logger = logging.getLogger(__name__)


def _clean_tag_json(raw: str) -> str:
    json_str = raw.strip()
    json_str = re.sub(r"^```[a-zA-Z]*", "", json_str).strip()
    json_str = re.sub(r"```$", "", json_str).strip()
    json_str = re.sub(r"^[*_]+", "", json_str).strip()
    json_str = re.sub(r"[*_]+$", "", json_str).strip()
    return re.sub(r'\\(?!["\\/bfnrtu])', "", json_str)


def extract_order_json(text: str) -> dict:
    """
    Ищет теги [ORDER_JSON] и [/ORDER_JSON] в тексте и парсит JSON,
    очищая его от возможных markdown-тегов разметки кода.
    """
    if not text:
        return None
    start_pattern = r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\]"
    end_pattern = r"\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]"

    start_match = re.search(start_pattern, text, re.IGNORECASE)
    end_match = re.search(end_pattern, text, re.IGNORECASE)

    if start_match and end_match and start_match.end() < end_match.start():
        json_str = _clean_tag_json(text[start_match.end():end_match.start()])
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            logger.error(f"Не удалось распарсить JSON заказа: {json_str}")
    return None


def extract_cancel_json(text: str) -> dict:
    """
    Ищет теги [CANCEL_JSON] или [CANCEL_BOOKING] в тексте и парсит JSON отмены записи.
    Также проверяет [ORDER_JSON] со статусом отмены и строгий словесный фолбек.
    """
    if not text:
        return None
    cancel_patterns = [
        (r"\\*\[\\*CANCEL\\*[-_]\\*JSON\\*\]", r"\\*\[\\*\/\\*CANCEL\\*[-_]\\*JSON\\*\]"),
        (r"\\*\[\\*CANCEL\\*[-_]\\*BOOKING\\*\]", r"\\*\[\\*\/\\*CANCEL\\*[-_]\\*BOOKING\\*\]"),
    ]

    for start_pattern, end_pattern in cancel_patterns:
        start_match = re.search(start_pattern, text, re.IGNORECASE)
        end_match = re.search(end_pattern, text, re.IGNORECASE)

        if start_match and end_match and start_match.end() < end_match.start():
            json_str = _clean_tag_json(text[start_match.end():end_match.start()])
            try:
                data = json.loads(json_str)
                if isinstance(data, dict):
                    data["action"] = "cancel"
                    return data
            except json.JSONDecodeError:
                logger.error(f"Не удалось распарсить JSON отмены: {json_str}")

    order_data = extract_order_json(text)
    if order_data and isinstance(order_data, dict):
        act = str(order_data.get("action", "")).lower()
        st = str(order_data.get("status", "")).lower()
        if act in ("cancel", "cancelled", "отмена", "отменить") or st in ("cancelled", "отменен", "отменено"):
            order_data["action"] = "cancel"
            return order_data
        return None

    text_lower = text.lower()
    if re.search(r"\b(?:можете|можно|если|чтобы|просьба|необходимо|рекомендуем|за\s+\d)\b[^.!?\n]{0,40}\bотмен", text_lower):
        return None
    if re.search(r"\b(?:ранее|уже\s+была|была\s+ранее|в\s+системе\s+отменен|числятся\s+отменен)", text_lower):
        return None
    if re.search(r"\bбыла\s+отменен[ао]?\b", text_lower) and re.search(r"\b(?:активн\w+|сохранен\w+|действу\w+|остаетс\w+|остаётс\w+|записан\w*)\b", text_lower):
        return None

    verbal_cancel_patterns = [
        r"\b(?:ваша\s+)?(?:запись|визит|урок|занятие)\s+(?:успешно\s+)?отменен[ао]?\b",
        r"\bотменил[а]?\s+(?:вашу\s+|ваше\s+)?(?:запись|визит|урок|занятие)\b",
        r"\bотменяю\s+(?:вашу\s+|ваше\s+)?(?:запись|визит|урок|занятие)\b",
        r"\bпереда[юем]\s+информаци\w*\s+об\s+отмене\b",
    ]
    if any(re.search(p, text_lower) for p in verbal_cancel_patterns):
        logger.info(f"Обнаружено текстовое подтверждение отмены записи в ответе ИИ: '{text}'")
        extracted_time = ""
        t_match = re.search(
            r"(?i)(?:на|в)\s+((?:понедельник\w*|вторник\w*|сред\w*|четверг\w*|пятниц\w*|суббот\w*|воскресень\w*|\d{1,2}\s+[а-яА-ЯёЁ]+)(?:\s+(?:в\s+)?\d{1,2}[:\.\s]\d{2})?)",
            text,
        )
        if t_match:
            extracted_time = t_match.group(1).strip()
        else:
            time_match = re.search(r"(?i)запис\w*\s+(?:на\s+)?([^,.!\n]+)", text)
            if time_match:
                extracted_time = re.sub(r"(?i)\bотменяю\b", "", time_match.group(1).strip()).strip()

        return {
            "action": "cancel",
            "booking_time": extracted_time,
            "text_fallback": True,
        }

    return None


def clean_response_text(text: str) -> str:
    """
    Удаляет JSON-структуры ([ORDER_JSON], [CANCEL_JSON]), служебные теги ([TRANSFER_TO_HUMAN],
    [CHECK_SLOT] и т.д.) из текста ответа и зачищает галлюцинации диалога.
    """
    if not text:
        return ""
    patterns = [
        r"\\*\[\\*ORDER\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*ORDER\\*[-_]\\*JSON\\*\]",
        r"\\*\[\\*CANCEL\\*[-_]\\*JSON\\*\].*?\\*\[\\*\/\\*CANCEL\\*[-_]\\*JSON\\*\]",
        r"\\*\[\\*CANCEL\\*[-_]\\*BOOKING\\*\].*?\\*\[\\*\/\\*CANCEL\\*[-_]\\*BOOKING\\*\]",
        r"\\*\[\\*CHECK\\*[-_]\\*SLOT\\*\].*?\\*\[\\*\/\\*CHECK\\*[-_]\\*SLOT\\*\]",
        r"\\*\[\\*CHECK\\*[-_]\\*SLOT\\*\]",
        r"\\*\[\\*TRANSFER\\*[-_]\\*TO\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]",
        r"\\*\[\\*TRANSFER\\*[-_]\\*(?:HUMAN|OPERATOR|ADMIN)\\*\]",
        r"\\*\[\\*TRANSFER\\*\]",
        r"\[\*?TRANSFER.*?\]",
        r"TRANSFER_TO_HUMAN",
        r"<think>.*?</think>",
        r"<thought>.*?</thought>",
        r"<think>.*$",
        r"<thought>.*$",
        r"<system_feedback>.*?</system_feedback>",
        r"<system_feedback>",
        r"<[\s\|_]*begin_of_sentence[\s\|_]*>",
        r"<[\s\|_]*end_of_sentence[\s\|_]*>",
        r"<[｜\s]*begin of sentence[｜\s]*>",
        r"<[｜\s]*end of sentence[｜\s]*>",
        r"<\|im_start\|>.*?<\|im_end\|>",
        r"<\|(?:im_start|im_end|eot_id|start_header_id|end_header_id|bos|eos)\b[^>]*>",
        r"<\/?s>",
    ]

    cleaned = text
    for p in patterns:
        cleaned = re.sub(p, "", cleaned, flags=re.DOTALL | re.IGNORECASE)

    comment_header_patterns = [
        r"^\s*#+\s*(?:Комментарий|Пояснение|Примечание|Мысли|Размышления|Рассуждение|Служебная запись|Служебное сообщение)\s*:.*?(?:\n+|$)",
        r"^\s*(?:Комментарий|Пояснение|Примечание|Служебная запись|Служебное сообщение)\s*(?:мастера|оператора|ассистента|администратора|ИИ|llm)?\s*:.*?(?:\n+|$)",
        r"^\s*#+\s*Передаю управление\s*(?:ассистенту|боту|оператору|мастеру)?.*?(?:\n+|$)",
    ]
    for cp in comment_header_patterns:
        cleaned = re.sub(cp, "", cleaned, flags=re.DOTALL | re.IGNORECASE)

    for ap in (r"(?i)ассистент\s*:", r"(?i)assistant\s*:"):
        parts = re.split(ap, cleaned)
        if len(parts) > 1:
            cleaned = parts[-1]

    for hp in (
        r"(?i)\n*пользователь\s*:",
        r"(?i)\n*user\s*:",
        r"\n*<system_feedback>",
        r"\n*\[CHECK_SLOT\]",
        r"\n*\[TRANSFER",
    ):
        parts = re.split(hp, cleaned, flags=re.IGNORECASE)
        if len(parts) > 1:
            cleaned = parts[0]

    cleaned = cleaned.replace(r"\*\*", "**")

    from core.phone_utils import sanitize_masked_phones_in_text

    cleaned = sanitize_masked_phones_in_text(cleaned)
    return cleaned.strip()

# -*- coding: utf-8 -*-
"""
services/dialog_summary_service.py — Генерация краткой AI-выжимки диалога для администраторов и мастеров через DeepSeek.

Используется при эскалации/переводе диалога на человека:
- Извлекает недавнюю историю переписки
- Генерирует лаконичную суть в 1-2 предложениях через DeepSeek (deepseek-v4-flash)
- Форматирует цитаты последних сообщений для контекста
- Имеет надежный мгновенный fallback при таймауте или сетевых сбоях
"""

import logging
import os
import requests
from typing import List, Dict, Any, Tuple

logger = logging.getLogger("ai_admin.summary")

def format_recent_dialog_context(
    history: List[Dict[str, Any]],
    current_user_msg: str = "",
    current_ai_reply: str = "",
    max_turns: int = 4
) -> str:
    """
    Форматирует последние несколько реплик диалога в компактный список для уведомления.
    """
    all_turns: List[Tuple[str, str]] = []
    
    # Собираем реплики из истории
    if history:
        for msg in history:
            role = msg.get("role", "")
            txt = (msg.get("text") or msg.get("content") or "").strip()
            if not txt or txt.startswith("<system_feedback>"):
                continue
            role_label = "Клиент" if role == "user" else "ИИ"
            all_turns.append((role_label, txt))
            
    # Добавляем текущую пару (если их еще нет в хвосте истории)
    if current_user_msg and (not all_turns or all_turns[-1][1] != current_user_msg.strip()):
        all_turns.append(("Клиент", current_user_msg.strip()))
    if current_ai_reply and (not all_turns or all_turns[-1][1] != current_ai_reply.strip()):
        all_turns.append(("ИИ", current_ai_reply.strip()))
        
    if not all_turns:
        return ""
        
    # Берем последние max_turns реплик
    recent = all_turns[-max_turns:]
    lines = []
    for role, text in recent:
        # Укорачиваем длинные реплики до 150 символов
        short_txt = text if len(text) <= 150 else (text[:147] + "...")
        lines.append(f"— <b>{role}:</b> «{short_txt}»")
        
    return "\n".join(lines)


def generate_handover_summary_deepseek(
    history: List[Dict[str, Any]],
    user_message: str = "",
    ai_reply: str = "",
    client_name: str = "Клиент",
    business_type: str = "gladkaya",
    timeout_sec: float = 8.0
) -> Tuple[str, str]:
    """
    Генерирует краткую выжимку сути диалога через DeepSeek (1-2 предложения)
    и возвращает (summary_text, recent_dialog_formatted).
    """
    recent_dialog_formatted = format_recent_dialog_context(
        history=history,
        current_user_msg=user_message,
        current_ai_reply=ai_reply,
        max_turns=4
    )
    
    # 1. Если диалог совсем короткий (только 1 сообщение клиента типа "переведи на мастера")
    meaningful_user_messages = [
        msg.get("text", "").strip() for msg in (history or [])
        if msg.get("role") == "user" and msg.get("text", "").strip()
    ]
    if user_message and user_message.strip() not in meaningful_user_messages:
        meaningful_user_messages.append(user_message.strip())
        
    if len(meaningful_user_messages) <= 1:
        single_msg = meaningful_user_messages[0] if meaningful_user_messages else user_message
        return (
            f"Клиент сразу запросил живого специалиста/мастера: «{single_msg}». Диалог только начат.",
            recent_dialog_formatted
        )
        
    # 2. Формируем диалог для промпта DeepSeek
    dialog_turns_text = []
    for msg in (history or []):
        r = "Клиент" if msg.get("role") == "user" else "ИИ-ассистент"
        t = (msg.get("text") or msg.get("content") or "").strip()
        if t and not t.startswith("<system_feedback>"):
            dialog_turns_text.append(f"{r}: {t}")
            
    if user_message and (not dialog_turns_text or not dialog_turns_text[-1].endswith(user_message.strip())):
        dialog_turns_text.append(f"Клиент: {user_message.strip()}")
    if ai_reply and (not dialog_turns_text or not dialog_turns_text[-1].endswith(ai_reply.strip())):
        dialog_turns_text.append(f"ИИ-ассистент: {ai_reply.strip()}")
        
    conversation_str = "\n".join(dialog_turns_text[-10:])
    
    # 3. Вызываем DeepSeek
    api_key = (os.getenv("DEEPSEEK_API_KEY", "") or os.getenv("AITUNNEL_API_KEY", "")).strip()
    api_url = os.getenv("DEEPSEEK_API_URL", "https://api.aitunnel.ru/v1/chat/completions").strip()
    model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()
    
    if not api_key or "your_" in api_key:
        logger.warning("[HandoverSummary] DEEPSEEK_API_KEY отсутствует, используем fallback-выжимку")
        return (
            f"Клиент обсуждает запись/консультацию. Последний вопрос: «{user_message}».",
            recent_dialog_formatted
        )
        
    system_prompt = (
        "Ты — старший администратор салона красоты / бьюти-сферы. "
        "Тебе передан диалог клиента с ИИ-ботом. "
        "Напиши предельно краткую суть (1-2 предложения, до 250 символов) для мастера: "
        "какие услуги/проблемы интересуют клиента, что уже обсудили (цены, даты, конкретный мастер) и на чем остановились. "
        "Пиши строго по фактам в третьем лице (например: 'Клиентка интересуется пилингом и чисткой, уточняла цены и мастера Александру. Запись не оформлена.'). "
        "Без приветствий, без лишних слов."
    )
    
    user_prompt = f"Имя клиента: {client_name}\n\nИстория диалога:\n{conversation_str}\n\nКраткая суть для мастера (1-2 предложения):"
    
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 150
    }
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    try:
        resp = requests.post(api_url, headers=headers, json=payload, timeout=timeout_sec)
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices", [])
            if choices:
                summary = choices[0].get("message", {}).get("content", "").strip()
                # Очищаем от возможных кавычек в начале/конце
                summary = summary.strip("\"'«»")
                if summary:
                    return summary, recent_dialog_formatted
        logger.warning(f"[HandoverSummary] DeepSeek API вернул {resp.status_code}: {resp.text[:100]}")
    except Exception as e:
        logger.warning(f"[HandoverSummary] Ошибка вызова DeepSeek для выжимки: {e}")
        
    # Fallback при ошибке сети/таймауте
    fallback_summary = f"Клиент обсуждает услуги салона. Последний запрос: «{user_message}»."
    return fallback_summary, recent_dialog_formatted

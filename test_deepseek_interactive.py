#!/usr/bin/env python3
"""
Интерактивный скрипт для общения с DeepSeek через адаптер.
"""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Загружаем переменные окружения
load_dotenv()

# Импортируем адаптер DeepSeek
from yandex_gpt import call_llm

def main():
    print("=== DeepSeek Chat Interactive ===")
    print("Конфигурация:")
    print(f"  Provider: {os.getenv('LLM_PROVIDER', 'yandex')}")
    print(f"  DeepSeek URL: {os.getenv('DEEPSEEK_API_URL', 'https://api.aitunnel.ru/v1/chat/completions')}")
    print(f"  DeepSeek Model: {os.getenv('DEEPSEEK_MODEL', 'deepseek-v4-flash')}")
    print()
    print("Введите вопросы, выход: 'exit' или 'quit'\n")
    
    history = []
    
    while True:
        try:
            user_input = input("Вы: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nВыход.")
            break
        
        if user_input.lower() in ("exit", "quit", "выход"):
            print("Выход.")
            break
        
        if not user_input:
            continue
        
        # Добавляем сообщение пользователя в историю
        history.append({"role": "user", "text": user_input})
        
        print("Думаю...", end=" ", flush=True)
        
        try:
            # Вызываем DeepSeek через адаптер
            response = call_llm(
                api_key=os.getenv("YANDEX_API_KEY", ""),  # не используется для DeepSeek, но нужен для сигнатуры
                folder_id=os.getenv("YANDEX_FOLDER_ID", ""),  # не используется для DeepSeek
                history=history,
                business_type="cyberschool",  # IT-школа
                session_id=None,
                trace_id=None
            )
            
            # response — это LLMResponse, который наследует str
            response_text = str(response)
            input_tokens = getattr(response, "input_tokens", 0)
            output_tokens = getattr(response, "output_tokens", 0)
            
            print(f"\nDeepSeek: {response_text}")
            print(f"  [Токены: input={input_tokens}, output={output_tokens}]\n")
            
            # Добавляем ответ в историю
            history.append({"role": "assistant", "text": response_text})
        
        except Exception as e:
            print(f"\nОшибка: {e}\n")

if __name__ == "__main__":
    main()

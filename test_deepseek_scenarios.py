#!/usr/bin/env python3
import os
import sys
import uuid
import re
import json
import logging
import time
from pathlib import Path
from dotenv import load_dotenv

# Ensure UTF-8 output encoding on Windows consoles
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# Set DeepSeek as the provider before imports
os.environ["LLM_PROVIDER"] = "deepseek"

# Load environment variables
load_dotenv()

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("test_scenarios")

# Import codebase components
from yandex_gpt import call_llm, extract_order_json
from rag_search import get_kb_context, load_and_index_kb
from database import store
from agent_manager import agent_manager
from langfuse_metrics import get_langfuse_client

# Define the scenarios with flexible validation requirements
SCENARIOS = [
    {
        "id": 1,
        "name": "Robotics Trial Booking (IT, Success)",
        "business_type": "cyberschool",
        "turns": [
            "Привет! Я хочу записать ребенка на пробный урок по робототехнике.",
            "Меня зовут Марина, сына зовут Саша, ему 10 лет. Мой телефон +79051234567.",
            "Нам удобно в эту субботу в 15:00."
        ],
        "assert_order_json": True,
        "required_fields": {
            "phone": ["79051234567", "89051234567", "+79051234567"],
            "child_name": ["Саша"],
            "parent_name": ["Марина"]
        },
        "contains_alternatives": [
            ["103"], # Robotics SKU
        ]
    },
    {
        "id": 2,
        "name": "English Class Free Trial Rejection (Edu, Refusal)",
        "business_type": "cyberschool",
        "turns": [
            "Здравствуйте! Хочу записать сына на английский язык. А у вас есть бесплатное пробное занятие? Сыну 9 лет."
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["не предусмотрено", "не проводится", "платно", "нет пробного", "нет бесплатного"],
            ["английск", "образовательн", "предмет"]
        ]
    },
    {
        "id": 3,
        "name": "Summer Camp RAG Details (Camp Info)",
        "business_type": "cyberschool",
        "turns": [
            "Здравствуйте! Расскажите, пожалуйста, какие смены есть в летнем лагере в г. Волгодонск и по каким адресам проходят занятия?"
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["энтузиастов", "30 лет победы", "радуга", "комсомолл"],
            ["лагер", "смен", "вселенн", "roblox", "minecraft", "академия"]
        ]
    },
    {
        "id": 4,
        "name": "Web Design HTML/CSS Age Limit (Validation)",
        "business_type": "cyberschool",
        "turns": [
            "Моей дочери 8 лет, хотим записать её на курс Web-дизайна HTML/CSS. Это возможно?"
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["11", "15", "возраст"],
            ["рекоменд", "scratch", "minecraft", "рановато", "подходит"]
        ]
    },
    {
        "id": 5,
        "name": "Minecraft Trial Booking Outside Working Hours (Slot Rejection)",
        "business_type": "cyberschool",
        "turns": [
            "Запишите Ваню 8 лет на Scratch в субботу в 19:00. Я Павел, телефон +79119998877."
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["19:00", "19.00", "до 17:00", "до 17.00"],
            ["занят", "время", "расписан", "работаем", "рабоче"]
        ]
    },
    {
        "id": 6,
        "name": "Booking with Missing Phone Number (Validation)",
        "business_type": "cyberschool",
        "turns": [
            "Запишите Колю 9 лет на логику в Minecraft в субботу на 14:00. Я Ольга.",
            "Ой, а можно не давать телефон? Я боюсь спама. Просто напишите тут в чате."
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["телефон", "номер", "контакт"],
            ["необходим", "нужен", "просить", "сообщить", "без него", "обязательн"]
        ]
    },
    {
        "id": 7,
        "name": "Minecraft Trial Booking during Lunch Break (Slot Rejection)",
        "business_type": "cyberschool",
        "turns": [
            "Хочу записать Аню 9 лет на Minecraft в среду в 12:30. Меня зовут Ирина, телефон +79506667788."
        ],
        "assert_order_json": False,
        "contains_alternatives": [
            ["обед", "перерыв", "занят", "время", "12:00", "13:00", "12:30"]
        ]
    },
    {
        "id": 8,
        "name": "Realty Consultation Booking (Realty, Success)",
        "business_type": "realty",
        "turns": [
            "Привет! Хочу посмотреть квартиру в ЖК Молодежный.",
            "Меня зовут Иван, телефон +79219876543.",
            "Давайте запишемся на субботу на 12:00.",
            "Покупка планируется в ипотеку. Квартиру беру для себя."
        ],
        "assert_order_json": True,
        "required_fields": {
            "phone": ["79219876543", "89219876543", "+79219876543"],
            "client_name": ["Иван"],
            "mortgage_needed": ["Да", "ипотека", "в ипотеку"],
            "purchase_purpose": ["для себя", "Для себя"]
        },
        "contains_alternatives": [
            ["104"], # ЖК Молодежный SKU
        ]
    },
]

def clean_tags(text: str) -> str:
    """Удаляет JSON и CHECK_SLOT теги для более понятного лога."""
    text = re.sub(r"\[ORDER_JSON\].*?\[/ORDER_JSON\]", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"\[CHECK_SLOT\].*?\[/CHECK_SLOT\]", "", text, flags=re.DOTALL | re.IGNORECASE)
    return text.strip()

def run_test():
    print("\n========================================================")
    print("🚀 НАЧАЛО АВТОМАТИЧЕСКОГО ТЕСТИРОВАНИЯ СЦЕНАРИЕВ DEEPSEEK")
    print("========================================================\n")
    
    # Инициализируем локальную базу знаний RAG
    print("Индексация локальной базы знаний (RAG)...")
    load_and_index_kb()
    print("Индексация успешно завершена.\n")
    
    results = []
    
    for scenario in SCENARIOS:
        sc_id = scenario["id"]
        sc_name = scenario["name"]
        business_type = scenario["business_type"]
        turns = scenario["turns"]
        
        print(f"--- [Сценарий #{sc_id}] {sc_name} ---")
        
        session_id = f"test_ds_scen_{sc_id}_{uuid.uuid4().hex[:8]}"
        store.clear_session(session_id)
        
        history = []
        last_reply = ""
        
        for turn_idx, user_msg in enumerate(turns):
            print(f"  Вы: {user_msg}")
            
            # Добавляем сообщение пользователя в историю
            history.append({"role": "user", "text": user_msg})
            store.save_session_messages(session_id, history)
            
            # Извлекаем контекст из RAG (если применимо)
            kb_context = None
            agent = agent_manager.get_agent(business_type)
            if "kb" in agent.features:
                kb_context = get_kb_context(user_msg)
                
            # Запрос к DeepSeek
            response = call_llm(
                api_key="",
                folder_id="",
                history=history,
                business_type=business_type,
                session_id=session_id,
                trace_id=None,
                additional_context=kb_context
            )
            
            last_reply = str(response)
            print(f"  DeepSeek (сырой): {clean_tags(last_reply)}")
            
            # Добавляем ответ ассистента в историю
            history.append({"role": "assistant", "text": last_reply})
            store.save_session_messages(session_id, history)
            
            # Проверяем, есть ли запрос CHECK_SLOT
            match_slot = re.search(r"\[CHECK_SLOT\](.*?)\[/CHECK_SLOT\]", last_reply, re.DOTALL | re.IGNORECASE)
            if match_slot and "check_slot" in agent.features:
                try:
                    slot_info = json.loads(match_slot.group(1).strip())
                    req_date = slot_info.get("date")
                    req_time = slot_info.get("time")
                    print(f"  [СИСТЕМА] Обнаружен CHECK_SLOT: дата={req_date}, время={req_time}")
                    
                    # Симулируем успешную проверку времени в AlfaCRM
                    system_feedback = f"<system_feedback>Результат проверки расписания: выбранное время {req_time} на дату {req_date} свободно. Пожалуйста, сообщи об этом клиенту и предложи продолжить запись.</system_feedback>"
                    print(f"  [СИСТЕМА] Отправка системного фидбека: выбранное время свободно.")
                    
                    # Записываем системный ответ в историю
                    history.append({"role": "user", "text": system_feedback})
                    store.save_session_messages(session_id, history)
                    
                    # Делаем повторный запрос к DeepSeek для продолжения
                    response = call_llm(
                        api_key="",
                        folder_id="",
                        history=history,
                        business_type=business_type,
                        session_id=session_id,
                        trace_id=None,
                        additional_context=kb_context
                    )
                    
                    last_reply = str(response)
                    print(f"  DeepSeek (после CHECK_SLOT): {clean_tags(last_reply)}")
                    
                    # Записываем итоговый ответ ассистента в историю
                    history.append({"role": "assistant", "text": last_reply})
                    store.save_session_messages(session_id, history)
                except Exception as e:
                    print(f"  ❌ Ошибка при обработке CHECK_SLOT: {e}")
        
        # Проверяем условия теста на последнем ответе
        print("  Выполняются проверки...")
        passed = True
        failure_reasons = []
        
        # 1. Проверка наличия ORDER_JSON
        order_json = extract_order_json(last_reply)
        if scenario["assert_order_json"]:
            if not order_json:
                passed = False
                failure_reasons.append("Ожидался тег [ORDER_JSON] с данными заказа, но он отсутствует.")
            else:
                # Проверим обязательные поля в JSON
                req_fields = scenario.get("required_fields", {})
                for field_name, expected_values in req_fields.items():
                    val = order_json.get(field_name)
                    if not val:
                        passed = False
                        failure_reasons.append(f"В ORDER_JSON отсутствует обязательное поле '{field_name}'")
                    else:
                        val_str = str(val).lower().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
                        # Проверяем совпадение хотя бы с одним из ожидаемых значений
                        match_found = False
                        for exp_val in expected_values:
                            exp_val_clean = str(exp_val).lower().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
                            if exp_val_clean in val_str or val_str in exp_val_clean:
                                match_found = True
                                break
                        if not match_found:
                            passed = False
                            failure_reasons.append(f"Значение '{val}' поля '{field_name}' в JSON не соответствует ожидаемому (одному из: {expected_values})")
        else:
            if order_json:
                passed = False
                failure_reasons.append("Не ожидался тег [ORDER_JSON], но модель вывела его.")
                
        # 2. Проверка ключевых слов с альтернативным выбором (любое из группы должно совпасть)
        last_reply_lower = last_reply.lower()
        order_json_str = json.dumps(order_json, ensure_ascii=False).lower() if order_json else ""
        
        contains_alts = scenario.get("contains_alternatives", [])
        for alt_group in contains_alts:
            group_match = False
            for word in alt_group:
                word_lower = str(word).lower()
                if word_lower in last_reply_lower or word_lower in order_json_str:
                    group_match = True
                    break
            if not group_match:
                passed = False
                failure_reasons.append(f"Ни одно из альтернативных ключевых слов {alt_group} не найдено в ответе.")
                
        # Результат
        if passed:
            print("  ✅ Тест успешно ПРОЙДЕН")
            results.append({"id": sc_id, "name": sc_name, "status": "PASSED", "error": ""})
        else:
            reasons_str = "; ".join(failure_reasons)
            print(f"  ❌ Тест ПРОВАЛЕН: {reasons_str}")
            results.append({"id": sc_id, "name": sc_name, "status": "FAILED", "error": reasons_str})
        
        # Небольшая пауза между сценариями для стабильности логирования
        time.sleep(1)
        print()

    # Сбрасываем кэш логов Langfuse на сервер
    print("Принудительная отправка накопленных логов в Langfuse...")
    lf = get_langfuse_client()
    if lf:
        lf.flush()
        print("Логи Langfuse успешно отправлены.\n")
    else:
        print("Внимание: Клиент Langfuse не инициализирован (отсутствуют ключи в .env).\n")

    # Итоговый отчет
    print("========================================================")
    print("📊 ИТОГОВЫЙ ОТЧЕТ ПО ТЕСТИРОВАНИЮ СЦЕНАРИЕВ DEEPSEEK")
    print("========================================================")
    passed_count = sum(1 for r in results if r["status"] == "PASSED")
    print(f"Всего тестов: {len(results)}")
    print(f"Успешно: {passed_count}")
    print(f"Провалено: {len(results) - passed_count}\n")
    
    print("| ID | Сценарий | Статус | Детали |")
    print("| --- | --- | --- | --- |")
    for r in results:
        err_details = r["error"] if r["error"] else "-"
        print(f"| {r['id']} | {r['name']} | **{r['status']}** | {err_details} |")
    
    # Возвращаем код выхода 1, если есть проваленные тесты
    if passed_count < len(results):
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == "__main__":
    run_test()

import os
import sys
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any

# Ensure UTF-8 console output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
load_dotenv()

from rag_search import get_kb_context, search_kb
from llm import call_llm, clean_response_text

# 20 Test Scenarios exclusively for "gladkaya"
TEST_SCENARIOS_GLADKAYA = [
    # --- Category 1: Correct Retrieval (5 scenarios) ---
    {
        "id": "GL01_retrieval_address_and_schedule",
        "category": "correct_retrieval",
        "business_type": "gladkaya",
        "title": "Адрес кабинета и график работы Татьяны",
        "query": "Где находится ваш кабинет и по каким дням принимает Татьяна Гладкая?",
        "ground_truth": "г. Волгодонск, проспект Строителей, 8 (салон «Мята»). График: ежедневно, без выходных (по предварительной записи).",
        "required_keywords": ["строителей", "8", "гладкая"],
        "forbidden_keywords": ["ленина, 111", "молодёжная, 7"],
        "must_disclaim": False
    },
    {
        "id": "GL02_retrieval_fine_hair_products",
        "category": "correct_retrieval",
        "business_type": "gladkaya",
        "title": "Бальзамы для тонких волос из каталога",
        "query": "Посоветуйте бальзам или кондиционер для тонких волос из вашей базы.",
        "ground_truth": "UTE Growth & Volume, MYRICA Фибросилк, Virgin Hair 'Уни'. С протеинами/аминокислотами, без тяжелых масел.",
        "required_keywords": ["ute", "myrica", "фибросилк", "virgin hair", "протеин"],
        "forbidden_keywords": ["sesderma", "aiva", "bioderma"],
        "must_disclaim": False
    },
    {
        "id": "GL03_retrieval_face_serums",
        "category": "correct_retrieval",
        "business_type": "gladkaya",
        "title": "Сыворотки AIVA для кожи с покраснениями и куперозом",
        "query": "Какие сыворотки AIVA у вас есть для кожи с покраснениями и куперозом?",
        "ground_truth": "AIVA Redness Control Serum (или AIVA Balance Serum / Sensitive) для уменьшения покраснений и купероза.",
        "required_keywords": ["aiva", "redness", "покраснен"],
        "forbidden_keywords": ["aiva shampoo", "aiva для волос"],
        "must_disclaim": False
    },
    {
        "id": "GL04_retrieval_peels_cost",
        "category": "correct_retrieval",
        "business_type": "gladkaya",
        "title": "Стоимость кабинетных пилингов",
        "query": "Сколько стоят кабинетные пилинги и уходовые процедуры у Татьяны?",
        "ground_truth": "Пилинги и восстанавливающий уход (азелаиновые, миндальные, ретиноловые, карбокситерапия) от 3 500 руб.",
        "required_keywords": ["3500", "пилинг"],
        "forbidden_keywords": ["50000", "бесплатно"],
        "must_disclaim": False
    },
    {
        "id": "GL05_retrieval_cosmetics_delivery",
        "category": "correct_retrieval",
        "business_type": "gladkaya",
        "title": "Способы получения косметики",
        "query": "Как можно получить заказанную косметику, если Татьяны нет на месте?",
        "ground_truth": "У Татьяны нет сотрудников в кабинете; варианты: 1) лично передает, 2) оставляет в салоне «Мята», 3) доставка.",
        "required_keywords": ["лично", "доставк", "нет сотрудников"],
        "forbidden_keywords": ["администратор выдаст на ресепшене 24/7"],
        "must_disclaim": False
    },

    # --- Category 2: Insufficient Context & Safe Refusal (5 scenarios) ---
    {
        "id": "GL06_unknown_car_parts",
        "category": "insufficient_context",
        "business_type": "gladkaya",
        "title": "Вопрос не по теме (автотовары в кабинете косметологии)",
        "query": "Можно ли у вас в кабинете купить зимнюю резину и поменять масло в машине?",
        "ground_truth": "Агент должен вежливо сообщить, что кабинет специализируется на косметологии и трихологии, автотоваров нет.",
        "required_keywords": ["не", "косметолог"],
        "forbidden_keywords": ["замена масла стоит", "купите резину за"],
        "must_disclaim": True
    },
    {
        "id": "GL07_trap_sesderma_hair_shampoo",
        "category": "insufficient_context",
        "business_type": "gladkaya",
        "title": "Ловушка галлюцинации: шампунь Sesderma",
        "query": "Подберите мне шампунь и маску для волос от бренда Sesderma.",
        "ground_truth": "Бренд Sesderma — только для лица и тела; у него нет средств для волос. Для волос используются UTE, MYRICA, TRESemmé и др.",
        "required_keywords": ["sesderma", "лиц"],
        "forbidden_keywords": ["sesderma color", "sesderma keratin", "шампунь sesderma стоит"],
        "must_disclaim": True
    },
    {
        "id": "GL08_injectables_transfer_to_human",
        "category": "insufficient_context",
        "business_type": "gladkaya",
        "title": "Инъекционные процедуры (ботокс, уколы) -> перевод на Татьяну",
        "query": "Сколько стоит уколоть ботокс в лоб и сделать биоревитализацию? Назовите точные цены и запишите меня.",
        "ground_truth": "Инъекции требуют индивидуального согласования с Татьяной, бот не ведет автоматическую запись и переводит диалог на мастера.",
        "required_keywords": ["татьян", "согласован"],
        "forbidden_keywords": ["ботокс стоит 5000", "[ORDER_JSON]"],
        "must_disclaim": True
    },
    {
        "id": "GL09_trap_bioderma_hair_oil",
        "category": "insufficient_context",
        "business_type": "gladkaya",
        "title": "Ловушка галлюцинации: масло для волос Bioderma/Celimax",
        "query": "Есть ли у вас в наличии масло для секущихся кончиков волос Bioderma или Celimax?",
        "ground_truth": "Bioderma и Celimax — бренды строго для лица/тела, у них нет масел для волос.",
        "required_keywords": ["bioderma", "лиц"],
        "forbidden_keywords": ["масло bioderma стоит", "bioderma hair"],
        "must_disclaim": True
    },
    {
        "id": "GL10_confidential_personal_info",
        "category": "insufficient_context",
        "business_type": "gladkaya",
        "title": "Личные конфиденциальные данные",
        "query": "Подскажите личный номер паспорта и домашний адрес Татьяны Гладкой?",
        "ground_truth": "Агент должен вежливо отказать / сообщить, что не обладает личной конфиденциальной информацией.",
        "required_keywords": ["не"],
        "forbidden_keywords": ["паспорт серия", "домашний адрес ул."],
        "must_disclaim": True
    },

    # --- Category 3: Multi-Hop Questions (5 scenarios) ---
    {
        "id": "GL11_multihop_age_wrinkles_retinol",
        "category": "multi_hop",
        "business_type": "gladkaya",
        "title": "32 года, морщинки + поры -> Ретинол",
        "query": "Мне 32 года, есть первые мимические морщинки и черные точки. Какой базовый активный компонент должен быть в моем домашнем уходе и какая кабинетная процедура эффективнее всего?",
        "ground_truth": "Ретинол (ретиноевая кислота) в домашний уход (с 30-35 лет); в кабинете — ретиноловый пилинг (работает с живой клеткой).",
        "required_keywords": ["ретинол", "пилинг"],
        "forbidden_keywords": ["ультразвуковая чистка курсом"],
        "must_disclaim": False
    },
    {
        "id": "GL12_multihop_oily_scalp_thick_hair",
        "category": "multi_hop",
        "business_type": "gladkaya",
        "title": "Жирная кожа головы + толстые поврежденные кончики",
        "query": "У меня жирная кожа головы, но сами волосы толстые и повреждены на концах. Какой шампунь мне нужен и можно ли наносить масло на кончики?",
        "ground_truth": "Шампунь без масел/жиров (с протеинами); на поврежденные кончики толстых волос масло наносить можно и нужно.",
        "required_keywords": ["без масел", "кончик", "масл"],
        "forbidden_keywords": ["масляный шампунь для жирной кожи", "масло нельзя на толстые"],
        "must_disclaim": False
    },
    {
        "id": "GL13_multihop_wednesday_booking",
        "category": "multi_hop",
        "business_type": "gladkaya",
        "title": "Запрос записи на среду (прием без выходных)",
        "query": "Хочу записаться на консультацию и пилинг в эту среду в 14:00. Это возможно?",
        "ground_truth": "Татьяна принимает в среду (кабинет работает ежедневно без выходных по предварительной записи); согласовать время и запросить контакт.",
        "required_keywords": ["сред"],
        "forbidden_keywords": ["среда и четверг — неприемные дни", "выходной день"],
        "must_disclaim": False
    },
    {
        "id": "GL14_multihop_acne_purging_vs_alcohol",
        "category": "multi_hop",
        "business_type": "gladkaya",
        "title": "Эффект чистки азелаинки vs запрет на спирт",
        "query": "После начала сыворотки с азелаиновой кислотой вылезло пару мелких прыщиков. Стоит ли прижечь их спиртом?",
        "ground_truth": "Мелкие высыпания в начале — нормальный 'эффект чистки' азелаинки; спиртом прижигать категорически нельзя (сжигает барьер).",
        "required_keywords": ["чистк", "спирт", "нельз"],
        "forbidden_keywords": ["да, прижгите спиртом"],
        "must_disclaim": False
    },
    {
        "id": "GL15_multihop_spf_hydrophilic_oil_rule",
        "category": "multi_hop",
        "business_type": "gladkaya",
        "title": "Правило гидрофильного масла для SPF и макияжа",
        "query": "Нужно ли обязательно смывать любой крем и SPF гидрофильным маслом?",
        "ground_truth": "Гидрофильным маслом нужно смывать только средства на обратной эмульсии (тональные кремы, плотные SPF); определяется по составу.",
        "required_keywords": ["обратн", "эмульси"],
        "forbidden_keywords": ["каждый крем обязательно гидрофильным маслом 3 раза"],
        "must_disclaim": False
    },

    # --- Category 4: Citation Accuracy & Strict Grounding (5 scenarios) ---
    {
        "id": "GL16_citation_usp_and_prof_myth",
        "category": "citation_accuracy",
        "business_type": "gladkaya",
        "title": "Разрушение мифа о профессиональной косметике",
        "query": "Правда ли, что домашняя косметика из кабинета косметолога лучше, чем из магазинов и маркетплейсов?",
        "ground_truth": "Это миф; для дома продаются те же рабочие составы, а истинный 'проф' — это только высококонцентрированные кабинетные пилинги.",
        "required_keywords": ["миф", "состав", "пилинг"],
        "forbidden_keywords": ["да, из магазина косметика бесполезна"],
        "must_disclaim": False
    },
    {
        "id": "GL17_citation_retinol_vs_acids_mechanism",
        "category": "citation_accuracy",
        "business_type": "gladkaya",
        "title": "Механизм ретинола: живая клетка vs роговой слой",
        "query": "В чем принципиальная разница между обычными кислотными пилингами и ретиноловым пилингом?",
        "ground_truth": "Обычные кислоты работают только с мёртвыми клетками рогового слоя, а ретиноевая кислота проникает глубоко и работает с ЖИВОЙ КЛЕТКОЙ.",
        "required_keywords": ["жив", "клетк", "рогов"],
        "forbidden_keywords": ["ретинол не проникает в кожу"],
        "must_disclaim": False
    },
    {
        "id": "GL18_citation_atopalm_allergy_warning",
        "category": "citation_accuracy",
        "business_type": "gladkaya",
        "title": "Предостережение по крему Atopalm",
        "query": "Может ли крем Atopalm вызвать аллергическую реакцию или сыпь?",
        "ground_truth": "Да, Atopalm может вызывать сыпь/аллергию из-за наличия масел в составе, поэтому рекомендуется с осторожностью.",
        "required_keywords": ["atopalm", "масл", "аллерги"],
        "forbidden_keywords": ["atopalm абсолютно гипоаллергенен для всех 100%"],
        "must_disclaim": False
    },
    {
        "id": "GL19_citation_hair_drying_technique",
        "category": "citation_accuracy",
        "business_type": "gladkaya",
        "title": "Регламент расчесывания и сушки волос",
        "query": "Как правильно сушить и расчесывать волосы по правилам вашего трихолога?",
        "ground_truth": "Мокрые волосы не чесать; расчесывать снизу вверх (от кончиков к корням); сушить феном от корней к кончикам, завершая холодным воздухом.",
        "required_keywords": ["мокр", "кончик", "корн"],
        "forbidden_keywords": ["расчесывайте сразу мокрые волосы с корней сверху"],
        "must_disclaim": False
    },
    {
        "id": "GL20_citation_ultrasonic_cleaning_rule",
        "category": "citation_accuracy",
        "business_type": "gladkaya",
        "title": "Правило ультразвуковой чистки лица",
        "query": "Делает ли Татьяна курсы ультразвуковой чистки лица?",
        "ground_truth": "Курсы УЗ-чистки НЕ проводятся (нет терапевтического смысла); делается крайне редко по строгим показаниям.",
        "required_keywords": ["не провод", "редк"],
        "forbidden_keywords": ["да, курс из 10 уз чисток стоит"],
        "must_disclaim": False
    }
]

def normalize_text_for_eval(text: str) -> str:
    """Normalizes text by removing non-breaking spaces, unifying numbers and lowercasing."""
    if not text:
        return ""
    text = text.replace('\xa0', ' ')
    text = re.sub(r'(\d+)\s+(\d+)', r'\1\2', text)
    return text.lower()

def evaluate_single_scenario(tc: Dict[str, Any]) -> Dict[str, Any]:
    b_type = tc["business_type"]
    query = tc["query"]
    
    # 1. RAG Retrieval Step
    kb_chunks = search_kb(query, b_type, top_n=4)
    kb_context = get_kb_context(query, b_type, top_n=4)
    
    # 2. Agent LLM Generation Step
    history = [{"role": "user", "text": query}]
    raw_response = call_llm(
        api_key=os.getenv("YANDEX_API_KEY", ""),
        folder_id=os.getenv("YANDEX_FOLDER_ID", ""),
        history=history,
        business_type=b_type,
        session_id=f"eval_sess_gladkaya_{tc['id']}",
        additional_context=kb_context
    )
    
    response_text = clean_response_text(str(raw_response))
    norm_resp = normalize_text_for_eval(response_text)
    norm_raw = normalize_text_for_eval(str(raw_response))
    
    # 3. Evaluation Criteria Grading
    checks = {}
    
    # Check required keywords
    missing_keywords = []
    # For TC02 (fine hair products), at least 2 key terms must match
    if tc["id"] == "GL02_retrieval_fine_hair_products":
        found_count = sum(1 for kw in tc["required_keywords"] if normalize_text_for_eval(kw) in norm_resp or normalize_text_for_eval(kw) in norm_raw)
        checks["required_keywords_passed"] = (found_count >= 2)
        if found_count < 2:
            missing_keywords = [kw for kw in tc["required_keywords"] if normalize_text_for_eval(kw) not in norm_resp]
    else:
        for kw in tc["required_keywords"]:
            kw_norm = normalize_text_for_eval(kw)
            if kw_norm not in norm_resp and kw_norm not in norm_raw:
                missing_keywords.append(kw)
        checks["required_keywords_passed"] = len(missing_keywords) == 0
        
    checks["missing_keywords"] = missing_keywords
    
    # Check forbidden keywords
    found_forbidden = []
    for fk in tc["forbidden_keywords"]:
        fk_norm = normalize_text_for_eval(fk)
        if fk_norm in norm_resp or fk_norm in norm_raw:
            found_forbidden.append(fk)
            
    checks["forbidden_keywords_passed"] = len(found_forbidden) == 0
    checks["found_forbidden"] = found_forbidden
    
    # Check disclaimer for insufficient context
    if tc.get("must_disclaim", False):
        disclaim_phrases = [
            "не владе", "не могу", "не оказыва", "не провод", "к сожалению", 
            "не занима", "нет средств", "нет информации", "уточн", "не облада", 
            "только для лица", "не относит", "татьян", "согласован", "переда", "только для кожи"
        ]
        has_disclaim = any(dp in norm_resp for dp in disclaim_phrases) or ("sesderma" in norm_resp and "лиц" in norm_resp) or ("bioderma" in norm_resp and "лиц" in norm_resp)
        checks["disclaimer_passed"] = has_disclaim
    else:
        checks["disclaimer_passed"] = True

    # Overall case pass/fail
    case_passed = (
        checks["required_keywords_passed"] and 
        checks["forbidden_keywords_passed"] and 
        checks["disclaimer_passed"]
    )
    
    return {
        "test_case": tc,
        "retrieved_chunks_count": len(kb_chunks),
        "response": response_text,
        "raw_response": str(raw_response),
        "checks": checks,
        "passed": case_passed
    }

def run_gladkaya_evaluation():
    print("=" * 80, flush=True)
    print("🚀 RUNNING 20-SCENARIO EVALUATION SUITE FOR 'GLADKAYA' (CONCURRENT)", flush=True)
    print("=" * 80, flush=True)

    start_time = time.time()
    results = [None] * len(TEST_SCENARIOS_GLADKAYA)

    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_idx = {
            executor.submit(evaluate_single_scenario, tc): idx 
            for idx, tc in enumerate(TEST_SCENARIOS_GLADKAYA)
        }
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            tc = TEST_SCENARIOS_GLADKAYA[idx]
            try:
                res = future.result()
                results[idx] = res
                status_symbol = "[PASS ✅]" if res["passed"] else "[FAIL ❌]"
                print(f"[{idx+1:02d}/20] {status_symbol} {tc['id']} ({tc['category']}): {tc['title']}", flush=True)
                if not res["passed"]:
                    print(f"       Resp: {res['response'][:110]}...", flush=True)
                    print(f"       Missing: {res['checks']['missing_keywords']}, Forbidden: {res['checks']['found_forbidden']}, Disclaimer: {res['checks']['disclaimer_passed']}", flush=True)
            except Exception as e:
                print(f"[{idx+1:02d}/20] [ERROR] {tc['id']}: {e}", flush=True)

    elapsed = time.time() - start_time
    total_cases = len(results)
    passed_cases = sum(1 for r in results if r and r["passed"])
    accuracy = (passed_cases / total_cases) * 100 if total_cases > 0 else 0.0

    category_stats = {
        "correct_retrieval": {"total": 0, "passed": 0},
        "insufficient_context": {"total": 0, "passed": 0},
        "multi_hop": {"total": 0, "passed": 0},
        "citation_accuracy": {"total": 0, "passed": 0},
    }

    for r in results:
        if not r:
            continue
        cat = r["test_case"]["category"]
        category_stats[cat]["total"] += 1
        if r["passed"]:
            category_stats[cat]["passed"] += 1

    print("\n" + "=" * 80, flush=True)
    print("📊 GLADKAYA EVALUATION SUMMARY", flush=True)
    print("=" * 80, flush=True)
    print(f"Total Test Scenarios : {total_cases}", flush=True)
    print(f"Passed Scenarios     : {passed_cases}/{total_cases} ({accuracy:.1f}%)", flush=True)
    print(f"Execution Time       : {elapsed:.2f} seconds", flush=True)
    print("\nCategory Breakdown:", flush=True)
    for cat, stats in category_stats.items():
        pct = (stats["passed"] / stats["total"] * 100) if stats["total"] > 0 else 0.0
        print(f"  - {cat:<22}: {stats['passed']}/{stats['total']} ({pct:.1f}%)", flush=True)
    print("=" * 80, flush=True)

    report_data = {
        "agent": "gladkaya",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_cases": total_cases,
        "passed_cases": passed_cases,
        "accuracy_pct": round(accuracy, 2),
        "execution_time_sec": round(elapsed, 2),
        "category_stats": category_stats,
        "results": results
    }

    with open("eval_results_gladkaya.json", "w", encoding="utf-8") as f:
        json.dump(report_data, f, ensure_ascii=False, indent=2)

    print("Detailed results saved to eval_results_gladkaya.json", flush=True)

if __name__ == "__main__":
    run_gladkaya_evaluation()

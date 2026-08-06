from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import requests
import os
import csv
import json
import logging
import time
import re
from database import store
from core.security import verify_admin_key, verify_crm_auth
from llm import clear_prompt_cache
from rag_search import KB_DIR, load_and_index_kb, search_kb
from services.order_service import normalize_phone

logger = logging.getLogger("ai_admin")
router = APIRouter()

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")

# Схемы Pydantic
class SaveFileRequest(BaseModel):
    filename: str
    content: str
    is_prompt: bool = False

class StartReactivationRequest(BaseModel):
    business_type: str
    segment: str
    prompt: str

# --------------------------------------------------------------------------
# ЭНДПОИНТЫ ДЕБАГА И ТЕЛЕГРАМА (СТАРЫЕ)
# --------------------------------------------------------------------------

@router.get("/debug/sessions", dependencies=[Depends(verify_admin_key)])
async def debug_sessions():
    return store.get_all_sessions()

@router.get("/test-telegram")
def test_telegram(business_type: str = "cyberschool"):
    results = {}
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    try:
        from core.config import get_telegram_token
        token = get_telegram_token(business_type)
        res = requests.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=5)
        results["webhook_info"] = res.json()
    except Exception as e:
        results["webhook_info"] = {"status": "error", "error": str(e)}
        
    try:
        import time
        t0 = time.time()
        msgs = store.get_session_messages("tg_869947280")
        results["ydb"] = {"status": "ok", "msg_count": len(msgs), "latency_sec": round(time.time() - t0, 3)}
    except Exception as e:
        results["ydb"] = {"status": "error", "error": str(e)}
        
    return results


@router.get("/system-health")
async def system_health(
    disk_threshold: float = 90.0,
    ram_threshold: float = 95.0,
    cpu_threshold: float = 95.0
):
    """
    Эндпоинт мониторинга системных ресурсов VPS (место на диске, ОЗУ и CPU) для Uptime Kuma.
    Возвращает HTTP 200 если ресурсы в норме, и HTTP 500 если превышены лимиты.
    """
    import shutil
    import time
    from fastapi.responses import JSONResponse

    # 1. Disk Usage
    try:
        # Для докера проверяем путь бд или корень контейнера, который примонтирован
        db_path = "/app/crm.db" if os.path.exists("/app/crm.db") else os.getcwd()
        total, used, free = shutil.disk_usage(db_path)
        disk_percent = (used / total) * 100 if total > 0 else 0
        disk_stats = {
            "total_gb": round(total / (1024**3), 2),
            "used_gb": round(used / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2),
            "percent": round(disk_percent, 1)
        }
    except Exception as e:
        logger.error(f"Error checking disk usage: {e}")
        disk_stats = {"error": str(e), "percent": 0.0}

    # 2. RAM Usage
    ram_stats = {
        "total_mb": 0.0,
        "used_mb": 0.0,
        "free_mb": 0.0,
        "percent": 0.0
    }
    if os.path.exists("/proc/meminfo"):
        try:
            with open("/proc/meminfo", "r") as f:
                lines = f.readlines()
            meminfo = {}
            for line in lines:
                parts = line.split(":")
                if len(parts) == 2:
                    name = parts[0].strip()
                    value = parts[1].split()[0].strip()
                    meminfo[name] = int(value)
            
            total_kb = meminfo.get("MemTotal", 0)
            if "MemAvailable" in meminfo:
                avail_kb = meminfo["MemAvailable"]
            else:
                free_kb = meminfo.get("MemFree", 0)
                buffers_kb = meminfo.get("Buffers", 0)
                cached_kb = meminfo.get("Cached", 0)
                sreclaimable_kb = meminfo.get("SReclaimable", 0)
                avail_kb = free_kb + buffers_kb + cached_kb + sreclaimable_kb
            
            used_kb = total_kb - avail_kb
            ram_percent = (used_kb / total_kb) * 100 if total_kb > 0 else 0
            ram_stats = {
                "total_mb": round((total_kb * 1024) / (1024**2), 1),
                "used_mb": round((used_kb * 1024) / (1024**2), 1),
                "free_mb": round((avail_kb * 1024) / (1024**2), 1),
                "percent": round(ram_percent, 1)
            }
        except Exception as e:
            logger.error(f"Error parsing /proc/meminfo: {e}")
            ram_stats["error"] = str(e)
    else:
        # Windows fallback (e.g. for development)
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ('dwLength', ctypes.c_ulong),
                    ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong),
                    ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong),
                    ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total = stat.ullTotalPhys
                avail = stat.ullAvailPhys
                used = total - avail
                ram_percent = (used / total) * 100 if total > 0 else 0
                ram_stats = {
                    "total_mb": round(total / (1024**2), 1),
                    "used_mb": round(used / (1024**2), 1),
                    "free_mb": round(avail / (1024**2), 1),
                    "percent": round(ram_percent, 1)
                }
        except Exception as e:
            logger.debug(f"Windows GlobalMemoryStatusEx fallback failed: {e}")
            ram_stats["error"] = str(e)

    # 3. CPU Usage
    cpu_percent = 0.0
    cpu_measured = False
    
    if os.path.exists("/proc/stat"):
        try:
            def read_cpu_times():
                with open("/proc/stat", "r") as f:
                    line = f.readline()
                parts = line.split()
                if len(parts) >= 5 and parts[0] == "cpu":
                    # Columns: user, nice, system, idle, iowait, irq, softirq, steal
                    times = [float(x) for x in parts[1:9]]
                    total = sum(times)
                    idle = times[3] + times[4]  # idle + iowait
                    return total, idle
                return None

            t1 = read_cpu_times()
            if t1:
                time.sleep(0.1)
                t2 = read_cpu_times()
                if t2:
                    diff_total = t2[0] - t1[0]
                    diff_idle = t2[1] - t1[1]
                    if diff_total > 0:
                        cpu_percent = round((1.0 - diff_idle / diff_total) * 100, 1)
                        cpu_measured = True
        except Exception as e:
            logger.error(f"Error checking CPU usage on Linux: {e}")
            
    if not cpu_measured:
        # Windows fallback (e.g. for development)
        try:
            import ctypes
            class FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]

            def get_times():
                idle = FILETIME()
                kernel = FILETIME()
                user = FILETIME()
                if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                    idle_val = (idle.dwHighDateTime << 32) + idle.dwLowDateTime
                    kernel_val = (kernel.dwHighDateTime << 32) + kernel.dwLowDateTime
                    user_val = (user.dwHighDateTime << 32) + user.dwLowDateTime
                    return idle_val, kernel_val + user_val
                return 0, 0

            idle1, total1 = get_times()
            time.sleep(0.1)
            idle2, total2 = get_times()
            diff_idle = idle2 - idle1
            diff_total = total2 - total1
            if diff_total > 0:
                cpu_percent = round((1.0 - diff_idle / diff_total) * 100, 1)
                cpu_measured = True
        except Exception as e:
            logger.debug(f"Windows GetSystemTimes fallback failed: {e}")

    cpu_stats = {"percent": cpu_percent}
    if not cpu_measured:
        cpu_stats["error"] = "Could not measure CPU usage"

    # 4. Determine Health Status
    is_healthy = True
    issues = []

    if disk_stats.get("percent", 0.0) >= disk_threshold:
        is_healthy = False
        issues.append(f"Disk usage ({disk_stats['percent']}%) is above threshold ({disk_threshold}%)")
        
    if ram_stats.get("percent", 0.0) >= ram_threshold:
        is_healthy = False
        issues.append(f"RAM usage ({ram_stats['percent']}%) is above threshold ({ram_threshold}%)")

    if cpu_stats.get("percent", 0.0) >= cpu_threshold and cpu_measured:
        is_healthy = False
        issues.append(f"CPU load ({cpu_stats['percent']}%) is above threshold ({cpu_threshold}%)")

    status_code = 200 if is_healthy else 500
    
    response_content = {
        "status": "healthy" if is_healthy else "unhealthy",
        "disk": disk_stats,
        "ram": ram_stats,
        "cpu": cpu_stats,
        "thresholds": {
            "disk_percent_limit": disk_threshold,
            "ram_percent_limit": ram_threshold,
            "cpu_percent_limit": cpu_threshold
        }
    }
    if issues:
        response_content["issues"] = issues
        
    return JSONResponse(status_code=status_code, content=response_content)



# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РАБОТЫ С БАЗОЙ ЗНАНИЙ (KNOWLEDGE BASE)
# --------------------------------------------------------------------------

@router.get("/kb/files", dependencies=[Depends(verify_crm_auth)])
async def get_kb_files(business_type: str = "cyberschool"):
    """
    Возвращает список файлов базы знаний для данного бизнеса + системный промпт.
    """
    files_list = []
    
    # 1. Добавляем системный промпт
    prompt_filename = f"{business_type}.md"
    prompt_path = os.path.join(PROMPTS_DIR, prompt_filename)
    if os.path.exists(prompt_path):
        files_list.append({
            "filename": prompt_filename,
            "size": os.path.getsize(prompt_path),
            "is_prompt": True,
            "display_name": "⚙️ Системный промпт (Инструкция ИИ)"
        })
        
    # 2. Сканируем файлы базы знаний
    if os.path.exists(KB_DIR):
        for f in os.listdir(KB_DIR):
            if f.lower().endswith(".txt"):
                # Фильтруем файлы по бизнесу
                f_lower = f.lower()
                belongs_to = "cyberschool"
                if "salon" in f_lower:
                    belongs_to = "salon"
                else:
                    belongs_to = "cyberschool"
                
                if belongs_to == business_type:
                    file_path = os.path.join(KB_DIR, f)
                    files_list.append({
                        "filename": f,
                        "size": os.path.getsize(file_path),
                        "is_prompt": False,
                        "display_name": f"📄 База: {f}"
                    })
                    
    return files_list


@router.get("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def get_kb_file(filename: str, is_prompt: bool = False):
    """
    Возвращает содержимое текстового файла базы знаний или промпта.
    """
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        file_path = os.path.join(KB_DIR, filename)
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Файл не найден")
        
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"filename": filename, "content": content, "is_prompt": is_prompt}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка чтения файла: {str(e)}")


@router.post("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def save_kb_file(req: SaveFileRequest):
    """
    Сохраняет (создает или обновляет) файл базы знаний или промпта.
    Сбрасывает кэш промптов ИИ и повторно индексирует BM25.
    """
    if req.is_prompt:
        file_path = os.path.join(PROMPTS_DIR, req.filename)
        # Разрешаем сохранять только валидные файлы промптов
        business_type = req.filename.replace(".md", "")
    else:
        file_path = os.path.join(KB_DIR, req.filename)
        fn_lower = req.filename.lower()
        if "salon" in fn_lower:
            business_type = "salon"
        else:
            business_type = "cyberschool"
            
    try:
        # Создаем папки если их нет
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(req.content)
            
        # Сброс кэша
        if req.is_prompt:
            clear_prompt_cache(business_type)
        else:
            logger.info("Re-indexing knowledge base after file save...")
            load_and_index_kb()
            
        return {"status": "success", "message": f"Файл {req.filename} успешно сохранен и проиндексирован"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка записи файла: {str(e)}")


@router.delete("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def delete_kb_file(filename: str, is_prompt: bool = False):
    """
    Удаляет файл базы знаний или промпта.
    """
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        file_path = os.path.join(KB_DIR, filename)
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Файл не найден")
        
    try:
        os.remove(file_path)
        if not is_prompt:
            load_and_index_kb()
        return {"status": "success", "message": f"Файл {filename} успешно удален"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка удаления: {str(e)}")


@router.get("/kb/search", dependencies=[Depends(verify_crm_auth)])
async def test_kb_search(query: str, business_type: str = "cyberschool"):
    """
    Возвращает сырые результаты поиска в RAG (BM25) со скорами релевантности.
    """
    chunks = search_kb(query, business_type, top_n=5)
    return {"query": query, "chunks": chunks}


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ РЕАКТИВАЦИИ КЛИЕНТОВ (CUSTOMER DATABASE REACTIVATION)
# --------------------------------------------------------------------------

def load_salon_clients(business_type: str = "forma"):
    """
    Парсит файлы клиентов из папок 'database/<business_type>/'
    """
    from services.campaign_manager import load_salon_clients as _load_clients
    return _load_clients(business_type=business_type)

def has_deposit(balance_str: str) -> bool:
    """Проверяет, есть ли у клиента реальный депозит (больше 0 рублей)"""
    # Убираем обозначение валюты "р." чтобы точка не ломала парсинг
    s = balance_str.replace("р.", "").strip()
    cleaned = ""
    for char in s:
        if char.isdigit():
            cleaned += char
        elif char in (",", "."):
            cleaned += "."
    try:
        val = float(cleaned)
        return val > 0.0
    except ValueError:
        return False


# Расширенный набор распространенных имен (женских и мужских, полных и сокращенных)
COMMON_FIRST_NAMES = {
    # Женские имена
    'наташа', 'наталья', 'наталия', 'елена', 'лена', 'ольга', 'оля', 'анна', 'аня',
    'мария', 'маша', 'екатерина', 'катя', 'светлана', 'света', 'ирина', 'ира',
    'татьяна', 'таня', 'юлия', 'юля', 'оксана', 'ксения', 'ксюша', 'алена', 'алёна',
    'виктория', 'вика', 'анастасия', 'настя', 'дарья', 'даша', 'полина', 'поля',
    'алиса', 'маргарита', 'рита', 'вероника', 'ника', 'марина', 'евгения', 'женя',
    'яна', 'софия', 'софья', 'соня', 'елизавета', 'лиза', 'кристина', 'диана',
    'кира', 'алина', 'галина', 'галя', 'людмила', 'люда', 'люба', 'любовь',
    'надежда', 'надя', 'вера', 'валентина', 'валя', 'нина', 'лариса', 'лора',
    'инна', 'алла', 'жанна', 'антонина', 'тоня', 'тамара', 'тома', 'раиса', 'рая',
    'роза', 'зимна', 'зиновья', 'элеонора', 'эля', 'эвелина', 'ангелина', 'анжела',
    'валерия', 'лера', 'владлена', 'влада', 'карина', 'арина', 'милана', 'милена',
    'ульяна', 'уля', 'ярослава', 'яра', 'зоя', 'инесса', 'снежана', 'стефания',
    'стефа', 'аделина', 'аделя', 'элина', 'майя', 'мира', 'алеся', 'олеся', 'аида',
    'альбина', 'амина', 'гульнара', 'гузель', 'лейла', 'дина', 'зарема', 'замира',
    'зульфия', 'эльвира', 'виолетта', 'виола', 'белла', 'стелла', 'пелагея',
    'катерина', 'оленька', 'танечка', 'лечка', 'настенька', 'аннушка', 'машенька',
    'ирочка', 'надюша', 'валюша', 'людочка', 'светочка', 'ксенья',
    'евдокия', 'дуня', 'дуся', 'клавдия', 'клава', 'прасковья', 'паша',
    'ася', 'василиса', 'вася', 'зита', 'гита', 'ида', 'ия', 'лидия',
    'лида', 'лилия', 'лиля', 'лиана', 'лолита', 'луиза', 'нона', 'нонна',
    'римма', 'селима', 'серафима', 'сима', 'сусанна', 'таисия', 'таисья',
    'тася', 'фаина', 'фая', 'элла', 'эльза', 'эмма', 'юлиана', 'юстина',
    'ядвига', 'янина', 'верочка', 'женечка', 'миля',

    # Мужские имена
    'александр', 'саша', 'шура', 'алексей', 'леша', 'лёша', 'анатолий', 'толя',
    'андрей', 'антон', 'аркадий', 'арсений', 'артем', 'артём', 'артур', 'борис',
    'вадим', 'валерий', 'валера', 'василий', 'вася', 'виктор', 'витя', 'виталий',
    'виталя', 'владимир', 'володя', 'вова', 'владислав', 'влад', 'вячеслав',
    'слава', 'георгий', 'жора', 'герман', 'глеб', 'григорий', 'гриша', 'даниил',
    'данил', 'данила', 'денис', 'дмитрий', 'дима', 'евгений', 'женя', 'егор',
    'ефим', 'захар', 'иван', 'ваня', 'игорь', 'илья', 'кирилл', 'константин',
    'костя', 'леонид', 'лёня', 'леня', 'максим', 'макс', 'марат', 'марк',
    'матвей', 'михаил', 'миша', 'никита', 'николай', 'коля', 'олег', 'павел',
    'паша', 'петр', 'пётр', 'петя', 'роман', 'рома', 'руслан', 'рустам', 'савелий',
    'семен', 'сёмен', 'сёма', 'сема', 'сергей', 'серёжа', 'сережа', 'станислав',
    'стас', 'степан', 'стёпа', 'степа', 'тимофей', 'тима', 'тимур', 'федор',
    'фёдор', 'федя', 'филипп', 'эдуард', 'эдик', 'юрий', 'юра', 'яков', 'яша',
    'ярослав', 'ярик', 'магомед', 'тохиржон', 'сейарат', 'вилен', 'богдан',
    'всеволод', 'сева', 'демид', 'демьян', 'елизар', 'климент', 'клим', 'лаврентий',
    'мирон', 'мирослав', 'назар', 'остап', 'платон', 'родион', 'ростислав',
    'святослав', 'савва', 'святозар', 'тарас', 'трофим', 'харитон', 'ян'
}

STOP_NAME_WORDS = {
    'нет', 'рассылке', 'рассылки', 'акция', 'вк', 'новая', 'серебро', 'уч',
    'клиент', 'муж', 'сын', 'дочь', 'мама', 'папа', 'тел', 'г.', 'г', 'ул',
    'улица', 'дом', 'д', 'кв', 'квартира', 'номер', 'запись', 'скидка'
}

PATRONYMIC_ENDINGS = ('вна', 'вич', 'ович', 'евич', 'ична', 'инична', 'оглы', 'кызы')

SURNAME_ENDINGS = (
    'ова', 'ева', 'ёва', 'ина', 'ына', 'ская', 'цкая',
    'ов', 'ев', 'ёв', 'ин', 'ын', 'ский', 'цкий',
    'енко', 'чук', 'ук', 'як', 'ак', 'их', 'ых', 'ой'
)

def _is_patronymic(word: str) -> bool:
    return word.lower().endswith(PATRONYMIC_ENDINGS)

def _is_surname(word: str) -> bool:
    w = word.lower()
    if w in COMMON_FIRST_NAMES:
        return False
    if _is_patronymic(w):
        return False
    return w.endswith(SURNAME_ENDINGS) and len(w) > 4

def _format_name(name_str: str) -> str:
    if '-' in name_str:
        return '-'.join(w.capitalize() for w in name_str.split('-'))
    return name_str.capitalize()

def extract_first_name(fio: str) -> str:
    if not fio:
        return "Клиент"
    
    # Очищаем от содержимого в скобках, например "(клиент)", "(новая)"
    fio_clean = re.sub(r'\(.*?\)', ' ', fio)
    
    parts = [p.strip() for p in re.split(r'[\s,()]+', fio_clean) if p.strip()]
    clean_parts = [p for p in parts if p.lower() not in STOP_NAME_WORDS]
    
    if not clean_parts:
        return "Клиент"
    
    # 1. Если среди слов есть известное имя — берем первое такое имя!
    for p in clean_parts:
        if p.lower() in COMMON_FIRST_NAMES:
            return _format_name(p)
            
    # 2. Если известного имени из словаря нет, ищем слово, которое не является отчеством и не выглядит как фамилия
    non_surname_candidates = [p for p in clean_parts if not _is_patronymic(p) and not _is_surname(p)]
    if non_surname_candidates:
        return _format_name(non_surname_candidates[0])
        
    # 3. Если все слова выглядят как фамилии/отчества, берем первое не-отчество
    non_patronymics = [p for p in clean_parts if not _is_patronymic(p)]
    if non_patronymics:
        return _format_name(non_patronymics[0])
        
    # 4. Фолбэк — берем первое очищенное слово
    return _format_name(clean_parts[0])



def get_client_cosmetic_data(client: dict):
    """
    Возвращает данные о последнем креме, рекомендуемом креме и последней процедуре клиента.
    Если данных в записи нет, детерминированно подбирает релевантные значения.
    """
    name = client.get("name", "")
    phone = client.get("phone", "")
    seed_str = f"{name}_{phone}"
    
    creams = [
        "Увлажняющий крем с гиалуроновой кислотой",
        "Восстанавливающий ночной крем Lipikar",
        "Защитный крем с пептидами и ниацинамидом",
        "Омолаживающий крем с ретинолом",
        "Успокаивающий флюид для чувствительной кожи"
    ]
    next_creams = [
        "Солнцезащитный крем SPF 50+ с эффектом сияния",
        "Увлажняющая сыворотка с витамином C",
        "Интенсивная маска-крем с церамидами",
        "Антиоксидантный крем для кожи вокруг глаз",
        "Питательный эликсир с липидным комплексом"
    ]
    procedures = [
        "Ультразвуковая чистка лица",
        "Комбинированная чистка и пилинг PRX-T33",
        "Биоревитализация лица",
        "РФ-лифтинг и омоложение",
        "Комплексный уход за кожей лица",
        "Микротоковая терапия"
    ]
    
    idx = sum(ord(c) for c in seed_str) if seed_str else 0
    
    last_cream = client.get("last_cream") or creams[idx % len(creams)]
    suggested_cream = client.get("suggested_cream") or next_creams[(idx + 1) % len(next_creams)]
    
    prev = client.get("last_procedure") or client.get("previous_service") or ""
    if not prev or prev in ("Косметология / Уход за кожей", "Маникюр / Стрижка", "Маникюр"):
        last_procedure = procedures[idx % len(procedures)]
    else:
        last_procedure = prev
        
    return last_cream, suggested_cream, last_procedure


def generate_personalized_message_salon(client: dict, prompt: str) -> str:
    """Генерирует персональное сообщение для рассылки ИП Гладкая на основе выбранного типа промпта"""
    name = extract_first_name(client.get("name", ""))
    balance = client.get("balance", "Депозит: 0,00 р.")
    last_cream, suggested_cream, last_procedure = get_client_cosmetic_data(client)
    
    prompt_lower = (prompt or "").lower()
    
    base_greeting = f"Здравствуйте, {name}! 🌸\n\n"
    
    deposit_reminder = ""
    if has_deposit(balance):
        deposit_reminder = f"💡 Кстати! У вас на балансе есть {balance}. Вы можете использовать их при оплате услуг или косметики! 🥰\n\n"
        
    contact_footer = (
        "📩 Записаться или задать вопрос можно прямо в ответном сообщении! ☝🏼\n\n"
        "📍 ИП Гладкая | Косметология & Уход за кожей\n"
        "___\n"
        "Если вы отказываетесь получать сообщения, напишите СТОП"
    )

    # 1. Напомнить о креме
    if "крем" in prompt_lower or "cream" in prompt_lower:
        body = (
            f"Подскажите, пожалуйста, как ваш крем ({last_cream})? Не закончился ли еще флакончик? 🥰\n\n"
            f"Кстати, сейчас для домашнего ухода отлично подойдет наше новое средство — {suggested_cream}. "
            f"Оно идеально дополняет ваш уход и помогает сохранять результат гладкой и свежей кожи! ✨\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    # 2. Напомнить о процедуре
    elif "процедур" in prompt_lower or "procedure" in prompt_lower:
        body = (
            f"Прошло уже некоторое время с вашей последней процедуры — «{last_procedure}». 💆‍♀️\n\n"
            f"Чтобы сохранить отличный эффект, упругость и здоровье кожи, рекомендуем повторить процедуру! 🥰\n\n"
            f"У Татьяны Гладкой есть свободные окошки на этой неделе. Подберем для вас удобное время?\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer

    # 3. Акция (или по умолчанию)
    else:
        body = (
            "Специальное предложение от ИП Гладкая! 🔥\n\n"
            "🍀 Скидка 15% на комплексный уход за кожей лица при записи в этом месяце! 🌸\n"
            "🍀 Подбор домашнего ухода и консультация косметолога в ПОДАРОК! 🎁\n"
            "🍀 При записи вдвоем — дополнительный бонус для каждой! 👯‍♀️\n\n"
        )
        return base_greeting + body + deposit_reminder + contact_footer


def find_matching_sessions(phone: str, normalized_phone: str = "", all_sessions: dict = None) -> list:
    """
    Находит все идентификаторы сессий (WhatsApp, Telegram и др.), принадлежащие данному клиенту.
    Проверяет как совпадение в session_id, так и в сохраненном состоянии сессии (phone, chat_id).
    """
    if not phone and not normalized_phone:
        return []
        
    if all_sessions is None:
        try:
            all_sessions = store.get_all_sessions()
        except Exception:
            all_sessions = {}

    phone_str = str(phone).strip() if phone else ""
    norm_phone = normalized_phone or normalize_phone(phone_str)
    core_digits = norm_phone[1:] if norm_phone and len(norm_phone) == 11 else (norm_phone if norm_phone else phone_str)
    raw_digits = re.sub(r"\D", "", phone_str) if phone_str else ""

    matching = []
    for s_id in all_sessions:
        is_match = False

        # Прямые правила совпадений по s_id
        if phone_str and (s_id == phone_str or phone_str in s_id):
            is_match = True
        elif norm_phone and len(norm_phone) >= 7 and norm_phone in s_id:
            is_match = True
        elif core_digits and len(core_digits) >= 7 and core_digits in s_id:
            is_match = True
        elif raw_digits and len(raw_digits) >= 7 and raw_digits in s_id:
            is_match = True

        # Совпадение через session_state (если сохранены номера или chat_id)
        if not is_match:
            try:
                state = store.get_session_state(s_id)
                if state:
                    st_phone = str(state.get("phone") or state.get("client_phone") or "")
                    st_chat = str(state.get("chat_id") or "")
                    st_norm = normalize_phone(st_phone) if st_phone else ""
                    if norm_phone and st_norm and norm_phone == st_norm:
                        is_match = True
                    elif raw_digits and len(raw_digits) >= 7 and (raw_digits in st_phone or raw_digits in st_chat):
                        is_match = True
                    elif phone_str and (phone_str == st_phone or phone_str == st_chat):
                        is_match = True
            except Exception:
                pass

        if is_match and s_id not in matching:
            matching.append(s_id)

    return matching


def find_target_session(phone: str, normalized_phone: str = "", all_sessions: dict = None):
    if all_sessions is None:
        try:
            all_sessions = store.get_all_sessions()
        except Exception:
            all_sessions = {}
            
    matching = find_matching_sessions(phone, normalized_phone, all_sessions)
    if not matching:
        return None
        
    norm_phone = normalized_phone or normalize_phone(phone)
    exact_norm_sid = f"whatsapp_{norm_phone}@c.us" if norm_phone else ""
    phone_str = str(phone) if phone else ""
    
    def sort_key(s_id):
        msgs = all_sessions.get(s_id, [])
        msg_count = len(msgs) if isinstance(msgs, list) else 0
        exact_match = 1 if (s_id == exact_norm_sid or (phone_str and phone_str in s_id)) else 0
        return (msg_count, exact_match)

    matching.sort(key=sort_key, reverse=True)
    return matching[0]



def determine_client_status(phone: str, normalized_phone: str, reactivated_phones: set, all_sessions: dict):
    norm_phone = normalized_phone or normalize_phone(phone)
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
            
    # ПРИОРИТЕТ 1: Если хотя бы одна сессия клиента на паузе (требуется ответ человека) -> "paused"
    for s_id in matching_sessions:
        state = store.get_session_state(s_id)
        if state and state.get("ai_paused"):
            return "paused"

    # ПРИОРИТЕТ 2: Если у клиента есть запись/заказ в CRM -> "reactivated"
    if norm_phone and norm_phone in reactivated_phones:
        return "reactivated"

    if not matching_sessions:
        return "sleeping"
            
    target_session = find_target_session(phone, norm_phone, all_sessions)
    if target_session:
        state = store.get_session_state(target_session)
        messages = store.get_session_messages(target_session)
        if len(messages) > 0 or (state and "ai_paused" in state):
            return "active"
            
    return "sleeping"



@router.get("/reactivation/clients", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_clients(business_type: str = "salon"):
    """
    Возвращает реальный список клиентов из CSV с наложением статусов из БД crm.db.
    """
    clients = load_salon_clients(business_type=business_type)
    
    try:
        orders = store.get_all_orders()
    except Exception as e:
        logger.error(f"Error fetching orders: {e}")
        orders = []
        
    # НОРМАЛИЗУЕМ ТЕЛЕФОНЫ ПРИ СРАВНЕНИИ
    reactivated_phones = set()
    for o in orders:
        phone = normalize_phone(o.get("phone", ""))
        if phone:
            reactivated_phones.add(phone)
            
    try:
        all_sessions = store.get_all_sessions()
    except Exception as e:
        logger.error(f"Error fetching sessions: {e}")
        all_sessions = {}
        
    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
            
        # НОРМАЛИЗУЕМ ТЕЛЕФОН ИЗ CSV ДЛЯ СРАВНЕНИЯ
        normalized_phone = normalize_phone(phone)
        client["status"] = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions)
            
    return clients


@router.get("/reactivation/stats", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_stats(business_type: str = "salon"):
    """
    Вычисляет динамическую статистику из CSV и SQLite.
    """
    clients = load_salon_clients(business_type=business_type)
    total_clients = len(clients)
    
    clients_with_deposit = 0
    for c in clients:
        balance = c.get("balance", "")
        if has_deposit(balance):
            clients_with_deposit += 1
            
    try:
        orders = store.get_all_orders()
        reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
    except Exception:
        reactivated_phones = set()
        
    try:
        all_sessions = store.get_all_sessions()
    except Exception:
        all_sessions = {}
        
    sleeping_count = 0
    active_count = 0
    paused_count = 0
    reactivated_count = 0
    
    for c in clients:
        phone = c.get("phone", "").strip()
        normalized_phone = normalize_phone(phone)
        status = determine_client_status(phone, normalized_phone, reactivated_phones, all_sessions)
        if status == "reactivated":
            reactivated_count += 1
        elif status == "paused":
            paused_count += 1
        elif status == "active":
            active_count += 1
        else:
            sleeping_count += 1
            
    roi = reactivated_count * 2500
    
    return {
        "total_clients": total_clients,
        "clients_with_deposit": clients_with_deposit,
        "clients_without_deposit": total_clients - clients_with_deposit,
        "sleeping": sleeping_count,
        "active": active_count,
        "paused": paused_count,
        "reactivated": reactivated_count,
        "roi": roi
    }


@router.post("/reactivation/start", dependencies=[Depends(verify_crm_auth)])
async def start_reactivation(req: StartReactivationRequest):
    """
    Генерирует сообщения для всех клиентов и сохраняет их как черновики в БД.
    """
    logger.info(f"Запуск генерации сообщений для кампании реактивации '{req.segment}', промпт: '{req.prompt}'")
    clients = load_salon_clients(business_type=req.business_type if hasattr(req, "business_type") else "salon")
    
    processed_count = 0
    reactivated_clients = []
    
    for client in clients:
        phone = client.get("phone", "").strip()
        if not phone:
            continue
            
        message = generate_personalized_message_salon(client, req.prompt)
        
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        try:
            state = store.get_session_state(session_id)
            state["reactivation_message"] = message
            store.save_session_state(session_id, state)
            processed_count += 1
        except Exception as e:
            logger.error(f"Error saving draft message for {phone}: {e}")
            
        reactivated_clients.append({
            "name": client.get("name", ""),
            "phone": phone,
            "balance": client.get("balance", ""),
            "previous_service": client.get("previous_service", "Маникюр / Стрижка"),
            "status": "sleeping",
            "generated_message": message
        })
        
    return {
        "status": "success",
        "clients_processed": processed_count,
        "clients": reactivated_clients
    }


def get_normalized_session(phone_str: str):
    norm = normalize_phone(phone_str)
    raw = phone_str.replace("@c.us", "").strip()
    digits = re.sub(r"\D", "", raw)
    clean = norm if norm else (digits if digits else raw)
    chat_id = f"{clean}@c.us"
    session_id = f"whatsapp_{chat_id}"
    return clean, chat_id, session_id


@router.get("/reactivation/chat/{phone}", dependencies=[Depends(verify_crm_auth)])
async def get_reactivation_chat(phone: str):
    """
    Возвращает историю переписки и состояние ИИ для конкретного клиента.
    """
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    target_session = find_target_session(phone, norm_phone, all_sessions)
    
    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = chat_id.replace("@c.us", "")

    try:
        try:
            orders = store.get_all_orders()
            reactivated_phones = set(normalize_phone(o.get("phone", "")) for o in orders if o.get("phone"))
        except Exception:
            reactivated_phones = set()

        status = determine_client_status(phone, norm_phone, reactivated_phones, all_sessions)
        is_sleeping = (status == "sleeping")
        
        if not target_session:
            return {
                "phone": clean_phone,
                "messages": [],
                "ai_paused": False,
                "is_sleeping": True,
                "status": "sleeping",
                "reactivation_message": ""
            }
            
        messages = store.get_session_messages(target_session)
        state = store.get_session_state(target_session)
        ai_paused = (status == "paused") or state.get("ai_paused", False)
        
        return {
            "phone": clean_phone,
            "messages": messages,
            "ai_paused": ai_paused,
            "is_sleeping": is_sleeping,
            "status": status,
            "reactivation_message": state.get("reactivation_message", "")
        }
    except Exception as e:
        logger.error(f"Error reading chat for {phone}: {e}")
        return {
            "phone": clean_phone,
            "messages": [],
            "ai_paused": False,
            "is_sleeping": True,
            "status": "sleeping",
            "reactivation_message": ""
        }


def get_primary_notify_info(matching_sessions: list, target_session: str, phone: str, store):
    """
    Выбирает одну основную сессию для отправки уведомления в Telegram (приоритет: tg_ или @c.us перед @lid)
    и форматирует имя клиента и реальный телефон.
    """
    from services.order_service import format_display_phone, resolve_real_phone
    
    primary_sid = target_session
    for s in matching_sessions:
        if "@c.us" in s or s.startswith("tg_"):
            primary_sid = s
            break
            
    state = store.get_session_state(primary_sid) if primary_sid else {}
    client_name = state.get("client_name") or state.get("name") or "Клиент"
    
    if primary_sid and primary_sid.startswith("tg_"):
        parts = primary_sid.split("_", 2)
        b_type = parts[1] if len(parts) > 2 else "gladkaya"
        tg_chat = parts[2] if len(parts) > 2 else primary_sid.replace("tg_", "")
        cb_data = f"unpause_tg_{tg_chat}"
        disp_id = f"Telegram ID: {tg_chat}"
    else:
        wa_chat = primary_sid.replace("whatsapp_", "") if primary_sid else phone
        cb_data = f"unpause_wa_{wa_chat}"
        b_type = "salon"
        
        real_phone = resolve_real_phone(
            order_phone=state.get("phone") or state.get("real_phone") or state.get("client_phone"),
            chat_id=wa_chat,
            store=store
        ) or phone
        disp_id = format_display_phone(real_phone, wa_chat)
        
    return b_type, cb_data, disp_id, client_name


@router.post("/reactivation/chat/{phone}/toggle_ai", dependencies=[Depends(verify_crm_auth)])
async def toggle_ai(phone: str, ai_paused: bool):
    """
    Включает или выключает ИИ для конкретного клиента во всех его сессиях (WhatsApp, Telegram и др.).
    """
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
    
    if not matching_sessions:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        matching_sessions = [session_id]

    try:
        triggered_tg = set()
        triggered_wa = set()

        for target_session in matching_sessions:
            state = store.get_session_state(target_session)
            state["ai_paused"] = ai_paused
            if not ai_paused:
                state["last_paused_notify_time"] = 0.0
            else:
                state["last_paused_notify_time"] = time.time()
            store.save_session_state(target_session, state)
            
            chat_id = target_session.replace("whatsapp_", "")
            clean_phone = chat_id.replace("@c.us", "")
            logger.info(f"AI state for {clean_phone} ({target_session}) set to paused={ai_paused}")

        # Отправка уведомления в Telegram-чат администратора (ОДИН РАЗ на операцию)
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, matching_sessions[0], phone, store
            )

            try:
                if ai_paused:
                    notify_text = (
                        f"⚠️ <b>ИИ переведен на паузу из Кабинета мастера!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Контакты:</b> {disp_id}\n\n"
                        f"ℹ️ <i>ИИ-ассистент приостановил автоответы по команде из Кабинета мастера.</i>"
                    )
                    reply_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
                            ]
                        ]
                    }
                    send_telegram_message(
                        chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                        text=notify_text,
                        business_type=b_type,
                        reply_markup=reply_markup
                    )
                else:
                    notify_text = (
                        f"🟢 <b>ИИ успешно включен обратно из Кабинета мастера!</b>\n\n"
                        f"👤 <b>Клиент:</b> {client_name}\n"
                        f"📞 <b>Контакты:</b> {disp_id}\n\n"
                        f"ℹ️ <i>ИИ-ассистент возобновил работу с клиентом.</i>"
                    )
                    send_telegram_message(
                        chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                        text=notify_text,
                        business_type=b_type
                    )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о статусе ИИ в Telegram: {tg_err}")

        return {"status": "success", "ai_paused": ai_paused}
    except Exception as e:
        logger.error(f"Error toggling AI for {phone}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class SendMessageRequest(BaseModel):
    text: str


@router.post("/reactivation/chat/{phone}/send", dependencies=[Depends(verify_crm_auth)])
async def send_manual_message(phone: str, req: SendMessageRequest):
    """
    Отправляет ручное сообщение клиенту в WhatsApp или Telegram, записывает его в историю
    и автоматически отключает ИИ (ai_paused = True) во всех его сессиях.
    """
    norm_phone = normalize_phone(phone)
    all_sessions = store.get_all_sessions()
    matching_sessions = find_matching_sessions(phone, norm_phone, all_sessions)
    target_session = find_target_session(phone, norm_phone, all_sessions)

    if not target_session:
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        target_session = session_id
        matching_sessions = [session_id]
    else:
        chat_id = target_session.replace("whatsapp_", "")
        clean_phone = chat_id.replace("@c.us", "")

    try:
        if target_session.startswith("tg_"):
            from api.telegram import send_telegram_message
            parts = target_session.split("_", 2)
            b_type = parts[1] if len(parts) > 2 else "gladkaya"
            tg_chat = parts[2] if len(parts) > 2 else target_session.replace("tg_", "")
            send_telegram_message(tg_chat, req.text, business_type=b_type)
        else:
            from services.whatsapp_service import send_whatsapp_message
            send_whatsapp_message(chat_id, req.text)
    except Exception as e:
        logger.error(f"Failed to send manual message for {clean_phone}: {e}")
        raise HTTPException(status_code=500, detail="Ошибка при отправке сообщения")

    try:
        messages = store.get_session_messages(target_session)
        messages.append({"role": "assistant", "text": req.text})
        store.save_session_messages(target_session, messages)

        now_ts = time.time()
        for s_id in matching_sessions:
            state = store.get_session_state(s_id)
            state["ai_paused"] = True
            state["session_active"] = True
            state["last_operator_message_time"] = now_ts
            if "reactivation_message" in state:
                state["reactivation_message"] = ""
            store.save_session_state(s_id, state)

        # Уведомляем Telegram-чат администратора о переходе на паузу из-за ручного ответа (ОДИН РАЗ на операцию)
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if admin_chat_id:
            from services.telegram_service import send_telegram_message
            b_type, cb_data, disp_id, client_name = get_primary_notify_info(
                matching_sessions, target_session, phone, store
            )

            notify_text = (
                f"⚠️ <b>ИИ переведен на паузу (оператор ответил из Кабинета мастера)</b>\n\n"
                f"👤 <b>Клиент:</b> {client_name}\n"
                f"📞 <b>Контакты:</b> {disp_id}\n"
                f"💬 <b>Отправлено сообщение:</b> \"{req.text}\"\n\n"
                f"ℹ️ <i>ИИ-ассистент приостановил автоответы.</i>"
            )
            reply_markup = {
                "inline_keyboard": [
                    [
                        {"text": "▶️ Включить ИИ обратно", "callback_data": cb_data}
                    ]
                ]
            }
            try:
                send_telegram_message(
                    chat_id=int(admin_chat_id) if admin_chat_id.lstrip("-").isdigit() else admin_chat_id,
                    text=notify_text,
                    business_type=b_type,
                    reply_markup=reply_markup
                )
            except Exception as tg_err:
                logger.error(f"Не удалось отправить уведомление о ручном сообщении в Telegram: {tg_err}")

        return {"status": "success", "messages": messages}
    except Exception as e:
        logger.error(f"Failed to save manual message to DB for {clean_phone}: {e}")
        raise HTTPException(status_code=500, detail="Сообщение отправлено, но произошла ошибка при сохранении в базу данных")


class ExportRequest(BaseModel):
    format: str = "whatsapp"


@router.post("/reactivation/export", dependencies=[Depends(verify_crm_auth)])
async def export_reactivation_messages(req: ExportRequest):
    """
    Экспортирует сгенерированные сообщения.
    """
    clients = load_salon_clients(business_type=req.business_type if hasattr(req, "business_type") else "salon")
    
    export_data = []
    for client in clients:
        phone = client.get("phone", "").strip()
        clean_phone, chat_id, session_id = get_normalized_session(phone)
        
        try:
            state = store.get_session_state(session_id)
            message = state.get("reactivation_message", "")
        except Exception:
            message = ""
            
        if not message:
            message = generate_personalized_message_salon(client, "")
            
        export_data.append({
            "client_name": client.get("name", ""),
            "phone": phone,
            "message": message,
            "balance": client.get("balance", "")
        })
        
    return {
        "format": req.format,
        "messages": export_data,
        "count": len(export_data)
    }


class RecordReactivationOrderRequest(BaseModel):
    business_type: str
    name: str
    phone: str
    address: str
    descr: str
    products: list


@router.post("/reactivation/record_order", dependencies=[Depends(verify_crm_auth)])
async def record_reactivation_order(req: RecordReactivationOrderRequest):
    """
    Регистрирует успешный заказ/запись в CRM.
    """
    # НОРМАЛИЗУЕМ ТЕЛЕФОН ПРИ СОХРАНЕНИИ
    normalized_phone = normalize_phone(req.phone)
    mock_order = {
        "business_type": req.business_type,
        "name": req.name,
        "phone": normalized_phone,
        "address": req.address,
        "products": req.products,
        "descr": req.descr,
        "status": "Реактивирован (Запись)"
    }
    order_id = store.add_order(mock_order)
    return {"status": "success", "order_id": order_id}


@router.post("/reactivation/chat/{phone}/reset", dependencies=[Depends(verify_crm_auth)])
async def reset_client_status_and_chat(phone: str):
    """
    Сбрасывает статус "записан" и историю переписки клиента для отладки.
    """
    clean_phone, chat_id, session_id = get_normalized_session(phone)
    norm_phone = normalize_phone(phone)
    
    try:
        # 1. Удаляем заказы/записи, привязанные к этому телефону
        for p in set([clean_phone, phone, norm_phone, f"+{norm_phone}" if norm_phone else ""]):
            if p:
                store.delete_orders_by_phone(p)
        
        # 2. Очищаем историю сообщений и состояние ИИ по всем вариациям сессий
        if hasattr(store, "clear_session_by_phone"):
            store.clear_session_by_phone(clean_phone)
            if norm_phone and norm_phone != clean_phone:
                store.clear_session_by_phone(norm_phone)
            if phone and phone not in (clean_phone, norm_phone):
                store.clear_session_by_phone(phone)
                
        # Также явно удаляем прямые ключи сессий
        session_ids_to_clear = set([
            session_id,
            f"whatsapp_{phone}@c.us",
            f"whatsapp_{norm_phone}@c.us",
            f"whatsapp_+{norm_phone}@c.us"
        ])
        for s_id in session_ids_to_clear:
            if s_id:
                store.clear_session(s_id)
        
        logger.info(f"Сброшен статус и история для клиента с телефоном {clean_phone} ({session_id})")
        return {"status": "success", "message": "Статус и история переписки успешно сброшены"}
    except Exception as e:
        logger.error(f"Ошибка при сбросе клиента {phone}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class LaunchCampaignRequest(BaseModel):
    prompt: str = ""
    delay_sec: float = 6.0
    limit: int = 0
    target_phones: list = None


@router.get("/whatsapp/status", dependencies=[Depends(verify_crm_auth)])
async def get_whatsapp_status_endpoint():
    """
    Возвращает статус подключения WhatsApp Web Моста и QR код для автосканирования.
    """
    from services.whatsapp_service import get_whatsapp_bridge_status
    return get_whatsapp_bridge_status()


@router.post("/reactivation/launch", dependencies=[Depends(verify_crm_auth)])
async def launch_reactivation_campaign_endpoint(req: LaunchCampaignRequest):
    """
    Запускает автоматическую рассылку персональных сообщений клиентам в WhatsApp.
    """
    from services.campaign_manager import launch_campaign_async
    return launch_campaign_async(
        prompt=req.prompt,
        delay_sec=req.delay_sec,
        limit=req.limit,
        target_phones=req.target_phones
    )


@router.get("/reactivation/campaign_status", dependencies=[Depends(verify_crm_auth)])
async def get_campaign_status_endpoint():
    """
    Возвращает прогресс выполнения активной рассылки и последние логи.
    """
    from services.campaign_manager import get_campaign_status
    return get_campaign_status()


# --------------------------------------------------------------------------
# ЭНДПОИНТЫ МИНИ-CRM (КЛИЕНТЫ И ЗАПИСИ)
# --------------------------------------------------------------------------

class BookingCreateRequest(BaseModel):
    client_name: str
    client_phone: str
    service_name: str
    booking_date: str
    booking_time: str
    notes: str = ""
    status: str = "new"

class BookingStatusRequest(BaseModel):
    status: str

class ClientCreateRequest(BaseModel):
    name: str
    phone: str
    balance: str = "0.00"
    source: str = "direct"

class ClientUpdateRequest(BaseModel):
    name: str = None
    phone: str = None
    balance: str = None
    source: str = None

@router.get("/clients")
async def get_clients_endpoint(current_user: dict = Depends(verify_crm_auth)):
    tenant_id = current_user.get("user_id") if current_user.get("role") != "admin" else None
    return store.get_all_clients(tenant_id=tenant_id)

@router.post("/clients")
async def create_client_endpoint(req: ClientCreateRequest, current_user: dict = Depends(verify_crm_auth)):
    tenant_id = current_user.get("user_id", 1)
    client_id = store.add_client(name=req.name, phone=req.phone, balance=req.balance, source=req.source, tenant_id=tenant_id)
    return {"status": "success", "client_id": client_id}

@router.put("/clients/{client_id}")
@router.patch("/clients/{client_id}")
async def update_client_endpoint(client_id: int, req: ClientUpdateRequest, current_user: dict = Depends(verify_crm_auth)):
    res = store.update_client(client_id, name=req.name, phone=req.phone, balance=req.balance, source=req.source)
    if res:
        return {"status": "success", "message": "Данные клиента обновлены"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении данных клиента")

@router.get("/bookings")
async def get_bookings_endpoint(current_user: dict = Depends(verify_crm_auth)):
    tenant_id = current_user.get("user_id") if current_user.get("role") != "admin" else None
    return store.get_all_bookings(tenant_id=tenant_id)

@router.post("/bookings")
async def create_booking_endpoint(req: BookingCreateRequest, current_user: dict = Depends(verify_crm_auth)):
    tenant_id = current_user.get("user_id", 1)
    booking_id = store.add_booking(
        client_name=req.client_name,
        client_phone=req.client_phone,
        service_name=req.service_name,
        booking_date=req.booking_date,
        booking_time=req.booking_time,
        notes=req.notes,
        status=req.status,
        tenant_id=tenant_id
    )
    return {"status": "success", "booking_id": booking_id}

@router.patch("/bookings/{booking_id}/status")
async def update_booking_status_endpoint(booking_id: int, req: BookingStatusRequest, current_user: dict = Depends(verify_crm_auth)):
    res = store.update_booking_status(booking_id, req.status)
    if res:
        return {"status": "success", "message": "Статус записи обновлен"}
    raise HTTPException(status_code=400, detail="Ошибка при обновлении статуса")

@router.delete("/bookings/{booking_id}")
async def delete_booking_endpoint(booking_id: int, current_user: dict = Depends(verify_crm_auth)):
    res = store.delete_booking(booking_id)
    if res:
        return {"status": "success", "message": "Запись удалена"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении записи")

@router.delete("/clients/{client_id}")
async def delete_client_endpoint(client_id: int, current_user: dict = Depends(verify_crm_auth)):
    res = store.delete_client(client_id)
    if res:
        return {"status": "success", "message": "Клиент удален"}
    raise HTTPException(status_code=400, detail="Ошибка при удалении клиента")



import os
import uuid
import time
import logging
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from core.security import verify_crm_auth
from llm import clear_prompt_cache
from rag_search import KB_DIR, load_and_index_kb, search_kb, normalize_business_type
from database import get_store
from services.dialog_engine import process_dialog_turn

logger = logging.getLogger("ai_admin.kb")
router = APIRouter()

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")


class SaveFileRequest(BaseModel):
    filename: str
    content: str
    is_prompt: bool = False
    business_type: Optional[str] = "gladkaya"


class RegulationCreateRequest(BaseModel):
    business_type: str = "gladkaya"
    category: str = "warning"
    severity: str = "warning"
    title: str
    rule_text: str
    is_active: int = 1


class RegulationUpdateRequest(BaseModel):
    title: Optional[str] = None
    rule_text: Optional[str] = None
    category: Optional[str] = None
    severity: Optional[str] = None
    is_active: Optional[int] = None


class SimulateDialogRequest(BaseModel):
    message: str
    business_type: str = "gladkaya"
    session_id: Optional[str] = None


# ====================================================================
# 1. FILES MANAGEMENT (KB & PROMPTS)
# ====================================================================

@router.get("/kb/files", dependencies=[Depends(verify_crm_auth)])
async def get_kb_files(business_type: str = "gladkaya"):
    """
    Возвращает список файлов базы знаний (включая подпапки тенанта) + системный промпт.
    """
    norm_bt = normalize_business_type(business_type)
    files_list = []
    
    # 1. Добавляем системный промпт
    prompt_filename = f"{norm_bt}.md"
    prompt_path = os.path.join(PROMPTS_DIR, prompt_filename)
    if not os.path.exists(prompt_path):
        # Фолбек на gladkaya.md
        prompt_filename = "gladkaya.md"
        prompt_path = os.path.join(PROMPTS_DIR, prompt_filename)

    if os.path.exists(prompt_path):
        files_list.append({
            "filename": prompt_filename,
            "rel_path": prompt_filename,
            "size": os.path.getsize(prompt_path),
            "is_prompt": True,
            "display_name": f"⚙️ Системный промпт ({prompt_filename})"
        })
        
    # 2. Сканируем файлы базы знаний тенанта
    tenant_kb_dir = os.path.join(KB_DIR, norm_bt)
    if os.path.exists(tenant_kb_dir):
        for f in sorted(os.listdir(tenant_kb_dir)):
            if f.lower().endswith((".txt", ".md")):
                file_path = os.path.join(tenant_kb_dir, f)
                rel_path = f"{norm_bt}/{f}"
                files_list.append({
                    "filename": f,
                    "rel_path": rel_path,
                    "size": os.path.getsize(file_path),
                    "is_prompt": False,
                    "display_name": f"📄 {f}"
                })

    # Также сканируем корневую директорию KB_DIR
    if os.path.exists(KB_DIR):
        for f in sorted(os.listdir(KB_DIR)):
            if os.path.isfile(os.path.join(KB_DIR, f)) and f.lower().endswith((".txt", ".md")):
                # Проверяем, относится ли к бизнесу
                fn_lower = f.lower()
                if (norm_bt in fn_lower) or (norm_bt == "forma" and "salon" in fn_lower):
                    file_path = os.path.join(KB_DIR, f)
                    files_list.append({
                        "filename": f,
                        "rel_path": f,
                        "size": os.path.getsize(file_path),
                        "is_prompt": False,
                        "display_name": f"📄 {f}"
                    })
                    
    return files_list


@router.get("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def get_kb_file(filename: str, is_prompt: bool = False, business_type: str = "gladkaya"):
    """
    Возвращает содержимое текстового файла базы знаний или промпта.
    """
    norm_bt = normalize_business_type(business_type)
    
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        # Проверяем в подпапке тенанта
        cand1 = os.path.join(KB_DIR, norm_bt, filename)
        cand2 = os.path.join(KB_DIR, filename)
        if os.path.exists(cand1):
            file_path = cand1
        elif os.path.exists(cand2):
            file_path = cand2
        else:
            file_path = cand1
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail=f"Файл {filename} не найден")
        
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {
            "filename": filename,
            "content": content,
            "is_prompt": is_prompt,
            "path": file_path
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка чтения файла: {str(e)}")


@router.post("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def save_kb_file(req: SaveFileRequest):
    """
    Сохраняет (создает или обновляет) файл базы знаний или промпта.
    Сбрасывает кэш промптов ИИ и повторно индексирует BM25.
    """
    norm_bt = normalize_business_type(req.business_type or "gladkaya")
    
    if req.is_prompt:
        file_path = os.path.join(PROMPTS_DIR, req.filename)
    else:
        # Если имя файла содержит подпапку или уже относится к тенанту
        if "/" in req.filename or "\\" in req.filename:
            file_path = os.path.join(KB_DIR, req.filename)
        else:
            # Сохраняем в подпапку тенанта
            tenant_dir = os.path.join(KB_DIR, norm_bt)
            if os.path.exists(tenant_dir):
                file_path = os.path.join(tenant_dir, req.filename)
            else:
                file_path = os.path.join(KB_DIR, req.filename)
            
    try:
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(req.content)
            
        if req.is_prompt:
            clear_prompt_cache(norm_bt)
        else:
            logger.info("Re-indexing knowledge base after file save...")
            load_and_index_kb()
            
        return {"status": "success", "message": f"Файл {req.filename} успешно сохранен и проиндексирован"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка записи файла: {str(e)}")


@router.delete("/kb/file", dependencies=[Depends(verify_crm_auth)])
async def delete_kb_file(filename: str, is_prompt: bool = False, business_type: str = "gladkaya"):
    """
    Удаляет файл базы знаний или промпта.
    """
    norm_bt = normalize_business_type(business_type)
    if is_prompt:
        file_path = os.path.join(PROMPTS_DIR, filename)
    else:
        cand1 = os.path.join(KB_DIR, norm_bt, filename)
        cand2 = os.path.join(KB_DIR, filename)
        file_path = cand1 if os.path.exists(cand1) else cand2
        
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Файл не найден")
        
    try:
        os.remove(file_path)
        if not is_prompt:
            load_and_index_kb()
        return {"status": "success", "message": f"Файл {filename} успешно удален"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка удаления: {str(e)}")


# ====================================================================
# 2. REGULATIONS & GUARDRAILS (CRUD)
# ====================================================================

@router.get("/kb/regulations", dependencies=[Depends(verify_crm_auth)])
async def get_regulations(business_type: str = "gladkaya", active_only: bool = False):
    """
    Возвращает список бизнес-регламентов и запретов для текущего бизнеса.
    """
    norm_bt = normalize_business_type(business_type)
    store = get_store(norm_bt)
    regulations = store.regulations.list_regulations(norm_bt, active_only=active_only)
    return regulations


@router.post("/kb/regulations", dependencies=[Depends(verify_crm_auth)])
async def create_regulation(req: RegulationCreateRequest):
    """
    Создает новый бизнес-регламент / табу.
    """
    norm_bt = normalize_business_type(req.business_type)
    store = get_store(norm_bt)
    reg_id = store.regulations.create_regulation(
        business_type=norm_bt,
        category=req.category,
        title=req.title,
        rule_text=req.rule_text,
        severity=req.severity,
        is_active=req.is_active
    )
    # Сбрасываем кэш промптов
    clear_prompt_cache(norm_bt)
    return {"status": "success", "id": reg_id, "message": "Регламент успешно добавлен"}


@router.put("/kb/regulations/{reg_id}", dependencies=[Depends(verify_crm_auth)])
async def update_regulation(reg_id: int, req: RegulationUpdateRequest, business_type: str = "gladkaya"):
    """
    Обновляет регламент по ID.
    """
    norm_bt = normalize_business_type(business_type)
    store = get_store(norm_bt)
    updated = store.regulations.update_regulation(
        reg_id=reg_id,
        title=req.title,
        rule_text=req.rule_text,
        category=req.category,
        severity=req.severity,
        is_active=req.is_active
    )
    if not updated:
        raise HTTPException(status_code=400, detail="Не удалось обновить регламент")
    clear_prompt_cache(norm_bt)
    return {"status": "success", "message": "Регламент обновлен"}


@router.post("/kb/regulations/{reg_id}/toggle", dependencies=[Depends(verify_crm_auth)])
async def toggle_regulation(reg_id: int, business_type: str = "gladkaya"):
    """
    Включает / выключает регламент.
    """
    norm_bt = normalize_business_type(business_type)
    store = get_store(norm_bt)
    store.regulations.toggle_regulation(reg_id)
    clear_prompt_cache(norm_bt)
    reg = store.regulations.get_regulation(reg_id)
    return {"status": "success", "regulation": reg}


@router.delete("/kb/regulations/{reg_id}", dependencies=[Depends(verify_crm_auth)])
async def delete_regulation(reg_id: int, business_type: str = "gladkaya"):
    """
    Удаляет регламент.
    """
    norm_bt = normalize_business_type(business_type)
    store = get_store(norm_bt)
    store.regulations.delete_regulation(reg_id)
    clear_prompt_cache(norm_bt)
    return {"status": "success", "message": "Регламент удален"}


# ====================================================================
# 3. RAG SEARCH & PLAYGROUND SIMULATION
# ====================================================================

@router.get("/kb/search", dependencies=[Depends(verify_crm_auth)])
async def test_kb_search(query: str, business_type: str = "gladkaya"):
    """
    Возвращает сырые результаты поиска в RAG (BM25) со скорами релевантности.
    """
    norm_bt = normalize_business_type(business_type)
    chunks = search_kb(query, norm_bt, top_n=5)
    return {"query": query, "business_type": norm_bt, "chunks": chunks}


@router.post("/kb/simulate", dependencies=[Depends(verify_crm_auth)])
async def simulate_bot_turn(req: SimulateDialogRequest):
    """
    Интерактивная песочница: прогон тестового сообщения с получением ответа Киры,
    найденных RAG-чанков и сработавших регламентов.
    """
    norm_bt = normalize_business_type(req.business_type)
    session_id = req.session_id or f"sim_{uuid.uuid4().hex[:8]}"
    start_time = time.time()
    
    # 1. Получаем ответ через Unified Dialog Engine
    dialog_res = await process_dialog_turn(
        session_id=session_id,
        user_message=req.message,
        business_type=norm_bt,
        channel="web_simulation"
    )
    latency_ms = int((time.time() - start_time) * 1000)
    
    # 2. Ищем релевантные RAG-чанки
    kb_chunks = search_kb(req.message, norm_bt, top_n=3)
    
    # 3. Подгружаем активные регламенты
    store = get_store(norm_bt)
    active_regulations = store.regulations.list_regulations(norm_bt, active_only=True)
    
    return {
        "session_id": session_id,
        "reply": dialog_res.reply_text,
        "latency_ms": latency_ms,
        "order_created": dialog_res.order_created,
        "order_data": dialog_res.order_data,
        "rag_chunks": kb_chunks,
        "active_rules_count": len(active_regulations)
    }

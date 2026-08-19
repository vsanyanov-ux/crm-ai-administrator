import os
import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from core.security import verify_crm_auth
from llm import clear_prompt_cache
from rag_search import KB_DIR, load_and_index_kb, search_kb

logger = logging.getLogger("ai_admin")
router = APIRouter()

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")


class SaveFileRequest(BaseModel):
    filename: str
    content: str
    is_prompt: bool = False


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
                if "salon" in f_lower or "forma" in f_lower:
                    belongs_to = "forma" if "forma" in f_lower else "salon"
                elif "gladkaya" in f_lower:
                    belongs_to = "gladkaya"
                else:
                    belongs_to = "cyberschool"
                
                if belongs_to == business_type or (business_type in ("salon", "forma") and belongs_to in ("salon", "forma")):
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
        business_type = req.filename.replace(".md", "")
    else:
        file_path = os.path.join(KB_DIR, req.filename)
        fn_lower = req.filename.lower()
        if "salon" in fn_lower or "forma" in fn_lower:
            business_type = "forma"
        elif "gladkaya" in fn_lower:
            business_type = "gladkaya"
        else:
            business_type = "cyberschool"
            
    try:
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(req.content)
            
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

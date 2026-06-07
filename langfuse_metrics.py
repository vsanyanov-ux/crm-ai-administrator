import os
import logging
import uuid
from typing import Dict, Any, List

logger = logging.getLogger(__name__)

# Инициализация Langfuse
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
LANGFUSE_HOST = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com"

_langfuse_client = None

def get_langfuse_client() -> Any:
    global _langfuse_client
    if _langfuse_client is None:
        if LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY:
            try:
                from langfuse import Langfuse
                _langfuse_client = Langfuse(
                    public_key=LANGFUSE_PUBLIC_KEY,
                    secret_key=LANGFUSE_SECRET_KEY,
                    host=LANGFUSE_HOST
                )
                logger.info(f"Langfuse успешно инициализирован. Хост: {LANGFUSE_HOST}")
            except Exception as e:
                logger.error(f"Не удалось инициализировать Langfuse: {e}")
        else:
            logger.warning("Langfuse credentials (PUBLIC/SECRET KEY) отсутствуют в .env. Логирование отключено.")
    return _langfuse_client

def calculate_cost_rub(model_name: str, input_tokens: int, output_tokens: int) -> tuple[float, float]:
    """
    Рассчитывает стоимость токенов в рублях (с НДС) для Yandex Cloud.
    - YandexGPT Pro (по умолчанию): 1.2 ₽ за 1000 входящих, 1.2 ₽ за 1000 исходящих
    - YandexGPT Lite: 0.2 ₽ за 1000 входящих, 0.2 ₽ за 1000 исходящих
    """
    model_name_lower = model_name.lower()
    if "lite" in model_name_lower:
        input_price = 0.2 / 1000
        output_price = 0.2 / 1000
    else:
        input_price = 1.2 / 1000
        output_price = 1.2 / 1000
        
    input_cost = input_tokens * input_price
    output_cost = output_tokens * output_price
    return round(input_cost, 6), round(output_cost, 6)

def log_session_generation(
    session_id: str,
    business_type: str,
    messages: List[Dict[str, str]],
    ai_raw_reply: str,
    model_name: str,
    input_tokens: int,
    output_tokens: int,
    trace_id: str = None
) -> str | None:
    """
    Создает или обновляет trace и добавляет generation в Langfuse, рассчитывает и записывает стоимость в рублях.
    Возвращает trace_id для последующего добавления оценок (evals).
    """
    lf = get_langfuse_client()
    if not lf:
        return None

    try:
        # Рассчитываем стоимость
        input_cost_rub, output_cost_rub = calculate_cost_rub(model_name, input_tokens, output_tokens)
        total_cost_rub = input_cost_rub + output_cost_rub
        
        # Если trace_id не передан, сгенерируем его
        if not trace_id:
            trace_id = uuid.uuid4().hex
            
        clean_trace_id = trace_id.replace("-", "")
        
        # SDK v4: сессия и глобальные метаданные пробрасываются через propagate_attributes
        import langfuse
        attr_ctx = langfuse.propagate_attributes(
            session_id=session_id,
            metadata={
                "business_type": business_type,
                "currency": "RUB"
            }
        )
        
        with attr_ctx:
            # Для установки кастомного trace_id и имени трейса используем start_as_current_observation
            with lf.start_as_current_observation(
                name="chat-session",
                trace_context={"trace_id": clean_trace_id},
                input=messages,
                output=ai_raw_reply
            ) as trace_obs:
                
                # Создаем generation внутри трейса
                with trace_obs.start_as_current_observation(
                    name="yandexgpt-generation",
                    as_type="generation",
                    model=model_name,
                    input=messages,
                    output=ai_raw_reply,
                    usage_details={
                        "input": input_tokens,
                        "output": output_tokens,
                        "total": input_tokens + output_tokens
                    },
                    cost_details={
                        "input": input_cost_rub,
                        "output": output_cost_rub
                    }
                ) as gen:
                    pass
                    
        # Принудительно отправляем данные на сервер Langfuse
        lf.flush()
        
        logger.info(f"Лог успешно отправлен в Langfuse. Trace ID: {clean_trace_id}, Стоимость: {total_cost_rub} RUB ({input_tokens} in / {output_tokens} out)")
        return clean_trace_id

    except Exception as e:
        logger.error(f"Ошибка при логировании в Langfuse: {e}", exc_info=True)
        return None

from langchain_core.embeddings import Embeddings

class YandexGPTEmbeddings(Embeddings):
    """
    Кастомный класс для получения эмбеддингов Yandex Cloud через прямой REST API.
    Позволяет обойти несовместимость параметров OpenAI API (например, base64 кодирование).
    """
    def __init__(self, folder_id: str, api_key: str, model_type: str = "text-search-query"):
        self.folder_id = folder_id
        self.api_key = api_key
        self.model_type = model_type
        self.url = "https://llm.api.cloud.yandex.net/foundationModels/v1/textEmbedding"
        self.headers = {
            "Authorization": f"Api-Key {api_key}",
            "Content-Type": "application/json"
        }

    def _embed(self, text: str) -> List[float]:
        payload = {
            "modelUri": f"emb://{self.folder_id}/{self.model_type}/latest",
            "text": text
        }
        try:
            import requests
            res = requests.post(self.url, headers=self.headers, json=payload, timeout=10)
            if res.status_code == 200:
                result = res.json()
                return result["embedding"]
            else:
                logger.error(f"Yandex Embeddings API error: {res.status_code}, {res.text}")
                raise RuntimeError(f"Yandex Embeddings API returned status {res.status_code}: {res.text}")
        except requests.RequestException as e:
            logger.error(f"Yandex Embeddings request exception: {e}")
            raise RuntimeError(f"Yandex Embeddings request failed: {e}") from e

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed(text)


# Фоновая оценка с помощью RAGAS и YandexGPT Lite
def run_ragas_evaluation(
    trace_id: str,
    question: str,
    answer: str,
    context: str
):
    """
    Запускает оценку Ragas на базе YandexGPT Lite и отправляет метрики в Langfuse.
    Принимает trace_id, вопрос, сгенерированный ответ и системный промпт (в качестве контекста).
    """
    lf = get_langfuse_client()
    if not lf:
        return

    YANDEX_API_KEY = os.getenv("YANDEX_API_KEY")
    YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID")
    
    if not YANDEX_API_KEY or not YANDEX_FOLDER_ID:
        logger.warning("Оценка Ragas пропущена: отсутствуют ключи YANDEX_API_KEY или YANDEX_FOLDER_ID.")
        return

    logger.info(f"Запуск оценки Ragas для trace {trace_id} с использованием YandexGPT Lite...")
    try:
        from ragas.llms import llm_factory
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.metrics import Faithfulness, AnswerRelevancy
        from ragas import evaluate
        from openai import OpenAI
        from datasets import Dataset

        # Создаем клиента OpenAI, совместимого с API Yandex Cloud
        yandex_client = OpenAI(
            api_key=YANDEX_API_KEY,
            base_url="https://ai.api.cloud.yandex.net/v1",
            default_headers={"x-folder-id": YANDEX_FOLDER_ID}
        )

        # Конфигурируем модель YandexGPT Lite для Ragas
        evaluator_llm = llm_factory(
            model=f"gpt://{YANDEX_FOLDER_ID}/yandexgpt-lite/latest",
            client=yandex_client
        )

        # Конфигурируем кастомные эмбеддинги Yandex Cloud для Ragas
        custom_embeddings = YandexGPTEmbeddings(folder_id=YANDEX_FOLDER_ID, api_key=YANDEX_API_KEY)
        evaluator_embeddings = LangchainEmbeddingsWrapper(custom_embeddings)

        # Подготовка датасета (contexts должен быть списком списков)
        data = {
            "question": [question],
            "answer": [answer],
            "contexts": [[context]]
        }
        dataset = Dataset.from_dict(data)

        # Настраиваем метрики как инициализированные объекты
        faithfulness_metric = Faithfulness(llm=evaluator_llm)
        answer_relevancy_metric = AnswerRelevancy(llm=evaluator_llm, embeddings=evaluator_embeddings)

        # Выполняем оценку
        eval_result = evaluate(
            dataset=dataset,
            metrics=[faithfulness_metric, answer_relevancy_metric]
        )

        # Получаем оценки из EvaluationResult
        scores_list = getattr(eval_result, "scores", [])
        faithfulness_score = None
        answer_relevancy_score = None
        if scores_list and len(scores_list) > 0:
            first_score = scores_list[0]
            faithfulness_score = first_score.get("faithfulness")
            answer_relevancy_score = first_score.get("answer_relevancy")

        logger.info(f"Результаты Ragas для {trace_id}: Faithfulness: {faithfulness_score}, Answer Relevancy: {answer_relevancy_score}")

        # Отправляем результаты в Langfuse с использованием create_score (низкоуровневый API v4)
        clean_trace_id = trace_id.replace("-", "")
        if faithfulness_score is not None:
            try:
                lf.create_score(
                    trace_id=clean_trace_id,
                    name="ragas_faithfulness",
                    value=float(faithfulness_score),
                    comment="Оценка Faithfulness на базе YandexGPT Lite"
                )
            except Exception as se:
                logger.error(f"Failed to create faithfulness score: {se}")

        if answer_relevancy_score is not None:
            try:
                lf.create_score(
                    trace_id=clean_trace_id,
                    name="ragas_answer_relevancy",
                    value=float(answer_relevancy_score),
                    comment="Оценка Answer Relevancy на базе YandexGPT Lite"
                )
            except Exception as se:
                logger.error(f"Failed to create answer_relevancy score: {se}")
            
        lf.flush()
        logger.info(f"Оценки Ragas для trace {trace_id} успешно переданы в Langfuse.")
    except Exception as e:
        logger.error(f"Ошибка при расчете или отправке оценок Ragas: {e}", exc_info=True)


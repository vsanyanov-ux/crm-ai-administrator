# 🏛️ Архитектурная карта системы AIDA (AI Dynamic Administrator)
### Полное техническое руководство по устройству платформы v4.32.0

> **Назначение документа**: Систематизация всех слоев кодовой базы для архитектора, команды разработки и технического аудита. Документ связывает бизнес-логику, AI-рантайм, контуры самообучения и физическую инфраструктуру.

---

## 🗺️ 1. Высокоуровневая C4-диаграмма платформы

```mermaid
flowchart TB
    subgraph Clients["Внешний мир / Клиентские каналы"]
        WA["WhatsApp Web Bridge<br/>(whatsapp_bridge)"]
        TG["Telegram Bot<br/>(aiogram / webhook)"]
        TEL["АТС / Call-to-Chat<br/>(МТС, Мегафон, Билайн, Zadarma)"]
        WEB["Виджет Web Chat & Лендинг<br/>(/, /aida)"]
    end

    subgraph Gateway["Слой адаптеров и маршрутизации (FastAPI)"]
        API_GATE["API Gateway (main.py, api/)"]
        TELEPHONY_API["api/telephony.py<br/>(Call-to-Chat Шлюз)"]
        RSI_API["api/rsi.py<br/>(Метрики, Diff, Rollback)"]
        CRM_API["api/crm.py, api/chat.py<br/>(REST & WebSocket)"]
    end

    subgraph DialogEngine["Оркестратор диалогов (services/)"]
        DE["services/dialog_engine.py<br/>(Unified Dialog Engine)"]
        STT["services/stt_service.py<br/>(Whisper Large Turbo)"]
        REMINDERS["services/reminder_service.py<br/>services/cosmetic_reminder_service.py"]
    end

    subgraph CognitionCore["Когнитивное ядро (core/ - Google ADK Standard)"]
        ADK_RUNTIME["core/adk_runtime.py<br/>(Cognition Loop & Tool Calling)"]
        ROUTER["llm.py / Smart Router<br/>(DeepSeek-First -> Qwen Fallback)"]
        CRITIC["core/adk_reflexion.py<br/>(Cognitive Critic & Self-Reflexion)"]
        TOOLS["core/tools.py<br/>(Pydantic Action Declarations)"]
        RAG["rag_search.py<br/>(Прайс, Регламенты, Услуги)"]
    end

    subgraph RSI_System["Контур рекурсивного самообучения (RSI)"]
        FEW_SHOT["services/few_shot_curator.py<br/>(Few-Shot Auto-Curation, Jaccard)"]
        RSI_OPT["core/rsi_optimizer.py<br/>(Macro-RSI Meta-Optimizer)"]
        EVALS["evals/trajectory_evaluator.py<br/>(Golden Benchmark 36/36)"]
        HARVEST["evals/harvest_failures.py<br/>(Сбор сбоев из продакшена)"]
        ROLLBACK["prompts/history/<br/>(1-Click Rollback Engine)"]
    end

    subgraph StorageLayer["Слой данных (Изолированные SQLite & Observability)"]
        ROUTING_STORE["core/db/store.py<br/>(get_store Routing Factory)"]
        DB_GLADKAYA[("gladkaya.db<br/>Косметология")]
        DB_FORMA[("forma.db<br/>Салон красоты")]
        DB_SCHOOL[("it_school.db<br/>IT-Школа")]
        PHOENIX["Arize Phoenix Tracing<br/>(Observability & Latency)"]
    end

    Clients --> Gateway
    Gateway --> DialogEngine
    DialogEngine --> CognitionCore
    CognitionCore --> StorageLayer
    CognitionCore -.->|"Runtime Reflexion"| CRITIC
    
    DialogEngine -.->|"Логирование сбоев"| HARVEST
    HARVEST --> RSI_OPT
    RSI_OPT --> EVALS
    EVALS -->|"Quality Gate ≥ 95%"| ROLLBACK
    ROLLBACK -->|"Обновление промпта"| CognitionCore
    FEW_SHOT --> StorageLayer
```

---

## 🧩 2. Декомпозиция слоев архитектуры

### Слой 1. Входные каналы и Адаптеры (Bridges & Gateway)
* **[`main.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/main.py)**: Главный входной узел FastAPI, монтирование статики SPA CRM 2.0, подключение роутеров.
* **Триада мессенджера MAX (Ролевой микро-офис «Аида»)**:
  - **Ресепшионист (`MaxBot`, `api/maxbot.py`)**: Встреча холодного трафика 24/7, меню, свободные слоты, первичная запись без риска блокировок.
  - **Менеджер (`MaxPersonal`, `max_bridge/`, `api/max_personal.py`)**: Персональное сопровождение действующей базы в личном чате от лица косметолога (T-24h, T+48h, T+45d) с автопаузой при ответе человека.
  - **Секретарь (`MaxNotifier`, `services/maxbot_service.py`)**: Служебный бот косметолога для оперативных сводок, мгновенных оповещений о бронях и эскалации сложных вопросов.
  - *Полная спецификация*: [`docs/AIDA_TRIAD_WIKI.md`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/docs/AIDA_TRIAD_WIKI.md).
* **`whatsapp_bridge/`**: Автономный микросервис интеграции с WhatsApp Web (Baileys / Puppeteer). Пересылает текстовые и голосовые сообщения в бэкенд через Webhook.
* **[`api/telephony.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/telephony.py)**: Call-to-Chat шлюз. Принимает события звонков от операторов (МТС, Мегафон, Билайн, Mango, Zadarma). Если звонок пропущен — инициирует заботливый контакт в мессенджере за 5 секунд.
* **[`services/stt_service.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/stt_service.py)**: Распознавание голосовых сообщений (Whisper Large Turbo) с авто-конвертацией аудио через `ffmpeg`.

### Слой 2. Оркестрация диалога (Unified Dialog Engine)
* **[`services/dialog_engine.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/dialog_engine.py)**:
  - Единая точка входа для всех каналов (Web, WhatsApp, Telegram, MAXBot).
  - Сквозная дедупликация сообщений (защита от повторных кликов и повторной отправки клиентом).
  - Управление жизненным циклом сессии, контекстным окном и состоянием оператора (Human Handover).

### Слой 3. Когнитивное ядро (Cognition Core & Google ADK)
* **[`core/adk_runtime.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/adk_runtime.py)**:
  - Реализация стандарта **Google ADK (Agent Development Kit)** и **AEBOP™**.
  - **Cognition Loop**: Детерминированный цикл `Think ➔ Tool Selection ➔ Approval Gate ➔ Tool Execution ➔ Reflexion ➔ Final Answer`.
* **[`llm.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/llm.py)**:
  - **Двухуровневый умный роутер (DeepSeek-First)**:
    - Первичная модель: `deepseek-v4-flash` (3.36 ₽/1M токенов ввод, скорость 4-8 сек).
    - Автоматический Fallback: каскадный перехват на `qwen3.7-flash` или `qwen3.7-plus` при таймауте или 5xx ошибках провайдера.
* **[`core/adk_reflexion.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/adk_reflexion.py)**:
  - `CognitiveCritic`: Контур рантайм-рефлексии (RSI Уровень 1). Проверяет дерматологическую безопасность, совпадение цен с прайсом и наличие мягкого CTA.
* **[`core/tools.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/tools.py)**:
  - Строго типизированные Pydantic-контракты инструментов (`book_appointment`, `check_availability`, `cancel_booking`, `get_cosmetic_info`).

### Слой 4. Замкнутый контур самообучения (Recursive Self-Improvement / RSI)
* **[`services/few_shot_curator.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/few_shot_curator.py)**:
  - Автоматическая чистка и дедупликация базы эталонных ответов на основе коэффициента Жаккара.
* **[`core/rsi_optimizer.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/rsi_optimizer.py)**:
  - Замкнутый мета-оптимизатор системных инструкций (`Harvest ➔ Cluster ➔ Mutate ➔ Benchmark ➔ Promote / Reject`).
* **[`evals/trajectory_evaluator.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/evals/trajectory_evaluator.py)**:
  - Экзаменатор сквозных траекторий на Golden Benchmark (36/36 эталонов, 100% Pass Rate).
* **[`api/rsi.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/rsi.py)**:
  - REST API для дашборда CRM: расчет unified diff, управление историей версий в `prompts/history/` и 1-Click Rollback.

### Слой 5. Хранение данных и мульти-тенантность (Isolated Storage)
* **[`core/db/store.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/db/store.py)**:
  - Фабрика `get_store(business_type)`.
  - Физическое разделение баз данных:
    - `gladkaya.db` — Косметологическая клиника.
    - `forma.db` — Салон красоты.
    - `it_school.db` — Школа программирования (AlfaCRM).
  - Никакой утечки данных между клиентами на уровне операционной системы.

---

## 🔄 3. Диаграмма сквозного жизненного цикла сообщения

```mermaid
sequenceDiagram
    autonumber
    actor Client as Клиент (WhatsApp/Web)
    participant Bridge as WhatsApp Bridge / Gateway
    participant DE as Dialog Engine
    participant LLM as Smart Router (DeepSeek)
    participant Critic as Cognitive Critic (RSI L1)
    participant Store as SQLite Store
    actor Master as Мастер/Наставник (CRM)

    Client->>Bridge: Сообщение: "Сколько стоит чистка лица?"
    Bridge->>DE: POST /webhook/message
    DE->>Store: Загрузка контекста и LTV-профиля
    DE->>LLM: Промпт + RAG-прайс + История
    LLM-->>DE: Черновик ответа: "Стоимость 3500р..."
    DE->>Critic: Оценка черновика (Безопасность + Прайс + CTA)
    alt Ответ одобрен Critic (PASS)
        Critic-->>DE: Утверждено
        DE->>Bridge: Отправка клиенту
        Bridge->>Client: "Стоимость 3500р. В процедуру входит..."
    else Нарушение (FAIL)
        Critic-->>LLM: Рефлексия: "Ошибка в прайсе / нет CTA!"
        LLM-->>DE: Скорректированный ответ
        DE->>Bridge: Отправка исправленного ответа
    end

    opt Если наставник в CRM правит ответ
        Master->>Store: Правка эталона в CRM
        Store->>DE: Trigger Few-Shot Curator (RSI L2)
    end
```

---

## 📈 4. Карта ключевых каталогов репозитория

```
AI Admin/
├── api/                   # REST API эндпоинты (FastAPI)
│   ├── chat.py            # Веб-чат и сокеты
│   ├── crm.py             # Управление клиентами, записями и каталогом
│   ├── rsi.py             # Управление самообучением, версиями и 1-Click Rollback
│   └── telephony.py       # Call-to-Chat шлюз АТС
├── core/                  # Инженерный каркас стандарта Google ADK
│   ├── adk_runtime.py     # Cognition Loop агента
│   ├── adk_reflexion.py   # Runtime Critic (Уровень 1 RSI)
│   ├── rsi_optimizer.py   # Мета-оптимизатор (Уровень 3 RSI)
│   ├── tools.py           # Контракты Pydantic-инструментов
│   └── db/                # Репозитории и доступ к изолированным БД
├── evals/                 # Модули бенчмаркинга и эвалов
│   ├── harvest_failures.py# Сбор сбоев из продакшена
│   ├── trajectory_evaluator.py # LLM-as-a-Judge экзаменатор
│   └── datasets/          # Золотые бенчмарки (Golden Dataset)
├── prompts/               # Системные промпты и версии
│   ├── history/           # Версионированные снимки для 1-Click Rollback
│   └── gladkaya_system.md # Актуальный рабочий промпт Киры
├── services/              # Бизнес-сервисы
│   ├── dialog_engine.py   # Центральный оркестратор диалогов
│   ├── few_shot_curator.py# Авто-санирование памяти (Уровень 2 RSI)
│   ├── reminder_service.py# Двухэтапные сервисные напоминания (24ч / 2ч)
│   ├── cosmetic_reminder_service.py # Smart LifeCycle (45 дней)
│   └── stt_service.py     # Whisper STT шлюз
├── static/                # Фронтенд CRM 2.0 (SPA)
│   ├── css/crm.css        # Корпоративные стили
│   └── js/crm/            # Модульная JS-архитектура (10 модулей)
└── whatsapp_bridge/       # Шлюз интеграции с WhatsApp Web
```

---

## 🛡️ 5. Инженерные гарантии надежности

1. **Zero-Downtime LLM Resilience**: При любых задержках или сбоях сервера DeepSeek резервная цепочка Qwen бесшовно принимает трафик за < 800 мс.
2. **Medical Safety Gate**: Ни одно сообщение с сомнительными клиническими рекомендациями не покидает систему благодаря встроенным блокирующим правилам `CognitiveCritic`.
3. **Физическая изоляция данных**: Базы SQLite разделены физически по файлам (`gladkaya.db`, `forma.db`, `it_school.db`), исключая риск утечки данных между организациями.
4. **Контроль регрессий**: Ни одна мутация системного промпта не попадет в прод, если она ломает хотя бы 1 из 36 золотых тестов бенчмарка.

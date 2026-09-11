# 📋 ТЕХНИЧЕСКОЕ ЗАДАНИЕ (ТЗ / PRD)
## Автоматизированная омниканальная система «CRM AI Administrator»
**Версия документа:** 1.0  
**Версия системы:** 3.7.0  
**Статус проекта:** Production / Коммерческая эксплуатация  
**Дата составления:** Август 2026  

---

## 📑 1. Общие сведения о проекте

### 1.1. Наименование системы
* **Полное наименование:** Мульти-тенантная омниканальная платформа ИИ-администрирования, реактивации клиентской базы и управления лидогенерацией «CRM AI Administrator».
* **Краткое наименование:** AI Admin / Reactivator.

### 1.2. Назначение и бизнес-цели системы
Система предназначена для комплексной автоматизации клиентского сервиса, квалификации лидов, ведения экспертных консультаций, реактивации «спящей» клиентской базы и бесшовной записи клиентов на услуги без участия живого администратора в режиме 24/7.

**Ключевые бизнес-цели:**
1. **Устранение потерь выручки («Hands-on» проблема):** Обеспечение мгновенного отклика (SLO < 5-10 сек) на входящие обращения в мессенджерах в моменты, когда мастер или персонал заняты обслуживанием клиентов.
2. **Управляемая реактивация базы (LTV & Retention):** Автоматическая генерация и рассылка персонализированных сообщений «спящим» клиентам с учетом истории визитов, баланса депозитов и расчетных циклов окончания домашнего ухода (через 1.5–2 месяца).
3. **Бесшовная запись и интеграция с CRM:** Извлечение параметров записи из естественного языка диалога и прямая синхронизация с CRM-системами (AlfaCRM, Bitrix24, локальная мульти-тенантная база данных).
4. **Снижение операционных расходов:** Выполнение роли цифрового сотрудника («Zero-to-One») для соло-мастеров и разгрузка администраторов в сетевых салонах.

---

## 🎯 2. Целевая аудитория и модель Multi-Tenancy

Система спроектирована как **мульти-тенантная платформа (Multi-Tenant SaaS)** с логической изоляцией данных (`tenant_id`) и адаптивными профилями под различные сферы бизнеса:

| Бизнес-направление (`tenant_id` / `business_type`) | Специфика и целевая аудитория | Основной стек задач ИИ | Интеграция с CRM |
| :--- | :--- | :--- | :--- |
| **`gladkaya`** (Флагманский кейс: Кабинет косметологии и трихологии «Мята», ИП Гладкая) | **Соло-мастера бьюти-сферы** (косметологи, трихологи, массажисты, мастера эпиляции). Высочайшая потребность в ИИ из-за отсутствия штатного админа. | • Экспертный подбор домашнего ухода.<br>• Консультация по составам и активам.<br>• Реактивация и напоминания о пополнении средств.<br>• Запись на процедуры. | Локальная CRM (`crm.html`) + Telegram |
| **`forma`** (Салон красоты и здоровья «Форма») | **Средние и сетевые салоны красоты** со штатом мастеров различных категорий. | • Квалификация услуг (волосы, ногти, тело).<br>• Выбор мастера и времени.<br>• Передача лида в воронку. | Bitrix24 REST API (лиды с тегом `салон-красоты`) |
| **`new_generation`** (IT-Школа «Новое Поколение») | **Образовательные центры, кибершколы, детские клубы**. | • Консультация по учебным программам.<br>• Показ свободных окон в расписании.<br>• Запись на пробный бесплатный урок. | AlfaCRM API v2 (двухэтапная авторизация, бронирование слотов) |

> [!TIP]
> **Прямое подтверждение Product-Market Fit (Отзыв заказчика — Татьяна Гладкая):**
> *«Весной мне подруга настоятельно рекомендовала найти администратора, который будет мне помогать отвечать на вопросы клиентов, записывать на процедуры и консультации, делать допродажи… и тут я узнала что у тебя есть проект, который может мне помочь, разгрузить меня. А самое прикольное — что на его обучение нужно гораздо меньше времени, чем обучить человека. Ну и для малого бизнеса это конечно вопрос цены, тут гораздо выгоднее)).»*
> 
> *Подробная специализированная спецификация доступна в документе:* [`TZ_GLADKAYA.md`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/TZ_GLADKAYA.md).


---

## 🏗️ 3. Архитектура системы и стек технологий

```mermaid
flowchart TD
    subgraph Clients["Каналы взаимодействия с клиентами"]
        TG["Telegram"]
        WA["WhatsApp (Direct / Bridge)"]
        MAX["VK Teams (MaxBot)"]
        WEB["Веб-виджет сайта"]
    end

    subgraph CoreBackend["FastAPI Сервер (VPS Linux / Docker)"]
        Router["API Routers (/api/v1)"]
        AuthModule["Модуль аутентификации (PBKDF2 / Session HMAC)"]
        ServiceLayer["Бизнес-логика (Campaign, Chat, Orders, Reminders)"]
        StateEngine["State Machine диалогов и Entity Memory"]
        RAGModule["RAG Engine (BM25 + Snowball Stemmer)"]
        
        subgraph DataLayer["Слой хранения данных"]
            SQLiteDB[(SQLite: crm.db)]
            KB_Files["База знаний (Markdown / TXT)"]
            PromptReg["Prompt Registry (Phoenix / Prompts/*.md)"]
        end
    end

    subgraph AIEngine["LLM & Observability"]
        LLMAdapter["llm.py (Универсальный адаптер)"]
        YGPT["YandexGPT API"]
        DeepSeek["DeepSeek / AI Tunnel API"]
        Phoenix["Arize Phoenix (Tracing, Evals, Prompts)"]
    end

    subgraph Integrations["Внешние CRM и шлюзы"]
        Alfa["AlfaCRM API v2"]
        B24["Bitrix24 REST API"]
        TGAdmin["Telegram Bot (Уведомления мастеру)"]
        WABridge["Node.js whatsapp_bridge (Puppeteer/wwebjs)"]
    end

    Clients --> Router
    Router --> AuthModule
    Router --> ServiceLayer
    ServiceLayer --> StateEngine
    ServiceLayer --> RAGModule
    RAGModule --> KB_Files
    ServiceLayer --> LLMAdapter
    LLMAdapter --> YGPT
    LLMAdapter --> DeepSeek
    LLMAdapter --> Phoenix
    StateEngine --> SQLiteDB

    ServiceLayer --> Alfa
    ServiceLayer --> B24
    ServiceLayer --> TGAdmin
    WA <--> WABridge
    WABridge <--> Router
```

### 3.1. Технологический стек
* **Язык программирования:** Python 3.11, Node.js 18+ (для WhatsApp Bridge).
* **Фреймворк бэкенда:** FastAPI (ASGI), Uvicorn.
* **База данных:** SQLite 3 (с поддержкой миграций, WAL-режимом и изоляцией тенантов).
* **Контейнеризация & Инфраструктура:** Docker, Docker Compose, Nginx (Reverse Proxy, SSL), Linux VPS.
* **ИИ-провайдеры:** YandexGPT Pro / Lite API, DeepSeek V3 / R1 (через AI Tunnel).
* **Observability & MLOps:** Arize Phoenix (OTel Tracing, Dataset Evals, Prompt Management).
* **Фронтенд:** Vanilla HTML5, CSS3 (Modern Glassmorphism UI), JavaScript ES6+ (SPA без тяжелых фреймворков).

---

## ⚙️ 4. Функциональные требования (Модули платформы)

### 4.1. Модуль омниканальной коммуникации (Omnichannel Bridge)
1. **Telegram-интеграция (`api/telegram.py`):**
   * Обработка вебхуков входящих сообщений.
   * Конвертация разметки ответов LLM (Markdown → безопасный Telegram HTML).
   * Идемпотентность: дедупликация входящих сообщений по `message_id`.
2. **WhatsApp-интеграция (`api/whatsapp.py` + `whatsapp_bridge/`):**
   * Собственный мост на базе Puppeteer / `whatsapp-web.js` без платных сторонних шлюзов.
   * **Двухуровневый LID-резолвинг:** автоматическое преобразование внутренних технических `@lid` идентификаторов WhatsApp в реальные телефонные номера `+7...`.
   * Поддержка отправки исходящих рассылок и диалоговых сообщений.
3. **VK Teams / MaxBot (`api/maxbot.py`):**
   * Поддержка корпоративного мессенджера MaxBot с изоляцией токенов.
4. **Веб-чат виджет (`api/chat.py`):**
   * Встраиваемый виджет для сайтов с сохранением истории диалога по `session_id`.

---

### 4.2. Модуль диалогового интеллекта, RAG и извлечения сущностей
1. **RAG-поисковый движок (`rag_search.py`):**
   * Локальная индексация файлов базы знаний (`knowledge_base/<tenant_id>/*.txt`, `*.md`).
   * Алгоритм BM25 в связке с лексическим стеммингом NLTK Snowball (RU/EN).
   * Строгая фильтрация чанков по `business_type`.
2. **Управление контекстом (Context Engineering):**
   * **Token-based Truncation:** динамическое усечение истории диалога по фактическому счетчику токенов (защита от переполнения контекстного окна модели).
   * **Entity Memory (Session State):** извлечение и сохранение сущностей (Имя, Телефон, Желаемая услуга, Дата, Домашний уход) в поле `session_state_json` таблицы `sessions` с автоинъекцией в контекст диалога.
3. **Структурированный парсинг заявок (`[ORDER_JSON]`):**
   * Модель генерирует скрытый служебный блок в формате:
     ```json
     [ORDER_JSON]
     {
       "client_name": "Анна",
       "phone": "+79991234567",
       "service": "Комбинированная чистка лица",
       "date_time": "2026-08-25 14:00",
       "comment": "Кожа склонна к покраснениям"
     }
     [/ORDER_JSON]
     ```
   * Автоматическая валидация обязательных полей (запрет оформления без подтвержденного номера телефона).
4. **Безопасная передача оператору (`[TRANSFER_TO_HUMAN]`):**
   * При обнаружении жалоб, сложных медицинских вопросов или явного требования позвать человека, модель отправляет служебный тег `[TRANSFER_TO_HUMAN]`.
   * Статус сессии переключается в режим ручного управления (`is_active = 0`), бот замолкает, а мастер получает мгновенное уведомление в Telegram.

---

### 4.3. Модуль реактивации базы и маркетинговых рассылок (`services/campaign_manager.py`)
1. **Импорт и фильтрация базы:**
   * Загрузка списков клиентов с атрибутами: Имя, Телефон, Дата последнего визита, Баланс депозита, Категория ухода.
2. **Интеллектуальная персонализация:**
   * Эвристическое определение пола (по именам/отчествам) для корректных окончаний в тексте.
   * Персонализированная подстановка остатков депозитов и истории процедур.
3. **Управление рассылкой:**
   * Настройка задержек между отправками (антиспам).
   * Отслеживание статусов: `pending`, `sent`, `failed`, `replied`.

---

### 4.4. Модуль двухэтапных автоматических напоминаний о визитах (`services/reminder_service.py`)
1. **Фоновый планировщик (`asyncio.create_task`):**
   * Регулярный опрос таблицы `bookings` (каждые 15 минут).
   * Выборка подтвержденных записей за 24 часа (накануне) и за 2 часа (в день визита).
2. **Защита от дублей:**
   * Проверка и выставление атомарных флагов `reminder_sent_24h = 1` и `reminder_sent_2h = 1`.
3. **Отправка напоминаний:**
   * **За 24 часа**: Заботливое напоминание с датой, временем и просьбой подтвердить/перенести приём.
   * **За 2 часа**: Экспресс-напоминание с временем, услугой, точным адресом кабинета и предупреждением о задержке.

---

### 4.5. Личный кабинет мастера и CRM-панель (`static/crm.html`, `api/admin.py`)
1. **Мульти-пользовательская авторизация:**
   * Форма входа по логину и паролю.
   * Хеширование паролей: PBKDF2-SHA256.
   * HMAC-токены сессий с ролевой моделью (`master`, `admin`).
2. **Функционал рабочего места мастера:**
   * **Раздел «Диалоги»:** просмотр живой переписки в реальном времени, отображение статуса ИИ (`Бот активен` / `Ручной режим`), кнопка перехвата диалога и ручной отправки сообщений.
   * **Раздел «Клиенты»:** таблица клиентской базы, балансы депозитов, история визитов, живой поиск по имени/телефону, модальное окно редактирования клиента.
   * **Раздел «Записи и заявки»:** календарь визитов, статусы записей (`confirmed`, `completed`, `cancelled`).
   * **Раздел «Рассылки»:** мастер запуска кампаний реактивации.

---

## 🗄️ 5. Схема базы данных (Data Schema)

База данных реализована на SQLite (`crm.db`) со следующей реляционной структурой:

```sql
-- Пользователи / Мастера (Тенанты)
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT,
    phone TEXT,
    salon_address TEXT,
    role TEXT DEFAULT 'master',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Сессии диалогов
CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY,
    tenant_id INTEGER DEFAULT 1,
    business_type TEXT DEFAULT 'gladkaya',
    messages_json TEXT,
    session_state_json TEXT,
    is_active INTEGER DEFAULT 1, -- 1: ИИ отвечает, 0: ручной перехват
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(tenant_id) REFERENCES users(id)
);

-- Клиентская база
CREATE TABLE clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id INTEGER DEFAULT 1,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    deposit REAL DEFAULT 0.0,
    history TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(tenant_id) REFERENCES users(id)
);

-- Лиды и оформленные заказы
CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id INTEGER DEFAULT 1,
    client_name TEXT,
    phone TEXT,
    service TEXT,
    date_time TEXT,
    status TEXT DEFAULT 'new', -- 'new', 'confirmed', 'rejected'
    comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(tenant_id) REFERENCES users(id)
);

-- Календарь записей на прием
CREATE TABLE bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id INTEGER DEFAULT 1,
    client_id INTEGER,
    client_name TEXT,
    phone TEXT,
    service TEXT,
    booking_time TIMESTAMP,
    status TEXT DEFAULT 'confirmed',
    reminder_sent_24h INTEGER DEFAULT 0, -- Флаг отправки напоминания
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(tenant_id) REFERENCES users(id),
    FOREIGN KEY(client_id) REFERENCES clients(id)
);
```

---

## 🔌 6. Спецификация программных интерфейсов (API Endpoints)

| Метод | Путь | Назначение | Доступ |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/login` | Авторизация мастера (выдача HMAC токена) | Public |
| `POST` | `/api/auth/register` | Регистрация нового мастера / салона | Admin |
| `GET` | `/api/auth/check` | Проверка валидности текущей сессии | Auth |
| `POST` | `/api/telegram/webhook` | Прием входящих сообщений из Telegram | Webhook |
| `POST` | `/api/whatsapp/webhook` | Прием входящих сообщений из WhatsApp Bridge | Webhook |
| `POST` | `/api/maxbot/webhook` | Прием вебхуков корпоративного мессенджера MaxBot | Webhook |
| `POST` | `/api/chat` | Обработка сообщений из веб-виджета сайта | Public |
| `GET` | `/api/clients` | Получение списка клиентов тенанта (с поиском и пагинацией) | Auth |
| `PUT` | `/api/clients/{id}` | Редактирование данных клиента (ФИО, телефон, баланс) | Auth |
| `GET` | `/api/sessions` | Список активных и архивных диалогов | Auth |
| `POST` | `/api/sessions/{id}/toggle-ai` | Включение / выключение автоответов ИИ (перехват управления) | Auth |
| `POST` | `/api/sessions/{id}/send-message` | Ручная отправка сообщения клиенту в мессенджер от имени мастера | Auth |
| `GET` | `/api/bookings` | Получение расписания записей и визитов | Auth |
| `POST` | `/api/campaigns/start` | Запуск пакетной реактивационной рассылки | Auth |
| `GET` | `/healthz` | Системный health-check мониторинга работоспособности | Public |

---

## 🛡️ 7. Нефункциональные требования (NFR)

1. **Производительность:**
   * Время ответа ИИ в диалоге: **≤ 5-8 секунд** (с учетом выполнения RAG-поиска и вызова LLM).
   * Время выполнения health-check проверки: **≤ 100 мс**.
2. **Отказоустойчивость и сохранность данных:**
   * Персистентное хранение состояния диалога в SQLite при каждом шаге переписки.
   * Автоматический перезапуск сервисов в Docker при аварийном завершении (`restart: unless-stopped`).
   * Ежесуточное резервное копирование базы данных (`backup.sh`).
3. **Безопасность:**
   * Защита паролей алгоритмом PBKDF2 с солью (SHA-256).
   * Защита всех административных эндпоинтов проверкой подписанных токенов сессий.
   * Изоляция тенантов: исключена возможность просмотра данных чужого кабинета.
4. **Наблюдаемость и MLOps:**
   * Полное сквозное трассирование вызовов промптов и RAG-запросов через **Arize Phoenix**.
   * Логирование метрик токенов, латентности и точности извлечения JSON.

---

## 🧪 8. Контроль качества и приемочное тестирование

Система сопровождается пакетом автоматизированных тестов качества:

1. **Тесты синтаксической валидности заказов (`autotest_order_json.py`):**
   * Валидация корректности структуры JSON, номеров телефонов и дат.
2. **Эвалюация качества консультаций (`eval_test_suite_gladkaya.py`):**
   * Оценка соответствия Tone of Voice мастера (эмпатия, отсутствие навязывания, грамотные медицинские предостережения).
   * Проверка корректности рекомендаций домашнего ухода по каталогу брендов (*AIVA, Sesderma, Celimax, Atopalm*).
   * Проверка своевременного срабатывания флага `[TRANSFER_TO_HUMAN]` при критических триггерах.
3. **Регрессионные тесты в Arize Phoenix (`run_phoenix_evals.py`):**
   * Сравнение качества ответов при изменении системных промптов в Registry.

---

## 🚀 9. Регламент развертывания (Deployment)

* **Целевая среда:** Linux VPS (Ubuntu 22.04+).
* **Скрипт автоматического обновления:** [`deploy/deploy_vps.ps1`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/deploy/deploy_vps.ps1).
* **Конфигурация контейнеров:** [`docker-compose.yml`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/docker-compose.yml) (FastAPI Backend + Node.js WhatsApp Bridge + Nginx Reverse Proxy).

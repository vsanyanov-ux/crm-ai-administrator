# Умный реактиватор базы клиентов (FastAPI + YandexGPT + CRM Bridge)

![Version](https://img.shields.io/badge/version-2.7.0-blue) ![Python](https://img.shields.io/badge/python-3.11-green) ![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688) ![Docker](https://img.shields.io/badge/docker-ready-blue) [![Deployed on Turkish VPS](https://img.shields.io/badge/Deployed%20on-Turkish%20VPS-success)]() [![Observability](https://img.shields.io/badge/Observability-Arize%20Phoenix-purple)](https://app.phoenix.arize.com)

Этот проект представляет собой систему умной реактивации «спящей» базы клиентов, которая автоматически генерирует персонализированные рассылки (с учетом депозитов и истории клиентов), отправляет их в WhatsApp через Green-API, ведет интеллектуальный диалог с ответившими клиентами с помощью ИИ-ассистента Анатолия (на базе DeepSeek/YandexGPT), позволяет оператору вручную перехватывать управление и автоматически отправляет готовых лидов/записи в CRM-системы (Битрикс24, AlfaCRM, Frontpad) и Telegram-уведомления администратору.

**🚀 Статус**: Проект успешно мигрировал с Яндекс.Облака на турецкий VPS — теперь работает напрямую без промежуточных прокси и Cloudflare Workers!

---

## 🌟 Основные возможности

1. **Поддержка 5 направлений бизнеса**:
   * 🍕 **Пиццерия "Pizza da Mamma"** (интеграция с Frontpad CRM, сценарий апсейла соусов/напитков).
   * 🚀 **Детская кибершкола "Кибершкола"** (интеграция с AlfaCRM, запись на бесплатный пробный урок).
   * 🏢 **Центр недвижимости "Салита"** (запись на консультации, квалификация лидов, срочный выкуп, одобрение ипотеки в г. Волгодонск).
   * 🌸 **Салон красоты и здоровья "Форма"** (бронирование услуг и мастеров с интеграцией в CRM Битрикс24).
   * 💼 **Личный бизнес-ассистент "Ассистент"** (расшифровка и анализ голосовых сообщений из Telegram, составление списка задач с дедлайнами).

2. **Интеграция с мессенджерами и каналами связи**:
   * **Telegram-бот** — прием сообщений и аудиозаписей через вебхуки, отправка форматированного HTML с автоматическим преобразованием разметки Markdown в HTML.
   * **MaxBot (VK Teams)** — поддержка работы в корпоративном мессенджере с изоляцией сессий по токенам.
   * **WhatsApp (Green-API)** — модуль приема вебхуков от клиентов и отправки ответов через Green-API.
   * **Умные рассылки** — менеджер рассылок по базе клиентов с эвристическим определением пола (имени/отчества) для персонализации текстов рассылок.

3. **Три CRM-интеграции**:
   * **Frontpad API** — создание новых заказов с SKU товаров, адресом доставки и комментариями.
   * **AlfaCRM API v2** — двухэтапная авторизация (получение сессионного токена) и создание карточек клиентов в статусе лидов (`is_study=0`, `legal_type=1`) с примечаниями и контактными данными.
   * **Bitrix24 REST API** — создание лидов через входящие вебхуки с передачей подробных параметров квалификации для недвижимости и деталями записи с тегом `салон-красоты` для салона "Форма".

3. **Telegram-бот**:
   * Прием сообщений через POST-вебхук `/api/telegram/webhook`.
   * Сохранение контекста переписки в сессиях по `chat_id` пользователя.
   * Автоматический разбор диалога ИИ с формированием карточки клиента и отправкой лида в CRM.
   * Отправка форматированных сообщений с HTML-разметкой обратно в Telegram.

4. **Интеллектуальный разбор диалога (YandexGPT)**:
   * Использование системных промптов с жесткими правилами валидации данных (запрет оформления без телефона/имени/адреса).
   * Нормализация и маппинг альтернативных ключей в JSON для повышения отказоустойчивости.
   * Извлечение блока данных в тегах `[ORDER_JSON] ... [/ORDER_JSON]`.

5. **Контейнеризация**:
   * Наличие `Dockerfile` и `docker-compose.yml` для продакшен-развертывания в облачных средах (например, Yandex Serverless Containers).

6. **Продвинутый Context Engineering & Эвалуация (v1.3.0)**:
   * **Separation of Concerns**: Системные промпты вынесены в файлы Markdown (`prompts/*.md`) и могут динамически загружаться из **Phoenix Prompt Registry** без перезапуска сервера.
   * **Token-based Truncation**: История диалога обрезается по фактическому лимиту токенов (до 2500) вместо жесткого среза по сообщениям, защищая от перегрузки контекста.
   * **Entity Memory (Session State)**: Накопление извлеченных данных клиента (телефон, имя, время) в SQLite/Redis и их автоматическая инжекция в системный контекст для исключения повторного опроса.
   * **Проактивное расписание**: Кэшируемый (TTL 5 мин) предзапрос свободных слотов из AlfaCRM для проактивного предложения свободных окон при первом же вопросе о свободном времени.
   * **Context Isolation**: Автоматическое экранирование пользовательского ввода и строгая XML-разметка `<system_feedback>...</system_feedback>` системных данных для защиты от Prompt Injection.
   * **Выравнивание Ragas**: (Оптимизировано и удалено в v1.9.0 для ускорения FastAPI и облегчения Docker-образа).

7. **Расписание работы и автоматическое исправление дат (v1.4.0)**:
   * **Динамические слоты**: Автоматический выбор свободных окон с учетом дня недели (Пн-Пт: 09:00-18:00, Сб-Вс: 10:00-16:00).
   * **Корректное разрешение дат**: Добавлена сверка дня недели из `trial_time` с `checked_date` для предотвращения ошибочного переноса занятий на другие дни.
   * **Предотвращение зацикливания**: Внедрен детектор бесконечных циклов `CHECK_SLOT` для защиты от зависаний бота на этапе проверки расписания.

8. **Интеграция с продуктовой AlfaCRM и Прайс-лист Новое поколение (v1.5.0)**:
   * **Реальный маппинг предметов**: Привязка предметов (курсов) к реальным ID базы заказчика (ID 11 — Создание сайтов, ID 1 — Робототехника и др.).
   * **Официальный прайс-лист**: Обновление системного промпта `prompts/cyberschool.md` с тарифами IT-школы "Новое поколение" (г. Волгодонск) на 2025-2026 год.
   * **Дифференциация пробных уроков**: Пробные занятия предоставляются бесплатно только на IT-направления и Робототехнику; на образовательные предметы и подготовку к экзаменам пробные уроки не проводятся.
   * **Источник лидов**: Автоматическая передача `ALFACRM_LEAD_SOURCE_ID=24` (Telegram) для точной аналитики.

9. **Голосовой Бизнес-Ассистент (v1.7.0)**:
   * **STT (Speech-to-Text)**: Распознавание голосовых сообщений из Telegram с помощью `whisper-large-v3-turbo`.
   * **Извлечение задач**: Автоматический парсинг Action Items (задач с дедлайнами), краткой сути и фактов из аудиосообщений с помощью LLM.
   * **Проксирование**: Интеграция с AI Tunnel для прозрачной оплаты STT-запросов.

10. **Интеграция с Bitrix24 и изолированный RAG по бизнесам (v1.9.0)**:
    * **Интеграция с Bitrix24 CRM**: Добавлен Bitrix24CRMConnector для отправки сделок/лидов в Битрикс24 через REST API вебхуки с передачей параметров квалификации (бюджет, ипотека, цель покупки) и локальным MOCK-режимом.
    * **Изолированный RAG по BM25**: Раздельные базы знаний RAG по направлениям бизнеса (на основе имен файлов), исключающие перекрестное загрязнение контекстов. Скрыты пути файлов из контекста промпта.
    * **Синхронное логирование в Langfuse и поддержка USD**: Синхронный режим отправки для стабильности в Serverless, расчет стоимости в долларах (USD) по курсу USD_TO_RUB_RATE и трекинг latency LLM.
    * **Ребрендинг и квалификация**: Переименование агентов в ЦН "Салита" и Центр красоты "Форма", новые промпты квалификации лидов (цель покупки, ипотека, бюджет) с гибкой валидацией.

11. **Работа с WhatsApp и смарт-рассылки (v2.0.0)**:
    * **Прием и отправка WhatsApp**: Интегрирован прием вебхуков от Green-API `/api/whatsapp/webhook` и отправка текстовых сообщений с повторными попытками и MOCK-режимом.
    * **Умные рассылки**: Реализован модуль рассылок `campaign_manager.py` (например, для июльской рассылки от лица ассистента Анатолия с акциями салона "Форма") с эвристическим распознаванием пола клиентов (по имени, отчеству, ключевым словам) для подстановки персонализированного контента.
    * **Миграция салона красоты на Bitrix24**: Салон "Форма" переведен с Frontpad на CRM Битрикс24. Записи тегируются как `салон-красоты` и содержат информацию об услуге, мастере и времени.
    * **Личный бизнес-ассистент**: Добавлен и зарегистрирован агент `assistant` ("Личный бизнес-ассистент") для анализа аудиосообщений.
    * **Авто-исправление разметки Telegram**: Добавлено автоматическое преобразование Markdown -> HTML во избежание падения Telegram API при невалидном синтаксисе.

12. **Интеграция Реактиватора базы клиентов и гибридный чат (v2.2.0)**:
    * **Слияние модулей**: Полная консолидация функционала реактивации базы данных в основное приложение на порту 8000.
    * **Интерактивный Dashboard**: Разработка единой панели управления (`static/final_index.html`) с живым списком клиентов, поиском, фильтрами и логом чата.
    * **Авто-обновление**: Автоматический опрос истории чата (раз в 3 секунды) для мгновенного отображения новых сообщений.
    * **Гибридный ИИ-оператор режим**: Ручное переключение активности ИИ («Включить ИИ» / «ИИ на паузе») и автоматическое срабатывание паузы (Interruption logic) при отправке ручных сообщений оператором в WhatsApp.
    * **Динамические ROI и Депозиты**: Динамический расчет ROI кампании и корректное распознавание депозитов (парсинг цен с пробелами/запятыми вроде `1 000,00 р.`).
    * **Сквозная интеграция**: Закрытие сделки с автоматическим сохранением лида в БД и отправкой уведомления администратору в Telegram.

13. **Наблюдаемость (Observability) с Arize Phoenix (v2.4.0)**:
    * **Полная замена Langfuse → Arize Phoenix**: Нативная интеграция через стандарт OpenTelemetry (OTLP/HTTP Protobuf) вместо проприетарного SDK.
    * **Декоратор `@observe(name)`**: Один декоратор автоматически трассирует любую sync/async функцию, передаёт контекст в Phoenix и проставляет статус спана `OK`/`ERROR`.
    * **Phoenix Sessions**: Передача `session_id` и бизнес-метаданных в каждый спан через `propagate_attributes()` — полная история диалога в одной сессии.
    * **Phoenix Prompt Registry**: Динамическая загрузка промптов через `get_phoenix_prompt()` с кэшем TTL 5 мин (аналог Langfuse Prompt Registry).
    * **Корректный Kind/Status**: Span `kind` = `SERVER` для хендлеров, `CLIENT` для LLM-вызовов; `status` = `OK`/`ERROR` — никаких «undefined» / «unknown» на дашборде.

14. **Мониторинг ресурсов хоста и резервное копирование (v2.7.0)**:
    * **Uptime Kuma**: Добавлен официальный контейнер `uptime-kuma` в `docker-compose.yml`. Реализован эндпоинт `/api/system-health` для мониторинга использования диска, RAM и CPU на VPS с настраиваемыми лимитами.
    * **Бэкап с rclone**: Настроен bash-скрипт `backup.sh` для создания горячей SQLite резервной копии базы `crm.db`, сжатия в gzip и отправки в Google Drive с ротацией (удаление архивов старше 7 дней).

---

## 🏗️ Миграция инфраструктуры (из Yandex Cloud на Turkish VPS)

**Версия 2.2.0**: Проект полностью переехал с Яндекс.Облака на турецкий VPS.

| Компонент | Было (Yandex Cloud) | Стало (Turkish VPS) |
|-----------|---------------------|---------------------|
| Хостинг | Yandex Serverless Containers | Turkish VPS с Docker |
| БД сессий | Yandex Database (YDB) | SQLite (`crm.db`) |
| Прокси | Cloudflare Workers | Прямой доступ |
| Деплой | `deploy.ps1` (yc cli) | `docker-compose up -d` |
| Ростеры | Cloudflare Workers proxy | nginx reverse proxy |

### Преимущества VPS:
* ✅ Прямой доступ Telegram и WhatsApp без промежуточных прокси
* ✅ Нет зависимости от Yandex Cloud network restrictions
* ✅ Упрощенный деплой — один `docker-compose.yml`
* ✅ Нет Cloudflare Workers расходов
* ✅ Более низкая задержка (latency) без цепочек proxy

---

## 📊 Архитектура системы

Ниже представлена актуальная схема взаимодействия компонентов системы:

```mermaid
flowchart TD
    TGClient["Пользователь Telegram"]
    MaxClient["Пользователь VK Teams"]
    WhaClient["Пользователь WhatsApp"]
    WebClient["Веб-интерфейс сайта"]

    subgraph Turkish_VPS["Turkish VPS (Docker)"]
        subgraph FastAPI["FastAPI Backend"]
            subgraph API_Routers["API маршруты"]
                WebhookEP["telegram.py /api/telegram/webhook"]
                MaxbotEP["maxbot.py /api/maxbot/webhook"]
                WhaEP["whatsapp.py /api/whatsapp/webhook"]
                ChatEP["chat.py /api/chat"]
            end

            subgraph Services["Бизнес-логика"]
                TGSvc["telegram_service.py"]
                MaxSvc["maxbot_service.py"]
                WhaSvc["whatsapp_service.py"]
                CampaignSvc["campaign_manager.py"]
                ChatSvc["chat_service.py"]
                OrderSvc["order_service.py"]
                CRMSvc["crm_service.py"]
            end

            AgentMgr["agent_manager.py"]
            AudioSvc["audio_service.py"]
            SessionMgr["database.py"]
            RAGSearch["rag_search.py"]
            Parser["Парсер JSON"]
        end

        SQLiteDB[(SQLite Database: crm.db sessions)]
        LocalKB[(Knowledge Base: knowledge_base/*.txt)]
    end

    subgraph AI_Engines["Интеллектуальная обработка"]
        CallLLM["llm.py"]
        DS["DeepSeek API"]
        YGPT["YandexGPT API"]
        AITunnel["AI Tunnel"]
        Whisper["Whisper API"]
    end

    subgraph CRM_Bridge["CRM интеграции"]
        AlfaAPI["alfacrm_api.py"]
        FrontpadAPI["frontpad_api.py"]
        BitrixAPI["Bitrix24 REST API"]
        WhaAPI["Green-API client"]
    end

    AlfaCRM["AlfaCRM Cloud"]
    Frontpad["Frontpad CRM"]
    Bitrix24["Bitrix24 CRM"]
    WhatsAppCloud["Green-API Cloud"]

    TGClient -->|"HTTP POST: текст или голос"| WebhookEP
    MaxClient -->|"HTTP POST: текст"| MaxbotEP
    WhaClient -->|"HTTP POST: текст"| WhaEP
    WebClient -->|"HTTP POST /api/chat"| ChatEP

    WebhookEP -->|"Аудиофайл OGG"| AudioSvc
    AudioSvc -->|"STT запрос"| AITunnel
    AITunnel -->|"Распознавание речи"| Whisper

    AudioSvc -->|"Расшифрованный текст"| TGSvc
    WebhookEP -->|"Текстовое сообщение"| TGSvc
    MaxbotEP -->|"Текстовое сообщение"| MaxSvc
    WhaEP -->|"Текстовое сообщение"| WhaSvc
    ChatEP --> ChatSvc

    TGSvc --> SessionMgr
    MaxSvc --> SessionMgr
    WhaSvc --> SessionMgr
    ChatSvc --> SessionMgr

    SessionMgr <-->|"Чтение и запись сессий"| SQLiteDB

    TGSvc --> RAGSearch
    MaxSvc --> RAGSearch
    WhaSvc --> RAGSearch
    ChatSvc --> RAGSearch

    RAGSearch <-->|"BM25 поиск"| LocalKB

    TGSvc --> AgentMgr
    MaxSvc --> AgentMgr
    WhaSvc --> AgentMgr
    ChatSvc --> AgentMgr

    AgentMgr <-->|"Генерация ответа и задач"| CallLLM
    CallLLM <-->|"provider deepseek"| DS
    CallLLM <-->|"provider yandex"| YGPT

    CallLLM -->|"Сырой текст и ORDER_JSON"| Parser

    Parser -->|"Валидные данные"| CRMSvc
    Parser -->|"Нормализация ключей"| OrderSvc

    CRMSvc --> AlfaAPI
    CRMSvc --> FrontpadAPI
    CRMSvc --> BitrixAPI
    WhaSvc --> WhaAPI
    WhaAPI --> WhatsAppCloud

    AlfaAPI -->|"Авторизация и запись в календарь"| AlfaCRM
    FrontpadAPI -->|"POST new_order"| Frontpad
    BitrixAPI -->|"POST crm.lead.add.json"| Bitrix24
```

---

## 📡 Наблюдаемость (Observability)

Проект использует **Arize Phoenix** в качестве платформы наблюдаемости на базе стандарта OpenTelemetry.

| Компонент | Было (Langfuse) | Стало (Arize Phoenix) |
|-----------|-----------------|------------------------|
| Трейсинг | Langfuse SDK (проприетарный) | OTLP/HTTP Protobuf (OTEL-стандарт) |
| Сессии | Langfuse Sessions | Phoenix Sessions (session_id в атрибутах) |
| Промпты | Langfuse Prompt Registry | Phoenix Prompt Registry |
| Инициализация | `langfuse_metrics.py` | `metrics.py` (`phoenix.otel.register()`) |
| Зависимости | `langfuse` | `arize-phoenix-otel`, `arize-phoenix-client` |

### Настройка Phoenix
```env
PHOENIX_API_KEY=your_phoenix_api_key_here
PHOENIX_PROJECT_NAME=crm-ai-administrator
PHOENIX_BASE_URL=https://app.phoenix.arize.com
# Опционально: загружать промпты из Phoenix Prompt Registry
USE_PHOENIX_PROMPT_REGISTRY=false
```

### Ключевые компоненты `metrics.py`
* **`@observe(name)`** — декоратор трассировки для sync/async функций.
* **`propagate_attributes(session_id, metadata)`** — передача сессионного ID и метаданных в Phoenix Sessions.
* **`get_phoenix_prompt(name)`** — загрузка промпта из Phoenix Prompt Registry с кэшем.
* **`calculate_cost_rub(model, in_tokens, out_tokens)`** — расчёт стоимости токенов в рублях.

---

## 🛠️ Структура проекта

* `main.py` — точка входа FastAPI (инициализация приложения и подключение роутеров).
* `api/` — маршруты контроллеров (`telegram.py`, `chat.py`, `admin.py`).
* `services/` — сервисный слой с бизнес-логикой (работа с чатом, заказами, CRM).
* `core/` — базовые утилиты, конфигурация и безопасность.
* `agent_manager.py` — менеджер ИИ-агентов, отвечающий за выбор промптов и конфигурацию по направлениям бизнеса.
* `llm.py` — адаптер для вызова YandexGPT / DeepSeek API и парсинга ответов.
* `metrics.py` — интеграция Arize Phoenix (OTEL-трейсинг, промпты, расчёт стоимости).
* `database.py` — работа с сессиями в SQLite.
* `alfacrm_api.py` / `frontpad_api.py` — API-клиенты для CRM.
* `Dockerfile` / `docker-compose.yml` — конфигурация деплоя.
* `static/` — интерактивный веб-интерфейс (чат-симулятор и консоль разработчика для отладки).

---

## 🚀 Быстрый запуск

### 1. Настройка переменных окружения
Создайте файл `.env` в корневом каталоге на основе `.env.example`:

```env
# Yandex Cloud (YandexGPT) Credentials
YANDEX_API_KEY=ваш_api_ключ_от_яндекс_облака
YANDEX_FOLDER_ID=ваш_folder_id_каталога

# Frontpad API Credentials
FRONTPAD_API_SECRET=ваш_секрет_api_из_настроек_frontpad

# Telegram Bot Credentials
TELEGRAM_BOT_TOKEN=токен_вашего_телеграм_бота

# AlfaCRM API Credentials
ALFACRM_HOSTNAME=kibershkola.s20.online
ALFACRM_EMAIL=email_администратора_в_crm
ALFACRM_API_KEY=api_ключ_из_профиля_alfacrm
ALFACRM_BRANCH_ID=4
ALFACRM_LEAD_SOURCE_ID=
MAX_CONCURRENT_LESSONS=1

# Bitrix24 API Credentials
BITRIX24_WEBHOOK_URL=https://ваш_субдомен.bitrix24.ru/rest/1/ваш_токен_вебхука/
```

> [!NOTE]
> Если API-ключи CRM-систем не заполнены или содержат плейсхолдеры, проект автоматически активирует **MOCK-режим** (эмуляцию создания заказов/лидов с выводом информации в лог сервера).

### 2. Запуск локально (Python)
Убедитесь, что установлены все зависимости:
```bash
pip install -r requirements.txt
```
Запустите сервер разработки:
```bash
uvicorn main:app --reload
```
Приложение будет доступно по адресу [http://localhost:8000](http://localhost:8000).

### 3. Запуск в Docker (Рекомендуемый)
Соберите образ и запустите контейнер:
```bash
docker-compose up --build -d
```
Сервер запустится в фоновом режиме на порту 8000.

---

## 🤖 Настройка Telegram-бота (Вебхук)

### 🛠️ Локальное тестирование (ngrok)

Для быстрого запуска и привязки вебхука к Telegram-боту используется автоматизированный скрипт:
1. Запустите сервер разработки FastAPI (на порту `8000`).
2. Запустите скрипт автоматизации `ngrok`:
   ```bash
   python setup_ngrok.py <ВАШ_NGROK_AUTHTOKEN>
   ```
   *(Скрипт автоматически применит токен, поднимет туннель, получит публичный адрес и зарегистрирует его в Telegram API в качестве вебхука).*
3. Перейдите в Telegram, найдите своего бота и отправьте ему `/start`. Бот готов к работе!

---

### 🖥️ Продакшен-деплой на VPS

Проект разворачивается на VPS с Docker и Nginx. Все зависимости от Yandex Cloud полностью исключены.

#### Схема работы на VPS
```
WhatsApp/Telegram → Green-API/Telegram API
        ↓
  nginx (443 HTTPS) → Docker-контейнер (8080)
        ↓
  FastAPI + DeepSeek/LLM → self-invocation (127.0.0.1:8080)
        ↓
  Ответ → клиент
```

> **Важно**: self-invocation (внутренний вызов обработчика) должен идти напрямую на `http://127.0.0.1:<PORT>` внутри контейнера, **минуя nginx**. Иначе nginx-редирект HTTP→HTTPS превращает POST в GET (405 Method Not Allowed), и бот перестаёт отвечать.

#### Шаги развёртывания

1. **Автоматический деплой с локальной машины** (рекомендуется):
   Запустите скрипт деплоя в PowerShell:
   ```powershell
   .\deploy_vps.ps1 -SshUser root -SshHost 156-67-63-13.nip.io
   ```
   *Скрипт автоматически упакует исходный код (исключая локальную БД и кэш), перенесет его на VPS по SSH/SCP и выполнит сборку образа прямо на сервере.*

2. **Ручной запуск на VPS**:
   Если файлы уже перенесены на сервер, перейдите в папку проекта и выполните сборку и запуск:
   ```bash
   docker compose up -d --build
   ```

3. **Настройка nginx** (файл `crm-nginx-8443.conf`):
   ```nginx
   server {
       server_name 156-67-63-13.nip.io;
       location / {
           proxy_pass http://127.0.0.1:8000;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
       listen 443 ssl;
       # ssl_certificate ...
   }
   ```

4. **Установка вебхука Green-API**:
   ```bash
   python set_green_api_webhook.py
   # Проверка:
   python check_green_api_webhook.py
   ```

5. **Диагностика** — если бот не отвечает:
    ```bash
    docker compose logs web --tail 50
    # Ищите строку "Sending self-invocation" и проверьте код ответа (должно быть POST 200, а не GET 405)
    ```

---

## 📈 Мониторинг Uptime Kuma

Проект включает сервис **Uptime Kuma** для визуального мониторинга всех внешних сервисов. После запуска вы получите интерактивную карту архитектуры с индикаторами доступности (зелёные/красные полоски).

### Запуск мониторинга

```bash
docker-compose up -d uptime-kuma
```

Панель доступна по адресу: <http://localhost:3001> (или через домен на VPS).

### Настройка мониторов

После первого запуска создайте следующие мониторы в веб-интерфейсе Uptime Kuma:

| № | Монитор | Тип | URL/Хост:Порт | Описание |
|---|---------|-----|-----------------|----------|
| 1 | `[Вход] FastAPI Backend` | HTTP(s) | `https://156-67-63-13.nip.io/` | Основной API |
| 2 | `[Канал] WhatsApp (Green API)` | HTTP(s) | `https://api.green-api.com` | WhatsApp интеграция |
| 3 | `[Канал] Telegram API` | TCP Port | `api.telegram.org:443` | Telegram Bot API |
| 4 | `[ИИ] YandexGPT completion` | HTTP(s) | `https://llm.api.cloud.yandex.net` | YandexGPT |
| 5 | `[ИИ] DeepSeek (AI Tunnel)` | HTTP(s) | `https://api.aitunnel.ru` | DeepSeek через AI Tunnel |
| 6 | `[Аналитика] Arize Phoenix` | HTTP(s) | `https://app.phoenix.arize.com` | Observability |
| 7 | `[CRM] AlfaCRM` | HTTP(s) | `https://<ваш-subdomain>.s20.online` | CRM для кибершколы |
| 8 | `[CRM] Frontpad` | HTTP(s) | `https://app.frontpad.ru` | CRM для пиццерии |
| 9 | `[CRM] Bitrix24` | HTTP(s) | `https://<ваш-subdomain>.bitrix24.ru` | CRM для салона |
| 10 | `[Система] VPS Resources` | HTTP(s) | `https://156-67-63-13.nip.io/api/system-health` | Мониторинг CPU, RAM, Disk |

### SSL (опционально)

Для доступа через домен с SSL добавьте в `crm-nginx-8443.conf`:

```nginx
location /status/ {
    proxy_pass http://127.0.0.1:3001/;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Затем перезагрузите nginx: `nginx -s reload`.

---

## 💾 Резервное копирование (Backup c rclone)

Скрипт `backup.sh` автоматизирует создание горячих резервных копий SQLite базы данных `crm.db` и их отправку в облачное хранилище (по умолчанию Google Drive) с помощью утилиты `rclone`.

### Алгоритм работы скрипта:
1. Выполняется SQLite hot backup базы данных (`/usr/bin/sqlite3 ".backup ..."`), что предотвращает повреждение базы при копировании во время активных транзакций.
2. Файл сжимается с помощью `gzip` для экономии места.
3. Полученный архив `crm_backup_YYYYMMDD_HHMMSS.db.gz` загружается в облачную папку Google Drive через `rclone`.
4. Локальные бэкапы старше 7 дней автоматически удаляются.

### Настройка на VPS:

1. **Установка необходимых утилит**:
   Убедитесь, что на сервере установлены `sqlite3` и `rclone`:
   ```bash
   sudo apt update
   sudo apt install sqlite3 rclone -y
   ```

2. **Настройка rclone**:
   Запустите интерактивную конфигурацию `rclone` для создания подключения к вашему облаку (Google Drive):
   ```bash
   rclone config
   ```
   *Создайте новый пульт (new remote) с именем `gdrive` и типом `drive` (Google Drive), затем пройдите авторизацию.*

3. **Права на выполнение скрипта**:
   Сделайте скрипт `backup.sh` исполняемым:
   ```bash
   chmod +x /app/crm-backend/backup.sh
   ```

4. **Настройка расписания (Cron)**:
   Откройте редактор cron:
   ```bash
   crontab -e
   ```
   Добавьте в конец файла строку для запуска бэкапа каждый день в 3:00 ночи:
   ```cron
   0 3 * * * /app/crm-backend/backup.sh >> /app/crm-backend/backups/backup.log 2>&1
   ```

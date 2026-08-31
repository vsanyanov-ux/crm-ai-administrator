# Умный ассистент косметолога (FastAPI + LLM + CRM Bridge)

![Version](https://img.shields.io/badge/version-4.19.0-blue) ![Agentic Standard](https://img.shields.io/badge/Agentic%20Standard-Google%20ADK%2097.5%25-success) ![Tests](https://img.shields.io/badge/Tests-18%2F18%20PASS%20(100%25)-brightgreen) ![Python](https://img.shields.io/badge/python-3.11-green) ![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688) ![Docker](https://img.shields.io/badge/docker-ready-blue) [![Deployed on Turkish VPS](https://img.shields.io/badge/Deployed%20on-Turkish%20VPS-success)]() [![Observability](https://img.shields.io/badge/Observability-Arize%20Phoenix-purple)](https://app.phoenix.arize.com)

Этот проект представляет собой систему умной реактивации «спящей» базы клиентов, которая автоматически генерирует персонализированные рассылки (с учетом депозитов и истории клиентов), отправляет их в WhatsApp через собственный мост (`whatsapp_bridge`), выдает автоматические напоминания за 24 часа до приёма и за 2 часа до визита, ведет интеллектуальный диалог с ответившими клиентами с помощью ИИ-ассистента (на базе DeepSeek/YandexGPT), выдает гарантированные памятки перед процедурой, позволяет оператору вручную перехватывать управление и автоматически отправляет готовых лидов/записи в CRM-системы (Битрикс24, AlfaCRM) с динамическим разделением «Услуга» / «Товар».

**🚀 Статус**: Проект в коммерческом продакшене! Развернут на продуктовом VPS — работает напрямую без промежуточных прокси с высокой отказоустойчивостью.

---

## 🌟 Основные возможности

1. **Архитектура стандарта Google ADK & AEBOP™ (Agentic Engineering)**:
   * **Cognition Loop (`core/adk_runtime.py`)**: детерминированный цикл мышления и безопасного выполнения действий агента (*Plan ➔ Tool Dispatch ➔ Guardrails ➔ Audit ➔ Clean Response*).
   * **Модульный Repository Pattern (`core/db/`)**: чистая архитектура работы с данными (репозитории клиентов, записей, заказов, косметики, диалогов, аналитики) с сохранением 100% обратной совместимости через фасад `database.py`.
   * **Физическая изоляция баз данных (Domain Bounded Context)**: полное физическое разделение на 3 независимых базы SQLite (`gladkaya.db`, `forma.db`, `it_school.db`) с фабрикой маршрутизации `get_store(business_type)`. Исключает любые коллизии и перезаписи клиентов между бизнесами.
   * **Разделение State & Session**: физическое разделение истории диалога (`messages_json`) и бизнес-состояния FSM (`session_state_json`).
   * **Мультиарендные рассылки и реактивация (Multi-Tenant Reactivator)**: строгая изоляция клиентских баз и генерации рассылок под каждого мастера (Ольга Потапова / салон «Форма» — 42 клиента, Татьяна Гладкая — 14 клиентов).
   * **Сквозная аутентификация (Cross-Tenant Auth & Aliases)**: интеллектуальный поиск учетных записей по всем базам с поддержкой бизнес-алиасов (`forma`, `gladkaya`, `school`) и защитой от перебора (Brute-force protection).
   * **Жизненный цикл и Callbacks (`core/adk_callbacks.py`)**: хуки `before_tool_callback` (E.164 нормализация телефонов, pre-flight проверка свободных слотов) и `after_tool_callback` (OpenInference телеметрия в Arize Phoenix).
   * **Строгие контракты инструментов (`core/tools.py`)**: типизированные Pydantic Function Declarations с Approval Gates для защиты от опасных действий.

2. **Единый диалоговый движок (Unified Dialog Engine)**:
   * Централизованный модуль `services/dialog_engine.py` инкапсулирует полный цикл обработки входящего сообщения с вызовом инструментов через ADK Dispatcher.
   * Унифицированная работа во всех поддерживаемых каналах: **Web Chat**, **Telegram Bot**, **WhatsApp**, **VK Teams (MaxBot)**.

3. **Поддержка 3 направлений бизнеса (Multi-Agent & Multi-Database)**:
   * 🚀 **IT-школа "Новое Поколение"** (`new_generation` / `it_school.db`) — интеграция с AlfaCRM, запись на бесплатный пробный урок.
   * 🌸 **Салон красоты и здоровья "Форма"** (`forma` / `forma.db`) — бронирование бьюти-услуг и мастеров с интеграцией в CRM Битрикс24.
   * ✨ **Косметология "ИП Гладкая"** (`gladkaya` / `gladkaya.db`) — консультация по подбору уходовой косметики, протоколы пилингов, трихология и запись на процедуры. Оцифровано и верифицировано **81 карточка клиентов** с привязкой скан-копий анкет.
   * 📄 **Генерация официальных PDF-карточек клиентов**: исполнительские карточки в формате A4 с полной поддержкой кириллицы ReportLab.

4. **Двухэтапные автоматические напоминания о визитах (за 24 часа и за 2 часа)**:
   * Фоновый сервис `services/reminder_service.py` проверяет предстоящие приёмы в БД и автоматически отправляет клиенту напоминания в WhatsApp/Telegram:
     - **За 24 часа**: напоминание накануне с просьбой подтвердить или перенести визит (флаг `reminder_sent_24h`).
     - **За 2 часа**: экспресс-напоминание в день приёма с точным временем, услугой и физическим адресом кабинета (флаг `reminder_sent_2h`).
   * Защита от повторной отправки благодаря атомарным флагам в БД и сохранение контекста в историю диалога.

5. **Автоматические напоминания о пополнении косметики (Smart LifeCycle 45 дней)**:
   * Фоновый сервис `services/cosmetic_reminder_service.py` отслеживает жизненный цикл приобретенных средств (кремы, сыворотки, уход за волосами).
   * Автоматическая отправка заботливого персонализированного сообщения день-в-день через 45–60 дней после покупки с возможностью повторного заказа в 1 клик.

6. **📞 Мост перевода звонков в чат (Call-to-Chat Bridge)**:
   * Универсальный шлюз `api/telephony.py` перехватывает пропущенные и входящие звонки из любых АТС (**МТС Автосекретарь**, **Мегафон ВАТС**, **Билайн**, **Mango Office**, **Zadarma**, **UIS**, **Android SMS Forwarder**).
   * Автоматическая отправка персонализированного сообщения в **WhatsApp** или **SMS** (`SMS.RU`, `SMSC.RU`, Mock) с прямой deep-link ссылкой на Telegram-бота или WhatsApp.
   * Автосоздание лида в CRM (`source='call_bridge'`), антиспам Rate-Limiting (15 минут) и симулятор тестового звонка в 1 клик.

7. **🗺️ Сквозной Customer Journey (CJM) & Аналитика воронки**:
   * Модуль `services/journey_service.py` отслеживает стадии клиента: *Приветствие (1) ➔ Выявление потребности (2) ➔ Выбор услуги/ухода (3) ➔ Выбор даты и слота (4) ➔ Сбор контактов (5) ➔ Подтвержденная запись / Заказ косметики (6)*.
   * Анализ конверсий на каждом этапе воронки и выявление точек отвала лидов.

8. **Сквозная финансовая аналитика и расчёт окупаемости («Экономика и ROI»)**:
   * Сквозная фиксация сумм чеков (`amount`) и источников привлечения (`source = 'ai_assistant'`).
   * Расчет чистой прибыли ($\text{Net Profit} = \text{Выручка} - \text{Расходы}$), ROI (%), среднего чека (AOV) и сэкономленных часов работы администратора.
   * Интерактивный калькулятор прямых затрат (токены LLM, VPS, WhatsApp) с живым пересчетом.
   * Генерация и копирование готовой сводки для собственника бизнеса в 1 клик для отправки в Telegram/WhatsApp.

9. **Несгораемый архив диалогов (Append-Only Dialog Audit Log)**:
   * Таблица `dialog_logs` накапливает полную, не подверженную вытеснению историю всех входящих и исходящих реплик во всех каналах (Web, Telegram, WhatsApp, MaxBot).
   * Индексированный доступ по клиентам и сессиям для формирования `Golden Dataset` и анализа конверсий.

10. **Интеграция с мессенджерами и каналами связи**:
    * **Telegram-бот** — прием сообщений через вебхуки, интерактивные инлайн-кнопки управления ИИ, отправка форматированного HTML.
    * **MaxBot (VK Teams)** — поддержка работы в корпоративном мессенджере с изоляцией сессий по токенам.
    * **WhatsApp (Собственный мост / `whatsapp_bridge`)** — модуль прямого взаимодействия с WhatsApp на базе Puppeteer / wwebjs без сторонних платных сервисов.
    * **Умные рассылки** — менеджер реактивации по базе клиентов с эвристическим определением пола (имени/отчества) для персонализации текстов.

11. **⚡ Высокоскоростная оптимизация (1400x) & Codebase Performance Auditor**:
    * **Ликвидация N+1 квадратичной сложности**: пакетная выгрузка сессий `get_all_session_states()` за 1 SQL-запрос ускорила рендеринг списков реактивации с 32.6 сек до 22.6 мс.
    * **Параллельный неблокирующий фронтенд**: параллельная инициализация вкладок в `crm.html` и полная защита от `null` в данных контактов.
    * **Индексация баз данных SQLite**: созданы B-Tree индексы для таблиц `orders`, `bookings`, `cosmetic_purchases`, `clients`, `sessions`.
    * **Автоматический профилировщик (`scripts/performance_audit.py`)**: встроенный AST-сканер антипаттернов и бенчмарк латентности эндпоинтов (<25 мс).

12. **🔄 Quality Flywheel (Самообучающийся контур качества)**:
    * **Dynamic Few-Shot Service (`services/few_shot_service.py`)**: токенизация, стемминг и Jaccard-поиск лучших эталонных диалогов для подмешивания в системный промпт LLM на лету.
    * **Обратная связь оператора (`/api/feedback`)**: фиксация оценок, лайков/дизлайков и эталонных правок от оператора с мгновенным продвижением в активную базу Few-Shot (`is_verified=1`).
    * **Harvest Failures & Golden Dataset (`evals/harvest_failures.py`)**: автоматический сбор проблемных диалогов из прод-базы в стандартные тестовые датасеты Google ADK.

---

## 🛠️ Структура проекта

```text
├── api/                  # Модульные FastAPI роутеры
│   ├── admin.py          # Фасад-агрегатор административного API
│   ├── telephony.py      # Мост перевода звонков в чат (Call-to-Chat Webhook & Settings)
│   ├── system.py         # Системное здоровье (/system-health), сессии и пинг каналов
│   ├── kb.py             # Управление базой знаний, файлами и промптами
│   ├── crm.py            # CRUD клиентов и записей с поддержкой tenant_id
│   ├── reactivation.py   # Кампании реактивации, Live-чат оператора и ручные ответы
│   ├── chat.py           # Веб-чат эндпоинт
│   ├── telegram.py       # Вебхук и интеграция Telegram Bot
│   ├── whatsapp.py       # Вебхук и интеграция WhatsApp Bridge
│   ├── maxbot.py         # Вебхук и интеграция Messenger MAX (VK Teams)
│   ├── auth.py           # Аутентификация соло-мастеров (PBKDF2, HMAC)
│   └── orders.py         # Управление заказами
├── core/                 # Общие ядровые модули и архитектура ADK
│   ├── adk_runtime.py    # ADK Agent Runner & Cognition Loop
│   ├── adk_callbacks.py  # ADK Lifecycle Callbacks, Guardrails & Approval Gates
│   ├── tools.py          # Pydantic Function Declarations & Tool Contracts
│   ├── config.py         # Конфигурация приложения и чтение .env
│   ├── phone_utils.py    # Стандартизированная нормализация и валидация телефонов
│   ├── fio_utils.py      # Извлечение имен, классификация пола и транслитерация
│   ├── utils.py          # Санитизация входных данных, handover, парсинг дат
│   └── schemas.py        # Pydantic модели запросов и ответов
├── services/             # Сервисы бизнес-логики
│   ├── dialog_engine.py  # Unified Dialog Engine (process_dialog_turn)
│   ├── call_bridge_service.py # Мост перехвата звонков и отправки ссылок
│   ├── sms_service.py        # Шлюз отправки SMS (SMS.RU / SMSC.RU / Mock)
│   ├── journey_service.py    # Отслеживание стадий Customer Journey (CJM)
│   ├── monitoring_service.py # Сбор метрик железа VPS и пинг каналов
│   ├── reminder_service.py   # Сервис автонапоминаний за 24 часа
│   ├── cosmetic_reminder_service.py # Сервис автонапоминаний о косметике (45 дней)
│   ├── order_service.py      # Валидация и нормализация данных заявок/заказов
│   ├── campaign_manager.py   # Менеджер рассылок и реактивации
│   ├── crm_service.py        # Адаптер и коннекторы к CRM-системам
│   ├── eval_service.py       # Фоновый запуск онлайн-эвалюаций Arize Phoenix
│   ├── telegram_service.py   # Отправка сообщений в Telegram
│   ├── whatsapp_service.py   # Отправка сообщений через WhatsApp Bridge
│   ├── maxbot_service.py     # Отправка сообщений в MaxBot
│   ├── slots_service.py      # Получение и кэширование свободных слотов
│   └── chat_service.py       # Проверка доступности слотов и обновление состояний
├── scripts/              # Сервисные скрипты и утилиты
│   ├── sync_knowledge.py     # Синхронизация файлов базы знаний
│   ├── export_clients_csv.py # Экспорт клиентской базы
│   ├── bulk_reactivation.py  # Массовый запуск рассылок
│   ├── register_webhooks.py  # Регистрация вебхуков мессенджеров
│   └── ...
├── tests/                # Golden Datasets & Evals (Google agents-cli)
│   └── eval/
│       ├── datasets/     # Золотые датасеты (Golden Multi-Turn Trajectories)
│       └── eval_config.yaml # Конфигурация метрик agents-cli eval
├── evals/                # Наборы тестов, эвалюаций и Quality Gate
│   ├── run_regression_evals.py # Предрелизный Quality Gate раннер
│   ├── trajectory_evaluator.py # Движок эвалюации траекторий диалогов
│   ├── autotest_order_json.py  # Автотест парсинга заказов
│   ├── eval_test_suite.py      # Эвалюационный тест-сьют
│   └── run_phoenix_evals.py    # Эксперименты Arize Phoenix
├── deploy/               # Скрипты и конфигурации деплоя
│   ├── deploy_vps.ps1    # Скрипт быстрого деплоя на VPS
│   ├── backup.sh         # Скрипт резервного копирования
│   └── crm-nginx.conf    # Конфигурация Nginx
├── knowledge_base/       # Мульти-арендная база знаний (RAG)
├── prompts/              # Системные промпты по направлениям бизнеса
├── whatsapp_bridge/      # Node.js сервис моста к WhatsApp Web
├── static/               # Веб-дашборд и Live-чат оператора
├── database.py           # Слой хранения SQLite / YDB (crm.db)
├── agent_manager.py      # Менеджер конфигурации мульти-агентов
├── llm.py                # Адаптер вызова DeepSeek / YandexGPT
├── main.py               # Точка входа приложения FastAPI
├── Dockerfile            # Dockerfile бэкенда
└── docker-compose.yml    # Описание контейнеров сервиса
```

---

## 🚀 Быстрый запуск

### 1. Локальный запуск (Python)

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Приложение будет доступно по адресу [http://localhost:8080](http://localhost:8080).

### 2. Запуск через Docker Compose

```bash
docker compose up -d --build
```

### 3. Предрелизное тестирование и Quality Gate (agents-cli eval)

```bash
# Быстрый детерминированный прогон золотых траекторий (Quality Gate >= 95%)
python evals/run_regression_evals.py --mock --threshold 95

# Live-прогон с обращением к рабочей модели
python evals/run_regression_evals.py --live
```
Отчеты сохраняются в `artifacts/grade_results/results_<timestamp>.html`.

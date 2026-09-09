# 💎 AIDA (AI Dynamic Administrator)
### Автономная платформа управления клиентским сервисом на базе Recursive Self-Improvement (RSI)

![Version](https://img.shields.io/badge/version-4.30.0-blue) ![AIDA Platform](https://img.shields.io/badge/AIDA-Enterprise%20RSI-purple) ![Agentic Standard](https://img.shields.io/badge/Agentic%20Standard-Google%20ADK%2097.5%25-success) ![Golden Benchmark](https://img.shields.io/badge/Golden%20Benchmark-36%2F36%20PASS%20(100%25)-brightgreen) ![Python](https://img.shields.io/badge/python-3.11-green) ![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688) ![Docker](https://img.shields.io/badge/docker-ready-blue) [![Deployed on Turkish VPS](https://img.shields.io/badge/Deployed%20on-Turkish%20VPS-success)]() [![Observability](https://img.shields.io/badge/Observability-Arize%20Phoenix-purple)](https://app.phoenix.arize.com)

**AIDA** (*AI Dynamic Administrator*) — автономная флагманская платформа клиентского сервиса и реактивации базы, оснащенная замкнутым циклом рекурсивного самосовершенствования (**Recursive Self-Improvement / RSI**). 

Платформа разворачивает и обучает индивидуальных цифровых сотрудников клиники (в продакшене — заботливый виртуальный администратор **Кира**), которые ведут живые продажи по классической воронке **AIDA** (*Attention ➔ Interest ➔ Desire ➔ Action*), управляют записями, контролируют медицинскую безопасность процедур и никогда не повторяют ошибок благодаря 4-уровневой когнитивной рефлексии.

**🚀 Статус**: Проект в коммерческом продакшене! Развернут на продуктовом VPS — работает напрямую без промежуточных прокси с высокой отказоустойчивостью.

---

## 🌟 Основные возможности

0. **🧬 Технология RSI (Recursive Self-Improvement): 4 Уровня Автономного Самосовершенствования**:
   * **Уровень 1 (Runtime Self-Reflexion & Cognitive Critic)**:
     - Оценка черновика ответа модели «на лету» перед отправкой клиенту через `CognitiveCritic` (`core/adk_reflexion.py`).
     - Защита дерматологической безопасности (контроль кожного барьера при ожогах и сухости, запрет агрессивных пилингов), верификация цен и проверка наличия призыва к действию (CTA).
   * **Уровень 2 (Auto-Curation Few-Shot базы)**:
     - Алгоритмическая гигиена динамических обучающих примеров через Jaccard token similarity (`services/few_shot_curator.py`).
     - Автоматическая дедупликация и разрешение смысловых конфликтов (устаревшие цены и регламенты архивируются в пользу свежих эталонов).
   * **Уровень 3 (Macro-RSI Meta-Optimizer)**:
     - Автономный замкнутый цикл (`core/rsi_optimizer.py`): сбор сбоев из продакшена (`store.feedback`) ➔ кластеризация ошибок ➔ генерация точечной мутации промпта ➔ регрессионный бенчмарк `TrajectoryEvaluator` на Golden Dataset ➔ безопасное авто-применение с расчетом unified diff.
     - **Quality Gate блокировка**: кандидат утверждается только при отсутствии регрессий и скоре $\ge 95\%$.
   * **Уровень 4 (Безопасность бизнеса и 1-Click Rollback)**:
     - Версионирование в SQLite (`rsi_iterations`) и файловой истории `prompts/history/`.
     - REST API (`/api/rsi/trigger-cycle`, `/api/rsi/status`, `/api/rsi/history`, `/api/rsi/rollback/{id}`) и консольная утилита `scripts/run_rsi_cycle.py`.
     - Мгновенный откат к любой предыдущей версии промпта в 1 клик при обнаружении аномалий.

1. **⚡ Двухуровневый Умный Роутинг LLM (DeepSeek-First), Zero Downtime Fallback и AI Playground в CRM**:
   * **Архитектура «DeepSeek-First»**: основным ядром системы на обоих уровнях остается проверенный, молниеносный (отклик 4-8 сек) и ультра-выгодный **DeepSeek V4 Flash** (**3.36 ₽** ввод / **33.6 ₽** вывод).
   * **Двухуровневый каскад и отказоустойчивость**:
     * **Уровень 1 (Рутина & FAQ)**: Primary = `deepseek-v4-flash` ➡️ Fallback = `qwen3.7-flash` (бесшовный перехват при сетевых сбоях).
     * **Уровень 2 (Сложные переговоры)**: Primary = `deepseek-v4-flash` ➡️ Fallback = `qwen3.7-plus` (глубокий агентный reasoning).
   * **Автоматический Fallback каскад (Zero Downtime)**: при любых сбоях, перегрузках или таймаутах сервера DeepSeek резервные модели семейства Qwen мгновенно подхватывают диалог через единый API-ключ AI-Tunnel. Клиент никогда не заметит ошибки.
   * **Интерактивный AI Playground в CRM**: вкладка «AI Модели & Роутер» в Маховике качества позволяет параллельно сравнивать ответы моделей Side-by-Side с живым замером времени (сек) и стоимости в рублях (₽).
   * **Экспресс-экзамен моделей (Evals Benchmark)**: автоматический прогон контрольных эталонов Киры с расчетом Pass Rate %.
   * **100% прохождение регрессионного экзамена**: 30 предметных RAG-сценариев + 6 сквозных мультитёрн-траекторий валидированы через LLM-as-a-Judge (DeepSeek V4 Flash) с максимальными баллами.
   * **🛡️ Composite Quality Gate $\ge 85\%$ & Защитный барьер 3-Pillars $\ge 80\%$**:
     * Строгий шлюз допуска: общий индекс качества $\ge 85\%$, при этом **ни один из 3 столпов не должен быть ниже $80\%$** (Эвалы 40%, Оценки наставника 40%, Автономность 20%).
     * **Двухканальное оповещение о просадках**: мгновенные алерты в **Telegram** и внешние **Webhooks** с умным анти-флуд кулдауном.
     * **Динамические предупреждения в CRM (`#q-gate-warnings-box`)**: разбор нарушенных метрик и индикаторы проседания прямо на карточках столпов.
   * **Динамика эволюции и микро-тренды**: расчет Composite Quality Gate по скользящему окну текущей недели с мгновенным показом недельной дельты (`▲ +16.3%`) и встроенным SVG Sparkline.
   * **Декомпозиция слоев 3-Pillars**: интерактивное переключение между сводным графиком и раздельными кривыми (Эвалы 40%, Оценки 40%, Автономность 20%).
   * **Вехи релизов (Milestones 🚩) и Лестница зрелости**: флажки ключевых архитектурных релизов на временной оси и 4 ступени допуска (Обучение ➔ Калибровка ➔ Пилот ➔ Автономный прод).
   * Компактный виджет Quality Gate Киры в CRM: аватар, мониторинг калибровки Золотого датасета (до 500 эталонов), эволюция званий (Junior ➔ Middle ➔ Senior ➔ AI Co-Pilot).
   * Модульная архитектура SPA 2.0 (`static/css/crm.css`, 10 профильных JS-модулей в `static/js/crm/`) с дисковым кэшированием браузера.

1. **🎙️ Распознавание голосовых сообщений (AI Tunnel Whisper STT)**:
   * Модуль `services/stt_service.py` на базе OpenAI Whisper (`whisper-large-v3-turbo` / `whisper-1`) через экономичный шлюз **AI Tunnel**.
   * Прямая загрузка и расшифровка войсов из **WhatsApp Web (`whatsapp_bridge`)** и **Telegram Bot** с автоматической конвертацией любых аудио-форматов (`ffmpeg`).

2. **Архитектура стандарта Google ADK & AEBOP™ (Agentic Engineering)**:
   * **Cognition Loop (`core/adk_runtime.py`)**: детерминированный цикл мышления и безопасного выполнения действий агента.
   * **Модульный Repository Pattern (`core/db/`)**: чистая архитектура работы с данными с сохранением 100% обратной совместимости.
   * **Физическая изоляция баз данных**: полное разделение на 3 независимых базы SQLite с фабрикой маршрутизации `get_store(business_type)`.
   * **Строгие контракты инструментов (`core/tools.py`)**: типизированные Pydantic Function Declarations с Approval Gates.

3. **Единый диалоговый движок (Unified Dialog Engine)**:
   * Централизованный модуль `services/dialog_engine.py` для обработки сообщений в **Web Chat**, **Telegram Bot**, **WhatsApp**, **VK Teams (MaxBot)**.

4. **Поддержка 3 направлений бизнеса**:
   * **IT-школа "Новое Поколение"** (AlfaCRM), **Салон "Форма"** (Битрикс24), **Косметология "ИП Гладкая"**.
   * Генерация официальных PDF-карточек клиентов в формате A4.

5. **💎 Карточки клиентов 360° и Интерактивный каталог**:
   * Досье клиента (анкета, история визитов, таймеры расхода косметики) и управление прейскурантом/товарами прямо из CRM.

6. **Двухэтапные автоматические напоминания**:
   * Фоновый сервис `services/reminder_service.py` (за 24 часа и за 2 часа до визита) с защитой от дублей.

7. **Автоматические напоминания о пополнении косметики (Smart LifeCycle 45 дней)**:
   * Фоновый сервис `services/cosmetic_reminder_service.py` отслеживает жизненный цикл приобретенных средств (кремы, сыворотки, уход за волосами).
   * Автоматическая отправка заботливого персонализированного сообщения день-в-день через 45–60 дней после покупки с возможностью повторного заказа в 1 клик.

8. **📞 Мост перевода звонков в чат (Call-to-Chat Bridge)**:
   * Универсальный шлюз `api/telephony.py` перехватывает пропущенные и входящие звонки из любых АТС (**МТС Автосекретарь**, **Мегафон ВАТС**, **Билайн**, **Mango Office**, **Zadarma**, **UIS**, **Android SMS Forwarder**).
   * Автоматическая отправка персонализированного сообщения в **WhatsApp** или **SMS** (`SMS.RU`, `SMSC.RU`, Mock) с прямой deep-link ссылкой на Telegram-бота или WhatsApp.
   * Автосоздание лида в CRM (`source='call_bridge'`), антиспам Rate-Limiting (15 минут) и симулятор тестового звонка в 1 клик.

9. **🗺️ Сквозной Customer Journey (CJM) & Аналитика воронки**:
   * Модуль `services/journey_service.py` отслеживает стадии клиента: *Приветствие (1) ➔ Выявление потребности (2) ➔ Выбор услуги/ухода (3) ➔ Выбор даты и слота (4) ➔ Сбор контактов (5) ➔ Подтвержденная запись / Заказ косметики (6)*.
   * Анализ конверсий на каждом этапе воронки и выявление точек отвала лидов.

10. **Сквозная финансовая аналитика и расчёт окупаемости («Экономика и ROI»)**:
    * Сквозная фиксация сумм чеков (`amount`) и источников привлечения (`source = 'ai_assistant'`).
    * Расчет чистой прибыли ($\text{Net Profit} = \text{Выручка} - \text{Расходы}$), ROI (%), среднего чека (AOV) и сэкономленных часов работы администратора.
    * Интерактивный калькулятор прямых затрат (токены LLM, VPS, WhatsApp) с живым пересчетом.
    * Генерация и копирование готовой сводки для собственника бизнеса в 1 клик для отправки в Telegram/WhatsApp.

11. **Несгораемый архив диалогов (Append-Only Dialog Audit Log)**:
    * Таблица `dialog_logs` накапливает полную, не подверженную вытеснению историю всех входящих и исходящих реплик во всех каналах (Web, Telegram, WhatsApp, MaxBot).
    * Индексированный доступ по клиентам и сессиям для формирования `Golden Dataset` и анализа конверсий.

12. **Интеграция с мессенджерами и каналами связи**:
    * **Telegram-бот** — прием сообщений через вебхуки, интерактивные инлайн-кнопки управления ИИ, отправка форматированного HTML.
    * **MaxBot (VK Teams)** — поддержка работы в корпоративном мессенджере с изоляцией сессий по токенам.
    * **WhatsApp (Собственный мост / `whatsapp_bridge`)** — модуль прямого взаимодействия с WhatsApp на базе Puppeteer / wwebjs без сторонних платных сервисов.
    * **Умные рассылки** — менеджер реактивации по базе клиентов с эвристическим определением пола (имени/отчества) для персонализации текстов.

13. **⚡ Высокоскоростная оптимизация (1400x) & Codebase Performance Auditor**:
    * **Ликвидация N+1 квадратичной сложности**: пакетная выгрузка сессий `get_all_session_states()` за 1 SQL-запрос ускорила рендеринг списков реактивации с 32.6 сек до 22.6 мс.
    * **Параллельный неблокирующий фронтенд**: параллельная инициализация вкладок в `crm.html` и полная защита от `null` в данных контактов.
    * **Индексация баз данных SQLite**: созданы B-Tree индексы для таблиц `orders`, `bookings`, `cosmetic_purchases`, `clients`, `sessions`.
    * **Автоматический профилировщик (`scripts/performance_audit.py`)**: встроенный AST-сканер антипаттернов и бенчмарк латентности эндпоинтов (<25 мс).

14. **🔄 Quality Flywheel & Onboarding Framework (`ONBOARDING_FRAMEWORK.md`)**:
    * **Dynamic Few-Shot Service (`services/few_shot_service.py`)**: токенизация, стемминг и Jaccard-поиск лучших эталонных диалогов для подмешивания в системный промпт LLM на лету.
    * **Обратная связь оператора (`/api/feedback`)**: фиксация оценок, лайков/дизлайков и эталонных правок от оператора с мгновенным продвижением в активную базу Few-Shot (`is_verified=1`).
    * **Harvest Failures & Golden Dataset (`evals/harvest_failures.py`)**: автоматический сбор проблемных диалогов из прод-базы в стандартные тестовые датасеты Google ADK.
    * **Quality Gate Dashboard & Метрики взросления (`api/feedback.py`, `static/crm.html`)**: композитный скоринг качества (Composite Index: эвалы + оценки + автономность), динамика Handover Rate по неделям и отслеживание пути к 500+ эталонам для допуска к роли Цифрового Управляющего.

15. **🏢 Multi-Tenancy & Multi-Admin Architecture**:
    * **Изоляция арендаторов (Gladkaya & Forma)**: четкое разграничение каталогов, клиентских баз и динамическое скрытие вкладок интерфейса CRM.
    * **Мульти-админ доставка в Telegram**: параллельные уведомления и алерты нескольким администраторам (Татьяна и Владимир) с мгновенным подхватом диалогов.

16. **🔮 Arize Phoenix Cloud Observability & LLM-as-a-Judge (`services/eval_service.py`, `metrics.py`)**:
    * **Трейсинг и Observability в облаке**: непрерывный трейсинг диалогов, тулов и задержек OpenTelemetry/OpenInference в проект `Reactivator` на `app.phoenix.arize.com`.
    * **Автоматический аудит LLM-судьями**: оценка каждого ответа тремя специализированными судьями (`Hallucination`, `QA Correctness`, `Style & Brevity`) с прикреплением Span Annotations в облаке.
    * **Умный сетевой адаптер `_setup_phoenix_network_proxy()`**: автоматический байпас сетевых блокировок через локальный туннель (`socks5h://127.0.0.1:1080`) с сохранением прямого быстрого доступа к Yandex Cloud и DeepSeek через `NO_PROXY`.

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

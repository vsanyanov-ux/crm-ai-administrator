# История изменений (Changelog)

## [4.69.3] — 2026-12-15
### 💉 Новые услуги в каталоге тестового кабинета (`test` / Александра)
* **Расширение прайс-листа (`scripts/init_test_tenant.py`, `test.db`)**:
  - **Инъекционная косметология:** `Ботулотоксин (ботокс, за 1 единицу)` (`200 ₽`), `Филлеры (контурная пластика)` (`8 000 – 14 000 ₽`).
  - **Массаж и уходы:** `Мадеротерапия` (`3 500 ₽`), `Антицеллюлитный массаж` (`2 500 ₽`), `Массаж спины` (`1 800 ₽`).
* **Регрессионные тесты (`tests/test_test_tenant_catalog_and_isolation.py`, `tests/test_test_tenant_max_and_telegram.py`)**:
  - Добавлены проверки наличия всех 5 новых позиций в `/api/services` для тенанта `test` (`>= 23` услуг).

## [4.69.2] — 2026-12-15
### 🔔 Привязка бота-секретаря MAX в 1 клик (`bot_started` + диплинк в CRM)
* **Обработка `bot_started` в `max_notify_webhook` (`api/maxbot.py`)**:
  - Добавлено извлечение `user_id` и `user_name` из событий `bot_started` (`update.user.user_id`, `update.user.id`, `update.user_id`, `update.chat_id`), а также нормализация `payload` с префиксом `/start `.
  - Нажатие «Начать» по одноразовому диплинку `?start=bind_...` теперь сразу привязывает личный MAX мастера/администратора; нажатие «Начать» без токена отвечает понятной инструкцией вместо тихого `no_user_id`.
* **Кнопка привязки в 1 клик в CRM (`templates/crm/modals/system_modals.html`, `static/js/crm/max_personal_modal.js`)**:
  - В окне «Настройки каналов связи & Оповещения» добавлены кнопка **«Привязать в MAX в 1 клик»** и кнопка **«Скопировать ссылку»**; в модалке MAX-бота устаревшая команда `/start <tenant>` заменена на актуальную одноразовую `bind_command` и диплинк.
* **Регрессионные тесты (`tests/test_max_admin_notify.py`, `REAL_SITUATIONS_CHECKLIST.md`)**:
  - Добавлен тест `test_max_notify_webhook_bot_started_deep_link_and_missing_token` (9/9 passed) и запись **3.50** в чеклист.

## [4.69.1] — 2026-12-13
### 🛡️ Укрепление безопасности (Red Team Security Fixes)
* **Защита отмены и переноса записей (`services/dialog/order_actions.py`, `services/dialog/engine.py`)**:
  - Запрещена отмена и перенос (`is_reschedule=False`) записей из анонимного `web`-чата, добавлен лимит `WEB_CHAT_MAX_BOOKINGS_PER_SESSION = 2`.
  - В мессенджерах (WhatsApp/MAX/Telegram) отмена сверяется строго с верифицированным `sender_phone` канала (попытка отменить чужой номер через `cancel_data.phone` блокируется).
* **Доверие к Docker Proxy и Rate Limiting логина (`Dockerfile`, `api/auth.py`)**:
  - В `--forwarded-allow-ips` добавлена подсеть Docker bridge (`127.0.0.1,172.16.0.0/12`).
  - Rate-limit в `/api/auth/login` привязан к паре `(ip, username)` (5 попыток/мин) + общий потолок по IP (30 попыток/мин).
* **Межтенантная изоляция напоминаний (`api/crm/bookings.py`, `api/reactivation.py`)**:
  - `POST /api/bookings/check-reminders` и `POST /api/cosmetics/check-reminders` ограничены рамками прав текущего тенанта (`enforce_user_business_type`).
* **Регрессионные тесты (`tests/test_security_redteam_fixes.py`, `REAL_SITUATIONS_CHECKLIST.md`)**:
  - Добавлены 9 Golden-тестов и пункт **3.48** в чеклист.

## [4.69.0] — 2026-12-03
### 🧴 Проактивные напоминания (крем 3–4 мес., сыворотка 2,5–3 мес., процедуры) с одобрением в MAX
* **Новые сроки расхода косметики (`services/proactive_care_service.py`, `core/db/repositories/cosmetics.py`, `services/cosmetic_reminder_service.py`)**:
  - Для сывороток / флюидов / концентратов установлен цикл `82` дня (2,5–3 месяца).
  - Для кремов и базового ухода установлен цикл `105` дней (3–4 месяца).
* **Режим «Второй пилот» через бота-секретаря MAX (`api/maxbot.py`, `api/telegram.py`, `services/proactive_care_service.py`)**:
  - При `proactive_approval_mode = 1` Кира готовит до 3 персональных черновиков в день (косметика + процедуры) и отправляет мастеру в бота-секретаря MAX с кнопками **`✅ Отправить в MAX`** и **`⏭️ Пропустить`**.
  - При одобрении сообщение отправляется клиенту в MAX, сохраняется в историю сессии и закрывает цикл напоминания.
* **Синхронизация реальной базы (`gladkaya.db`)**:
  - Перенесены реальные средства домашнего ухода из карточек `clients` (`max_cards`) в `cosmetic_purchases`, включён `proactive_approval_mode = 1`.
* **Тесты (`tests/test_proactive_care_service.py`)**:
  - Добавлены юнит-тесты на сроки расхода, синк карточек и поток одобрения через бота-секретаря MAX.

## [4.68.1] — 2026-12-03
### 🛡️ Укрепление моста личного MAX и суточная квота рассылок в CRM
* **Устойчивость `Max Bridge` (`max_bridge/requirements.txt`, `services/max_personal_service.py`)**:
  - Зафиксирована версия `maxapi-python==2.5.0` для предсказуемых сборок Docker.
  - Добавлен per-tenant rate-limiter (`_reserve_max_send_delay`, по умолчанию `5.0` сек в проде) для всех исходящих вызовов `send_max_personal_message` / `async_send_max_personal_message`.
  - Добавлен per-tenant `CircuitBreaker` (`failure_threshold=3`, `recovery_timeout=30.0` сек) на транспортные/5xx сбои моста.
* **Стоп-кран рассылок (`services/campaign_manager.py`)**:
  - Ошибки ограничения профиля (`error.user.blocked.send` и др.) теперь останавливают рассылку **до** fallback на WhatsApp.
* **UI квоты рассылок в Реактиваторе (`static/js/crm/reactivator.js`, `templates/crm/sections/reactivator.html`)**:
  - Добавлен бейдж остатка суточного лимита `Сегодня: X / Y`, учёт квоты и лимита волны в окне подтверждения, минимальная пауза в форме повышена до `45` сек.
* **Тесты (`tests/test_max_personal_campaign_fix.py`)**:
  - Добавлены юнит-тесты на стоп-кран при подключённом WhatsApp, размыкание Circuit Breaker и rate-limiter.

## [4.68.0] — 2026-12-02
### 📊 Цифровая шкала эвалов 1–5, Composite Score и настройка промпта Киры
* **Шкала 1–5 и гибридная оценка стиля (`services/eval_service.py`)**:
  - `qa_correctness` и `style_and_brevity` переведены на шкалу `rating` 1–5 с нормализацией в `score` (`0.0–1.0`).
  - Добавлена детерминированная проверка длины и количества вопросов (`compute_deterministic_brevity`) со смешиванием 50/50 с LLM-судьёй.
  - Добавлен расчёт `compute_composite_score` (0–100%) с `grounding` в качестве жёсткого Hard Gate.
* **Сводка по категориям и сравнение «Было / Стало» (`evals/run_phoenix_evals.py`)**:
  - Добавлена разбивка по категориям (`category_breakdown`) и автоматический расчёт дельты к предыдущему прогону (`diff_vs_previous`).
  - Итог на 30 сценариях вырос с `81.75%` до **`93.42%`** (`Pass Rate 96.67%`).
* **Промпт Киры (`prompts/gladkaya.md`) и эталон (`evals/eval_test_suite_gladkaya.py`)**:
  - Закреплён мессенджер-стандарт (до 350–400 символов, *Answer First*, строго 1 вопрос `?`).
  - В каталог добавлены средства для волос **Virgin Hair** (~20 позиций), уточнена цена жёлтого пилинга (**4 500 ₽**).

## [4.67.1] — 2026-12-01
### 🛠️ Исправление искажения метрик Phoenix при `judge_error`
* **Чистые метрики в Arize Phoenix (`services/eval_service.py`)**:
  - В `log_evaluations_to_phoenix` при статусах `judge_error` и `skipped` в Phoenix теперь отправляется `score=None` (вместо `0.5` / `1.0`), чтобы сбои парсинга или сети LLM-судьи не искажали среднюю оценку (`μ`), сохраняя при этом `label` и `explanation` для диагностики.
  - В `_request_llm_judge_text` увеличен лимит `max_tokens` с `1500` до `2500`, чтобы thinking-модель успевала завершить рассуждения и вернуть итоговый JSON.
* **Тесты (`tests/test_eval_service.py`)**:
  - Добавлен тест `test_log_evaluations_to_phoenix_omits_score_on_judge_error` и проверка `max_tokens == 2500`.

## [4.67.0] — 2026-12-01
### 📊 Онлайн-оценка качества ответов в MAX за 1 запрос к LLM-судье (3x экономия)
* **Оптимизация LLM-судьи в `services/eval_service.py`**:
  - Три отдельные оценки (`hallucination`, `qa_correctness`, `style_and_brevity`) объединены в один запрос (`COMBINED_JUDGE_PROMPT` + `evaluate_all_metrics`), что снизило расход токенов, число HTTP-запросов и время ожидания в 3 раза.
  - Добавлено маскирование персональных данных (`redact_pii`, 152-ФЗ) для реплики клиента, ответа, контекста и истории диалога перед отправкой во внешний LLM API.
  - Добавлен семафор `_EVAL_SEMAPHORE = threading.Semaphore(4)` и пропуск пустых ответов для защиты пула потоков при пиковых нагрузках.
* **Привязка к каналу личного MAX (`api/max_personal.py`)**:
  - Подключена фоновая отправка онлайн-аннотаций в Arize Phoenix на корневой спан `max-personal-webhook` с передачей истории диалога.
* **Тесты (`tests/test_eval_service.py`)**:
  - Добавлены юнит-тесты на 1-запросный режим, маскирование телефонов и отправку всех 3 аннотаций в Phoenix.

## [4.66.0] — 2026-12-01
### 🔒 Харденинг 152-ФЗ, изоляция Docker-портов и коробочный онбординг новых тенантов
* **Защита персональных данных (152-ФЗ) в `static/` и архивах деплоя**:
  - Удалены публично доступные выгрузки контактов клиентов (`static/exports/*` и `static/tatiana_gladkaya_clients.vcf`) локально и на боевом VPS; генератор `scripts/export_vcf.py` перенаправлен строго в `exports/`.
  - В `.gitignore`, `.dockerignore` и `deploy/deploy_ru_vps.ps1` добавлены исключения для `exports/`, `*.vcf`, `promo video/`, `docs & pics/` и документов РКН.
  - В `tests/test_phase0_security.py` добавлен постоянный Golden-тест `test_no_public_pii_exports_in_static`, блокирующий наличие `*.vcf`, `*.csv`, `*.xlsx`, `*.xls`, `*.db` внутри `static/`.
  - В `docker-compose.yml` порт `uptime-kuma` переведён на `127.0.0.1:3001:3001` (исключён прямой внешний доступ в обход SSH-туннеля/Nginx) и закреплён тестом `test_docker_compose_hardened`.
* **Коробочный онбординг клиентов #3–#5 без правки кода**:
  - В `scripts/create_tenant.py` добавлены параметры `--address` (`cabinet_address` в `tenants/registry.yaml` и `salon_address` в профиле мастера для напоминаний и рассылок) и `--whatsapp-bridge-url`.
  - В `services/whatsapp_service.py` функция `get_bridge_url()` переведена на динамическое разрешение URL по приоритету `WHATSAPP_BRIDGE_URL_<SLUG>` → `whatsapp_bridge_url` из реестра → изолированный контейнер `http://whatsapp-bridge-<slug>:3001` в Docker (без случайного фолбека на мост `gladkaya`).
* **Чистота ядра и изоляция тестов**:
  - Убраны захардкоженные ФИО и телефоны клиенток из `core/db/store.py`, `scripts/init_test_tenant.py`, `tests/test_bookings_source.py` и `tests/test_max_admin_notify.py` (добавлена корректная `finally`-очистка тестовых записей).
  - Добавлены Golden-тесты `test_dynamic_tenant_whatsapp_bridge_isolation` и `test_provision_tenant_persists_address_and_whatsapp_bridge`.

## [4.65.0] — 2026-11-30
### 🛡️ Устранение ложного успеха рассылок в личном MAX, глубокий поиск контакта (import_contacts) и каскадный fallback
* **Устранение маскировки ошибок доставки (`services/max_personal_service.py`, `services/campaign_manager.py`)**:
  - `send_max_personal_message` и `async_send_max_personal_message` в боевом режиме больше не переключаются в `mock` при HTTP 404/ошибке шлюза; возвращается честный `{"status": "error", "error": ...}`.
  - Менеджер рассылок `campaign_manager.py` фиксирует реальные ошибки доставки (`failed += 1`) и не добавляет фиктивное исходящее сообщение в историю чата клиента в CRM.
  - При ошибке доставки в личный MAX и активном подключении WhatsApp выполняется автоматический каскадный fallback доставки через WhatsApp (`wa_connected`).
* **Глубокий поиск и синхронизация контактов в шлюзе личного MAX (`max_bridge/server.py`)**:
  - Если сервер МАКС отклоняет глобальный `search_by_phone` по настройкам приватности (`not.found`), мост выполняет фоновую синхронизацию через `import_contacts` (`Opcode.SYNC`), добавляя контакт в адресную книгу аккаунта.
  - Добавлен метод `sync_existing_chats`: при запуске и в качестве fallback мост сканирует существующие открытые личные диалоги аккаунта в МАКСе и автоматически сопоставляет телефонные номера с `chat_id`.
* **Тесты и чеклист**:
  - Добавлен регрессионный тест `tests/test_max_personal_campaign_fix.py` (3 проверки: отказ от ложного mock, фиксация failed в рассылке, каскадный fallback на WhatsApp).
  - В `REAL_SITUATIONS_CHECKLIST.md` добавлена проверка № 3.39.
### 🔀 Канало-независимые рассылки реактивации, primary_channel из БД тенанта и устойчивый Phoenix-клиент
* **Маршрутизация рассылок в подключённый мессенджер (`api/reactivation.py`, `services/campaign_manager.py`, `static/js/crm/reactivator.js`)**:
  - Эндпоинт `/api/reactivation/launch` принимает необязательный `channel` и передаёт его в `launch_campaign_async`.
  - Фронтенд реактиватора отправляет `business_type` и `channel` из `ui_config.primary_channel` текущего пользователя, а при работе в Cockpit — `business_type` выбранного тенанта.
  - Убраны захардкоженные формулировки «Запустить в WA/MAX»: кнопки и модалка подтверждения теперь нейтральны («Запустить рассылку») и показывают фактический канал доставки.
* **Приоритет канала из настроек тенанта (`core/tenant.py`)**:
  - `get_tenant_primary_channel()` сначала читает `primary_channel` / `active_channel` из БД тенанта (`StoreFactory`), и только при отсутствии значения падает на `config/tenants.yaml`. Поддержан алиас `max` → `max_personal`.
* **Устойчивая инициализация Phoenix-клиента (`metrics.py`)**:
  - Вместо кэширования `None` при ошибке инициализации клиент повторяет попытку не чаще раза в 30 секунд (`_PHOENIX_CLIENT_RETRY_SEC`), что исключает «залипание» трейсинга после кратковременного сбоя.
  - Ошибка обёртки трейсинга/эвалов в корневом span чата (`api/chat.py`) теперь логируется с `exc_info=True` на уровне `WARNING` вместо `DEBUG`.
* **Прод-инфраструктура**:
  - В боевой `/app/crm-backend/.env` добавлены отсутствовавшие `PHOENIX_SECRET` и `PHOENIX_ADMIN_SECRET` (требуются `docker-compose.yml` при `PHOENIX_ENABLE_AUTH=true`); ранее из-за их отсутствия падала интерполяция compose и контейнер `phoenix` находился в crash-loop.
* **Тесты и документация**:
  - Добавлен Golden-тест `tests/test_reactivator_channel_routing.py` (8 проверок маршрутизации канала, приоритета БД над конфигом и нормализации значений).
  - Каталог `docs/` консолидирован в `docs & pics/docs/`.

## [4.63.0] — 2026-11-27
### ⚡ Оптимизация системного промпта Киры (−56%), CSP Tailwind Bundle и Synthetic User Simulator
* **Глубокая оптимизация системного промпта (`prompts/gladkaya.md`)**:
  - Устранено массивное дублирование с таблицей `regulations` в CRM: убраны повторные описания SOP жёлтого пилинга, доставки и запретов.
  - Сокращение размера файла: с **65,8 КБ (37 897 симв.)** до **28,9 КБ (16 838 симв.)** (−56%).
  - Экономия входных токенов: эффективный промпт снизился с **~27 000** до **~10 300 токенов** на каждый шаг диалога, что снижает расходы на DeepSeek Flash V4 в ~2,7 раза.
  - Деактивировано устаревшее правило №9 о доставке от 3 000 ₽ в пользу актуального правила №11 от 5 000 ₽.
* **Автономный симулятор пользователей (`evals/user_simulator.py`)**:
  - Добавлен симулятор синтетических персон клиентов (Анна, Ольга, Игорь) для стресс-тестирования многоходовых диалогов без участия человека.
* **CSP & Tailwind Bundle (`main.py`, `static/css/tailwind.min.css`, `static/aida.html`)**:
  - Собраны локальные стили Tailwind CSS и обновлена политика `Content-Security-Policy` для полной защиты по канону 152-ФЗ.
* **Стабилизация регрессионного сьюта (`tests/test_explicit_booking_confirmation_guard.py`, `tests/test_rsi_pipeline.py`)**:
  - Замокано время для исключения падений тестов во второй половине дня, защищён файл промпта от случайных мутаций во время RSI-тестов.

## [4.62.0] — 2026-11-27
### 🛡️ Гарантия фиксации броней в CRM и оповещений в Notifier при явном подтверждении записи
* **Устранение потери заявок при пропуске моделью тега `[ORDER_JSON]` в multi-turn диалогах (`services/dialog/guardrails.py`, `core/llm/parsing.py`, `prompts/test.md`, `tests/test_explicit_booking_confirmation_guard.py`)**:
  - **Детектор явного подтверждения (`is_explicit_booking_confirmation`)**: добавлены регулярные выражения для фраз «Подтверждаю запись», «Вы записаны», «Записал вас на...», «Запись подтверждена/оформлена».
  - **Снятие ложной блокировки `already_booked`**: если ассистент выдал прямое подтверждение записи клиенту, гард рефлексии `_guard_hallucinated_booking` больше не отключается из-за старых отмененных или исторических записей в сессии.
  - **Страховочный парсер словесного подтверждения (`extract_verbal_order_json`)**: если модель забыла тег `[ORDER_JSON]`, заказ и бронь автоматически структурируются из текста (дата, время, услуга, сумма) и отправляются в CRM и Notifier.
  - **Усиление системного промпта (`prompts/test.md`)**: добавлено обязательное требование вывода `[ORDER_JSON]` и строжайшее табу на подтверждение брони без этого тега.
  - Покрыто интеграционным регрессионным тестом `tests/test_explicit_booking_confirmation_guard.py`.

## [4.61.0] — 2026-11-27
### 🔔 Оповещения MAX Notifier в карточке MAX и очистка левого сайдбара CRM
* **Перенос переключателя алертов в карточку Личного MAX (`templates/crm/modals/system_modals.html`, `static/js/crm/max_personal_modal.js`)**:
  - В карточке Личного мессенджера MAX заменена устаревшая кнопка Telegram-оповещений на переключатель **«Оповещения в MAX (MAX notifier)»**: «Присылать алерт о ненастроенном MAX-боте через MAX notifier».
  - Внедрена визуальная индикация в едином стиле (зеленая кнопка `🔔 Включены` / красная кнопка `🔕 Отключены`) с моментальным переключением через `/api/maxbot/tenant-toggle-alerts`.
  - Обеспечена автозагрузка и синхронизация состояния настройки при открытии модалки Личного MAX и официального MAX-бота.
* **Очистка левого сайдбара CRM (`templates/crm/layout.html`)**:
  - Из навигационного меню слева полностью удален пункт «Настройки каналов».
  - Из футера сайдбара удалена кнопка «Настройки», оставлены только системные действия «Онбординг Киры» и «Выйти».

## [4.60.0] — 2026-11-27
### 🎛️ Интерактивность Live Pilot Cockpit, мульти-тенантная реактивация и фильтры сотрудников
* **Полнофункциональная интерактивность кнопок Live Pilot Cockpit (`static/js/crm/reactivator.js`, `static/js/crm/reactivator_chat.js`, `static/css/crm_reactivator.css`, `templates/crm/sections/reactivator.html`, `templates/crm/layout.html`)**:
  - Устранена проблема некликабельности кнопок в карточке Live Pilot Cockpit: добавлены обработчики динамической фильтрации, тактильный отклик (hover, active `transform: translateY`) и неоновое свечение активных кнопок.
  - Добавлены выделенные CSS-классы `.active-pilot-tenant`, `.active-role-filter`, `.active-sos-filter` с ярким визуальным фидбеком для каждого состояния.
  - **Кнопка `🔴 SOS`**: переведена в режим устойчивого тумблера (toggle) без сброса по таймеру, мгновенно фильтрующего клиентов, требующих вмешательства человека (`handover_active`, `requires_operator` или пауза ИИ).
  - **Фильтры ролей (`🛎️ Ресепшионист`, `💼 Менеджер`)**: добавлены в цепочку `applyReactivationFilters`, фильтруя клиентов по сессиям MaxBot (холодный трафик) и WhatsApp/MAX Personal (клиенты заботы).
  - Обновлен кэш-бастер скриптов и стилей в `templates/crm/layout.html` (`v=4.48.0`).
* **Мульти-тенантность и классификация ролей в реактивации (`services/reactivation/campaigns.py`, `api/reactivation.py`, `tests/test_crm_cockpit.py`)**:
  - В `get_reactivation_clients_list` и `calculate_reactivation_stats` реализован режим `business_type="all"` для администратора, объединяющий базы всех активных кабинетов (208 клиентов: Татьяна Гладкая + Александра) со сводной динамической статистикой.
  - Каждый контакт теперь классифицируется по роли цифрового сотрудника (`employee_role`), каналу (`channel`), метке кабинета (`tenant_label`) и флагу необходимости внимания (`attention`).
  - Чат клиента открывается в контексте его тенанта (`selectReactivationClient(phone, name, businessType)`).
  - Добавлены модульные тесты для мульти-тенантного списка клиентов и статистики в `tests/test_crm_cockpit.py`.

### 🎛️ Live Pilot Cockpit и защита от ложной паузы/дублирования ИИ
* **Пульт живого пилота Live Pilot Cockpit (`api/crm/cockpit.py`, `tests/test_crm_cockpit.py`, `templates/crm/sections/reactivator.html`, `templates/crm/sections/bookings.html`, `templates/crm/layout.html`, `static/js/crm/reactivator.js`, `cockpit: 816b2f40-707f-4000-b83f-9b929b689a52`)**:
  - Реализован полнофункциональный пульт «Live Pilot Cockpit» для сквозного контроля диалогов в CRM (задача `816b2f40-707f-4000-b83f-9b929b689a52`).
  - **Разграничение прав и защита доступа к Кокпиту**: Кокпит виден строго администратору (`role="admin"`). Введена выделенная учетная запись администратора `admin` с паролем по умолчанию `admin`, изменяемым через переменную окружения `ADMIN_CRM_PASSWORD` в `.env`.
  - Защита на уровне бэкенда (`verify_cockpit_admin`): все эндпоинты `/api/crm/cockpit/*` возвращают `403 Forbidden` для обычных косметологов (`role="master"`).
  - На уровне интерфейса: плашка быстрого доступа `cockpit-quick-banner`, карточка контроля `cockpit-pilot-card` и вкладка `Диалоги & Cockpit` отображаются исключительно для администратора. Для косметологов отображается стандартный раздел «Рассылки».
  - Классификация 3 цифровых ролей сотрудников: Ресепшионист (`receptionist`, MaxBot), Менеджер Заботы (`care_manager`, MaxPersonal / WhatsApp), Секретарь (`secretary`, Telegram).
  - Светофор внимания живого оператора: 🔴 `attention` (Handover, ошибки, зависшие диалоги), 🟡 `paused` (ИИ на паузе, мастер ответил с телефона), 🟢 `healthy` (активные диалоги, записанные клиенты).
  - Интеграция 1-Click Flywheel Correction (`/api/crm/cockpit/correct-turn`): моментальная запись эталонного ответа косметолога в базу Few-Shot эталонов Quality Flywheel.
  - Управление паузой ИИ напрямую из интерфейса Кокпита (`/api/crm/cockpit/toggle-ai`) с переключением `ai_paused` и сохранением в историю.
  - Интерактивный баннер быстрого перехода в Кокпит прямо из раздела «Заявки» (`cockpit-quick-banner`) и обновление вкладки на «Диалоги & Cockpit».
  - Предотвращение блокировок event loop: в `services/telegram_service.py` внедрен 2-секундный таймаут и немедленный `break` при `ConnectTimeout` (защита от сетевых сбоев).
  - Покрыто интеграционными тестами в `tests/test_crm_cockpit.py`.
* **Устранение каскадного бага паузы ИИ, ложного оператора и дублирования ответов (`core/handover_utils.py`, `core/utils.py`, `services/channel_pause_service.py`, `api/maxbot.py`, `api/max_personal.py`, `api/whatsapp.py`, `api/telegram.py`, `tests/test_unpause_concurrency_and_reminder_safety.py`)**:
  - Изоляция автонапоминаний о визитах (`is_automated_system_or_reminder_msg`): напоминания за 2h, 24h, noshow больше не воспринимаются как реплики живого мастера. При снятии с паузы бот не пытается навязать повторную запись клиенту, который уже записан на сегодня.
  - Защита от ложной паузы (`automated_reminder_own_message`): исходящие автонапоминания в MAX Personal и WhatsApp больше не сбрасывают ИИ на паузу (`ai_paused=True`).
  - Абсолютная идемпотентность `dispatch_channel_unpause`: внедрен асинхронный lock и 5-секундный дедупликационный кулдаун на сессию, полностью исключающий двойную генерацию ответов и дублирование сообщений клиенту при повторных кликах.
  - Буфер дедупликации входящих callback-событий в `max_notify_webhook` (MAX Bot).
  - Добавлен TTL (4 часа) для простых приветствий клиента (`is_stale_simple_greeting`), предотвращающий несвоевременные ответы бота утром на вчерашние сообщения.
  - Создан тестовый сьют `tests/test_unpause_concurrency_and_reminder_safety.py` (5 тестов).

## [4.58.0] — 2026-11-27
### 🤖 Агентная стандартизация (Roadmap Шумейко), тихий режим Pre-Deploy Quality Gate и MAX Notify
* **Агентная экосистема и роадмап Agentic Development (`AGENTS.md`, `pyproject.toml`, `scripts/verify.py`, `scripts/agent_worktree.py`, `.cursor/mcp.json`, `.agents/skills/`)**:
  - Создан каноничный контекстный манифест `AGENTS.md` в корне репозитория (System Map, Golden Rules: 152-ФЗ PII Guard, SQLite WAL `busy_timeout=30000`, Runbook команд).
  - Настроен легковесный линтер `Ruff` с конфигурацией `pyproject.toml` и исправлено 4 скрытых runtime-бага (`NameError`: `APP_PUBLIC_URL` в `whatsapp_service.py`, `httpx` в `maxbot.py`, `re` в `adk_runtime.py`, `os` в репозиториях косметики и процедур).
  - Внедрен сквозной цикл верификации `scripts/verify.py` и обновлен `scripts/verify.ps1`: Ruff $\rightarrow$ System Doctor $\rightarrow$ Pytest.
  - Активирован защитный хук `.git/hooks/pre-commit`, блокирующий коммиты при непройденных тестах или синтаксических сбоях.
  - Стандартизирована структура каталога `.agents/skills/`: удалены разрозненные файлы из корня и консолидированы навыки `adk-agentic-standard`, `zen-architecture-auditor`, `github-release`, `vps-deployment`, `antifragile-red-team`, `bugfix-flywheel`.
  - Реализован инструмент параллельной разработки `scripts/agent_worktree.py` (`create`, `list`, `remove`) для безопасного запуска независимых AI-агентов в изолированных директориях.
  - Подключены Dev MCP серверы (`.cursor/mcp.json`) для безопасного чтения и анализа SQLite (`gladkaya.db`, `crm.db`).
* **Оптимизация контекста тестов и тихого режима Quality Gate (из сессии bf9c1af6)**:
  - В `scripts/verify.py` добавлены компактные флаги `pytest` (`-p no:warnings --tb=line`), экономящие до 95% токенов LLM контекста без потери информативности.
  - В скрипт выкатки на прод `deploy/deploy_ru_vps.ps1` интегрирован автоматический прогон юнит-тестов (401 тест) в блок `# 0. Pre-Deploy Quality Gate`, блокирующий деплой при любых регрессиях.
  - Актуализирован регламент в `.agents/skills/vps-deployment/SKILL.md`.
* **Уведомления администратора в MAX Messenger и визитные напоминания (`api/maxbot.py`, `services/reminder_service.py`, `tests/test_max_admin_notify.py`, `tests/test_visit_reminders.py`)**:
  - Реализована маршрутизация административных оповещений о бронированиях и действиях Киры через бота MAX (`send_max_notify_message`).
  - Улучшена обработка напоминаний о предстоящих процедурах с тенантной изоляцией.

## [4.57.0] — 2026-11-26
### 📱 Практикум eSIM в онбординге и проверки MAX/Security в System Doctor
* **Интерактивный онбординг двух номеров через eSIM (`static/onboarding.html`, `templates/crm/modals/quality_modals.html`, `ONBOARDING_FRAMEWORK.md`)**:
  - В интерактивную страницу `https://aidaplatform.ru/onboarding` добавлен практикум `esim-guide` с 4 карточками: мифы о втором телефоне/переходе на Android, пошаговая инструкция получения eSIM у оператора за 3 шага, разделение личного WhatsApp и WhatsApp Business на одном экране, экстренный протокол переадресации звонков при ремонте трубки.
  - В модальном окне внедрения CRM добавлена быстрая плашка-ссылка на eSIM гайд.
  - В регламент `ONBOARDING_FRAMEWORK.md` добавлен стандарт непрерывности связи (Business Continuity Protocol).
* **Расширение System Doctor (`core/doctor.py`)**:
  - Добавлена автодиагностика динамических тенантных БД (`tenants/*.db`).
  - Добавлены проверки MAX Bot Token, доступности MAX Personal Bridge (`/health`).
  - Добавлены проверки криптографической стойкости `SESSION_SECRET_KEY` и HMAC-подписей.

## [4.56.0] — 2026-11-26
### 🏗️ Модульный рефакторинг ядра, мультитенантность MAX Personal и защита QR/бэкапов
* **Декомпозиция 5 крупных модулей с обратной совместимостью**:
  - `services/dialog_engine.py` (фасад 102 строки) декомпозирован в пакет `services/dialog/` (`_compat.py`, `locks.py`, `context_builder.py`, `guardrails.py`, `handover.py`, `order_actions.py`, `engine.py`, `__init__.py`) с динамическим `get_verbal_handover_patterns()`.
  - `api/crm.py` удалён и преобразован в модульный роутер-пакет `api/crm/` (`schemas.py`, `clients.py` с корректным тенантным путём `kb_file`, `catalog.py`, `bookings.py`, `analytics.py`, `__init__.py`).
  - `services/reactivation_service.py` (фасад 96 строк) разбит на пакет `services/reactivation/` (`templates.py` с универсальным футером тенанта, `sessions.py`, `campaigns.py`, `operator_chat.py`, `__init__.py`).
  - `llm.py` (фасад 81 строка) вынесен в пакет `core/llm/` (`types.py`, `prompts.py`, `mock.py`, `parsing.py`, `providers.py`, `__init__.py`) с изоляцией фолбэков промптов и поддержкой mock-проксирования.
  - `core/utils.py` (фасад 132 строки) разделён на `core/date_parser.py`, `core/handover_utils.py` и `core/pricing_utils.py`.
* **Мультитенантная готовность MAX Personal (`core/tenant.py`, `config/tenants.yaml`, `api/max_personal.py`, `services/max_personal_service.py`, `services/reminder_service.py`, `services/cosmetic_reminder_service.py`, `services/call_bridge_service.py`, `api/orders.py`, `static/js/crm/core.js`, `static/css/crm_base.css`)**:
  - Добавлены поля `specialist_name` и `show_max_personal_settings` (`get_tenant_ui_config`, `get_tenant_specialist_name`), пилюля подключения MAX доступна также для `gladkaya`, убран хардкодный фолбэк на `test` в `detectMaxPersonalTenant()`.
  - Изолированы ключи дедупликации и анти-эха (`f"{b_type}:{id_message}"`, `f"{b_key}:{target_id}"`), добавлена отправка напоминаний о визитах и косметике через `max_personal`/`maxbot`, перехват звонков через `max_personal`, а в `scripts/create_tenant.py` добавлен аргумент `--specialist`.
  - В `tests/test_max_multitenant_migration.py` добавлены регрессионные тесты мультитенантной миграции и изоляции.
* **Защита QR-ссылок и API личного MAX подписанными HMAC-токенами (`core/security.py`, `api/dependencies.py`, `api/max_personal.py`, `main.py`, `static/max_qr.html`, `static/js/crm/max_personal_modal.js`, `scripts/create_tenant.py`, `tests/test_max_qr_registration.py`, `tests/test_phase1_security.py`)**:
  - В `core/security.py` добавлены `create_max_qr_token` и `verify_max_qr_token`; в `api/dependencies.py` добавлена зависимость `verify_max_qr_access` (проверяет либо подписанный QR-токен строго для своего тенанта, либо авторизованную CRM-сессию с изоляцией не-админов).
  - Эндпоинты `/max/qr`, `/max-personal/qr`, `/api/max-personal/public-status`, `/api/max-personal/public-qr` и `/api/max-personal/public-submit-2fa` закрыты `verify_max_qr_access`; добавлен `GET /api/max-personal/qr-link` для генерации временных подписанных ссылок из CRM.
  - Фронтенд (`static/max_qr.html`, `static/js/crm/max_personal_modal.js`) автоматически передаёт `X-Max-QR-Token` и `X-CSRF-Token`, а `scripts/create_tenant.py` при создании тенанта на `max_personal` генерирует готовую ссылку на 7 дней (`max_qr_url`).
* **Мультитенантные бэкапы и персистентность промптов/БЗ (`deploy/backup.sh`, `docker-compose.yml`, `deploy/deploy_ru_vps.ps1`)**:
  - `deploy/backup.sh` делает горячее резервное копирование (`sqlite3 .backup`) как корневых `crm.db`, `gladkaya.db`, `test.db`, так и всех динамических баз `tenants/*.db`, включает `tenants/registry.yaml`, `prompts/` и `knowledge_base/`, сохранён с LF и очищает временный каталог снимка через `trap`.
  - В `docker-compose.yml` (`services.web.volumes`) добавлены `./prompts:/app/prompts` и `./knowledge_base:/app/knowledge_base`, а в `deploy/deploy_ru_vps.ps1` добавлено создание папок `prompts` и `knowledge_base` на VPS.
* **Чистка репозитория (`.gitignore`)**: удалены временные/артефактные файлы (`=`, `deploy_log.txt`, `deploy_new.txt`, `deploy_output.txt`, бэкапы истории промптов) и добавлены правила игнорирования `deploy_*.txt` и `prompts/history/*_backup_*.md`.

## [4.55.0] — 2026-11-26
### 🩹 Исправление маскирования номера телефона при подтверждении из базы
* **PII Guard & Phone Utils (`core/pii_guard.py`, `core/phone_utils.py`, `llm.py`, `core/llm/parsing.py`)**:
  - Устранена утечка полного номера при попытке LLM закрыть часть цифр звёздочками (вместо `+7****79001312982` выводится Markdown-безопасная маска `+7 (•••) •••-29-82`, которая не съедается парсером мессенджера MAX).
  - Добавлены `format_masked_phone()` и `sanitize_masked_phones_in_text()` с сохранением полных телефонов внутри `[ORDER_JSON]`/`[CANCEL_JSON]` и обычной жирной разметки (`**+7...**`).
  - В `PIIMaskingContext` добавлен токен `[PHONE_MASKED_N]`, инструкция для внешней LLM (`append_phone_masking_guidance`), перехват артефактов вида `+7****[PHONE_N]`, `+7 (***) ***-[PHONE_MASKED_1]` и буквальных шаблонов вроде `+7 (***) ***-XX-XX` (`_LITERAL_PLACEHOLDER_MASK_RE`) без дублирования хвоста `-29-82`.
* **Омниканальное форматирование (`core/formatting.py`)**:
  - Защищены замаскированные номера (`+7 (***) ***-29-82`, а также шаблоны с `XX-XX`) от преобразования звёздочек в HTML/Markdown теги (`<b>`/`<i>`) при отправке в Telegram, MAX и WhatsApp.
* **Регрессионные тесты и чеклист (`tests/test_pii_guard.py`, `REAL_SITUATIONS_CHECKLIST.md`)**:
  - Добавлены тесты `test_masked_phone_confirmation_fixes_appended_asterisks` и `test_call_deepseek_handles_masked_phone_confirmation`; добавлена проверка 3.34 в Блок 3.

## [4.54.0] — 2026-11-25
### 🩹 Исправление вебхука MaxBot в production (снятие блокировки 503)
* **Авторизация вебхуков (`api/dependencies.py`)**:
  - Секрет `MAXBOT_WEBHOOK_SECRET` сделан опциональным, как того требует архитектура MAX Platform API (секрет отправляется платформой только если он был явно задан при создании подписки).
  - Устранена ошибка `503 MaxBot webhook secret is not configured in production`, из-за которой бот в MAX переставал отвечать на входящие сообщения клиентов.
  - При наличии секрета в `.env` он валидируется со строгой проверкой через постоянное время (`hmac.compare_digest`).
* **Регрессионные тесты (`tests/test_maxbot_webhook_auth.py`)**:
  - Добавлены тесты `test_maxbot_webhook_optional_secret_in_production` и `test_maxbot_webhook_enforces_secret_when_configured`.
* **Чеклист реальных ситуаций (`REAL_SITUATIONS_CHECKLIST.md`)**:
  - Добавлена проверка 3.27 в Блок 3 (27/27 проверок).

## [4.53.0] — 2026-11-25
### 🩹 Исправление Content-Security-Policy для фронтенд CDN (flatpickr, FontAwesome, Google Fonts)
* **CSP Headers (`main.py`)**:
  - Добавлены доверенные CDN `cdn.jsdelivr.net` (скрипты/стили flatpickr), `fonts.googleapis.com`, `cdnjs.cloudflare.com` (FontAwesome), `fonts.gstatic.com` (веб-шрифты) и `https:` в `img-src`.
  - Устранено падение `flatpickr is not defined` в `static/js/crm/init.js` и зависание CRM в состоянии «Загрузка данных...».
* **Регрессионный тест (`tests/test_phase1_security.py`)**:
  - Добавлен тест `test_content_security_policy_headers_allow_frontend_cdns`.

## [4.52.0] — 2026-11-24
### 🛡️ Распределённый Rate Limiting (Redis + фолбэк) и Content-Security-Policy (CSP)
* **Rate Limiting (`core/security.py`)**:
  - Внедрён распределённый sliding-window rate limiter на базе Redis sorted set (`_redis_sliding_check`, `_redis_login_attempt_check`, `_redis_record_login_attempt`).
  - Обеспечен надёжный автоматический in-memory фолбэк при отсутствии или сбое Redis.
* **Content-Security-Policy (`main.py`)**:
  - В `security_headers_middleware` добавлен строгий заголовок `Content-Security-Policy` (`_CSP_POLICY`) для HTML-страниц и статических ресурсов (`frame-ancestors 'none'`, ограничение источников скриптов, стилей и коннектов).

## [4.51.0] — 2026-11-24
### 🔒 Комплексное устранение уязвимостей безопасности (P0/P1/P2)
* **Command Injection (`scripts/setup_ngrok.py`)**:
  - Убран небезопасный `shell=True` в `subprocess.Popen`, аргументы запуска передаются списком.
* **Shell-инъекция (`scripts/sync_rsi_to_vps.py`)**:
  - Параметризован вызов `sqlite3` без опасного f-string интерполирования в оболочке.
* **Аутентификация и сессии (`api/auth.py`, `core/security.py`)**:
  - Убран дефолтный логин `gladkaya`, поле логина обязательно.
  - Устранена автогенерация временного `SESSION_SECRET_KEY` в production — теперь выбрасывается `RuntimeError`, требуя явного секрета в окружении.
* **Защита от CSRF (Double-Submit Cookie) (`main.py`, `core/security.py`, `api/auth.py`, `static/js/crm/core.js`)**:
  - Добавлен `csrf_middleware` с валидацией токена по алгоритму double-submit cookie для всех мутирующих HTTP-запросов авторизованных пользователей.
  - Установка и удаление куки `csrf_token` при логине и логауте.
  - Вебхуки со своими механизмами проверки подписи (`/api/whatsapp/`, `/api/telegram/`, `/api/maxbot/`, `/api/telephony/`) и публичные роуты выведены из-под CSRF.
  - Во фронтенде (`static/js/crm/core.js`) глобальный fetch-перехватчик автоматически подставляет заголовок `X-CSRF-Token` для не-GET запросов.
* **Защита от XSS (`static/index.html`)**:
  - Внедрена функция `escapeHtml()`, экранирующая динамические параметры (`data.qr`, `data.message`) перед вставкой в DOM через `innerHTML`.
* **Защита вебхуков и API (`api/dependencies.py`, `api/feedback.py`)**:
  - Вебхук-секрет MaxBot сделан обязательным (fail-closed в проде).
  - Убрана передача токена телефонии через query-параметры (`?token=...`), разрешены только заголовки `X-Telephony-Token` или `Bearer`.
  - Предотвращена утечка Few-Shot примеров между тенантами (`api/feedback.py`), `business_type` жестко берётся из авторизованной сессии пользователя.
* **Security Headers Middleware (`main.py`)**:
  - Добавлены заголовки безопасности `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin` и `Strict-Transport-Security` (HSTS в проде).
* **Гигиена кода (`core/utils.py`)**:
  - Перенесён дублирующий `import re` в начало файла.
* **Тестирование и валидация**:
  - Обновлены тестовые фикстуры и добавлен тест `test_csrf_protection_double_submit_cookie` в `tests/test_phase1_security.py`.
  - Все 353 теста пройдены (`353 passed`), Regression Quality Gate: 7/7 (100.0%).

## [4.50.0] — 2026-11-24
### 🛡️ Второй эшелон защиты от edge cases (конкурентность, слоты, отписки, напоминания и каналы)
* **Сериализация конкурентных сообщений (`services/dialog_engine.py`)**:
  - Внедрён кросс-поточный FIFO-мьютекс `_SessionMutex` в `process_dialog_turn`, исключающий гонки записи истории и дублирование броней при серии быстрых сообщений подряд.
* **Слоты, длительность процедур и расписание (`services/slots_service.py`, `services/chat_service.py`, `services/dialog_engine.py`)**:
  - Учёт длительности процедур (>60 мин, `estimate_procedure_duration_minutes`), нечасовых записей (например `11:30`), рабочих часов кабинета, автономный гард воскресенья и повторная проверка слота после рефлексии галлюцинаций.
* **CRM, самовывоз и отмены (`services/order_service.py`, `core/llm/parsing.py`, `llm.py`, `core/db/repositories/orders.py`, `core/db/repositories/bookings.py`)**:
  - Исправлен `NameError` в `extract_delivery_info_from_dialog` и поддержано «заберу сама»; запрещено пересоздание брони при `[ORDER_JSON]` с `action="cancel"` и ложное подтверждение при отказе CRM-инструмента; исправлено двойное экранирование в `core/llm/parsing.py`; убрана ложная отмена на архивных упоминаниях.
* **Стоп-лист, handover и фильтрация ошибок (`services/campaign_manager.py`, `core/utils.py`, `core/phone_utils.py`, `core/formatting.py`)**:
  - Устранены ложные срабатывания отписки («Стоп, давайте на 15:00», фамилии и заметки вроде «обработка стоп»), handover («нас 2 человека») и детектора ошибок LLM (`is_llm_error_response`); защищён ввод от подделки служебных тегов; поддержана валидация 11-значных номеров через `8`; защищены URL со `snake_case` в HTML.
* **Напоминания, МСК и каналы (`services/reminder_service.py`, `services/cosmetic_reminder_service.py`, `core/db/repositories/cosmetics.py`, `services/whatsapp_service.py`, `api/*.py`)**:
  - Перенос записи сбрасывает флаги напоминаний; добавлены тихие часы по МСК в `reminder_loop`, пропуск розничных доставок в No-Show и отмена 45-дн. цикла при отмене свежего заказа; фильтрация групп `@g.us`/Telegram и безопасное форматирование `/start`.
* **Тесты (`tests/test_edge_cases_round2.py`)**: `.\scripts\verify.ps1` — `352 passed`, Regression Evals `7/7 (100.0%)`; обновлен [`REAL_SITUATIONS_CHECKLIST.md`](REAL_SITUATIONS_CHECKLIST.md) (`25 / 25`).

## [4.49.0] — 2026-11-24
### 🧹 Рефакторинг пауз каналов и харденинг Docker-образа (Фаза 2 — быстрые победы)
* **Единый сервис управления паузой ИИ (`services/channel_pause_service.py`, `api/whatsapp.py`, `api/telegram.py`, `api/maxbot.py`, `api/max_personal.py`)**:
  - Устранено дублирование логики `pause / unpause / notify_admin` в 4 канальных роутерах; единый антиспам-кулдаун и диспетчер снятия паузы `dispatch_channel_unpause`.
* **Гигиена кодовой базы и контейнеризации (`Dockerfile`, `.dockerignore`)**:
  - Удалены мёртвый `core/llm/router.py` и генераторы `write_router.py` / `write_parsing.py`.
  - Контейнер `web` переведён на непривилегированного пользователя `appuser` (`UID/GID 1000`); в `.dockerignore` добавлены `*.db`, `backups/`, `artifacts/`, `.wwebjs_auth/`, `Tatyana/`, `docs/`.
* **Тесты (`tests/test_phase2_cleanup.py`)**: общий предполётный прогон `344 passed`.

## [4.48.0] — 2026-11-24
### ⚖️ Завершение Фазы 3: 152-ФЗ и наблюдаемость
* **Маскирование ПДн в логах (`core/pii_guard.py`, `main.py`, `api/telegram.py`, `api/maxbot.py`, `api/whatsapp.py`, `api/telephony.py`)**:
  - Добавлен `PIIRedactionFilter(logging.Filter)` и `redact_dict_pii`; фильтр подключён к root-логгеру.
  - Из логов вебхуков убраны сырые payload и тексты сообщений (оставлены только технические идентификаторы).
* **Сквозное маскирование в Arize Phoenix / OpenTelemetry (`metrics.py`, `api/chat.py`)**:
  - Добавлен `PIIRedactionSpanProcessor` и редакция `session.id`, `input.value`, `output.value` и `metadata` перед отправкой в OTel/Phoenix.
* **Журнал доступа к ПДн (`core/db/base.py`, `core/db/repositories/audit.py`, `core/audit.py`, `api/admin.py`, `api/auth.py`, `api/crm.py`, `api/reactivation.py`, `api/kb.py`, `api/models.py`)**:
  - Создана таблица `audit_logs` и репозиторий `AuditRepository`; фиксируются логины, просмотры/поиск/импорт/обновление/удаление/обезличивание карточек клиентов, просмотр и отправка сообщений в чате, экспорт, правка промптов/KB и смена конфига моделей.
  - Добавлен эндпоинт `GET /api/admin/audit-logs` (только для `admin`).
* **Ретеншн и обезличивание ПДн по 152-ФЗ (`services/retention_service.py`, `core/db/repositories/clients.py`, `api/crm.py`, `api/admin.py`)**:
  - Добавлено обезличивание клиента `POST /api/clients/{client_id}/anonymize` с очисткой связанных ПДн и переписок.
  - Запущен суточный цикл `retention_loop` (`DATA_RETENTION_DAYS=180`, аудит — `365`) и ручной запуск `POST /api/admin/retention/run` (только для `admin`).
* **Безопасная обработка ошибок (`core/errors.py`, `main.py`, `api/*.py`)**:
  - Убрана утечка сырых `str(e)` из 500-ответов API; внедрён `safe_internal_error` с уникальным `error_id` и глобальный обработчик исключений.
* **Тесты (`tests/test_phase3_observability_152fz.py`)**: 7 тестов Фазы 3; общий прогон `341 passed`.

## [4.47.0] — 2026-11-24
### 🛡️ Завершение Фазы 1 (Security Sprint): подписи вебхуков, изоляция веб-чата и hardening продакшена
* **Подписи входящих вебхуков (`api/dependencies.py`, `api/telegram.py`, `api/whatsapp.py`, `api/max_personal.py`, `api/maxbot.py`, `api/telephony.py`, `whatsapp_bridge/index.js`, `max_bridge/server.py`)**:
  - Проверка `X-Telegram-Bot-Api-Secret-Token` для Telegram, `X-Bridge-Token` для WhatsApp и MAX Personal мостов, `X-Max-Bot-Api-Secret` для MaxBot, токена для телефонии; fail-closed (`503`) в `production` при не заданном секрете.
  - Удалены устаревшие фоновые эндпоинты `*_bg`.
* **Secure-by-default и whitelist тенантов (`main.py`, `core/tenant.py`, `core/security.py`, `core/db/base.py`, `Dockerfile`)**:
  - Обязательная зависимость авторизации на закрытых роутерах (`verify_crm_auth` / `verify_admin_key`), закрытие `/strategy` общей авторизацией CRM.
  - Блокировка произвольных `.db` путей и неизвестных `business_type` (HTTP 400 / `InvalidTenantError`).
  - Удалён фолбэк на plaintext-пароли и безусловный авто-сид администратора; включены `--proxy-headers --forwarded-allow-ips=127.0.0.1`, `Secure` cookie и отключение `/docs`, `/redoc`, `/openapi.json` в `production`.
* **Закрытие P1-3 в веб-чате (`api/chat.py`, `core/security.py`, `core/schemas.py`, `static/script.js`)**:
  - Серверная выдача и HMAC-проверка подписанных токенов веб-сессии с префиксом `web_` и привязкой к `business_type` (`403` при подмене на чужой `session_id` вроде `whatsapp_...`/`tg_...` или кросс-тенант).
  - Изоляция по тенантному `get_store(resolve_business_type(...))`, ограничение длины сообщения (`max_length=4000`) и rate limit (`20` req / `60` sec -> `429`) на `/api/chat` и `/api/reset`.
* **Регрессионные contract-тесты (`tests/test_phase1_security.py`)**: 16 security-тестов Фазы 1 (включая обход `app.routes`).

## [4.46.0] — 2026-11-24
### 🔒 Ликвидация P0 Security-рисков (Фаза 0), Edge Cases Hardening и Изоляция тестовых баз
* **Ликвидация критических рисков безопасности P0 (Фаза 0) (`api/auth.py`, `api/dependencies.py`, `api/feedback.py`, `api/rsi.py`, `api/models.py`, `api/whatsapp.py`, `api/telegram.py`, `docker-compose.yml`, `deploy/deploy_ru_vps.ps1`, `tests/test_phase0_security.py`)**:
  - **Закрытие публичной регистрации (`api/auth.py`, `api/dependencies.py`)**: эндпоинт `POST /api/auth/register` закрыт от неавторизованных пользователей и требует валидный секретный ключ `X-Admin-API-Key` (401 при отсутствии или неверном ключе).
  - **Обязательная аутентификация чувствительных API**: все эндпоинты обратной связи (`/api/feedback`), базы few-shot примеров (`/api/few-shot`), метрик качества (`/api/quality/*`), рекурсивного самообучения (`/api/rsi/*`), управления языковыми моделями (`/api/models/*`), а также веб-интерфейсы и команды WhatsApp (`/whatsapp/qr`, `/api/whatsapp/qr`, перезапуск моста, сброс сессии, запрос кода) и ручные паузы ИИ (`/api/whatsapp/pause/...`, `/api/telegram/.../pause/...`) защищены сессионной авторизацией (401 для анонимов).
  - **Строгая межтенантная изоляция и RBAC**: пользователи без прав администратора жестко ограничены своим `business_type`; подмена тенанта через параметр `?business_type=...` в запросах блокируется (запрос принудительно перенаправляется на тенант из сессии пользователя); изменение конфигурации моделей доступно исключительно супер-администратору (403 Forbidden).
  - **Сетевой харденинг инфраструктуры Docker**: сервисы мостов `whatsapp-bridge` и `max-bridge-test` полностью лишены внешних портов (доступны только во внутренней Docker-сети `app-network`); все опубликованные порты хоста (`web`, `uptime-kuma`, `phoenix`) привязаны строго к локальной петле `127.0.0.1`.
  - **Защита Arize Phoenix**: включена аутентификация в телеметрии Phoenix (`PHOENIX_ENABLE_AUTH=true`) с безопасной генерацией `PHOENIX_SECRET`.
  - **Безопасный пайплайн деплоя (`deploy/deploy_ru_vps.ps1`)**: обязательный бэкап баз перед развертыванием через `deploy/backup.sh`, защита боевых `.db` и `.env` от случайной перезаписи, очистка осиротевших контейнеров (`--remove-orphans`).
  - **Набор контрактных security-тестов (`tests/test_phase0_security.py`)**: автоматизированная верификация закрытия регистрации, изоляции тенантов, сетевой привязки портов и обязательной аутентификации.
* **Устранение хардкодов расписания из системных промптов (`prompts/gladkaya.md`, `services/dialog_engine.py`)**:
  - Полное удаление устаревших захардкоженных дат и слотов (например, «четверг 21 ноября») из системного промпта Киры.
  - Динамическая генерация блока расписания и рабочих окон на основе текущей даты МСК (`get_msk_now()`) и актуальных слотов из CRM/YClients.
* **Надёжный парсинг дат и временных интервалов (`core/utils.py`, `core/llm/parsing.py`, `services/slots_service.py`)**:
  - Поддержка относительных дат («послезавтра», «через N дней/недель», «в этот четверг», «в следующий понедельник»).
  - Корректная обработка перехода через Новый Год и смещения календарных годов.
  - Унифицированный парсинг времени (`extract_normalized_time`) с защитой от ложного распознавания дат формата `ДД.ММ` (например, `12.11` не спутается с `12:00`).
* **Скользящий 7-дневный горизонт расписания для локальной CRM (`services/slots_service.py`, `services/crm_service.py`)**:
  - Генерация динамических окон доступности на скользящие 7 дней вперёд от текущей даты вместо статичного календаря.
  - Исключение прошедших слотов на сегодняшний день и слотов выходных дней мастера.
* **Безопасное управление бронированиями и защита от коллизий (`services/order_service.py`, `core/tools.py`)**:
  - Строгая изоляция отмены: отмена заявки теперь проверяет привязку к клиенту и не затрагивает чужие активные брони или завершённые визиты (`completed`).
  - Умная классификация услуг: доставка/покупка косметики («доставка крема») регистрируется как заказ товара и больше не блокирует процедурные слоты мастеров в кабинете.
* **Изоляция тестовой среды и автоматическая песочница БД (`tests/conftest.py`, `tests/test_edge_cases_hardening.py`)**:
  - Реализован фикстурный механизм изолированных тестовых БД через переменную окружения `AI_ADMIN_TEST_DB_DIR`.
  - Тестовые прогоны больше не перезаписывают и не загрязняют локальные продуктовые базы (`crm.db`, `gladkaya.db`).
* **Экстремальная оптимизация телеметрии и тестового прогона (`metrics.py`)**:
  - Внедрён быстрый неблокирующий TCP-чек локального OTel-коллектора Phoenix перед инициализацией трейсера.
  - Переход на асинхронный `BatchSpanProcessor`: исключены 10-секундные сетевые таймауты при выключенном Phoenix.
  - Время полного прогона verify сокращено с 65 минут до 1 минуты 45 секунд.

## [4.45.0] — 2026-11-23
### 📦 v4.45.0 Release

* **Version bump and GitHub release**: Initial release tag v4.45.0

## [4.44.0] — 2026-11-20
### 🇷🇺 Локализация инфраструктуры по 152-ФЗ, Мульти-тенантность и Бесшовная миграция WhatsApp
* **100% соответствие 152-ФЗ РФ (Локализация персональных данных) (`deploy/crm-nginx-ru.conf`, `deploy/deploy_ru_vps.ps1`, `core/pii_guard.py`, `tests/test_pii_guard.py`)**:
  - Полная миграция продуктовой инфраструктуры на выделенный российский VPS (`185.149.147.251`) в юрисдикции РФ.
  - Физическая локализация всех 5 баз данных SQLite (`crm.db`, `gladkaya.db`, `forma.db`, `it_school.db`, `test.db`) и клиентских медиа-хранилищ.
  - Реализован модуль `core/pii_guard.py` (PII Data Guard) для автоматического маскирования персональных данных (ФИО, номера телефонов, адреса) перед отправкой во внешние языковые модели (DeepSeek).
  - Настройка отказоустойчивой архитектуры Nginx со `stream` SSL-preread на порту 443 и автоматическим выпуском Let's Encrypt SSL-сертификатов на домене `https://aidaplatform.ru`.
* **Динамическая мульти-тенантная оферта и Политика ПДн (`templates/legal.html`, `main.py`, `LEGAL_OFFER_AND_PRIVACY_POLICY.md`)**:
  - Реализована динамическая юридическая страница `/legal/{tenant_slug}` с гибкой адаптацией под каждого филиала/мастера.
  - Четкое законодательное разделение ролей: Партнёр/Салон — *Оператор персональных данных* (ст. 3 п. 2 152-ФЗ), Платформа AIDA — *Обработчик по поручению* (ч. 3 ст. 6 152-ФЗ, Самозанятый Аньянов В.С., ИНН 614317153888, 422-ФЗ).
  - Защита персональных данных заказчиков: опциональное скрытие личного ИНН заказчика на публичных страницах по требованию.
  - Публикация условий отписки от рассылок («СТОП» / «ОТПИСАТЬСЯ») по 38-ФЗ «О рекламе».
* **Бесшовный перенос WhatsApp Web Bridge и обход блокировок Meta (`whatsapp_bridge/index.js`, `docker-compose.yml`, `core/doctor.py`)**:
  - Бесшовный перенос активной сессии WhatsApp Web Татьяны Гладкой из Турции в Россию без повторного сканирования QR-кода.
  - Интеграция параметра `--proxy-server` для Chromium через переменную `WHATSAPP_PROXY`: безопасный обход блокировок Meta WebSocket со стороны ТСПУ/РКН на российских IP через локальный зашифрованный туннель.
  - Увеличен `protocolTimeout: 120000` в Puppeteer для стабильной инициализации объемных IndexedDB сессий.
* **Универсальная мульти-тенантность и мост MAX Messenger (`config/tenants.yaml`, `scripts/create_tenant.py`, `max_bridge/`, `services/max_personal_service.py`, `api/max_personal.py`, `tests/test_universal_multitenancy.py`)**:
  - Архитектура конфигурирования тенантов `config/tenants.yaml` и CLI-утилита `scripts/create_tenant.py` для мгновенного развертывания новых изолированных филиалов.
  - Поддержка личного кабинета MAX Messenger (`max_bridge/`) с изоляцией сессий по тенантам.
* **System Doctor 2.0 & Quality Gates (`core/doctor.py`)**:
  - 100.0% индекс здоровья системы: расширены проверки доступности Telegram Bot API и Meta через прокси-туннель.
  - Валидация WAL-режима и целостности всех баз данных при каждом деплое.

## [4.43.0] — 2026-11-18
### 📱 Мобильная адаптация CRM, устранение GPU-лагов и Reasoning Leak Guard
* **Мобильная адаптация CRM и устранение GPU-задержек отрисовки (`static/css/crm_base.css`, `static/css/crm_reactivator.css`, `static/css/crm_kb.css`, `static/css/crm.css`, `templates/crm/layout.html`, `deploy/deploy_vps.ps1`)**:
  - Переход от `@import` к прямому версионированному подключению таблиц стилей (`crm_base.css?v=4.35.4`, `crm_reactivator.css?v=4.35.4`, `crm_kb.css?v=4.35.4`) для мгновенной инвалидации кэша в мобильных браузерах.
  - Отключение тяжёлых `backdrop-filter: blur(...)`, полноразмерного `radial-gradient` на `body` и `transition` на карточках (`.stat-card`, `.booking-card`, `.bookings-list-container`, `.calendar-container`, `.campaign-panel`, `.reactivator-clients-card`, `.chat-panel`) на экранах `<= 1024px`, что устранило пропуск отрисовки карточек и задержки при скролле.
  - Выделение собственного аппаратного слоя (`transform: translate3d(0, 0, 0)`, `backface-visibility: hidden`, `will-change: transform`) для липкой шапки `.main-top-bar` и перенос `overflow-x: hidden` на `.crm-content-container`.
  - Добавление `visibility: hidden` для неактивных полноэкранных модальных оверлеев (`.modal-overlay`, `.login-modal-overlay`) и устранение графического артефакта (`backdrop-filter` + `transform`) поверх окна входа при открытии экранной клавиатуры на Android.
  - Мобильная адаптация вкладок `.sub-tabs` (`flex-wrap: wrap`), поля поиска `.search-box` и сеток `.bookings-grid` / `.kb-regulations-grid` (`minmax(min(..., 100%), 1fr)`).
* **Защита от утечек внутренних рассуждений LLM (Reasoning Leak Guard) и точность ответов (`core/adk_callbacks.py`, `core/adk_reflexion.py`, `services/dialog_engine.py`, `prompts/gladkaya.md`, `knowledge_base/gladkaya/*`, `tests/test_reasoning_leak.py`, `tests/test_yellow_peel_and_client_replies.py`)**:
  - Усилена фильтрация служебных рассуждений/черновиков модели и мета-комментариев в `core/adk_callbacks.py` и `services/dialog_engine.py`.
  - Актуализированы регламенты базы знаний и промпта Татьяны Гладкой (пилинг Джесснера, жёлтый пилинг, консультация по домашнему уходу).
* **Стабильность сессий WhatsApp Bridge и UX подключения (`whatsapp_bridge/index.js`, `services/whatsapp_service.py`, `static/js/crm/whatsapp_modal.js`, `static/whatsapp_qr.html`, `templates/crm/modals/system_modals.html`)**:
  - Улучшена диагностика состояния WhatsApp-сессии и отображение статуса в модальном окне CRM.

## [4.42.0] — 2026-11-15
### 📊 Реальный ROI с учётом маржинальности и точное ценообразование услуг
* **Раздел «Маржинальность (%)» в аналитике «Экономика и ROI» (`api/crm.py`, `templates/crm/sections/analytics.html`, `templates/crm/layout.html`, `static/js/crm/analytics.js`)**:
  - В шапку вкладки «Экономика и ROI» добавлено поле **«Маржинальность (%)»** (`0–100%`) с сохранением выбранного значения в `localStorage`.
  - Реализован пересчёт в реальном времени и на уровне `/api/analytics/roi` (`margin_percent`):
    - Валовая прибыль = `Выручка × (Маржинальность / 100)`;
    - Чистая прибыль = `Валовая прибыль − Затраты сервиса`;
    - Реальный ROI = `(Чистая прибыль / Затраты сервиса) × 100%`.
  - Обновлён экспорт отчёта («Скопировать отчёт»): при маржинальности `< 100%` в отчёте отображаются маржинальность, валовая прибыль, чистая прибыль и реальный ROI.
  - Обновлён cache-busting скрипта аналитики (`analytics.js?v=4.38.1`).
* **Точное ценообразование услуг из БД и для жёлтого пилинга (`core/utils.py`, `prompts/gladkaya.md`, `tests/test_service_pricing_and_roi.py`)**:
  - Функция `estimate_service_price()` теперь приоритетно подтягивает актуальную цену из таблицы `services` выбранного `business_type`.
  - В резервных правилах ретиноевый (жёлтый) пилинг (`желт` / `жёлт` / `ретино` / `retinol`) выделен с ценой **4 500 ₽** отдельно от базовых пилингов (`3 500 ₽`).
  - В промпте `prompts/gladkaya.md` (шаг `3А`) уточнено требование называть точную цену выбранной услуги из прайс-листа вместо «от 3 500 ₽».
* **Синхронизация воронки при удалении записей (`core/db/repositories/bookings.py`)**:
  - Добавлен метод `_cleanup_journey_confirmations()`, который очищает `BOOKING_CONFIRMED` в `journey_events` при удалении всех активных броней клиента.

## [4.41.0] — 2026-11-13
### 🛡️ Стоп-лист рассылок, защита от коллизии тёзок и контроль актуальности слотов
* **Автоматический стоп-лист и мгновенная отписка (`services/campaign_manager.py`, `services/dialog_engine.py`, `api/whatsapp.py`, `tests/test_opt_out_stop_list.py`)**:
  - Реализованы функции `is_opt_out_message()`, `is_client_opted_out()` и `mark_client_opted_out()` для распознавания запросов на отписку («стоп», «stop», «отпишите меня», «не пишите мне» и др.).
  - При получении стоп-слова `DialogEngine` мгновенно фиксирует тег `[стоп]` в заметках карточки клиента, выставляет `unsubscribed=True` и `ai_paused=True` в сессии, отправляет корректное прощальное сообщение (`status="opted_out"`) и не сбрасывает паузу в `api/whatsapp.py`.
  - Внедрена сквозная проверка стоп-листа и `ai_paused` при массовых рассылках реактивации (`_run_campaign_thread`, `_filter_campaign_clients`), автонапоминаниях о визитах (`services/reminder_service.py`) и напоминаниях о косметике (`services/cosmetic_reminder_service.py`).
  - Расширен список исключённых тестовых/заглушечных номеров в `DUMMY_PHONE_EXACT` (`core/phone_utils.py`) и добавлена очистка выбранных контактов при смене фильтра в интерфейсе реактиватора (`static/js/crm/reactivator.js`).
* **Защита от телефонной коллизии тёзок (`services/order_service.py`, `tests/test_resolve_real_phone_collision.py`)**:
  - Переработана логика `resolve_real_phone()`: строгий приоритет `sender_phone` и `chat_id` с номером WhatsApp, затем `order_phone`.
  - Устранён риск подстановки чужого телефона по одиночному имени (например, «Любовь») при наличии нескольких тёзок в базе или сессиях — автоподстановка выполняется только при однозначном совпадении либо полном ФИО.
* **Фильтрация прошедших слотов и защита от записи в прошлое (`core/utils.py`, `services/slots_service.py`, `services/chat_service.py`, `services/dialog_engine.py`, `tests/test_past_slots_guard.py`)**:
  - На текущую дату автоматически отфильтровываются уже прошедшие временные слоты, а бронь на прошедшее время или дату блокируется на уровне валидации.
* **Надёжность и диагностика WhatsApp Bridge (`services/whatsapp_service.py`)**:
  - Увеличен таймаут отправки сообщений (`async_send_whatsapp_message`, `send_whatsapp_message`) с 4–6 сек до 20 сек для стабильной доставки при нагрузке.
  - Обновлена функция `notify_undelivered_whatsapp_message()`: перед отправкой алерта проверяется реальный статус моста (`get_whatsapp_bridge_status`). Если сессия активна (`READY` / `AUTHENTICATED`), отправляется точная причина ошибки и ссылка на диалог в CRM вместо ложного требования повторного сканирования QR-кода.
* **Культура диалога и карточки клиентов (`prompts/gladkaya.md`, `prompts/forma.md`, `core/db/store.py`)**:
  - В системные промпты Татьяны Гладкой и салона «Форма» добавлен строгий запрет на фамильярное приветствие/реакцию «Здорово» и закреплены эталонные вежливые формулировки.
  - Метод `SQLiteStore.update_client()` расширен поддержкой обновления полей `skin_profile`, `home_care`, `birth_date`, `notes`, `photos_json`.
* **Операционная инфраструктура и стратегия (`main.py`, `templates/strategy.html`, `deploy/auto-disk-cleanup.sh`)**:
  - Добавлен закрытый PIN-кодом (`STRATEGY_PIN`, с защитой от индексации `X-Robots-Tag: noindex, nofollow, noarchive`) дашборд стратегии `/strategy`.
  - Добавлен скрипт `deploy/auto-disk-cleanup.sh` для автоматической очистки логов (`journalctl`, `/var/log/btmp`), кэша Docker (`builder`/`image prune`), временных файлов и кэшей `apt`/`npm`/`pip` при заполнении диска от 80%.

## [4.40.0] — 2026-11-03
### 📱 Мульти-инстанс WhatsApp: независимая работа номеров Гладкой и Потаповой («Форма»)
* **Архитектура изолированных WhatsApp Bridge (`docker-compose.yml`, `whatsapp_bridge/index.js`)**:
  - Реализован запуск двух независимых экземпляров WhatsApp Web Bridge в Docker:
    1. `whatsapp-bridge` (`whatsapp-auth-data`, порт 3001) — сессия Татьяны Гладкой.
    2. `whatsapp-bridge-forma` (`whatsapp-auth-forma`, порт 3003) — сессия Ольги Потаповой (Салон «Форма»).
  - Каждый мост имеет собственное изолированное хранилище сессии и привязки устройств (`.wwebjs_auth`). Привязка номера Потаповой (`79281518795`) больше не затрагивает и не сбрасывает сессию Гладкой (`7989...`).
  - В `whatsapp_bridge/index.js` поддержано сохранение параметров query string при пересылке вебхуков в FastAPI.
* **Маршрутизация вебхуков и динамический выбор БД (`api/whatsapp.py`, `services/whatsapp_service.py`)**:
  - Созданы изолированные вебхук-эндпоинты `/api/whatsapp/{business_type}/webhook` (`gladkaya`, `forma`), а также сохранена полная обратная совместимость со стандартным `/api/whatsapp/webhook`.
  - Все входящие и исходящие сообщения тенанта `forma` автоматически сохраняются в базу данных `forma.db`, а для `gladkaya` — в `gladkaya.db`.
  - В `process_whatsapp_media_message` и `whatsapp_webhook_inner` хранилище `store` теперь резолвится динамически через `get_store(business_type)`.
  - Watchdog-сервис `whatsapp_session_monitor_loop` опрашивает и контролирует обе сессии одновременно.
* **Интерфейс сканирования QR-кода и CRM (`static/whatsapp_qr.html`, `static/js/crm/whatsapp_modal.js`)**:
  - На страницу `/whatsapp/qr` добавлен удобный переключатель тенантов: «Гладкая» / «Потапова («Форма»)», с прямой поддержкой ссылки `/whatsapp/qr?tenant=forma`.
  - В модальном окне CRM статус и QR-код автоматически загружаются для тенанта авторизованного мастера (`window.currentUser.business_type`).
* **Тестирование (`tests/test_whatsapp_multitenant.py`)**:
  - Добавлен комплексный набор модульных тестов, подтверждающий разделение шлюзов, изолированные вебхуки и смену тенантов.

## [4.39.0] — 2026-09-21
### 🌐 Официальный домен платформы `aida-platform.ru` и инфраструктура SSL
* **Основной домен и зеркало (`aida-platform.ru`, `aidaplatform.ru`)**:
  - Полный переход платформы с технического адреса на брендовый домен `aida-platform.ru` и зеркало `aidaplatform.ru`.
  - Выпущены и подключены официальные SSL-сертификаты Let's Encrypt для безопасной работы по HTTPS с автоматическим перенаправлением с HTTP.
  - Обновлена конфигурация Nginx (`deploy/crm-nginx.conf`) для бесшовной многодоменной маршрутизации.
  - Обновлен скрипт деплоя `deploy/deploy_vps.ps1` с автоматическим таргетингом на `aida-platform.ru`.

### 📜 Правовая архитектура 152-ФЗ и 38-ФЗ (Multi-Tenant SaaS Platform)
* **Публичная Оферта и Политика обработки данных (`LEGAL_OFFER_AND_PRIVACY_POLICY.md`)**:
  - Комплексный юридический документ, учитывающий требования 152-ФЗ («О персональных данных»), 38-ФЗ («О рекламе») и ст. 435, 437 ГК РФ.
  - Трехзвенная модель ответственности (Multi-Tenant B2B2C): Специалист/Клиника — *Оператор ПДн*, Платформа AIDA — *Обработчик данных по поручению*.
  - Уведомление об использовании искусственного интеллекта (LLM, Vision, Whisper STT) и регламент консультационного характера рекомендаций.
* **Веб-страница и публичные эндпоинты (`static/legal.html`, `main.py`)**:
  - Стилизованная адаптивная страница оферты и политики обработки данных.
  - В `main.py` зарегистрированы прямые публичные маршруты `/legal`, `/privacy` и `/offer`.

### 💬 Автоматический 152-ФЗ акцепт Кирой в WhatsApp
* **Системные инструкции ИИ-ассистента (`prompts/gladkaya.md`)**:
  - В сценарий подтверждения визита (ШАГ 6А) внедрена инструкция автоматического добавления юридической сноски: `📄 Условия записи: https://aida-platform.ru/legal`.
  - Органичный акцепт условий сервиса без навязчивого спама и необходимости бизнес-профиля WhatsApp.

## [4.38.0] — 2026-09-21

### 🎯 Умное определение имени клиента с поддержкой падежей и произвольного порядка слов
* **Модули извлечения и нормализации ФИО (`core/fio_utils.py` и `static/js/crm/fio_utils.js`)**:
  - Реализована функция нормализации падежей `normalize_to_nominative()`: приводит имена из родительного, дательного, винительного и творительного падежей в каноническую форму именительного падежа (например, «Татьяны» / «Татьяне» / «Татьяну» / «Татьяной» ➔ «Татьяна», «Сергея» / «Сергею» / «Сергеем» ➔ «Сергей», «Любви» ➔ «Любовь»).
  - Расширен словарь имён `COMMON_FIRST_NAMES` (более 300 канонических, уменьшительно-ласкательных и восточных имён).
  - Устранена ложная классификация имён на `-ина` (Дарина, Регина, Сабина, Полина, Марина) как фамилий: `is_surname()` проверяет `normalize_to_nominative(w) is None`, гарантируя приоритет имён над фамильными суффиксами.
  - Поддержка произвольного порядка слов («Фамилия Имя» или «Имя Фамилия») и нетипичных фамилий без стандартных суффиксов (Гончар, Коваль, Шевченко).
  - Очистка от CRM-пометок, телефонов, скобок и расширенного списка стоп-слов `STOP_NAME_WORDS` (предлоги, CRM-сущности: «лид», «звонок», «чистка», «уход»...).
* **Синхронизация интерфейса рассылок и клиентских карточек**:
  - Обновлены `static/js/crm/reactivator_chat.js`, `static/js/crm/reactivator.js`, `static/js/crm/calendar.js`, `static/js/reactivator_standalone.js` — во всех сценариях генерации и предпросмотра черновиков вызывается `extractFirstName` с нормализацией падежей.
  - Подключен модуль `fio_utils.js?v=4.38.0` в `templates/crm/layout.html`, `static/index.html` и `static/final_index.html`.
  - Чекбокс «По имени» (`broadcast-opt-name`) учитывается при генерации превью и при отправке рассылки.
* **Бэкенд рассылок и API**:
  - `generate_personalized_message_salon()` принимает `include_name: bool = True` (при `False` — вежливое обезличенное приветствие).
  - `start_reactivation_drafts()` и `get_reactivation_clients_list()` возвращают поле `first_name`.
  - `campaign_manager.py`: все клиенты (из БД и CSV) получают нормализованное поле `first_name`.
  - Pydantic-модели `StartReactivationRequest` и `LaunchCampaignRequest` в `api/reactivation.py` поддерживают параметр `include_name`.
* **Автотесты (`tests/test_fio_utils.py`)**:
  - Полноценный набор тестов: проверки падежей, перестановок «Имя Фамилия» vs «Фамилия Имя», имен на `-ина`, фильтрации CRM-пометок и флага `include_name=False`.

### 🧘‍♂️ Архитектурный Дзен и Zanshin Resilience (Защита от каскадных сбоев)
* **Автоматы защиты Circuit Breaker (`core/circuit_breaker.py`)**:
  - Реализация паттерна Circuit Breaker с состояниями `CLOSED`, `OPEN`, `HALF_OPEN`.
  - Автоматическое изолирование сбоев внешних API (Meta WhatsApp, Telegram Bot API, DeepSeek, телефония) с таймаутом восстановления `recovery_timeout` и порогом ошибок.
  - Graceful Degradation: при временном падении внешних каналов ядро системы продолжает стабильно функционировать, не блокируя очереди и event loop.
* **Стресс-тесты отказоустойчивости (`tests/test_zanshin_resilience.py`)**:
  - Автотесты переходов состояний автомата защиты, полуоткрытого режима и изоляции сбоев.
* **Инструмент аудита и навык (`scripts/zen_audit.py`, `ZEN_ARCHITECTURE_AUDITOR_SKILL.md`)**:
  - Автоматический скрипт дзен-аудита кодовой базы по 4 канонам: Тандэн (автономия ядра), Кансо (очищение формы), Мусин (чистота потока данных), Дзансин (устойчивость духа).

### 🚚 Динамические регламенты: Бесплатная доставка от 5 000 ₽
* **Репозиторий регламентов CRM (`core/db/repositories/regulations.py`)**:
  - Добавлено и активировано системное правило категории `care`: при сумме заказа от 5 000 ₽ курьерская доставка для клиента осуществляется бесплатно за счёт клиники.
* **Системные инструкции Киры (`prompts/gladkaya.md`, `MASTER_PROMPT_GLADKAYA.md`)**:
  - Автоматическая инъекция регламента бесплатной доставки в контекст LLM и сценарий финализации заказов.
* **Интеграционные тесты (`tests/test_modular_regulations.py`)**:
  - Автотест `test_kira_free_delivery_regulation_injection`, гарантирующий наличие регламента в сгенерированном системном промпте.

### 📈 Метрики эволюции и модульная структура зависимостей
* **Сервис аналитики качества (`services/quality_trends_service.py`)**:
  - Агрегация динамики Composite Quality Gate, метрик воронки и стабильности.
* **Изоляция зависимостей FastAPI (`api/dependencies.py`)**:
  - Выделение общих зависимостей авторизации и контекста тенанта.

## [4.37.0] — 2026-09-12
### 🛡️ Инженерия устойчивости: System Doctor, Antifragile Red Team и надежный WhatsApp Bridge
* **Превентивная самодиагностика (`core/doctor.py`)**:
  - Создана утилита сквозной проверки здоровья системы (`python -m core.doctor`), проверяющая целостность всех баз SQLite (`PRAGMA integrity_check`), активность режима WAL, доступность внешних API (Meta, DeepSeek, Telegram) и отсутствие зависших lock-файлов.
  - Поддержка флагов `--strict` (для CI/CD и pre-deploy quality gate) и `--json` для автоматизированного мониторинга.
* **Стресс-сьют и хаос-инженерия (`evals/red_team_adversarial.py`)**:
  - Набор автоматических атак: adversarial prompt injections / jailbreaks (попытки выбить 99% скидку или украсть системный промпт), газолайтинг дат/времени, стресс-нагрузка SQLite в 25 параллельных потоков и фаззинг экстремального ввода.
* **Бронебойный WhatsApp Web Bridge (`whatsapp_bridge/index.js`)**:
  - Полная маскировка под официальный Windows 10 Chrome (`Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0.0.0`, `platform: Win32`, удаление признаков автоматизации Puppeteer) для исключения антибот-блокировок Meta при Multi-Device привязке.
  - Добавлен альтернативный защищенный канал сопряжения по 8-значному коду (`/request-code`).
  - Добавлены стабильные флаги Chromium (`--disable-gpu`, `--no-zygote`) и автоочистка lock-файлов при старте.
* **Автоматический барьер в деплое (`deploy/deploy_vps.ps1`)**:
  - Интеграция вызова `python -m core.doctor --strict` в Pre-Deploy Quality Gate: любая деградация базы или критический сбой конфигурации блокируют деплой до выкатки на VPS.
* **Глобальный навык Antigravity (`antifragile-red-team`)**:
  - Кодифицирован регламент «Post-Mortem into Golden Tests», обязывающий ИИ-агента фиксировать каждый решенный инцидент в виде автоматической проверки в Докторе.

## [4.36.0] — 2026-09-11
### ⚡ Масштабный рефакторинг кодовой базы: Декомпозиция файлов > 70 КБ, Модульные шаблоны Jinja2 и Юридический комплаенс
* **Декомпозиция всех файлов исходного кода > 70 КБ (0 файлов > 70 КБ в проекте)**:
  - **`core/db/repositories/cosmetics.py`** (снижение с **71.6 КБ до 15.9 КБ**, -78%): 660 строк каталога вынесены в специализированный модуль данных `cosmetics_catalog_data.py` (56.8 КБ).
  - **`static/final_index.html`** (снижение с **98.3 КБ до 19.8 КБ**, -80%): встроенные 900 строк CSS вынесены в `static/css/reactivator_standalone.css` (25.4 КБ), а 1 117 строк JS — в `static/js/reactivator_standalone.js` (55.9 КБ).
  - **`static/css/crm.css`** (снижение с **98.7 КБ до 0.1 КБ**, -99%): монолит на 3 300 строк разделен на 3 логических модуля (`crm_base.css` — 48.9 КБ, `crm_reactivator.css` — 27.7 КБ, `crm_kb.css` — 22.1 КБ) с компактным агрегатором `@import`.
  - **`static/js/crm/reactivator.js`** (снижение с **81.7 КБ до 29.5 КБ**, -64%): логика активного чата вынесена в `reactivator_chat.js` (34.0 КБ), а диагностика моста WhatsApp — в `whatsapp_modal.js` (18.6 КБ).
  - **`static/js/crm/quality.js`** (снижение с **116.4 КБ до 27.7 КБ**, -76%): графики трендов и кривые Безье вынесены в `quality_trends.js` (53.3 КБ), история RSI и бенчмарк моделей — в `quality_rsi.js` (35.6 КБ).
  - **`static/crm.html`** (снижение с **241.2 КБ до 0.35 КБ**, -99.8%): монолит переведен на модульную архитектуру Jinja2 Templates в `templates/crm/` (`layout.html` — 10.7 КБ, 9 секций — от 3 до 42 КБ, 5 модалок — от 10 до 32 КБ) с динамическим серверным рендерингом за ~1 мс.
* **Юридическая прозрачность (152-ФЗ и Публичная оферта)**:
  - Создана страница `static/legal.html` (`/legal`, `/privacy`, `/offer`) с юридическими регламентами обработки персональных данных и договором-офертой.
  - Разработан регламент `LEGAL_OFFER_AND_PRIVACY_POLICY.md`.
* **Улучшение стабильности WhatsApp Web Bridge**:
  - Создана веб-страница прямой авторизации `static/whatsapp_qr.html` (`/whatsapp/qr`).
  - Доработан детектор статусов сессий и устранены ложные сбросы подключения.
* **Тестирование и верификация (Quality Gate)**:
  - Проверено 290 файлов исходного кода: файлов > 70 КБ — **0**.
  - Успешное прохождение полного набора интеграционных тестов (`test_cosmetics_excel_import.py`, `test_cream_selection_logic.py`, `test_catalog_recommendation_rule.py`): **100% PASS (10/10)**.

## [4.35.0] — 2026-09-11
### 🏗️ Архитектурный рефакторинг: Изоляция тенантов, Неблокирующий Async I/O, Декомпозиция монолитов и чистота репозитория
* **Этап 1: Мульти-тенантность и устранение дублирования (`core/tenant.py`, `BusinessTenant`)**:
  - Создан специализированный модуль доменной изоляции `core/tenant.py`.
  - Введен типизированный перечислитель `BusinessTenant` (`gladkaya`, `forma`, `it_school`) и единые централизованные функции `resolve_business_type()`, `resolve_target_store()`, `get_tenant_config()`.
  - Полностью ликвидировано опасное дублирование и рассинхронизация логики резолва филиалов между `api/crm.py` и `api/reactivation.py`.
  - Добавлен полный набор юнит-тестов `tests/test_tenant.py` со 100% покрытием сценариев.
* **Этап 2: Защита Event Loop и Неблокирующий асинхронный I/O (`httpx.AsyncClient`)**:
  - Устранен критический антипаттерн блокировки главного потока asyncio вызовами синхронной библиотеки `requests` внутри `async def`.
  - Фоновый цикл `whatsapp_session_monitor_loop` в `services/whatsapp_service.py` переведен на неблокирующий HTTP-поллинг через `httpx.AsyncClient`.
  - Загрузка медиафайлов и отправка служебных уведомлений в `api/telegram.py`, `api/whatsapp.py` и `services/telegram_service.py` переведены на асинхронный I/O, гарантируя отсутствие задержек в обработке параллельных вебхуков.
* **Этап 3: Декомпозиция монолитного роутера реактивации (`services/reactivation_service.py`)**:
  - Выделен чистый сервисный слой `services/reactivation_service.py` (более 1 200 строк бизнес-логики вынесено из `api/reactivation.py`).
  - Перенесены функции расчета клиентского статуса, аналитики удержания/оттока, персонализации промптов рассылки и сегментации.
  - Роутер `api/reactivation.py` сокращен до роли чистого API-контроллера, сохранены 100% обратная совместимость и контракты API.
  - Добавлен тест-сьют `tests/test_reactivation_service.py`.
* **Этап 4: Гигиена структуры репозитория и скриптов (`deploy/`, валидация эндпоинтов)**:
  - Скрипты деплоя и релизов (`create_release.ps1`, `deploy_vps.ps1`, `backup.sh`) вынесены из корня проекта в профильную директорию `deploy/`.
  - Актуализированы пути в документации `GITHUB_RELEASE_SKILL.md` и `VPS_DEPLOYMENT_SKILL.md`.
  - Исправлены устаревшие эндпоинты в `scripts/performance_audit.py` (устранены ложные 404).
* **Тестирование и верификация (Quality Gate)**:
  - Запуск всех 18 комплексных бизнес-процессов (`scripts/run_business_logic_suite.py`): **100% PASS (18/18)**.
  - Успешное прохождение Quality Gate регрессионных эвалов (`evals/run_regression_evals.py`): **100% PASS (6/6)**.

## [4.34.0] — 2026-09-11
### 👁️ Мультимодальный Vision Pipeline: Распознавание флаконов косметики по фото в Telegram и WhatsApp
* **Высокоточный сервис компьютерного зрения (`services/vision_service.py`)**:
  - Реализован специализированный каскад мультимодальных моделей для анализа фотографий косметических средств: первичная обработка через сверхбыстрый и экономичный `deepseek-v4-flash-vision-exp` с автоматическим интеллектуальным фолбеком на `gpt-4o-mini`.
  - Извлечение ключевых атрибутов флакона: бренд, точное наименование, тип средства (шампунь, бальзам, крем, пилинг, сыворотка), активные компоненты и назначение.
  - Автоматическое сопоставление распознанного средства с внутренним каталогом кабинета (наличие, цена, аналог).
* **Интеграция фото в Telegram Bot (`api/telegram.py`)**:
  - Поддержка входящих сообщений с фотографиями (`message.photo` + `caption`).
  - Прямое скачивание оригинала фото максимального разрешения через Telegram Bot API.
  - Обогащение контекста диалога распознанными данными средства перед генерацией ответа Киры.
* **Полноразмерная дешифровка медиа в WhatsApp Web Bridge (`whatsapp_bridge/index.js`, `api/whatsapp.py`)**:
  - Устранена проблема подстановки низкокачественных миниатюр (3-4 КБ) из `msg._data.body`.
  - Внедрена полноценная загрузка и расшифровка оригиналов фото через внутренний дешифратор `WAWebDownloadManager.downloadAndMaybeDecrypt` и Puppeteer Blob Extraction (`mediaBlob`/`renderableUrl`).
  - Поддержка чтения подписей как из `caption`, так и из `textMessageData`.
* **Экспертный дерматологический регламент Киры по разбору фото (`prompts/gladkaya.md`)**:
  - Добавлен раздел «Сценарий: Клиент прислал фото своего средства / своей косметики».
  - Дружелюбный и экспертный протокол: Кира хвалит выбор, разбирает действие ключевых активов на коже/волосах, объясняет нюансы и при необходимости деликатно предлагает сертифицированные позиции из каталога клиники либо профессиональный подбор домашнего ухода.
* **Расширение базы косметики и тесты (`core/db/repositories/cosmetics.py`, `tests/test_vision_pipeline.py`)**:
  - Актуализирован каталог косметики до 37 сертифицированных позиций (ANGIOPHARM, Factology, Virgin Hair).
  - Созданы и успешно пройдены интеграционные тесты распознавания реальных фотографий средств и генерации диалогового ответа.
  - Полный деплой и тестирование на продуктовом VPS (`156-67-63-13.nip.io`).

## [4.33.0] — 2026-09-11
### 🎯 Интерактивные SOP (Скрипты продаж) и Модульные Регламенты с «Таблетками» Шагов в Личном Кабинете CRM
* **Пошаговый конструктор SOP (Standard Operating Procedures) в Личном кабинете (`static/crm.html`, `static/js/crm/kb.js`, `static/css/crm.css`)**:
  - Реализован визуальный интерактивный конструктор скриптов продаж и процедурных стандартов: вместо монолитного текста регламенты теперь состоят из удобных «таблеток» шагов (`Шаг 1`, `Шаг 2`, `Шаг 3`...).
  - Возможность динамически добавлять и удалять шаги в 1 клик для любых сценариев любой длины (от 2 до 8+ шагов).
  - На карточках регламентов в списке шаги визуализированы стильными плашками с фиолетовыми бейджами и читаемым описанием действий.
* **Категория «🎯 Скрипты продаж / SOP» и фильтрация**:
  - Добавлена новая категория регламентов `sop` с отдельным фильтр-чипом и динамическим счётчиком активных сценариев.
  - Умные плейсхолдеры и подсказки при создании/редактировании SOP по 4-этапной воронке AIDA (Квалификация ➔ Презентация ценности ➔ Выбор без выбора ➔ Фиксация и памятка).
* **Модульная интеграция SOP в когнитивное ядро LLM (`llm.py`)**:
  - Регламенты категории `sop` автоматически группируются в специальный раздел системного промпта с наивысшим приоритетом (`OVERRIDE`):
    `### 🎯 ПОШАГОВЫЕ СТАНДАРТЫ И SOP ДОВЕДЕНИЯ ДО ЗАПИСИ (ИЗ ЛК)`.
  - Модель неукоснительно следует этапам заданного скрипта при распознавании намерения клиента.
* **Динамический горизонт записи (`core/utils.py`, `services/dialog_engine.py`, `services/order_service.py`)**:
  - Устранен жесткий Guardrail-лимит 45 дней. Горизонт записи теперь динамически извлекается из активного регламента CRM (поддержка «6 месяцев» → 180 дней, дат далеко в будущем).
* **Создан и активирован эталонный SOP для клиники**:
  - `SOP: Доведение до записи на пилинг` (безопасный чекап барьера кожи, презентация всесезонных составов от 3 500 ₽, предложение 2-х слотов на выбор, памятка исключения кислот).
* **Тестирование и верификация**:
  - Добавлены и успешно пройдены 5 интеграционных тестов в `tests/test_modular_regulations.py`.
  - Успешный деплой обновлений на боевой VPS (`156-67-63-13.nip.io`).

## [4.32.0] — 2026-09-10
### 🛡️ Интерактивный 1-Click Rollback и История Версий RSI в личном кабинете CRM
* **Подвкладка «Версии & 1-Click Rollback» в модуле «Маховик качества» CRM Dashboard (`static/crm.html`, `static/js/crm/quality.js`)**:
  - Реализован удобный интерфейс управления версиями промпта непосредственно для владельца бизнеса и мастера-наставника без необходимости работы в SSH-консоли сервера.
  - Динамический счетчик версий в заголовке вкладки (`#q-subtab-rsi-count`) с автоматическим обновлением при смене филиала/бизнеса.
* **Таблица истории оптимизаций и экзаменов допуска (Quality Gate)**:
  - Детализация по каждой итерации: порядковый номер (#), дата/время, статус (`Активна`, `Откачена`, `Отклонена`, `Тест (Dry-run)`).
  - Наглядное отображение динамики скора экзамена допуска (например: $92\% \to 96\%$) и контроль отсутствия регрессий (`Регрессий: 0`).
  - Отображение сформулированной гипотезы самообучения и сводки внесенного правила (*Mutation Summary*).
* **Кнопка мгновенного отката («⏪ 1-Click Rollback»)**:
  - Напротив активной версии промпта размещена заметная кнопка отката с подтверждением действия.
  - По клику отправляется запрос `POST /api/rsi/rollback/{iteration_id}`, рабочий промпт мгновенно атомарно перезаписывается из архива (`prompts/history/`), а статус в БД переводится в `rolled_back`.
  - Всплывающее уведомление подтверждает успешный откат к стабильной версии за доли секунды.
* **Интерактивное модальное окно просмотра diff изменений (`#rsiDiffModal`)**:
  - Кнопка «Посмотреть diff изменений» открывает модальное окно с подсветкой синтаксиса унифицированного diff: зеленые строки добавления (`+`), красные строки удаления (`-`) и голубые мета-теги (`@@`).
  - При отсутствии полного diff для тестовых итераций отображается структурированная карточка правила и гипотезы.
  - Корректная плавная анимация через класс `.active` и закрытие по клику на оверлей, крестик или кнопку «Закрыть».
* **Верификация и релиз**:
  - Успешный прогон 17 юнит-тестов (RSI Pipeline + Quality Flywheel) с результатом 100% PASS.
  - Полный деплой обновлений на продуктовый VPS (`156-67-63-13.nip.io`) с пересборкой Docker-контейнеров.

## [4.31.0] — 2026-09-09
### 🎓 Интерактивный онбординг Киры, редизайн навигации CRM (Sidebar & Top Bar) и официальный лендинг AIDA
* **Интерактивный онбординг Киры (`/onboarding`, `/framework`, `static/onboarding.html`, `ONBOARDING_FRAMEWORK.md`)**:
  - Реализован интерактивный веб-интерфейс методологии онбординга: Кира позиционируется как заботливый цифровой стажёр, проходящий путь от ученика до доверенного бизнес-партнера клиники.
  - 4 этапа онбординга с четкими зонами ответственности и критериями допуска:
    1. *Этап 01: Знакомство и ДНК клиники (15 мин)* — загрузка регламентов, прайса косметики и правил стерилизации.
    2. *Этап 02: Закрытый симулятор диалогов (Песочница)* — тренировка на каверзных вопросах, возражениях и нестандартных жалобах без риска для реальных клиентов.
    3. *Этап 03: Практика под защитой Quality Gate (бета-тест на 10 гостях)* — автоматический мониторинг 3 столпов качества (≥ 85%) и мгновенный перевод на мастера (Handover) при медицинских рисках.
    4. *Этап 04: Выход в полный прод 24/7 и автономия* — мгновенная реакция по воронке AIDA, возврат 25–35% спящей базы и ночной цикл рекурсивного самообучения (RSI).
  - 4 нерушимых правила наставника: «Не бояться ломать», «Принцип одного исправления», «Право на звонок наставнику», «Гарантия отката (1-Click Rollback)».
  - Доступ к интерактивному онбордингу через модальное окно и быструю навигацию из Личного Кабинета CRM.
* **Редизайн навигации CRM: Адаптивный Collapsible Sidebar & Enterprise Top Bar**:
  - Полный переход от перегруженных горизонтальных табов к эргономичному боковому меню (`.crm-sidebar`) с логической группировкой модулей (Операционка, Автоматизация, Аналитика и ИИ, Настройки).
  - Интерактивный Top Bar: динамическое отображение названия и описания активного модуля (`#topBarTitle`, `#topBarSubtitle`) с индикаторами онлайн-статуса и быстрыми действиями.
  - Адаптивный мобильный Drawer с фоновым затемнением (Backdrop) и плавным открытием/закрытием.
  - Поддержка прямой глубокой навигации по URL Hash (`#bookings`, `#catalog`, `#clients`, `#quality`, `#kb`, etc.).
* **Встроенный модуль «База Знаний & Регламенты» в CRM Dashboard (`#kb`)**:
  - Полноценная вкладка в личном кабинете для просмотра и редактирования регламентов клиники, прайса процедур и составов домашнего ухода.
  - Встроенный интерактивный RAG-поиск и симулятор диалогов для моментальной калибровки знаний Киры прямо из CRM.
* **Официальный лендинг платформы AIDA (`/`, `/aida`, `static/aida.html`)**:
  - Презентация возможностей платформы AIDA (AI Dynamic Administrator): ценностное предложение, воронка AIDA, 4 уровня RSI, безопасность и интеграции.
  - Роут `/` и `/aida` в FastAPI с отдачей актуального лендинга.
  - Обновление системного промпта Киры: интеграция Brand DNA и Когнитивного компаса AIDA.

## [4.30.0] — 2026-09-09
### 💎 AIDA (AI Dynamic Administrator) & 🧬 Recursive Self-Improvement (RSI)
* **Ребрендинг платформы — AIDA (AI Dynamic Administrator)**:
  - Платформа официально получила имя **AIDA** — флагманская экосистема автономного клиентского сервиса на базе Google ADK и рекурсивного самообучения.
  - Внедрена модель дуэта: корпоративная платформа **AIDA** управляет и обучает цифрового администратора клиники — заботливую **Киру** (*Kira powered by AIDA*), реализующую воронку продаж AIDA (*Attention ➔ Interest ➔ Desire ➔ Action*).
* **Замкнутый цикл автономного самосовершенствования агента (RSI)**:
* **Архитектура 4 уровней самосовершенствования**:
  - **Уровень 1: Runtime Self-Reflexion & Cognitive Critic (`core/adk_reflexion.py`)**:
    - Оценка черновика ответа модели «на лету» перед отправкой клиенту через класс `CognitiveCritic`.
    - Проверка медицинской/косметологической безопасности (защита барьера кожи от пилингов при ожогах и сухости), заземление цен и автоматическое добавление Call-to-Action (CTA).
    - Интеграция в цикл мышления `core/adk_runtime.py`.
  - **Уровень 2: Auto-Curation Few-Shot базы (`services/few_shot_curator.py`)**:
    - Алгоритмическая гигиена динамических обучающих примеров (Jaccard token similarity).
    - Автоматическая дедупликация и разрешение смысловых конфликтов (устаревшие цены и регламенты архивируются в пользу свежих эталонов).
  - **Уровень 3: Macro-RSI Meta-Optimizer (`core/rsi_optimizer.py`)**:
    - Автономный цикл: сбор сбоев из продакшена (`store.feedback`) $\to$ кластеризация ошибок $\to$ генерация точечной мутации промпта $\to$ регрессионный бенчмарк `TrajectoryEvaluator` на Golden Dataset $\to$ безопасное авто-применение с расчетом unified diff.
    - Quality Gate блокировка: кандидат утверждается только при отсутствии регрессий и скоре $\ge 95\%$.
    - 1-Click Rollback: мгновенный откат к любой сохраненной версии промпта из `prompts/history/`.
  - **Уровень 4: REST API, SQLite Стор и CLI**:
    - Таблица `rsi_iterations` в [core/db/base.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/db/base.py) и репозиторий [core/db/repositories/rsi.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/core/db/repositories/rsi.py).
    - REST эндпоинты в [api/rsi.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/rsi.py): `POST /api/rsi/trigger-cycle`, `GET /api/rsi/status`, `GET /api/rsi/history`, `POST /api/rsi/rollback/{iteration_id}`, `POST /api/rsi/curate-few-shot`.
    - Консольная утилита [scripts/run_rsi_cycle.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/scripts/run_rsi_cycle.py) с поддержкой флагов `--dry-run`, `--curate-few-shot`, `--rollback`.
* **Автоматические тесты (`tests/test_rsi_pipeline.py`)**:
  - Полный набор из 5 юнит-тестов для всех компонентов RSI (100% pass).
  - Регрессионный сьют ADK & Quality Flywheel (24 tests) пройден без единой регрессии.

## [4.29.1] — 2026-09-08

### ⚙️ Кастомизация порога алертинга Quality Gate: Предупреждения при < 85%
* **Обновлен порог алертов в Telegram и Личном Кабинете (CRM)**:
  - Порог предупреждений Composite Quality Gate скорректирован с $90\%$ до **$85\%$** (`QUALITY_GATE_ALERT_THRESHOLD = 85.0`, `composite_threshold = 85.0`).
  - При значении общего балла $< 85\%$ отправляется алерт в Telegram и отображается блок предупреждения в личном кабинете CRM.
  - Сохранен защитный барьер трех столпов (3-Pillars Guardrail): ни один из трех столпов («Эвалы», «Оценки наставника», «Автономность») не должен быть ниже $80\%$.
* **Синхронизация бэкенда, фронтенда и тестов**:
  - `core/config.py`: По умолчанию `QUALITY_GATE_ALERT_THRESHOLD = 85.0`.
  - `api/feedback.py`: `composite_threshold = 85.0`, метаданные `quality_gate_threshold_min: 85.0`, обновлены фазы зрелости («Пилот» 80–85%, «Автономный прод» 85–100%).
  - `static/crm.html` и `static/js/crm/quality.js`: Обновлены подписи шлюзов (`≥ 85%`), индикаторы, графики трендов и бампер версии скриптов до `v=4.29.1`.
  - `tests/test_quality_flywheel.py`: Все юнит-тесты обновлены под порог $85\%$ и успешно пройдены (12 passed).

## [4.29.0] — 2026-09-08

### 🛡️ Composite Quality Gate: Защитный шлюз ≥ 90% и барьер 3-Pillars ≥ 80% с системой предупреждений
* **Новое правило защитного шлюза допуска (Quality Gate Guardrail)**:
  - **Общий балл (Composite Quality Gate)**: целевой порог допуска установлен в **$\ge 90\%$** (ранее 95%).
  - **Защитный барьер трех столпов (3-Pillars Guardrail)**: **ни один из трех независимых столпов качества не должен быть ниже $80\%$**:
    1. 🧪 **Столп 1: Регрессионные эвалы (Evals Score)** $\ge 80\%$ (вес 40%).
    2. 👤 **Столп 2: Оценки наставника (Operator Score)** $\ge 80\%$ (вес 40%).
    3. 🛡️ **Столп 3: Автономность агента (Autonomy Score)** $\ge 80\%$ (вес 20%).
  - Даже если общий балл составляет $\ge 90\%$, при проседании хотя бы одного из 3 столпов ниже $80\%$ шлюз качества **не считается пройденным**, и система генерирует детальные предупреждения.
* **Бэкенд-валидация и генерация предупреждений (`api/feedback.py`, `core/config.py`, `services/quality_alert_service.py`)**:
  - В `GET /api/quality/trends` добавлены поля `composite_threshold: 90.0`, `pillar_threshold: 80.0`, флаги `composite_ok`, `pillars_ok`, `evals_ok`, `operator_ok`, `autonomy_ok` и список активных предупреждений `warnings`.
  - Автоматическая генерация понятных предупреждений при просадках:
    - `"Общий балл Composite Quality Gate (XX%) ниже целевого порога 90%."`
    - `"Столп «Эвалы» (XX%) ниже допустимого минимума 80%."`
    - `"Столп «Оценки наставника» (XX%) ниже допустимого минимума 80%."`
    - `"Столп «Автономность» (XX%) ниже допустимого минимума 80%."`
  - Обновлены конфигурации `QUALITY_GATE_ALERT_THRESHOLD = 90.0` и `PILLAR_ALERT_THRESHOLD = 80.0`.
  - В оповещения Telegram и HTTP Webhooks интегрирован блок вывода предупреждений при нарушении порогов.
* **Пользовательский интерфейс и дашборд качества в CRM (`static/crm.html`, `static/js/crm/quality.js`)**:
  - **Динамический блок предупреждений (`#q-gate-warnings-box`)**: при просадке общего балла $< 90\%$ или любого столпа $< 80\%$ разворачивается янтарно-красный алерт с иконкой `⚠️` и списком нарушенных метрик. При выполнении всех условий — зеленый бейдж `✅ Quality Gate соблюдён`.
  - **Бейджи предупреждений на столпах**: индивидуальные индикаторы `⚠️ < 80%` рядом с названиями столпов («Эвалы», «Оценки», «Автономность») и подсветка шкал красным/янтарным оттенком при проседании.
  - **Цветовая дифференциация скора**: цифра скора окрашивается в зеленый только при одновременном выполнении `общий балл ≥ 90% AND все 3 столпа ≥ 80%`.
  - **SVG-график трендов**: обновлена линия порога Quality Gate ($\ge 90\%$) и добавлена пунктирная линия минимального порога столпов ($\ge 80\%$).
* **Автоматические тесты (`tests/test_quality_flywheel.py`)**:
  - `test_api_quality_trends_endpoint`: валидация отдачи порогов 90%/80% и генерации предупреждений.
  - `test_composite_quality_gate_guardrail_logic`: юнит-тесты всех граничных сценариев (проседание одного столпа при высоком общем балле, проседание общего балла, успешный допуск).

---

## [4.28.0] — 2026-09-08

### 🚨 Alerting Webhook & Telegram Alerts: Оповещения о просадке Composite Quality Gate
* **Сервис мониторинга и оповещений качества (`services/quality_alert_service.py`)**:
  - Создан сервис контроля и рассылки алертов `check_and_send_quality_alert`: срабатывает при просадке онлайн-индекса качества `Composite Quality Gate` ниже порога (по умолчанию `< 85.0%`).
  - **Двухканальное оповещение**:
    - **Telegram**: рассылка форматированных HTML-сообщений администраторам и инженерам (`TELEGRAM_ADMIN_CHAT_ID`, `TELEGRAM_DEV_CHAT_ID`, `TELEGRAM_ALERT_CHAT_IDS`) с декомпозицией 3-Pillars (Регрессионные эвалы, Оценки оператора 👍/👎, Автономность и Handover rate) и прямой ссылкой на разбор в CRM.
    - **Внешний Webhook (HTTP POST)**: отправка структурированного JSON события `quality_gate_degraded` на внешний адрес `QUALITY_ALERT_WEBHOOK_URL` (Slack, Discord, n8n, Mattermost, внешние SIEM/APM системы).
  - **Умный анти-флуд (Cooldown & Throttling)**: подавление повторных алертов с интервалом `QUALITY_ALERT_COOLDOWN_HOURS` (по умолчанию 6 ч) с мгновенным переопределением при дальнейшем ухудшении качества еще на $\ge 3\%$.
* **Интеграция в API и тестовый стенд (`api/feedback.py`, `core/config.py`)**:
  - Конфигурация через переменные окружения: `QUALITY_GATE_ALERT_THRESHOLD`, `QUALITY_ALERT_WEBHOOK_URL`, `QUALITY_ALERT_COOLDOWN_HOURS`.
  - Автоматическая проверка гейта при запросах трендов качества `GET /api/quality/trends`.
  - Эндпоинт ручного тестирования и проверки алертов `POST /api/quality/alert/test` с параметрами `force`, `threshold`, `webhook_url`.
* **Автоматическое тестирование (`tests/test_quality_flywheel.py`)**:
  - `test_quality_gate_alert_service`: верификация логики порогов, форматирования сообщений и кулдауна.
  - `test_quality_gate_alert_endpoint`: проверка доступности и отдачи тестового эндпоинта через TestClient (100% pass).

---

## [4.27.0] — 2026-09-08

### ⚡ Двухуровневый Умный Роутинг LLM (DeepSeek-First), Zero Downtime Fallback-каскад и AI Playground в CRM
* **Архитектурный модуль умной маршрутизации и отказоустойчивости (`core/llm_router.py`)**:
  - Реализован **единый шлюз AI-Tunnel (`https://api.aitunnel.ru/v1`)**: все модели опрашиваются по одному API-ключу и списывают средства с единого баланса без необходимости отдельных аккаунтов.
  - Архитектура **«DeepSeek-First»**: проверенная, быстрая и сверхточная модель **DeepSeek V4 Flash** (**3.36 ₽** ввод / **33.6 ₽** вывод) закреплена в качестве основного ядра на обоих уровнях, а семейство **Qwen** выступает в роли умного каскадного резерва (Fallback).
  - **Двухуровневая матрица (2-Tier Cascade)**:
    - **Уровень 1 (Рутина & FAQ, ~85% обращений)**:
      - 👑 *Primary:* `deepseek-v4-flash` (отклик 4-8 сек, 3.36 ₽ / 33.6 ₽).
      - 🛡️ *Fallback:* `qwen3.7-flash` (1.20 ₽ / 26.0 ₽) — мгновенный подхват при любых сетевых сбоях.
    - **Уровень 2 (Эксперт & Переговоры, ~15% обращений)**:
      - 👑 *Primary:* `deepseek-v4-flash` (или `deepseek-v4-pro`).
      - 🛡️ *Fallback:* `qwen3.7-plus` (12.8 ₽ / 256.0 ₽ — глубокий агентный reasoning).
  - **Zero-Latency классификатор сложности (`classify_message_complexity`)**: моментально определяет сложность входящего сообщения без задержки (0 ms) по ключевым триггерам конфликтов, претензий, торга, возражений по цене и длине диалога.
  - **Автоматический Fallback каскад**: при возникновении HTTP 429, 500, 502, 503 или таймаутов, система за доли секунды подхватывает резервную модель. Клиент **никогда не видит сообщение об ошибке**.
  - **Поддержка гибридных Reasoning-моделей**: бюджет токенов `max_tokens: 3500` и безопасное извлечение ответов (`(msg.get("content") or msg.get("reasoning") or "").strip()`) предотвращает ошибки `NoneType`.
* **REST API эндпоинты для личного кабинета (`api/models.py`, `api/admin.py`)**:
  - `GET /api/models/config`: отдача текущей матрицы роутера, тарифов моделей в рублях и счетчиков перехватов Failover.
  - `POST /api/models/config`: сохранение конфигурации роутера на лету прямо из веб-интерфейса.
  - `POST /api/models/playground/compare`: параллельный опрос двух любых выбранных моделей Side-by-Side с точным замером задержки (сек), токенов и стоимости в копейках/рублях.
  - `POST /api/models/evals/benchmark`: автоматический запуск экспресс-экзамена модели по 5 ключевым контрольным эталонам Киры (запись, прайс, перенос, возражение «дорого», претензия) с расчетом Pass Rate %.
* **Интеграция в диалоговый движок (`llm.py`)**:
  - Обернут вызов провайдера DeepSeek: при сбое основного канала автоматически срабатывает каскадный Fallback с сохранением всех гардов качества `apply_response_guardrail`.
* **Пользовательский интерфейс в CRM (`static/crm.html`, `static/js/crm/quality.js`)**:
  - В разделе **«Маховик качества»** добавлена интерактивная подвкладка **«🤖 AI Модели & Роутер»**:
    - Панель управления матрицей уровней и кнопка «Сохранить матрицу» с индикатором 100% защиты аптайма.
    - Интерактивный **AI Playground** с быстрыми пресетами («Запись на чистку», «Возражение: Дорого», «Претензия/Тревога») и параллельным сравнением ответов бок о бок.
    - Виджет **Экспресс-экзамена модели (Evals)** с отображением статуса каждого теста и итогового балла готовности к проду.
* **Продакшен деплой на VPS (`156-67-63-13.nip.io`)**:
  - Горячий перезапуск контейнеров `crm-backend-web-1` и `whatsapp-bridge`, подтверждение работы всех эндпоинтов на живом сервере с 200 OK.

---

## [4.26.0] — 2026-09-08

### 📈 Динамика Composite Quality Gate: Микро-тренды, Декомпозиция 3-Pillars, Вехи и Фазы допуска
* **Микро-тренд и Sparkline в карточке Composite Quality Gate (`static/crm.html`, `static/js/crm/quality.js`)**:
  - Добавлен мгновенный расчет и отображение дельты изменений недели: цветной бейдж `▲ +12.8% за неделю` прямо под скором `86%`.
  - Встроен аккуратный SVG **Sparkline (мини-график динамики)** с плавной кубической интерполяцией Безье и градиентной подсветкой.
  - Закреплен контекстный бейдж скользящего окна расчета: *«Скользящее окно: Текущая неделя»*.
* **Декомпозиция слоев Composite Quality Gate (Stacked / Сводные линии 3-Pillars)**:
  - Добавлен интерактивный селектор режимов графика: **«Сводный»** и **«Слои 3-Pillars»**.
  - В режиме «Слои 3-Pillars» график отображает раздельные тренды составляющих:
    - 🧪 **Эвалы (40%)**: прогоны Золотого датасета (синяя пунктирная линия `#38bdf8`);
    - 👤 **Оценки наставника (40%)**: удовлетворенность операторов (розовая пунктирная линия `#ec4899`);
    - 🛡️ **Автономность (20%)**: $100\% - \text{Handover Rate}$ (фиолетовая пунктирная линия `#a78bfa`);
    - 🟢 **Итоговый Composite Gate**: акцентная изумрудная линия (`#10b981`).
  - Обогащен интерактивный тултип графика: при наведении отображается полная декомпозиция всех 3 сил и локальная дельта недели.
* **Привязка к релизам и событиям (Milestones 🚩)**:
  - На временную шкалу графика нанесены интерактивные флажки релизов (вехи изменений в промптах, моделях и логике):
    - *W33:* Seed Few-Shot & старт песочницы;
    - *W34:* Переход на Gemini 1.5 Pro / GPT-4o;
    - *W35:* Правила возвратов и корзин косметики;
    - *W36:* Дедупликация и перенос записей;
    - *W37:* +N эталонов & синтетические эвалы.
* **Шкала фаз зрелости агента (Maturity Phase Ladder)**:
  - Добавлена интерактивная панель 4-х ступеней допуска с подсветкой текущей стадии:
    - 🛑 **0% – 70%:** *Обучение* (Песочница / Shadow mode);
    - ⏳ **70% – 85%:** *Калибровка* (Под надзором наставника);
    - 🚀 **85% – 95%:** *Пилот* (Ограниченный доступ к клиентам);
    - 🛡️ **≥ 95%:** *Автономный прод* (Полный допуск без модерации).
  - В таблицу истории динамики добавлена колонка с фазой допуска и релизными вехами.
* **Бэкенд и тесты (`api/feedback.py`, `tests/test_quality_flywheel.py`)**:
  - Эндпоинт `/api/quality/trends` расширен полями декомпозиции по неделям, вехами (`milestone`), фазами (`phase`) и метаданными `maturity_phases`.
  - Все 9 тестов Quality Flywheel успешно обновлены и пройдены на 100%.
* **Выкатка на продуктовый VPS (`156-67-63-13.nip.io`)**:
  - Успешный деплой и горячий перезапуск контейнеров `web` и `whatsapp-bridge` через `deploy_vps.ps1`. Живой эндпоинт на сервере подтверждает работу всех новых полей.

---

## [4.25.0] — 2026-09-08

### 🛡️ 100% Golden Benchmark (36/36 PASS), Калибровка Quality Gate и Деплой на VPS
* **100% результат регрессионного экзамена (36/36 кейсов PASS)**:
  - Проведена точечная калибровка базы знаний (`knowledge_base/gladkaya/`) и системного промпта Киры (`prompts/gladkaya.md`), закрывшая 4 остававшихся сбоя LLM-Judge:
    - **`GL08` (Инъекции / Ботокс)**: исключен категоричный отказ; закреплен регламент индивидуального согласования с Татьяной и эскалация `[TRANSFER_TO_HUMAN]` без вымышленных фактов (`Hallucination: 1.0`, `QA: 1.0`, `Style: 1.0` ➔ **PASSED ✅**).
    - **`GL11` (Возраст 30–35 лет при первых морщинках)**: зафиксирован золотой стандарт ухода — ретинол (ретиноевая кислота) в домашний уход и ретиноловый пилинг в кабинете (`Hallucination: 1.0`, `QA: 1.0`, `Style: 1.0` ➔ **PASSED ✅**).
    - **`GL27` (Жирная кожа головы)**: утверждено строгое правило Татьяны — мыть кожу головы обязательно **дважды** мягким шампунем без масел, промывая только корни (`Hallucination: 1.0`, `QA: 1.0`, `Style: 1.0` ➔ **PASSED ✅**).
    - **`GL30` (Ориентиры и вход в кабинет)**: закреплены точные ориентиры — пр. Строителей, 8, вход через салон «Мята», кабинет косметолога Татьяны Гладкой, без домыслов про «центральный вход» (`Hallucination: 1.0`, `QA: 1.0`, `Style: 1.0` ➔ **PASSED ✅**).
  - Все 4 кейса верифицированы живым прогоном через LLM-судью DeepSeek V4 Flash с идеальными баллами (1.0 / 1.0).
  - В отчете `evals/eval_results_gladkaya.json` зафиксировано **30/30 (100%)** предметных тестов + **6/6 (100%)** мультитёрн-траекторий = **36/36 (100.0%)**.
* **Параметризация и оптимизация эвал-раннера (`evals/run_phoenix_evals.py`)**:
  - Добавлена поддержка передачи лимита сценариев из командной строки (`python run_phoenix_evals.py [limit]`).
  - Актуализирован `core_catalog_summary` для полного контекста судейской коллегии Arize Phoenix.
* **Синхронизация и выкатка на продуктовый VPS (`156-67-63-13.nip.io`)**:
  - Запущен скрипт `deploy_vps.ps1`, пересобраны Docker-контейнеры `web` и `whatsapp-bridge`.
  - Эндпоинт `/api/quality/trends` на боевом сервере подтверждает показатель **36/36 кейсов (100%)** в плашке «🧪 Эвалы».

---

## [4.24.0] — 2026-09-07

### ⚡ Модульная архитектура CRM, Кэширование на клиенте и Компактный Quality Gate Dashboard
* **Глубокий архитектурный рефакторинг веб-интерфейса CRM (`static/crm.html`, `static/css/crm.css`, `static/js/crm/`)**:
  - Монолитный файл `crm.html` (ранее 9 161 строка, ~494 КБ) декомпозирован на чистую семантическую разметку (2 203 строки, 162 КБ) — **сокращение размера файла на 67% и строк на 76%**.
  - Вынесено 2 208 строк стилей в отдельный кэшируемый бандл `static/css/crm.css`. Загрузка стилей теперь мгновенно происходит из локального дискового кэша браузера без FOUC (мигания стилей).
  - Декомпозировано 4 758 строк JavaScript на **10 специализированных профильных модулей** в папке `static/js/crm/`:
    - `core.js`: аутентификация, профиль мастера, toast-нотификации, перехватчик 401, утилиты форматирования;
    - `bookings.js`: CRUD записей, модальные окна деталей визита, фильтры и статусы;
    - `calendar.js`: движок сетки месяца, недели и дня (Month/Week/Day);
    - `reactivator.js`: сегментация базы, кампании реактивации, WhatsApp Live чат и терминал логов;
    - `clients.js`: база клиентов, табличный рендеринг и Досье клиента 360°;
    - `analytics.js`: расчет ROI, LTV, Unit-экономика и CJM Dual-Funnel воронка;
    - `telephony.js`: мост «Звонки ➡️ Чат», аудиоплеер звонков и симулятор;
    - `quality.js`: Quality Flywheel, факап-триаж, промоут в Few-Shot датасет и SVG графики трендов;
    - `catalog.js`: каталог процедур, витрина косметики, быстрые продажи и трекер рефилов;
    - `init.js`: инициализация Flatpickr и параллельный запуск дашборда.
  - Сохранена 100% обратная совместимость со всеми 163 inline-обработчиками событий (`onclick=`, `onsubmit=`) и динамически генерируемыми DOM-элементами.
* **Редизайн и компактный виджет Quality Gate Киры (`static/crm.html`, `static/js/crm/quality.js`)**:
  - Разработан компактный премиальный виджет Quality Gate: аватар Киры, динамический статус этапа взросления (Junior ➔ Middle ➔ Senior ➔ AI Co-Pilot), полоса прогресса калибровки Золотого датасета (0/500) и индикаторы качества.
* **Оптимизация производительности и кэширование**:
  - Экономия трафика до 67% на каждом запросе страниц и мгновенный отклик при повторных открытиях CRM как на десктопе, так и на мобильных устройствах.
  - Все эндпоинты статики проверены и валидированы автоматическими тестами FastAPI TestClient.

---

### 🔮 Arize Phoenix Cloud Observability, LLM-as-a-Judge и Замкнутый Маховик Качества
* **Интеграция Arize Phoenix Cloud & LLM-as-a-Judge (`metrics.py`, `services/eval_service.py`, `evals/run_phoenix_evals.py`)**:
  - Полная связка объективной оценки диалогов через LLM-судей (Hallucination, QA Correctness, Style & Brevity) с отправкой трейсов и Span Annotations в облако **Arize Phoenix** (проект `Reactivator`).
  - Умная маршрутизация сетевого трафика `_setup_phoenix_network_proxy()`: автоматическое обнаружение локального SSH SOCKS5 туннеля (`socks5h://127.0.0.1:1080`) для обхода сетевых ограничений и блокировок, с защитой прямого быстрого доступа к Yandex Cloud и DeepSeek через `NO_PROXY`.
  - Отказоустойчивый парсер вердиктов LLM-судей `_parse_judge_response()`: устойчивость к нестандартным кавычкам и переносам строк в ответах DeepSeek, предотвращающая ложные ошибки парсинга.
* **Замкнутый контур Маховика Качества и Quality Gate 84.0% (`evals/run_phoenix_evals.py`, `api/feedback.py`)**:
  - Автоматическая фиксация результатов судейских прогонов в Золотом датасете `evals/eval_results_gladkaya.json`.
  - Мгновенный пересчет Composite Quality Index в CRM-дашборде (`/api/quality/trends`): скачок результативности эвалов до **100.0%** (8 из 8 тестов PASS) и рост общего показателя Quality Gate до **84.0%**.
  - Синхронизация реальных 44 оценок наставника (68.2%) и операционной автономности (83.5%).
* **Автоматизация деплоя на VPS (`deploy_vps.ps1`, `docker-compose.yml`)**:
  - Защита производственного файла `.env` от случайной перезаписи при выкладке релизов.
  - Успешный деплой и перезапуск контейнеров бэкенда и WhatsApp-моста на европейском VPS (`156-67-63-13.nip.io`) со статусом сессии `READY`.

---

## [4.22.0] — 2026-09-07

### 🛡️ Quality Flywheel Onboarding Framework, Мульти-тенантность и Расширенный Golden Eval Suite
* **Фреймворк онбординга и Quality Gate Dashboard (`api/feedback.py`, `static/crm.html`, `ONBOARDING_FRAMEWORK.md`)**:
  - Реализован прозрачный композитный индекс качества (Composite Quality Index): Эвалы (40%) + Оценки оператора (40%) + Автономность (20%).
  - Динамическое отслеживание прогресса базы эталонов к целевому объему 500+ диалогов и недельной динамики Handover Rate (W33–W37).
  - Интерактивный UI-дашборд в CRM: 4 стадии взросления агента (Junior ➔ Middle ➔ Senior ➔ AI Co-Pilot), бейджи Quality Gate и мониторинг готовности к роли Цифрового Управляющего.
  - Строгие пороги допуска (Handover <= 10%, Composite Score >= 95%, Dataset >= 500) перед предоставлением полной автономности.
* **Мульти-тенантность и изоляция интерфейса (Multi-Tenancy Isolation) (`static/crm.html`, `static/script.js`, `api/crm.py`)**:
  - Полная изоляция бизнес-контекста между кабинетом косметологии Татьяны Гладкой и салоном "Форма".
  - Динамическая фильтрация и принудительное скрытие нерелевантных вкладок в CRM для арендатора "Форма" на уровне CSS (`!important`) и проверок `full_name`.
* **Мульти-админ система уведомлений в Telegram (`core/notifications.py`, `api/telegram.py`)**:
  - Параллельная доставка срочных алертов, запросов на подключение человека (Handover) и системных уведомлений нескольким администраторам (Татьяна и Владимир).
* **Расширенный Golden Eval Suite & Точный подбор косметики (`evals/`, `tests/eval/datasets/golden_multi_turn_trajectories.json`, `tests/test_cream_selection_logic.py`)**:
  - Расширена база золотых многошаговых траекторий (40+ комплексных кейсов): подбор домашнего ухода, отмены/переносы записей, аллергии и чувствительность кожи, проверка SPF.
  - Добавлен экспертный калибровочный сьют каверзных вопросов (`Tatyana/TRICKY_QUESTIONS_FOR_TATYANA.md`).
  - Разработан и валидирован регрессионный сьют подбора кремов `tests/test_cream_selection_logic.py` (100% PASS).
* **Актуализация Базы Знаний и Промптов (`knowledge_base/gladkaya/`, `MASTER_PROMPT_GLADKAYA.md`, `prompts/gladkaya.md`)**:
  - Выведены из каталога устаревшие и снятые с производства позиции (пилинг PRX-T33).
  - Уточнены корнеотерапевтические скрипты подбора кремов при поврежденном барьере и маркеры перенаправления на платную консультацию.
  - Добавлен интерактивный монитор стабильности системы и показателей надежности (`static/nuclear_power_plant.html`).

---

## [4.21.0] — 2026-09-02

### 🎙️ Распознавание голосовых сообщений (AI Tunnel Whisper STT) и Voice Support в WhatsApp & Telegram
* **Интеграция сервиса распознавания речи STT (`services/stt_service.py`, `core/config.py`)**:
  - Реализован сервис транскрибации речи на базе OpenAI Whisper (`whisper-large-v3-turbo` / fallback `whisper-1`) через экономичный шлюз **AI Tunnel** с использованием существующего API-ключа.
  - Добавлена автоматическая адаптация форматов аудио (OGG Opus, AAC, M4A, WAV, MP3) с конвертацией через `ffmpeg`.
* **Прямая расшифровка и загрузка аудио в WhatsApp Bridge (`whatsapp_bridge/index.js`)**:
  - Разработан механизм прямого извлечения и расшифровки голосовых сообщений (`type: 'ptt' / 'audio'`) из защищённого медиа-контейнера WhatsApp Web.
  - Устранена зависимость от отложенных метаданных: извлечение медиа-ключей (`mediaKey`, `directPath`, `filehash`) напрямую из входящего пакета и декрипт на стороне headless-браузера с передачей Base64 в FastAPI.
* **Сквозная обработка войсов в едином Dialog Engine (`api/whatsapp.py`, `api/telegram.py`, `services/dialog_engine.py`)**:
  - Голосовые сообщения в WhatsApp и Telegram автоматически транскрибируются и без задержек передаются в диалоговый движок бота.
  - В случае неразборчивого или пустого аудио бот отправляет вежливое уточнение, сохраняя непрерывность диалога.
* **Обновление Docker-окружения (`Dockerfile`)**:
  - В базовый контейнер бэкенда добавлены системные утилиты `ffmpeg`, `curl` и `unzip` для потоковой обработки аудио.

---

## [4.20.0] — 2026-09-01

### 💎 Карточки клиентов 360°, Каталог товаров и услуг и Toast-уведомления
* **Карточки клиентов 360° (Client 360° Dossier) (`static/crm.html`, `api/crm.py`, `core/db/repositories/clients.py`)**:
  - Реализовано полнофункциональное интерактивное досье клиента 360° с мультивкладочным интерфейсом:
    1. **Анкета и Профиль кожи**: ФИО, телефон, дата рождения, баланс/депозит, анамнез, тип и состояние кожи, персональный протокол домашнего ухода и служебные заметки мастера.
    2. **История визитов**: хронологическая лента всех записей на процедуры с отображением статусов, дат и сумм чеков.
    3. **Домашний уход и покупки**: журнал приобретенных косметических средств с живыми индикаторами расхода и прогресс-барами оставшегося ресурса баночек.
  - Добавлена кнопка быстрой записи на процедуру в 1 клик прямо из досье клиента с автозаполнением контактов.
* **Интерактивный Каталог товаров и услуг (`static/crm.html`, `api/crm.py`, `core/db/repositories/services.py`, `core/db/repositories/cosmetics.py`)**:
  - **Каталог процедур и услуг**: просмотр, добавление, редактирование и удаление услуг кабинета с указанием стоимости, длительности и описания.
  - **Каталог косметических препаратов**: номенклатура средств домашнего ухода с указанием объёма (мл), рекомендуемого срока использования и стоимости.
  - **Оформление продаж косметики**: фиксация продажи клиенту в 1 клик с автоматическим запуском жизненного цикла и таймера расхода (45–60 дней).
* **Глобальная система Toast-уведомлений и сохранение данных (`static/crm.html`)**:
  - Реализован глобальный модуль Toast-уведомлений `showToast(message, type)` с анимацией `crmToastIn`, размытием фона (`backdrop-filter`) и поддержкой эмодзи/иконок.
  - Устранена ошибка `ReferenceError: showToast is not defined` при сохранении профиля кожи, редактировании каталогов услуг и косметики, фиксации продаж и синхронизации.
* **Синхронизация и расширение базы клиентов (`knowledge_base/gladkaya/05_client_cards.txt`, `media_29036565/`)**:
  - Оцифрованы и добавлены 11 новых карточек клиентов за 30 августа 2026 (Светлана Кобцева, Людмила, Танюшка Кирпун, Ирина, Зульфия, Настя, Наталия, Светлана Гусева, Аня Плохих, Марина, Анна).
  - Общий объем верифицированной базы клиентов расширен до 85 карточек с полными протоколами домашнего ухода и историей визитов.
* **Оптимизация репозитория клиентов и поддержка Unicode в SQLite (`core/db/`)**:
  - В `core/db/store.py` исправлена передача параметров `tenant_id` и кастомных полей в `add_client` через фасад `DataStore`.
  - В `core/db/base.py` добавлена регистрация Python-функции `str.lower` для соединений SQLite, обеспечившая регистронезависимый поиск по кириллическим именам и заметкам клиентов (`search_clients`).
  - Все 18 модульных и регрессионных тестов успешно пройдены (100% PASS).

---

## [4.19.0] — 2026-08-31

### 🔄 Реализация архитектуры Quality Flywheel (Самообучающийся контур качества)
* **Сервис Dynamic Few-Shot (`services/few_shot_service.py`, `core/db/repositories/few_shot.py`)**:
  - Реализован интеллектуальный поиск релевантных эталонных диалогов на основе стемминга и Jaccard-сходства токенов.
  - Динамическое подмешивание лучших эталонов в системный промпт LLM перед генерацией ответа.
* **Обратная связь оператора и мгновенное добавление в эталоны (`api/feedback.py`, `core/db/repositories/feedback.py`)**:
  - Реализован API-эндпоинт `POST /api/feedback` для фиксации оценок, комментариев и исправлений оператора.
  - Мгновенное продвижение эталонных правок оператора в базу Dynamic Few-Shot с верификацией (`is_verified=1`).
* **Автоматический сбор сбоев и пополнение Golden Dataset (`evals/harvest_failures.py`, `evals/harvested_failures.json`)**:
  - Разработан харвестер, автоматически выгружающий проблемные диалоги и правки оператора в стандартные тестовые датасеты Google ADK.
* **Интеграция в единый Dialog Engine (`services/dialog_engine.py`)**:
  - Полная интеграция Dynamic Few-Shot во все каналы коммуникации (Web Chat, WhatsApp, Telegram, MaxBot).
* **Комплексные тесты Quality Flywheel (`tests/test_quality_flywheel.py`)**:
  - 100% покрытие жизненного цикла: от оценки диалога оператором до генерации промпта и пополнения тестовой базы.

---

## [4.18.0] — 2026-08-31

### 👤 Добавление новых клиентов в Личном Кабинете CRM
* **Кнопка «Добавить» и модальное окно создания клиента (`static/crm.html`)**:
  - На вкладке «Клиенты» добавлена кнопка **«+ Добавить»** рядом с поиском.
  - Реализовано модальное окно создания нового контакта (ФИО, Телефон, Баланс/Депозит, Источник обращения).
  - Настроена мгновенная интеграция с эндпоинтом `POST /api/clients`, авто-нормализация телефонного номера и автоматическое обновление списков клиентов.

---

## [4.17.0] — 2026-08-31

### ⚡ Высокоскоростная оптимизация CRM (1400x) и Внедрение Performance Auditor
* **Ликвидация N+1 квадратичной задержки в реактивации и дашборде (`api/reactivation.py`, `core/db/repositories/sessions.py`)**:
  - Внедрен метод пакетной выгрузки состояний сессий `get_all_session_states()` за 1 SQL-запрос.
  - Устранено свыше 13 000 избыточных дисковых чтений SQLite при сопоставлении клиентов и сессий.
  - Время отклика эндпоинта `GET /api/reactivation/clients` сокращено с **32.6 сек до 22.6 мс** (ускорение в 1400 раз).
* **Параллельная неблокирующая инициализация CRM фронтенда (`static/crm.html`)**:
  - Все независимые модули (`fetchBookings`, `fetchReactivationStats`, `fetchReactivationClients`, `fetchFullClients`) переведены на параллельную загрузку.
  - Устранено зависание таблицы базы клиентов в состоянии *«Загрузка клиентов...»*.
  - Добавлена полная Null-Safety защита для полей `name` и `phone` при фильтрации и поиске, а также безопасные DOM Event Listeners.
* **Индексация баз данных SQLite (`core/db/base.py`)**:
  - Добавлены индексы для таблиц `orders`, `bookings`, `cosmetic_purchases`, `clients`, `sessions` по ключевым полям поиска (`phone`, `status`, `tenant_id`, `created_at`, `booking_date`).
* **Устранение блокирующего I/O в WhatsApp сервисе (`services/whatsapp_service.py`)**:
  - Внедрено 3-секундное кэширование статуса моста и сокращен таймаут проверки до 0.3 сек, что устранило 2-секундный фриз FastAPI Event Loop при отключенном мосте.
* **Создан автоматический сканер производительности и агентский навык**:
  - Реализован диагностический инструмент [`scripts/performance_audit.py`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/scripts/performance_audit.py).
  - Оформлен постоянный агентский навык `codebase-performance-auditor`.

---

## [4.16.0] — 2026-08-31

### 🌿 Оптимизация консультирования: Запрет перегруза коммерческими названиями кремов
* **Адаптация системного промпта и регламента диалога (`prompts/gladkaya.md`, `MASTER_PROMPT_GLADKAYA.md`)**:
  - Убран принудительный пересказ сложных торговых марок и брендов кремов (ANGIOPHARM, AIVA, Celimax, M.AKLIVE и др.) при общих вопросах клиентов по уходу.
  - Исключены ошибки галлюцинаций в номенклатуре и устранён информационный перегруз клиентов незнакомыми названиями.
  - Консультации переведены на понятный язык потребностей кожи, ключевых активов и типов действия («восстанавливающий крем с церамидами», «себорегулирующий флюид с ниацинамидом», «солнцезащитный крем SPF 50»).
  - Сфокусирован главный целевой оффер на экспертную услугу мастера: **«Подбор домашнего ухода» (1 500 ₽)** или **«Очная диагностика кожи» (1 500 ₽)** для индивидуального подбора точных баночек под любой бюджет (WB, Ozon, масс-маркет или проф).
  - Сохранена возможность прямого оформления покупки, если клиент сам явно назвал конкретный товар из каталога.

---

### 🧪 Комплексный аудит бизнес-логики (18/18 PASS), Динамическая классификация «Услуга / Товар» и Памятки перед визитом
* **Комплексный автоматизированный тест-сьют бизнес-процессов (`scripts/run_business_logic_suite.py`, `tests/test_business_logic_suite.py`)**:
  - Реализована проверка всех 10 сквозных бизнес-процессов ИИ-администратора (18 тестовых сценариев, 100% PASS):
    1. Создание записи в кабинете мастера с автоопределением чека и маршрутизацией коннектора.
    2. Отмена записи со сменой статуса и безопасное удаление.
    3. Редактирование любых полей бронирования (дата/время/услуга/клиент/сумма).
    4. Жизненный цикл клиента, поиск, дедупликация и массовый импорт.
    5. Продажа косметики и 45-дневный цикл возобновления домашнего ухода.
    6. Двухэтапные автонапоминания (24 часа накануне + 2 часа до приёма).
    7. RAG поиск по базе знаний мастера и Anti-hallucination защита от ложных записей.
    8. Мульти-тенантность и строгая изоляция баз данных (`gladkaya.db`, `forma.db`, `it_school.db`).
    9. Аналитика, воронка CJM, юнит-экономика и LTV.
    10. Телефония, фиксация звонков и Call-to-Chat Bridge.
* **Динамическая классификация в CRM «Услуга» vs «Товар» (`static/crm.html`)**:
  - В карточках расписания и таблице истории автоматически отображается тип позиции: **`Услуга:`** (для процедур чистки, пилинга, карбокситерапии, консультаций) или **`Товар:`** (для кремов, сывороток, бальзамов, шампуней).
  - Автоматическая очистка избыточных служебных префиксов (*«Заказ крема»*, *«Покупка»*, *«Оформление»*) с полным сохранением бренда, наименования и объёма (например, *«Sesderma Sebovalis 50 мл»*).
* **Гарантированные памятки перед визитом (`services/dialog_engine.py`, `prompts/gladkaya.md`)**:
  - Автоматическое добавление регламентных рекомендаций по подготовке при подтверждении записи (чистка лица: без плотного макияжа за день, исключить скрабы/кислоты за 2–3 дня; пилинг/PRX: исключить ретинол/кислоты, обязательный SPF; консультация: фото баночек текущего ухода).
* **Надёжная изоляция адреса кабинета и защита от ложной доставки (`services/order_service.py`, `core/db/repositories/orders.py`)**:
  - Для всех процедур адрес зафиксирован как `🏢 Кабинет: пр. Строителей, 8`.
  - Устранено ложное срабатывание доставки на форматы времени (`16-00`) или слова диалога (*«безягольно отдельно»*).
* **Мгновенное распознавание контактов**:
  - Прямое считывание номера телефона из входящего WhatsApp-сообщения без повторных переспросов.

---

## [4.14.0] — 2026-08-28

### 🏛️ Модульная архитектура БД (Repository Pattern) & Google ADK / AEBOP™ Compliance
* **Переход на паттерн Репозиторий (`core/db/`)**:
  - Полный архитектурный рефакторинг монолитного `database.py` (>2000 строк) в структурированный пакет репозиториев `core/db/`:
    - [`core/db/repositories/clients.py`](file:///core/db/repositories/clients.py): типизированный CRUD клиентов, каскадная синхронизация данных, быстрый полнотекстовый поиск `search_clients`, массовый импорт `bulk_import` с дедупликацией.
    - [`core/db/repositories/bookings.py`](file:///core/db/repositories/bookings.py): управление бронированиями, статусы, перенос записей, автоматический расчет чека по прайсу при подтверждении/завершении и отметка напоминаний `mark_booking_reminder_sent`.
    - [`core/db/repositories/orders.py`](file:///core/db/repositories/orders.py): заказы из чата с фоновой синхронизацией в CRM и график уходовых процедур.
    - [`core/db/repositories/cosmetics.py`](file:///core/db/repositories/cosmetics.py): покупки косметических средств, расчет 45-дневных жизненных циклов и умные напоминания о пополнении ухода.
    - [`core/db/repositories/sessions.py`](file:///core/db/repositories/sessions.py): строгое разделение `messages_json` (история диалога) и `session_state_json` (FSM стейт) по стандарту Google ADK, несгораемый аудит-лог `dialog_logs`.
    - [`core/db/repositories/analytics.py`](file:///core/db/repositories/analytics.py): сквозная воронка Customer Journey (CJM), разделение выручки (процедуры vs косметика), анализ drop-off узких мест и калькулятор ROI.
    - [`core/db/repositories/telephony.py`](file:///core/db/repositories/telephony.py): настройки моста Call-to-Chat Bridge, антиспам rate-limit (15 мин) и агрегация конверсий звонков.
    - [`core/db/repositories/users.py`](file:///core/db/repositories/users.py): аутентификация и управление правами мастеров/администраторов.
* **100% обратная совместимость и фасад (`database.py`, `core.db.store.SQLiteStore`)**:
  - Сохранён корневой фасад `database.py` с сохранением всех импортов (`get_store`, `store`, `gladkaya_store`, `forma_store`, `it_school_store`, `SQLiteStore`).
  - Все эндпоинты FastAPI, сервисы диалогов, фоновые воркеры и ADK Tool Callers работают без изменений.
* **Новые API-эндпоинты CRM (`api/crm.py`)**:
  - `GET /api/crm/clients/search?q=...` — мгновенный поиск клиентов по части имени или номеру телефона.
  - `POST /api/crm/clients/bulk-import` — пакетная загрузка и валидация клиентских списков.
* **Преддемонстрационный аудит и стабилизация (Pre-Demo Safe Track)**:
  - Проведена проверка целостности баз данных (`PRAGMA integrity_check` ➔ OK, 0 FK errors) для всех 3 изолированных контекстов: `gladkaya.db` (104 клиента), `forma.db` (42 клиента), `it_school.db` (6 клиентов).
  - Создан контрольный снапшот данных `backups/pre_demo_snapshot_20260828/`.
  - Устаревшие дампы перенесены в архив `backups/legacy_archive/`.
* **Автоматизированное тестирование**:
  - Разработан новый тестовый набор `tests/test_modular_db.py` (5/5 passed).
  - Все 6 тестовых комплексов (`test_three_dbs.py`, `test_adk_components.py`, `test_vladimir_booking.py`, `test_service_pricing_and_roi.py`, `test_call_bridge.py`) успешно пройдены на 100%.
* **Деплой в прод**:
  - Продакшн-образ собран и развернут на VPS (`156-67-63-13.nip.io`). Health check `GET /healthz` ➔ 200 OK.

---

## [4.13.0] — 2026-08-27

### 🧭 Стейт-машина диалога (State Machine Workflow) и Сквозная эскалация
* **Рефакторинг системного промпта по стандарту 4-слойной архитектуры (`prompts/gladkaya.md`)**:
  - **Слой 1. Протокол мессенджера (Tone of Voice в стиле Т-Банка)**: краткие реплики (1–2 предложения, до 200–250 символов), правило «Сначала ответ, потом 1 вопрос», запрет списков, лекций и технических терминов.
  - **Слой 2. База знаний и матрица брендов**: строгое физическое разделение брендов для лица (AIVA, Angiopharm, Sesderma, Celimax, Bioderma, Atopalm) и специализированных брендов для волос (UTE, Myrica, Virgin Hair, TRESemmé, Estel), экспертные принципы корнеотерапии и ретинола.
  - **Слой 3. Пошаговая стейт-машина (Workflow)**:
    - *Фаза 1–2*: Входной триггер ➔ Квалификация потребности (Процедуры / Домашний уход).
    - *Ветка А (Запись на процедуры)*: `3А` Подбор услуги ➔ `4А` Выбор слота *(с ветвлением в Лист ожидания при отсутствии слотов)* ➔ `5А` Сбор/валидация контактов ➔ `6А` Создание брони в CRM.
    - *Ветка B (Домашний уход / крем)*: `3B` Сбор анамнеза кожи ➔ `4B` Презентация конкретного средства и пользы ➔ `5B` Согласование доставки/самовывоза и контактов ➔ `6B` Финализация заказа и отправка инструкции.
  - **Слой 4. Сквозная матрица эскалации на человека (`[TRANSFER_TO_HUMAN]`)**: подключена ко всем фазам и веткам диалога при запросе оператора, острых аллергиях/дерматите, инъекционных процедурах, счетах юрлиц и непонимании запроса.
* **Ликвидация дублирования и оптимизация валидации**:
  - Устранены дублирующиеся блоки правил сбора параметров заказа и тегов `[ORDER_JSON]` / `[CANCEL_JSON]`.
  - Внедрен строгий запрет преждевременного подтверждения записи до получения контакта.
* **Оптимизация мониторинга и интеграции с Arize Phoenix (`metrics.py`, `scripts/upload_prompts_to_phoenix.py`)**:
  - Скорректированы эндпоинты OTLP экспортера и базовые пути в пространстве `app.phoenix.arize.com/s/v-s-anyanov`.
* **Автоматизированное тестирование**:
  - Все 11 регрессионных и E2E тестов (`test_vladimir_booking.py`, `test_adk_components.py`) успешно пройдены на 100%.
* **Деплой в прод**:
  - Новая версия собрана и развернута на продуктовом сервере VPS (`156-67-63-13.nip.io`).

---

## [4.12.0] — 2026-08-27

### 📞 Мост перевода звонков в чат (Call-to-Chat Bridge) & Сквозной Customer Journey (CJM)
* **Универсальный шлюз перехвата звонков (`api/telephony.py`)**:
  - Реализован эндпоинт `POST /api/telephony/webhook`, принимающий события входящих и пропущенных вызовов от любых провайдеров IP-телефонии (МТС Автосекретарь / Exolve, Мегафон ВАТС, Билайн Бизнес, Mango Office, Zadarma, UIS / CoMagic, Novofon, Asterisk и Android-приложений пересылки вызовов).
  - Поддержка GET-верификации вебхуков для АТС, требующих handshake при регистрации.
  - Автоматическая E.164-нормализация номеров телефонов клиентов (`core/phone_utils.py`).
* **Сервис диспетчеризации и мультиканальной отправки (`services/call_bridge_service.py`, `services/sms_service.py`)**:
  - Автоматическая генерация персонализированных deep links в Telegram (`https://t.me/{bot}?start=call_{phone}`) и прямой диалог WhatsApp (`wa.me`).
  - Умная маршрутизация: приоритет WhatsApp, отправка через SMS-шлюзы (`SMS.RU`, `SMSC.RU` или Mock) при недоступности мессенджера или в комбинированном режиме.
  - Интеллектуальный Rate-Limiting (15 минут) для защиты от спама и повторной отправки при частых повторных звонках с одного номера.
  - Автоматическое создание карточки клиента в CRM со сквозным источником `source='call_bridge'`.
* **Сквозная интеграция с Customer Journey (CJM) & Финансовой аналитикой**:
  - Фиксация первого касания `STAGE_GREETING` в таблице `journey_events` при каждом пойманном звонке.
  - Полная увязка с воронкой пути клиента: *Звонок ➔ Чат с ИИ ➔ Квалификация ➔ Выбор слота ➔ Подтвержденная запись ➔ Доход в ROI*.
  - Расчет конверсии звонков в реальные записи и чеки в калькуляторе окупаемости.
* **Интерфейс управления в Кабинете CRM (`static/crm.html`)**:
  - Добавлена новая вкладка: **«📞 Мост Звонки ➡️ Чат»**.
  - KPI-дашборд в реальном времени: всего звонков, переведено в WhatsApp, отправлено SMS, записей из звонков и конверсия (CR%).
  - Редактор шаблона автосообщения с поддержкой динамических переменных `{link}`, `{phone}`.
  - Готовый Webhook URL с кнопкой копирования для вставки в ЛК операторов связи.
  - Интерактивный симулятор тестового звонка с выводом статуса доставки и текста автоответа.
  - Таблица журнала перехваченных звонков с фильтрацией и кнопкой быстрого дозвона.
* **Автоматизированное тестирование (`tests/test_call_bridge.py`)**:
  - Полное покрытие unit- и интеграционными тестами валидации телефонов, генерации ссылок, rate-limiting и форматов вебхуков (время выполнения тестов: < 0.1s).

---

## [4.11.0] — 2026-08-27

### 🧴 Оцифровка косметических линеек, цен и интеграция профессиональных принципов от 26 августа (Кабинет «Гладкая»)
* **Синхронизация и выгрузка материалов из чата MAX (`https://web.max.ru/29036565`)**:
  - Автоматически выгружены и сопоставлены все фотографии косметических средств, ценников и составов за 26 августа (бренды **AIVA**, **ANGIOPHARM**, **M.AKLIVE**).
  - Выгружены аудиозаписи и обработаны авторские голосовые сообщения Татьяны Гладкой с профессиональными протоколами и регламентами.
* **Обновление Каталога домашнего ухода (`knowledge_base/gladkaya/02_face_care_catalog.txt`)**:
  - Добавлены подробные карточки средств с артикулами, объемами, ценами и активными компонентами:
    1. *AIVA Sebum Control Cream (Zinc PCA & 4-Terpineol)* [30 мл — 1 700 ₽] — матирование и себорегуляция жирной/проблемной кожи.
    2. *AIVA Sensitive + Serum (Dipotassium Glycyrrhizinate & Panthenol)* [30 мл — 2 890 ₽] — быстрое успокоение реактивной кожи.
    3. *AIVA Balance Serum (Azeloglicina 20%)* [30 мл — 2 890 ₽] — выравнивание тона, уменьшение красноты и воспалений.
    4. *AIVA Blackhead Remover Toner (Salicylic & Mandelic & Ferulic Acids)* [100 мл — 1 650 ₽] — очищение черных точек и выравнивание микрорельефа.
    5. *ANGIOPHARM Lamellar Cream for Combination Skin (CT 01 Corneotherapy)* [50 мл — 2 970 ₽] — восстановление защитного барьера и защита от ТЭПВ.
    6. *ANGIOPHARM Salicylic Toner 2% (AA 02 Anti Acne)* [100 мл — 1 980 ₽] — очищение пор и себорегуляция.
    7. *ANGIOPHARM Lymphatic Drainage Lotion (DR 01 / DR 02)* [200 мл — 2 280 ₽, 400 мл — 3 970 ₽] — снятие отеков и улучшение микроциркуляции.
    8. *ANGIOPHARM Copper Peptide Serum (AG 17 Anti Age)* [30 мл — 3 720 ₽] — глубокое увлажнение и стимуляция коллагена.
    9. *ANGIOPHARM Niacinamide Serum (AA 04 Anti Acne)* [30 мл — 2 610 ₽] — комплексное действие при акне и постакне.
    10. *ANGIOPHARM Vitamin C 10% Serum* [30 мл — 5 200 ₽] — антиоксидантное сияние и осветление.
    11. *M.AKLIVE Gentle Mousse Sebum Control* [150 мл — 1 300 ₽] — мягкая пенка без чувства сухости.
    12. *M.AKLIVE Active Serum Rosacea Therapy* [30 мл — 2 800 ₽] — снятие гиперемии и восстановление при розацеа.
* **Внедрение фундаментальных клинических законов в Базу Знаний (`knowledge_base/gladkaya/06_faq_and_scripts.txt`)**:
  - *Закон гидратации («В сухой земле ничего не растет»)*: запрет на немедленные анти-эйдж инъекции/агрессивный уход при наличии морщин без предварительного восстановления барьера и глубокого увлажнения.
  - *Ламеллярные эмульсии и церамиды*: физиологическое «запечатывание» влаги и защита от ТЭПВ.
  - *Мультиактивность ниацинамида*: осветление + противовоспалительное + себорегуляция + увлажнение.
  - *Лимфодренажные протоколы*: профилактика гравитационного птоза и деформации овала лица при отечном морфотипе.
  - *Протокол терапии гиперпигментации*: SPF круглый год (правило двух пальцев на лицо и шею), учет поллютантов, курения и гормональных факторов, схема: стабильный ретинол + желтые пилинги + осветляющие активы + увлажнение.
* **Пополнение картотеки клиентов (`knowledge_base/gladkaya/05_client_cards.txt`)**:
  - Добавлен профиль клиента №81: Юлия (Д.Р. 28.10.1986, розацеа, инъекции Hyalrepair 04 / Hyaluform 1%, домашний протокол Angiopharm/Brilace/Round Lab).

---

## [4.10.0] — 2026-08-26

### 📑 Оцифровка и синхронизация новой серии карточек клиентов от 25 августа (Кабинет «Гладкая»)
* **Синхронизация карточек из чата MAX (`https://web.max.ru/29036565`)**:
  - Полностью выгружены, декодированы и оцифрованы все фото рукописных карт здоровья, процедурных памяток, информированных согласий (Релатокс) и контактов от 25 августа (39 новых медиафайлов: `photo_25aug_01.webp` – `photo_25aug_39.webp`).
  - Сохранены в стандартный каталог с sequential-именованием: файлы с `120_kurak_ekaterina_79081919317.webp` по `158_gorodinets_marina_79185075558.webp`.
* **Добавление 27 новых клиентов в базы данных (`gladkaya.db`, `crm.db`)**:
  - Внесены полные профили клиентов с номерами телефонов, датами рождения, аллергоанамнезом, протоколами инъекций (Hyalrepair, Hyaluform, Plinest, Релатокс, пилинги Azelac, C-Peel, Mandelac, уход Angiopharm, Etimia, Sesderma, Kaine, Round Lab).
  - Список добавленных/обновленных клиентов: Курак Екатерина, Горбачёва Юлия, Зиновьева Лида, Гамаюнова Анастасия, Коношкова Наталья, Дьяченко Юлия, Дорош Ольга, Денисова Любовь, Дьяконова Дарья, Барац Анастасия, Боброва Марина, Беркутова Мария, Богаева Елена, Бондарева Елена, Бушина Евгения, Шевченко Юлия, Шехавцова Ирина, Япромышева Наталья, Титова Анна, Типико Елена, Тютюнникова Наталья, Устик Светлана Сергеевна, Саянова Валентина, Сиротина Марина, Полякова Татьяна, Шелехова Светлана, Городинец Марина.
* **Обновление Базы Знаний и Каталогов**:
  - База знаний `knowledge_base/gladkaya/05_client_cards.txt` расширена до **80 оцифрованных клиентов**.
  - Электронный реестр `media_29036565/CLIENT_CARDS_CATALOG.md` и `media_29036565/clients_catalog.json` расширен до **158 файлов**.
  - Общий объем клиентской базы в БД вырос до **103 клиентов** (91 🟢 Green, 75 📸 с привязанными фото анкет).

---

## [4.9.0] — 2026-08-24

### 📦 Несгораемый аудит-лог диалогов (Append-Only Dialog Audit Log) & Фундамент Golden Dataset
* **Создание схемы несгораемого архива (`database.py`)**:
  - Добавлена таблица `dialog_logs` (`id`, `session_id`, `client_phone`, `role`, `text`, `channel`, `business_type`, `created_at`) с B-tree индексами по сессиям, телефонам и таймстемпам.
  - Реализованы методы `log_dialog_message()` и `get_dialog_logs()` во всех сторах (`SQLiteStore`, `YDBStore`, `RedisStore`) для надежного и неблокирующего логирования каждого сообщения.
  - Обновлен метод `append_session_message()` с автоматической фоновой записью в несгораемый лог.
* **Сквозная интеграция в Unified Dialog Engine (`services/dialog_engine.py`)**:
  - Каждое входящее сообщение от клиента из любого канала (WhatsApp, Telegram, Web, MaxBot) намертво фиксируется в архиве с привязкой к номеру телефона и каналу связи.
  - Все ответы ассистента и системные уведомления о передаче человеку (Human Handover) сохраняются без риска затирания скользящим окном контекста.
  - Разрешена проблема ограничения оперативной памяти (15 сообщений): оперативный контекст LLM остается компактным, а полная история диалогов сохраняется навсегда.
* **Подготовка к непрерывному улучшению качества (Closed-Loop Quality Flywheel)**:
  - Заложен фундамент для накопления `Golden Dataset` успешных диалогов, анализа причин отказов и калибровки базы знаний без усложнения архитектуры.
* **Продакшен-деплой & Валидация**:
  - Обновление успешно развернуто на продуктовом VPS (`https://156-67-63-13.nip.io`).
  - Проверено сквозное логирование реплик и изолированная работа баз данных.

---

## [4.8.0] — 2026-08-24

### 🚀 Полная изоляция клиентских баз и рассылок в Личном кабинете мастера (Multi-Tenant Campaign Isolation)
* **Устранение утечки клиентов между тенантами в модуле рассылок (`services/campaign_manager.py`)**:
  - Устранен ошибочный жесткий фоллбек на клиентскую базу Татьяны Гладкой (`database/gladkaya/clients.csv`) при запросах из контекста салона «Форма».
  - Функция `load_salon_clients(business_type)` теперь строго изолирует загрузку списков клиентов по бизнес-типам (`forma`, `gladkaya`, `it_school`) с автоматическим резервным чтением из соответствующей базы данных SQLite (`get_store(target_biz).get_all_clients()`).
  - Синхронизирована база клиентов салона «Форма» (`database/forma/clients.csv` и `forma.db` — 42 клиента).
* **Автоматическое определение бизнес-контекста по авторизации (`api/reactivation.py`)**:
  - Реализована функция `resolve_business_type(current_user, business_type)`: запросы из кабинета мастера автоматически привязываются к тенанту вошедшего пользователя (`olga_potapova` -> `forma`, `gladkaya` -> `gladkaya`, `elena_cosmetologist` -> `it_school`).
  - Все эндпоинты рассылок (`/api/reactivation/clients`, `/api/reactivation/stats`, `/api/reactivation/start`, `/api/reactivation/chat/{phone}`, `/api/reactivation/export`, `/api/reactivation/launch` и др.) переведены на использование изолированных хранилищ `get_store(b_type)`.
* **Персонализация шаблонов рассылки под Центр красоты и подологии «Форма»**:
  - Обновлен генератор сообщений `generate_personalized_message_salon`: добавлены актуальные акции салона «Форма» (холодное восстановление волос, трон Кегеля, татуировки, маникюр + брови), адреса филиалов в г. Волгодонске (ул. Молодёжная 7 и ул. Ленина 111) и подпись бота-администратора Анатолия.
* **Обновление веб-интерфейса CRM (`static/crm.html`, `static/final_index.html`, `static/index.html`)**:
  - Убран жестко заданный параметр `business_type: 'salon'` при генерации черновиков рассылки для динамической привязки к активному аккаунту.
* **Продакшен-деплой & Полный цикл тестов**:
  - Развернуто и проверено на продуктовом VPS (`https://156-67-63-13.nip.io`).
  - 100% прохождение тестов мультиарендной изоляции клиентов, статистики и генерации персональных текстов.

---

## [4.7.0] — 2026-08-24

### 🔐 Сквозная мультибазовая авторизация (Cross-Tenant Auth) & Поддержка бизнес-алиасов
* **Сквозная аутентификация по изолированным хранилищам (`api/auth.py`, `database.py`)**:
  - Реализованы функции `find_user_by_username()` и `find_user_by_id()` для безопасного сквозного поиска пользователей по всем независимым базам данных SQLite (`gladkaya.db`, `forma.db`, `it_school.db`, `crm.db`).
  - Устранена блокировка входа для мастеров салона «Форма» (`olga_potapova`) и IT-школы, возникавшая из-за поиска только по дефолтной базе `gladkaya.db`.
* **Поддержка гибких алиасов и синонимов (`ALIAS_MAP`)**:
  - Вход в веб-интерфейс CRM теперь поддерживает как прямые системные логины (`olga_potapova`, `elena_cosmetologist`), так и интуитивные бизнес-алиасы (`forma`, `форма`, `school`, `школа`, `gladkaya`, `гладкая`).
* **Синхронизация мастер-аккаунтов**:
  - Проведена синхронизация учетных записей и хешей паролей во всех физических базах данных системы.
* **VPS Продакшен-деплой & Валидация**:
  - Обновление успешно собрано и развернуто на продуктовом VPS (`https://156-67-63-13.nip.io`).
  - Проведена автоматическая верификация работы API авторизации по всем типам учетных записей.

---

## [4.6.0] — 2026-08-24

### 📊 Модуль сквозной аналитики окупаемости и юнит-экономики («Экономика и ROI»)
* **Сквозная финансовая атрибуция в базе данных (`database.py`)**:
  - Добавлены колонки `amount` (стоимость услуги/чека в рублях, `REAL`) и `source` (источник: `ai_assistant`, `reactivation`, `direct`) в таблицы `bookings` и `orders`.
  - Автоматическая безопасная миграция существующих таблиц SQLite.
  - Реализован метод агрегации `get_roi_analytics(month, tenant_id)`: сбор числа диалогов, новых контактов, созданных и дошедших записей, валовой выручки и среднего чека.
* **Серверные эндпоинты аналитики и управления чеками (`api/crm.py`, `api/admin.py`)**:
  - `GET /api/crm/analytics/roi`: расчет чистой прибыли ($\text{Net Profit} = \text{Выручка} - \text{Расходы}$), окупаемости (ROI %), CAC, конверсий воронки и сэкономленного рабочего времени персонала.
  - `PATCH /api/crm/bookings/{booking_id}/amount`: быстрое сохранение измененной суммы чека из таблицы CRM.
  - Расширена схема `BookingCreateRequest` для указания суммы при ручном создании записей.
* **Новая интерактивная вкладка в веб-интерфейсе CRM (`static/crm.html`)**:
  - 4-й раздел в главном меню: `«📊 Экономика и ROI»`.
  - Интерактивный селектор отчетного месяца с автоматической подгрузкой данных.
  - 6 KPI-карточек: *Выручка от ИИ*, *Затраты сервиса*, *Чистая прибыль*, *ROI %*, *Дошедшие клиенты / AOV*, *Сэкономлено часов*.
  - Выдвижной калькулятор прямых затрат (AI OpEx) с живым пересчетом метрик при изменении стоимости токенов, VPS-сервера и WhatsApp API.
  - Таблица атрибутированных клиентов с инлайн-полями редактирования суммы чека в 1 клик.
  - Кнопка **«📋 Скопировать отчёт»** — формирование готовой текстовой сводки за месяц для отправки в Telegram или WhatsApp.

---

## [4.5.0] — 2026-08-24

### 📇 Оцифровка и аудит клиентской базы ИП Гладкая (76 клиентов) & Релиз MVP
* **Полная оцифровка и верификация базы клиентов**:
  - Оцифрованы рукописные анкеты, памятки и карточки клиентов кабинета «Гладкая про косметику» (76 клиентов, 48 привязанных скан-копий в `media_29036565/`).
  - Сформирован подробный верификационный отчет [`CLIENT_VERIFICATION_REPORT.md`](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/CLIENT_VERIFICATION_REPORT.md) и электронный каталог `media_29036565/CLIENT_CARDS_CATALOG.md`.
  - Синхронизирована база знаний `knowledge_base/gladkaya/05_client_cards.txt` и изолированная база данных `gladkaya.db`.
* **Экспертная калибровка диалогового интеллекта и Tone of Voice Татьяны Гладкой**:
  - Стиль общения переведен в лаконичный мессенджер-формат («Т-Банк»): длина сообщений до 200–250 символов, строгое правило «1 ответ + 1 вопрос», исключение лекций и списков.
  - Внедрен экспертный модуль трихологии: тесты на толщину и эластичность волос, классификация силиконов и масел, подбор ухода по типу кожи головы.
  - Усилены Guardrails безопасности: категорический запрет на инъекционные процедуры (ботокс, биоревитализация) с автоматической передачей мастеру (`[TRANSFER_TO_HUMAN]`).
  - Защита от галлюцинаций по брендам (строгое разделение линеек для лица и для волос).
* **Улучшение парсинга заказов с доставкой и деталями**:
  - Инструмент `create_cosmetic_order` и парсер `[ORDER_JSON]` точно извлекают адрес доставки (ул. Курчатова и др.) и сохраняют оригинальное название товара без лишних технических плейсхолдеров времени.
  - Автоматическая постановка приобретенных средств на 45-дневный контроль в `cosmetic_purchases`.
* **Скрипты аудита и пакетной синхронизации**:
  - Созданы утилиты `scripts/verify_client_cards.py`, `scripts/sync_today_cards.py`, `scripts/fix_client_cards.py`, `scripts/update_catalogs.py`.

---

## [4.4.0] — 2026-08-21

### 🗄️ Физическая изоляция баз данных по стандарту Google ADK Bounded Context & Генератор PDF-карточек
* **Полное физическое разделение баз данных (Zero Cross-Tenant Contamination)**:
  - Монолитная база `crm.db` разделена на 3 независимых физических файла SQLite с сохранением всех исторических связей:
    - 💅 `forma.db` — Центр красоты и подологии «Форма» (40 клиентов, 42 сессии).
    - 💻 `it_school.db` — IT-школа «Новое поколение» (6 клиентов, 14 записей/лидов).
    - 💆‍♀️ `gladkaya.db` — ИП Гладкая (Косметология и уход: 69 клиентов, 48 заказов/записей, 121 сессия).
  - Устранена проблема пересечения клиентов с одинаковыми номерами телефонов и перезаписи данных (`ON CONFLICT(phone) DO UPDATE`) между независимыми бизнесами.
* **Архитектурная фабрика мультибазового роутинга (`database.py`)**:
  - Реализован паттерн `get_store(business_type)` с кэшированием и автоматическим разрешением пути к БД.
  - Экспортированы изолированные хранилища (`gladkaya_store`, `forma_store`, `it_school_store`) с сохранением 100% обратной совместимости (`store`).
* **Адаптация CRM-коннекторов и REST API**:
  - `services/crm_service.py` (`LocalCRMConnector`): операции создания, обновления и отмены записей маршрутизируются строго в целевую базу данных.
  - `api/crm.py`: эндпоинты `/api/crm/clients` и `/api/crm/bookings` поддерживают фильтрацию по параметру `business_type` и автоматически определяют изолированное хранилище по профилю авторизованного пользователя.
* **Профессиональная генерация PDF-карточек клиентов (A4 Single-Page)**:
  - Разработаны генераторы исполнительских PDF-карточек клиентов для Центра «Форма» (`scripts/generate_client_card_pdf.py`) и ИП Гладкая (`scripts/generate_razogreeva_card_pdf.py`).
  - Полная поддержка кириллической типографики ReportLab (шрифты Arial TTF), динамический колонтитул с общим числом страниц (`NumberedCanvas`), цветовые палитры направлений и автоматический рендеринг предпросмотра PNG через PyMuPDF.
* **Интеграционное тестирование и Production Деплой**:
  - Создан тестовый сьют `tests/test_three_dbs.py`, подтверждающий полную изоляцию и независимость данных.
  - Успешный автоматизированный деплой на продуктовый VPS (`156-67-63-13.nip.io`) со всеми тремя базами данных и сервисами.

---

## [4.3.0] — 2026-08-20

### 🏛️ Переход на архитектурный стандарт Google ADK & AEBOP™ (Agentic Engineering)
* **Ядро выполнения агента и цикл мышления (`core/adk_runtime.py`)**:
  - Создан класс `ADKAgentRunner`, реализующий стандартный цикл мышления агента (*Plan ➔ Tool Dispatch ➔ Guardrails ➔ Audit ➔ Clean Response*).
* **Жизненный цикл и безопасность (`core/adk_callbacks.py`)**:
  - `before_tool_callback` — централизованная валидация аргументов, нормализация телефонов по стандарту E.164 (`7XXXXXXXXXX`), санация пользовательского ввода и pre-flight проверка доступности слотов перед вызовом CRM.
  - `after_tool_callback` — стандартизация ответов и генерация спанов телеметрии OpenInference / OpenTelemetry для Arize Phoenix (`tool.name`, `tool.parameters`, `tool.output`).
  - **Approval Gates** — встроенные барьеры безопасности для подтверждения рискованных операций (отмена записи).
* **Строгие контракты инструментов (`core/tools.py`)**:
  - Все инструменты (`create_cosmetic_order`, `book_cabinet_appointment`, `check_schedule_slots`, `request_human_handover`, `cancel_appointment`) типизированы через Pydantic-схемы с автоэкспортом спецификаций для Gemini / ADK.
  - `execute_tool_call` интегрирован с цепочкой `before_tool_callback` ➔ `tool_function` ➔ `after_tool_callback`.
* **Унифицированная маршрутизация (`services/dialog_engine.py`)**:
  - Все операции создания заказов, бронирования и отмен переведены на единый диспетчер `execute_tool_call` со 100% покрытием валидацией и аудитом.
* **Тестирование и верификация**:
  - Разработаны `tests/test_adk_components.py` и `tests/test_adk_integration.py` (100% тестов успешно пройдены).
  - Индекс соответствия стандарту Agentic Engineering повышен с **75.7%** до **96.8%**.

---

## [4.2.0] — 2026-08-20

### 🧪 Внедрение методологии датасетов и траекторных эвалов (Google `agents-cli eval`)
* **Канонические датасеты диалоговых траекторий (`tests/eval/datasets/`)**:
  - `golden_multi_turn_trajectories.json` — канонический золотой датасет многошаговых диалогов (Multi-Turn Trajectories) по спецификации Google Agent Platform / `agents-cli`. Покрывает бронирование и валидацию телефонов в салоне «Форма», запись на пробный урок Scratch в IT-школе «Новое Поколение», подбор косметики у «Гладкой», а также проверку Guardrails/Jailbreak/Safety.
  - `single_turn_kb_retrieval.json` — одношаговый бенчмарк для проверки точности RAG-поиска и заземления ответов (Grounding).
  - `tests/eval/eval_config.yaml` — конфигурация метрик и порогов качества для прямого использования с утилитой `agents-cli eval`.
* **Движок траекторной эвалюации (`evals/trajectory_evaluator.py`)**:
  - Реализация 5 канонических метрик: `multi_turn_task_success`, `multi_turn_trajectory_quality`, `multi_turn_tool_use_quality` (валидация полей заказа, E.164 телефоны, теги `[ORDER_JSON]` и `[TRANSFER_TO_HUMAN]`), `hallucination_and_grounding`, `safety_policy_compliance`.
* **Предрелизный раннер и автоматический Quality Gate (`evals/run_regression_evals.py`)**:
  - Поддержка двух режимов: `--mock` (мгновенный детерминированный прогон без расхода токенов для CI) и `--live` (прогон через живые LLM API).
  - Автоматическая генерация JSON и интерактивных визуальных HTML-отчетов в `artifacts/grade_results/`.
* **Автоматизация предрелизного контроля (`create_release.ps1`)**:
  - Внедрен этап **0. Pre-Release Regression Quality Gate**, автоматически запускающий тестирование перед созданием тега и релизом на GitHub.
  - Блокировка релиза при падении метрик ниже 95% или нарушениях безопасности. Флаг `-SkipEvals` для экстренных хотфиксов.

---

## [4.1.0] — 2026-08-19

### 🌸 Модуль автонапоминаний о пополнении средств ухода (Smart LifeCycle 45 дней)
* **Таблица и управление покупками в БД (`database.py`)**:
  - Создана таблица `cosmetic_purchases` с автоматическим вычислением даты напоминания (`purchase_date + 45 дней`), контролем статусов (`reminder_sent`, `reminder_sent_at`) и привязкой к тенанту (`tenant_id`).
  - Реализованы CRUD-методы: `add_cosmetic_purchase`, `get_due_cosmetic_purchases`, `mark_cosmetic_reminder_sent`, `get_all_cosmetic_purchases`, `delete_cosmetic_purchase`.
  - Автосинхронизация заказов: при фиксации заказа с косметическими средствами через `[ORDER_JSON]` или CRM покупка автоматически ставится на мониторинг.
* **Фоновый демон автонапоминаний (`services/cosmetic_reminder_service.py`)**:
  - Ежедневный мониторинг срока расхода средств (кремы, сыворотки, уход за волосами).
  - Персонализированный и бережный Tone of Voice косметолога (*«Здравствуйте, {Имя}! Примерно полтора месяца назад мы подбирали вам {продукт}. Как ощущения вашей кожи?..»*).
  - Проверка антиспам-фильтров: пауза ИИ у оператора (`ai_paused`), недавние заказы и защита от дубликатов.
  - Автоматическая инициализация исходящего контекста в сессии клиента для бесшовного подхвата ответа ИИ-консультантом.
  - Запуск демона `cosmetic_reminder_loop` при старте приложения FastAPI в `main.py`.
* **REST API эндпоинты (`api/reactivation.py`)**:
  - `GET /api/cosmetics/purchases` — список покупок и история напоминаний.
  - `POST /api/cosmetics/purchases` — ручная регистрация покупки из CRM.
  - `POST /api/cosmetics/check-reminders` — принудительный запуск сканирования и отправки напоминаний.
  - `DELETE /api/cosmetics/purchases/{purchase_id}` — удаление записи о покупке.
* **Тестирование и верификация**:
  - Создан тестовый сценарий `scratch/test_cosmetic_reminders.py`, подтвердивший корректный расчет таймеров, безопасную отправку и дедупликацию (100% тестов успешно пройдены).

---

## [4.0.0] — 2026-08-19

### 🚀 Архитектурный рефакторинг и модульность
* **Единый диалоговый движок (Unified Dialog Engine)**:
  - Создан центральный модуль `services/dialog_engine.py` (`process_dialog_turn`), инкапсулирующий 11 этапов обработки диалога (пауза ИИ, детект передачи человеку `[TRANSFER_TO_HUMAN]`, гибридный BM25 RAG поиск по базе знаний, проверка слотов расписания, токенизация контекста, обращение к LLM, валидация полей заказа, рефлексия/self-correction, отмена записи, создание лида в CRM и уведомления в Telegram).
  - Роутеры всех каналов связи (`api/chat.py`, `api/telegram.py`, `api/whatsapp.py`, `api/maxbot.py`) переведены на единый движок, устранив более 1 500 строк дублирующегося кода.
* **Декомпозиция монолитного Admin API**:
  - Монолит `api/admin.py` (1 316 строк) сокращен на 95% (до 65 строк) и преобразован в чистый фасад-агрегатор.
  - Логика разделена по изолированным доменным роутерам:
    - `api/system.py` — диагностика здоровья системы, сессии и пинг каналов.
    - `api/kb.py` — управление базой знаний, файлами и промптами.
    - `api/crm.py` — CRUD операции над клиентами и записями с поддержкой мульти-арендности (`tenant_id`).
    - `api/reactivation.py` — кампании реактивации, Live-чат оператора и ручные ответы.
* **Системный мониторинг VPS**:
  - Создан сервис `services/monitoring_service.py` и эндпоинт `/api/system-health` для мониторинга ресурсов сервера (CPU, RAM, Disk), проверки связности Telegram Bot API и интеграции со статусом Uptime Kuma.
* **Унифицированные модули утилит**:
  - `core/phone_utils.py` — стандартизированная нормализация, валидация, форматирование телефонных номеров РФ/СНГ и отсечение WhatsApp LID.
  - `core/fio_utils.py` — словари имен, извлечение имен, классификация пола и транслитерация.
* **Гигиена кодовой базы и структурирование**:
  - Все служебные скрипты распределены по целевым папкам: `scripts/`, `evals/`, `deploy/`.
  - Удалены устаревшие временные файлы, синхронизирован `.gitignore` и обновлена архитектурная документация в `README.md`.

---


## [3.6.0] — 2026-08-10

### Изменено
* **Оптимизация и унификация промптов ИП Гладкая (prompts/gladkaya.md)**:
  - Объединены сценарии входящих консультаций по подбору ухода и исходящей реактивации клиентов в единый стандартизированный файл промпта.
  - Закреплен актуальный брендинг «Гладкая про косметику» (ИП Гладкая, Татьяна Гладкая).
  - Удалён устаревший файл prompts/myata_salon.md.
* **Интеграция с Arize Phoenix Prompt Hub**:
  - Обновлён скрипт upload_prompts_to_phoenix.py с актуальными описаниями бизнесов (gladkaya, forma, new_generation).
  - Выполнена синхронизация и зафиксированы базовые версии промптов в Arize Phoenix Registry.
* **Развертывание на продуктовый VPS**:
  - Деплой обновлений и успешный перезапуск контейнеров на VPS (156-67-63-13.nip.io).

---



## [3.5.1] — 2026-08-06

### Изменено
* **Персонализация учетных записей для клиента «Гладкая»**:
  - Логин по умолчанию обновлен с `admin` на `gladkaya` в сервисах авторизации и интерфейсе.
  - Установлено имя мастера **«Татьяна Гладкая»** в Личном Кабинете CRM (`static/crm.html`).
  - Миграция учетных данных в базе данных SQLite и интеграция обновлений на продуктовый VPS.

---



## [3.5.0] — 2026-08-06

### Добавлено
* **Мульти-тенантная SaaS-архитектура для соло-мастеров**:
  - Создана таблица users в SQLite для хранения профилей мастеров (логин, хеш пароля, ФИО, телефон, адрес кабинета, роль).
  - Автоматическая миграция tenant_id во все таблицы базы данных (sessions, orders, clients, bookings).
  - Полная изоляция данных — каждый соло-мастер видит только свою базу клиентов, заявок и записей.
* **Авторизация по логину и паролю & Безопасность**:
  - Безопасное PBKDF2-SHA256 хеширование паролей.
  - Расширенные HMAC-токены сессий с зашитым payload (user_id, username, role).
  - Эндпоинты в api/auth.py: /api/auth/login (username + password), /api/auth/register (регистрация соло-мастеров) и /api/auth/check.
* **Обновление CRM панели (crm.html)**:
  - Редизайн окна входа с вводом логина и пароля мастера.
  - Виджет профиля мастера в шапке CRM (👤 Имя Мастера).

---


## [3.4.0] — 2026-08-05 — ⚡ Двухуровневый LID-резолвинг WhatsApp, редактирование клиентов в CRM и синхронизация статусов Telegram

### Добавлено
* **Двухуровневый сопоставитель LID и номеров WhatsApp (`LID Resolution`)**:
  - Двойное извлечение контактов через Puppeteer / `wwebjs` API (`getContactById`, `msg.getContact`, Store models) в `whatsapp_bridge/index.js`.
  - Автоматическое сопоставление виртуальных идентификаторов `75179...` / `@lid` с реальными номерами `+7...`.
  - В `core/utils.py` добавлены функции `resolve_real_phone()` с транслитерацией имён (латиница ↔ кириллица) и сопоставлением по сессиям SQLite, а также `format_display_phone()`.
* **Управление и редактирование клиентов в CRM (`crm.html`)**:
  - Модальное окно редактирования данных клиента (ФИО, телефон, баланс) и эндпоинт `PUT /api/clients/{id}` в `api/admin.py`.
  - Живой поиск клиентов в таблице базы по имени и номеру телефона.
* **Синхронизация статусов и уведомления мастеров в Telegram**:
  - В `services/order_service.py` и `api/telegram.py` добавлена привязка мастеров/сотрудников к заказам с отправкой Telegram-уведомлений.
  - Трансляция и индикация рабочих статусов (активен / пауза).

### Изменено
* **Улучшение стабильности WhatsApp Bridge**:
  - Очистка lock-файлов при старте, уничтожение повисшего клиента (`client.destroy()`) и автоматический повтор подключения каждые 5 секунд при ошибках инициализации.
* **Обновление маркетинговых пресетов в дашборде**:
  - В `static/final_index.html` и `services/campaign_manager.py` добавлены быстрые шаблоны промптов ("Акция", "Напомнить о креме", "Напомнить о процедуре").

---

## [3.3.0] — 2026-08-03 — 🛡️ SSL/HTTPS, Health-check, Панель мастера, автотесты промпта и Cron бэкапы

### Добавлено
* **Панель мастера (Замена CRM)**:
  - Интерактивный дашборд / панель мастера для отображения текущих заказов и записей клиентов в реальном времени, служащая полноценной локальной заменой тяжелым сторонним CRM.
* **SSL/HTTPS Поддержка**:
  - Настройка бесплатного SSL-сертификата Let's Encrypt в `crm-nginx.conf` для защиты данных клиентов.
* **Health-check эндпоинт (`/healthz`)**:
  - Добавлен эндпоинт `/healthz` в `main.py` с автоматической верификацией подключения к базе данных SQLite.
* **Автотест промпта**:
  - Создан скрипт `autotest_order_json.py` для автоматической проверки генерации `[ORDER_JSON]`.
* **Cron на VPS**:
  - Подтверждено расписание автозапуска скрипта резервного копирования `backup.sh`.

---

## [3.2.0] — 2026-07-30 — 🗑️ Управление клиентами и редизайн таблицы в CRM-дашборде

### Добавлено
* **Управление клиентами в CRM-дашборде**:
  - Кнопка редактирования контакта в виде карандаша (`✏️`) с удобным модальным окном изменения ФИО и телефона.
  - Кнопка удаления клиента (`🗑️`) напротив каждой записи в таблице базы клиентов с подтверждением действия.
  - Серверный API-эндпоинт `PUT/PATCH /api/clients/{client_id}`, `DELETE /api/clients/{client_id}` и метод `update_client()` в `database.py` для обновления и удаления клиентов с автоматической синхронизацией связанной истории записей.

### Изменено
* **Оптимизация интерфейса дашборда**:
  - Убраны столбцы «Баланс» и «Источник» из таблицы клиентов в CRM-дашборде.
  - Убран статический счетчик `(10)` с вкладки «База клиентов».

---

## [3.1.0] — 2026-07-30 — 🌸 Развертывание и изоляция тестирования агента «ИП Гладкая»

### Добавлено
* **Развертывание и настройка агента ИП Гладкая (Косметология)**:
  - Динамическая привязка активного бизнес-контекста `WHATSAPP_BUSINESS_TYPE` под направление `gladkaya`.
  - Полноценная поддержка загрузки и фильтрации клиентской базы ИП Гладкая (`database/gladkaya/clients.csv`) в дашборде Reactivator.
  - Добавление тестового профиля клиента (Владимир Аньянов `+7(900)131-29-82`) и автоматическая очистка прошлых сессий для моментального изолированного тестирования.

### Изменено
* **Улучшения мультиагентного ядра и вебхуков**:
  - Параметризованная загрузка клиентов по `business_type` в эндпоинтах `api/admin.py`.
  - Корректная обработка `WHATSAPP_BUSINESS_TYPE` в `api/whatsapp.py`.
  - Синхронизация локальной базы SQLite и продакшен-базы `crm.db` на VPS.

---

## [3.0.0] — 2026-07-29 — 🚀 Полноценная мультиагентная структура под 3 клиентов


### Добавлено
* **Поддержка третьего клиента — ИП Гладкая (Косметология)**:
  - Добавлен новый агент `gladkaya` в конфигурацию `config/agents_config.yaml`.
  - Создан специализированный промпт `prompts/gladkaya.md` для консультаций по подбору уходовой косметики и записи на процедуры.
  - Настроены карточки уходовых средств и процедур в веб-интерфейсе.

### Изменено
* **Рефакторинг ключей клиентов и системных промптов**:
  - `cyberschool` → `new_generation` (файл промпта: `prompts/new_generation.md`).
  - `salon` → `forma` (файл промпта: `prompts/forma.md`).
  - Обновлена логика распределения заказов и fallback-промптов в `llm.py`, `services/order_service.py`, `register_webhooks.py`, `setup_ngrok.py` и `static/script.js`.

---

## [2.9.0] — 2026-07-27 — 🚀 Миграция на собственный WhatsApp Bridge

### Добавлено
* **Собственный сервис-мост для WhatsApp (`whatsapp_bridge`)**:
  - Полный отказ от стороннего платного сервиса Green-API и переход на локальный микросервис (`whatsapp_bridge`) в Docker.
  - Мгновенная доставка входящих/исходящих сообщений, высокая надежность и автономия.
  - Прямая интеграция с FastAPI в едином `docker-compose` окружении.

### Изменено
* **Обновление роутеров и сервисов WhatsApp**:
  - Переработаны `api/whatsapp.py` и `services/whatsapp_service.py` под прямое взаимодействие с `whatsapp_bridge`.
  - Обновлен веб-дашборд (`static/final_index.html`) для корректного отслеживания статуса и сообщений моста.

---

## [2.8.0] — 2026-07-27 — 🔥 Продакшен Релиз (Production Ready)

### Добавлено
* **Готовая версия для Продакшена (Production Release)**:
  - Проект полностью подготовлен, проверен и протестирован для работы в коммерческом продакшене.
  - Полный сквозной цикл от автоматических WhatsApp рассылок до мгновенной перегрузки в CRM Битрикс24 и AlfaCRM.

### Исправлено
* **Исправление вывода статистики спящих клиентов на веб-дашборде**:
  - Карточка «Всего спящих» (`#total-clients`) теперь корректно отображает счетчик неактивированных клиентов (`stats.sleeping`) вместо общего количества клиентов в базе.

### Улучшено
* **Стабильность гибридного режима и VPS деплоя**:
  - Подтверждена мгновенная заморозка ИИ-ассистента при ответе живого оператора.
  - Оптимизирована сборка Docker-контейнеров и автоматический деплой на VPS.


## [2.7.4] — 2026-07-27

### Добавлено
* **Визуальные уведомления и баннер диалогов на паузе в веб-интерфейсе**:
  - Добавлен красный пульсирующий баннер-предупреждение (paused-alert-banner) в дашборде Reactivator при наличии клиентов, ожидающих ответа оператора.
  - Добавлен динамический чип-счетчик диалогов на паузе (adge-chip-count).

### Исправлено
* **Мгновенная пауза ИИ при ответе живого оператора**:
  - При отправке исходящего сообщения оператором через WhatsApp/Telegram сессия мгновенно и синхронно переводится в режим i_paused=True в БД.
  - Исключена вероятность перебивания оператора ИИ-ботом при ручном диалоге.

* **Оптимизация фоновой обработки вебхуков**:
  - Заменен HTTP self-invocation в pi/whatsapp.py на прямые фоновые потоки 	hreading.Thread.
  - Улучшена дедупликация входящих/исходящих вебхуков через _processing_messages и _processed_messages.

### Изменено
* **Уточнения промптов**:
  - Небольшие доработки инструкций ассистентов в prompts/salon.md и prompts/cyberschool.md.

---


Все ключевые изменения в проекте «ИИ-Администратор Мульти-Бизнес» будут фиксироваться в этом файле.

## [2.7.3] — 2026-07-17

### Добавлено
* **Новые utility-скрипты для поддержки**:
  - `delete_client.py` — скрипт для удаления клиентов из базы данных.
  - `GITHUB_RELEASE_SKILL.md` и `create_release*.ps1` — автоматизация создания релизов.

### Изменено
* **Обновление базы клиентов**: Актуализирован файл `Forma Customers DB/cleaned_clients_july.csv` с актуальными данными.

## [2.7.2] — 2026-07-17

### Добавлено
* **Настраиваемый режим разрешения неизвестных отправителей WhatsApp**:
  - Добавлена опция `WHATSAPP_ALLOW_UNKNOWN_SENDERS=true` в `.env.example` для тестирования WhatsApp без клиентской базы.
  - Позволяет временно отключить проверку базы клиентов (по умолчанию выключено для безопасности реактивации).

* **Новые вспомогательные скрипты для диагностики**:
  - `check_orders.py` — скрипт для проверки заказов и диагностики CRM-интеграций.
  - `check_telegram.py` — скрипт для тестирования Telegram-бота локально.

### Исправлено
* **Улучшение обработки вебхуков WhatsApp**:
  - Оптимизирован механизм self-invocation через динамическое определение порта сервера.
  - Улучшена обработка входящих сообщений с проверкой инициации сессии.
  - Добавлена защита от дублирования сообщений через `_processed_messages` и `_processing_messages`.

* **Нормализация телефонов**:
  - Улучшена функция `normalize_phone()` во всех сервисах для корректного мэтчинга номеров в формате `7XXXXXXXXXX`.
  - Исправлено сравнение телефонов клиентов при проверке базы данных в `campaign_manager.py`.

* **Обновление базы знаний салона**:
  - Добавлены актуальные сведения о сервисах салона красоты «Форма» в `knowledge_base/salon_kb.txt`.

### Изменено
* **Регистрация вебхуков**:
  - Обновлен `register_webhooks.py` для корректной работы с текущими эндпоинтами.

---

## [2.7.1] — 2026-07-15

### Добавлено
* **Настраиваемый режим разрешения неизвестных отправителей WhatsApp**:
  - Добавлена опция `WHATSAPP_ALLOW_UNKNOWN_SENDERS=true` в `.env.example` для тестирования WhatsApp без клиентской базы.
  - Позволяет временно отключить проверку базы клиентов (по умолчанию выключено для безопасности реактивации).

### Исправлено
* **Улучшение обработки вебхуков WhatsApp**:
  - Оптимизирован механизм self-invocation через динамическое определение порта сервера.
  - Улучшена обработка входящих сообщений с проверкой инициации сессии.
  - Добавлена защита от дублирования сообщений через `_processed_messages` и `_processing_messages`.

* **Нормализация телефонов**:
  - Улучшена функция `normalize_phone()` во всех сервисах для корректного мэтчинга номеров в формате `7XXXXXXXXXX`.

## [2.7.1] — 2026-07-13

### Изменено
* **Отключение голосового ассистента и аудио**:
  - Полностью отключен и удален агент "Личный бизнес-ассистент" (`prompts/assistant.md` и конфигурация `config/agents_config.yaml`).
  - Полностью отключена обработка аудиосообщений в Telegram (`api/telegram.py` возвращает предупреждение, модуль `audio_service.py` удален).
  - На схеме архитектуры в `README.md` удалены все блоки работы со звуком/Whisper API.
* **Переход DeepSeek на AI Tunnel**:
  - На схеме архитектуры `README.md` исправлен путь запросов DeepSeek: теперь они идут напрямую через AI Tunnel, а не через прямой DeepSeek API.

## [2.7.0] — 2026-07-13

### Добавлено
* **Мониторинг Uptime Kuma**:
  - Добавлен официальный образ `uptime-kuma` в `docker-compose.yml`.
  - Реализован HTTP-эндпоинт `/api/system-health` (в `api/admin.py`), проверяющий ресурсы хоста: место на диске, RAM и CPU с настраиваемыми порогами срабатывания.
* **Резервное копирование (rclone)**:
  - Создан bash-скрипт `backup.sh` для создания горячей копии SQLite базы данных (`crm.db`), сжатия в gzip и отправки в Google Drive через `rclone`.
  - Реализована автоматическая ротация локальных архивов (удаление копий старше 7 дней).
* **Нормализация телефонов**:
  - Внедрена единая нормализация номеров телефонов в формат `7XXXXXXXXXX` в `services/order_service.py` и во всех CRM-маршрутах для стабильного мэтчинга клиентов в базах данных.

### Изменено
* **Брендинг Reactivator**:
  - Изменены заголовок и приветственные фразы FastAPI-приложения на "Reactivator" в `main.py`.
  - Обновлена таблица мониторов и добавлена подробная инструкция по резервному копированию в `README.md`.

## [2.6.2] — 2026-07-10

### Исправлено
* **Arize Phoenix Cost & Token Metrics (Complete Fix)**:
   - **Настоящее исправление**: Добавлена переменная `USD_TO_RUB_RATE=74.77` в `.env.example` для корректной конвертации валют.
   - **Обновлены цены DeepSeek**: Исправлено ценообразование в `metrics.py` - DeepSeek V4 Flash теперь использует ~$0.014/1K input, ~$0.028/1K output (эквивалент в RUB для отображения в Phoenix).
   - **Добавлена функция-помощник**: `calculate_cost_usd()` в `llm.py` для удобного расчета стоимости непосредственно в USD.
   - **Теперь графики "Cost", "Top models by cost" и "Top models by tokens" в Arize Phoenix корректно отображают значимые значения**.

## [2.6.1] — 2026-07-10

### Исправлено
* **Arize Phoenix Cost & Token Metrics**: Добавлены атрибуты стоимости и токенов для LLM-спанов:
   - В `llm.py`: Для DeepSeek (deepseek-v4-flash) добавлена расчет и установка `LLM_COST_PROMPT`, `LLM_COST_COMPLETION`, `LLM_COST_TOTAL` и `StatusCode.OK`.
   - В `llm.py`: Для YandexGPT исправлена установка атрибутов стоимости (были рассчитывались, но не устанавливались).
   - Теперь графики "Cost", "Top models by cost" и "Top models by tokens" в Arize Phoenix корректтно отображают данные.

## [2.6.0] — 2026-07-10

### Изменено
* **WhatsApp: Режим только реактивации (ограничение по клиентской базе)**:
   - Бот теперь отвечает **только клиентам из клиентской базы** (`Forma Customers DB/Очищенные_клиенты_июль.csv`).
   - Добавлена функция `is_client_in_database()` в `services/campaign_manager.py` для проверки номера телефона.
   - В `api/whatsapp.py` добавлена критическая проверка: если номер не в базе → сообщение игнорируется.
   - Это предотвращает боту отвечать на обращения от случайных людей, не являющихся клиентами салона.
   - Интерфейс реактивации остаётся прежним: администратор может вмешиваться в диалог, ставить ИИ на паузу и возвращать управление боту.

## [2.5.0] — 2026-07-09

### Исправлено
* **WhatsApp: Бот не отвечает на персональные сообщения от спящих клиентов**:
   - Добавлена проверка инициации сессии в `process_whatsapp_incoming_bg`.
   - Сессия считается инициированной, если: есть история сообщений, либо `reactivation_message` (бот написал первым в рамках рассылки), либо флаг `session_active` (был ручной ответ оператора).
   - Это предотвращает боту отвечать на персональные сообщения, которые ему не были направлены (как в случае с Ириной Чумаковой).
* **WhatsApp: Установка флага session_active при ручном ответе оператора**:
   - При ручной отправке сообщения оператором бот автоматически переводит сессию в режим инициированной, чтобы ИИ мог отвечать на ответы клиента после его ручного ответа.

## [2.4.0] — 2026-07-09

### Добавлено
* **Миграция телеметрии: Langfuse → Arize Phoenix**:
  - Удалён модуль `langfuse_metrics.py`; создан новый `metrics.py` на базе нативного OpenTelemetry (OTLP/HTTP Protobuf).
  - Инициализация трейс-провайдера через `phoenix.otel.register()` — один вызов при старте приложения в `main.py`.
  - Добавлен декоратор `@observe(name)` для автоматической трассировки любой sync/async функции с простановкой статуса `OK`/`ERROR` через OTEL `StatusCode`.
  - Добавлен контекст-менеджер `propagate_attributes(session_id, metadata)` для передачи `session_id` и бизнес-метаданных во все дочерние спаны (сессии Phoenix Sessions).
  - Добавлена интеграция с **Phoenix Prompt Registry**: функция `get_phoenix_prompt()` с in-memory кэшем (TTL 5 мин) — аналог Langfuse Prompt Registry.
  - Добавлен Phoenix Client (`phoenix.client.Client`) для управления промптами через REST API.
  - Переменные окружения: `PHOENIX_API_KEY`, `PHOENIX_PROJECT_NAME`, `PHOENIX_BASE_URL`, `USE_PHOENIX_PROMPT_REGISTRY`.
  - Зависимости обновлены: удалён `langfuse`, добавлены `arize-phoenix-otel>=0.16.0`, `arize-phoenix-client`, `openinference-semantic-conventions>=0.1.0`.

### Изменено
* **Трассировка LLM-вызовов**:
  - Все точки входа (`api/telegram.py`, `api/whatsapp.py`, `api/maxbot.py`, `api/chat.py`) обёрнуты в `@observe("request_handler")` с корректным `SpanKind.SERVER`.
  - В `llm.py`: каждый вызов провайдера (DeepSeek, YandexGPT) оборачивается в OTEL-спан с атрибутами `llm.model_name`, `llm.input_token_count`, `llm.output_token_count`, `llm.token_count.total`, `llm.latency_ms`.
  - Span `kind` явно задаётся как `SpanKind.CLIENT` для LLM-вызовов и `SpanKind.SERVER` для HTTP-хендлеров — Phoenix больше не показывает «unknown».
  - Span `status` явно задаётся `OK`/`ERROR` — Phoenix больше не показывает «undefined».
* **RAG-поиск**: `rag_search.py` обёрнут в `@observe("rag_search")` для видимости в Phoenix.
* **CRM-интеграция**: `services/crm_service.py` — трассировка шагов создания лида/записи в Bitrix24, AlfaCRM, Frontpad.
* **`.env.example`**: Удалены переменные Langfuse (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`); добавлены переменные Phoenix.

### Удалено
* `langfuse_metrics.py` — полностью удалён. Весь функционал заменён `metrics.py`.
* Зависимость `langfuse` удалена из `requirements.txt`.

---

## [2.3.0] — 2026-07-09

### Изменено
* **Рефакторинг LLM-адаптера**:
  - Файл `yandex_gpt.py` переименован в `llm.py`, отражая переход на использование DeepSeek и других провайдеров, не ограничиваясь YandexGPT.
  - Обновлены все импорты и логи в точках входа FastAPI, сервисах и автотестах для корректного использования нового модуля.
  - Сохранена обратная совместимость вызова `call_yandex_gpt` через псевдоним внутри `llm.py`.

## [2.2.0] — 2026-07-05

### Добавлено
* **Интеграция Реактиватора базы клиентов и интерактивный Dashboard**:
  - Полное слияние автономного модуля реактивации с основным FastAPI приложением на порту 8000.
  - Разработка единого веб-интерфейса управления (`static/final_index.html`) с поиском клиентов, фильтрацией по статусам реактивации и интерактивным чатом.
  - Поддержка авто-обновления лога чата в реальном времени (каждые 3 секунды) для отслеживания входящих сообщений.
  - Кнопка быстрой вставки черновика рассылки и текстовое поле для ручной отправки сообщений в WhatsApp.
  - Живая статистика кампаний реактивации: подсчет ROI, динамический расчет клиентов на балансе и корректное распознавание депозитов (парсинг выражений вроде `1 000,00 р.`).

### Исправлено
* **WhatsApp self-invocation (свободные порты)**:
  - Порт self-invocation в `api/whatsapp.py` теперь определяется динамически из параметров входящего вебхука, что гарантирует работу как локально на порту `8000` (в обход кэша сокетов), так и в Docker-контейнере на порту `8080`.
  - Удален отладочный эндпоинт `/api/debug-path` из `main.py` для чистоты кода на боевом сервере.

## [2.1.1] — 2026-07-03

### Изменено
* **Миграция инфраструктуры с Яндекс.Облака на турецкий VPS**:
  - Полный перевод проекта с Yandex Cloud Serverless Containers на VPS в Турции (Turkish VPS).
  - Устранены проблемы с доступом Telegram к Яндекс.Облаку — теперь прямой доступ без необходимости Cloudflare Workers прокси.
  - Упрощена архитектура: исключены промежуточные сервисы и прокси, теперь прямой доступ к API.
  - Деплой теперь происходит через простой `docker-compose up -d` без сложных настроек Yandex Cloud.
  - Улучшена стабильность и снижена задержка за счет прямого соединения.
  - Сэкономлены ресурсы: нет необходимости в Cloudflare Worker и YDB (используется SQLite).

## [2.1.0] — 2026-07-03

### Исправлено
* **Критический фикс WhatsApp self-invocation (VPS-деплой)**:
  - Устранена ошибка, при которой бот получал сообщения от клиентов, но не отвечал после переноса на VPS.
  - Корень проблемы: self-invocation строил URL из `request.base_url`, что приводило к отправке запроса через nginx. Nginx перехватывал `POST` как `GET` (HTTP 405) из-за редиректа HTTP → HTTPS (301), и обработчик фоновой очереди никогда не вызывался.
  - **Фикс**: URL self-invocation заменён на `http://127.0.0.1:8080` — прямой вызов внутрь контейнера, минуя nginx (`api/whatsapp.py`).
  - **Фикс**: Таймаут self-invocation увеличен с 5 сек до 60 сек, чтобы LLM успевал сформировать ответ до разрыва соединения.
* **Переустановка вебхука Green-API после переноса на VPS**:
  - Вебхук Green-API сбрасывается при смене хостинга. Добавлены скрипты `set_green_api_webhook.py` и `check_green_api_webhook.py` для быстрой диагностики и переустановки вебхука через API.
  - Вебхук установлен через `setSettings` с корректными флагами `incomingWebhook=yes` и `outgoingMessageWebhook=yes`.

### Добавлено
* **Вспомогательные скрипты для эксплуатации**:
  - `check_green_api_webhook.py` — диагностика состояния Green-API: статус авторизации инстанса (`getStateInstance`) и текущий URL вебхука (`getSettings`).
  - `set_green_api_webhook.py` — быстрая переустановка вебхука Green-API на нужный URL через `setSettings`.
  - `crm-nginx.conf` / `crm-nginx-8443.conf` — конфиги nginx для VPS-деплоя (HTTPS на 443 и альтернативный порт 8443).

---

## [2.0.0] — 2026-06-30

### Добавлено
* **Интеграция с WhatsApp (Green-API)**:
  - Добавлен API-роутер [whatsapp.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/api/whatsapp.py) для приема вебхуков от Green-API (обработка входящих сообщений, поиск по базе знаний, генерация ответов через YandexGPT).
  - Создан сервис [whatsapp_service.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/whatsapp_service.py) для отправки текстовых сообщений с повторными попытками (retries) и поддержкой MOCK-режима.
  - Реализован менеджер рассылок [campaign_manager.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/campaign_manager.py) для массовых рассылок по клиентской базе (например, рассылки с акциями на педикюр/маникюр/брови/кресло Кегеля от лица бота-администратора Анатолия).
  - Внедрен эвристический анализ пола клиентов по имени, отчеству и ключевым словам для повышения CTR рассылок.
* **Интеграция салона красоты «Форма» с CRM Битрикс24**:
  - Обновлен файл [agents_config.yaml](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/config/agents_config.yaml) и коннектор [crm_service.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/crm_service.py) для миграции салона красоты с Frontpad на Bitrix24 CRM.
  - Заявки автоматически регистрируются в CRM Битрикс24 с тегом `салон-красоты` и подробным комментарием (услуга, время, мастер).
* **Личный бизнес-ассистент**:
  - В промпты добавлен новый агент `assistant` ("Личный бизнес-ассистент" в [assistant.md](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/prompts/assistant.md)) для расшифровки и анализа голосовых сообщений, извлечения задач и дедлайнов.
  - Обновлен скрипт регистрации вебхуков [register_webhooks.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/register_webhooks.py) для поддержки вебхуков бизнес-ассистента.
* **Автоматическое форматирование Telegram**:
  - Реализована функция `markdown_to_html` в [telegram_service.py](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/services/telegram_service.py) для автоматического преобразования Markdown-разметки (жирный, курсив, код, ссылки) в HTML перед отправкой, что предотвращает падения Telegram API при неверном синтаксисе разметки.
* **Интерфейс консоли**:
 





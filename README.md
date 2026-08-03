# Умный реактиватор базы клиентов (FastAPI + YandexGPT + CRM Bridge)

![Version](https://img.shields.io/badge/version-3.3.0-blue) ![Python](https://img.shields.io/badge/python-3.11-green) ![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688) ![Docker](https://img.shields.io/badge/docker-ready-blue) [![Deployed on Turkish VPS](https://img.shields.io/badge/Deployed%20on-Turkish%20VPS-success)]() [![Observability](https://img.shields.io/badge/Observability-Arize%20Phoenix-purple)](https://app.phoenix.arize.com)

Этот проект представляет собой систему умной реактивации «спящей» базы клиентов, которая автоматически генерирует персонализированные рассылки (с учетом депозитов и истории клиентов), отправляет их в WhatsApp через собственный мост (`whatsapp_bridge`), ведет интеллектуальный диалог с ответившими клиентами с помощью ИИ-ассистента (на базе DeepSeek/YandexGPT), позволяет оператору вручную перехватывать управление и автоматически отправляет готовых лидов/записи в CRM-системы (Битрикс24, AlfaCRM) и Telegram-уведомления администратору.

**🚀 Статус**: Проект в коммерческом продакшене! Перенесен на турецкий VPS — работает напрямую без промежуточных прокси.

---

## 🌟 Основные возможности

1. **Поддержка 3 направлений бизнеса**:
   * 🚀 **IT-школа "Новое Поколение"** (`new_generation`) — интеграция с AlfaCRM, запись на бесплатный пробный урок.
   * 🌸 **Салон красоты и здоровья "Форма"** (`forma`) — бронирование бьюти-услуг и мастеров с интеграцией в CRM Битрикс24.
   * ✨ **Косметология "ИП Гладкая"** (`gladkaya`) — консультация по подбору уходовой косметики и запись на процедуры.

2. **Интеграция с мессенджерами и каналами связи**:
   * **Telegram-бот** — прием сообщений через вебхуки, отправка форматированного HTML с автоматическим преобразованием разметки Markdown в HTML.
   * **MaxBot (VK Teams)** — поддержка работы в корпоративном мессенджере с изоляцией сессий по токенам.
   * **WhatsApp (Собственный мост / `whatsapp_bridge`)** — модуль прямого взаимодействия с WhatsApp без сторонних платных сервисов.
   * **Умные рассылки** — менеджер рассылок по базе клиентов с эвристическим определением пола (имени/отчества) для персонализации текстов.

3. **CRM-интеграции**:
   * **AlfaCRM API v2** — двухэтапная авторизация (получение сессионного токена) и создание карточек клиентов в статусе лидов с примечаниями и контактными данными.
   * **Bitrix24 REST API** — создание лидов через входящие вебхуки с деталями записи для салона "Форма" с тегом `салон-красоты`.

4. **Интеллектуальный разбор диалога (YandexGPT / DeepSeek)**:
   * Использование системных промптов с жесткими правилами валидации данных (запрет оформления без телефона/имени/адреса).
   * Нормализация и маппинг альтернативных ключей в JSON для повышения отказоустойчивости.
   * Извлечение блока данных в тегах `[ORDER_JSON] ... [/ORDER_JSON]`.

5. **Контейнеризация**:
   * Наличие `Dockerfile` и `docker-compose.yml` для продакшен-развертывания в облачных средах и VPS.

6. **Продвинутый Context Engineering & Эвалуация**:
   * **Separation of Concerns**: Системные промпты вынесены в файлы Markdown (`prompts/*.md`) и могут динамически загружаться из **Phoenix Prompt Registry** без перезапуска сервера.
   * **Token-based Truncation**: История диалога обрезается по фактическому лимиту токенов вместо жесткого среза по сообщениям.
   * **Entity Memory (Session State)**: Накопление извлеченных данных клиента в SQLite и их автоматическая инжекция в системный контекст.
   * **Проактивное расписание**: Кэшируемый предзапрос свободных слотов из AlfaCRM для проактивного предложения свободных окон.

---

## 🏗️ Миграция инфраструктуры (на Turkish VPS)

Проект работает на турецком VPS с Docker Compose.

| Компонент | Значение |
|---|---|
| **Хостинг** | Turkish VPS с Docker |
| **БД сессий** | SQLite (`crm.db`) |
| **Прокси** | nginx reverse proxy |
| **Деплой** | `deploy_vps.ps1` (`docker-compose up -d --build`) |

---

## 📊 Архитектура системы

```mermaid
flowchart TD
    TGClient["Пользователь Telegram"]
    WhaClient["Пользователь WhatsApp"]
    WebClient["Веб-интерфейс сайта"]

    subgraph VPS["Turkish VPS (Docker)"]
        subgraph FastAPI["FastAPI Backend"]
            WebhookEP["telegram.py /api/telegram/webhook"]
            WhaEP["whatsapp.py /api/whatsapp/webhook"]
            ChatEP["chat.py /api/chat"]

            Services["Бизнес-логика & Services"]
            AgentMgr["agent_manager.py"]
            SessionMgr["database.py"]
            Parser["Парсер JSON"]
        end
        SQLiteDB[(SQLite: crm.db)]
    end

    subgraph AI_Engines["ИИ Провайдеры"]
        CallLLM["llm.py"]
        YGPT["YandexGPT API"]
        AITunnel["DeepSeek / AI Tunnel"]
    end

    subgraph CRMs ["CRM-системы"]
        AlfaCRM["AlfaCRM"]
        Bitrix24["Bitrix24"]
    end

    TGClient --> WebhookEP
    WhaClient --> WhaEP
    WebClient --> ChatEP

    WebhookEP --> Services
    WhaEP --> Services
    ChatEP --> Services

    Services <--> SessionMgr
    SessionMgr <--> SQLiteDB

    Services --> AgentMgr
    AgentMgr <--> CallLLM
    CallLLM <--> YGPT
    CallLLM <--> AITunnel

    Parser --> CRMs
```

---

## 🛠️ Структура проекта

* `knowledge_base/` — мульти-арендная база знаний (RAG) и [PROJECT_KNOWLEDGE_BASE.md](file:///c:/Users/vanya/Antigravity%20Projects/Corporate/AI%20Admin/knowledge_base/PROJECT_KNOWLEDGE_BASE.md) (стратегия PMF, анализ аудитории, журнал решений).
* `main.py` — точка входа FastAPI.
* `config/agents_config.yaml` — конфигурация агентов и клиентов (`new_generation`, `forma`, `gladkaya`).
* `prompts/` — системные промпты по направлениям (`new_generation.md`, `forma.md`, `gladkaya.md`).
* `api/` — маршруты контроллеров (`telegram.py`, `chat.py`, `admin.py`, `whatsapp.py`).
* `services/` — бизнес-логика (работа с заказом, чатом, CRM, рассылками).
* `agent_manager.py` — менеджер ИИ-агентов.
* `llm.py` — адаптер для вызова YandexGPT / DeepSeek и загрузки промптов.
* `database.py` — сессии и хранение данных в SQLite (`crm.db`).
* `static/` — интерактивный веб-дашборд и симулятор чата.

---

## 🚀 Быстрый запуск

### 1. Локальный запуск (Python)

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Приложение будет доступно по адресу [http://localhost:8000](http://localhost:8000).

### 2. Деплой на VPS

```powershell
.\deploy_vps.ps1
```

---

## 💾 Резервное копирование

Скрипт `backup.sh` автоматизирует создание горячих бэкапов SQLite базы данных `crm.db` и выгрузку в Google Drive через `rclone`.

```cron
0 3 * * * /app/crm-backend/backup.sh >> /app/crm-backend/backups/backup.log 2>&1
```

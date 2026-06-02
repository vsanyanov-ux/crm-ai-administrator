# ИИ-Администратор Мульти-Бизнес (FastAPI + YandexGPT + CRM Bridge)

Этот проект представляет собой интеллектуального ИИ-ассистента (администратора), способного вести диалог с клиентами, консультировать их по услугам, собирать необходимые контактные данные и автоматически регистрировать заказы/лиды в CRM-системах.

Проект поддерживает **мульти-сценарный режим** для различных сфер бизнеса, а также интеграцию с Telegram-ботом через вебхуки.

---

## 🌟 Основные возможности

1. **Поддержка 4 направлений бизнеса**:
   * 🍕 **Пиццерия "Pizza da Mamma"** (интеграция с Frontpad CRM, сценарий апсейла соусов/напитков).
   * 🚀 **Детская кибершкола "Кибершкола"** (интеграция с AlfaCRM, запись на бесплатный пробный урок).
   * 🏢 **Агентство недвижимости "Royal Estate"** (запись на просмотр объектов, консультации по ипотеке).
   * 💅 **Салон красоты "Beauty Studio"** (бронирование услуг и мастеров).

2. **Две CRM-интеграции**:
   * **Frontpad API** — создание новых заказов с SKU товаров, адресом доставки и комментариями.
   * **AlfaCRM API v2** — двухэтапная авторизация (получение сессионного токена) и создание карточек клиентов в статусе лидов (`is_study=0`, `legal_type=1`) с примечаниями и контактными данными.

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

---

## 📊 Архитектура системы

Ниже представлена схема взаимодействия компонентов системы от пользовательского ввода до отправки данных в CRM-системы:

```mermaid
graph TD
    %% Actors and Interfaces
    WebClient["Веб-интерфейс (Сайт)"]
    TGClient["Пользователь Telegram"]
    
    %% Backend FastAPI
    subgraph FastAPI ["FastAPI Backend (main.py)"]
        ChatEP["/api/chat (Чат-виджет)"]
        WebhookEP["/api/telegram/webhook (Telegram)"]
        SessionMgr["Управление сессиями (sessions)"]
        Parser["Парсер и Валидатор заказов"]
    end
    
    %% AI Processing
    subgraph AI ["Интеллектуальная обработка"]
        YGPT["YandexGPT Bridge (yandex_gpt.py)"]
    end
    
    %% CRM Integrations
    subgraph CRM_Bridge ["CRM Интеграции"]
        AlfaAPI["AlfaCRM API Client (alfacrm_api.py)"]
        FrontpadAPI["Frontpad API Client (frontpad_api.py)"]
    end
    
    %% External CRMs
    AlfaCRM["AlfaCRM Cloud (Филиал №4)"]
    Frontpad["Frontpad CRM"]

    %% Connections
    WebClient --> ChatEP
    TGClient --> WebhookEP
    
    ChatEP --> SessionMgr
    WebhookEP --> SessionMgr
    
    SessionMgr <--> YGPT
    
    YGPT -- "Сырой текст + [ORDER_JSON]" --> Parser
    
    Parser -- "Валидный Лид (Кибершкола)" --> AlfaAPI
    Parser -- "Валидный Заказ (Пиццерия)" --> FrontpadAPI
    
    AlfaAPI -- "Авторизация + POST /customer/create" --> AlfaCRM
    FrontpadAPI -- "POST new_order" --> Frontpad
```

---

## 🛠️ Структура проекта

* `main.py` — основной веб-сервер на FastAPI. Обрабатывает диалоги через веб-интерфейс и вебхуки Telegram.
* `yandex_gpt.py` — модуль работы с YandexGPT API. Содержит системные промпты для всех видов бизнеса, логику парсинга и очистки ответов.
* `alfacrm_api.py` — модуль интеграции с AlfaCRM (авторизация по API-ключу, создание лида).
* `frontpad_api.py` — модуль интеграции с Frontpad API (создание заказа).
* `Dockerfile` / `docker-compose.yml` — файлы для сборки и запуска Docker-контейнера.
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

1. Запустите сервер (локально или в Docker).
2. Пробросьте локальный порт наружу с помощью ngrok или localtunnel:
   ```bash
   npx localtunnel --port 8000
   ```
3. Скопируйте полученный HTTPS-адрес (например, `https://clever-lands-win.loca.lt`).
4. Зарегистрируйте вебхук в Telegram, выполнив запрос в браузере или через curl:
   ```text
   https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=<ВАШ_HTTPS_АДРЕС>/api/telegram/webhook
   ```
5. Перейдите в Telegram, найдите бота и отправьте `/start`. Диалог начнется автоматически!

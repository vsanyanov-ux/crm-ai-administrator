# Skill: VPS Deployment (Turkish VPS)

Автоматический деплой FastAPI-приложения на турецкий VPS через SSH/SCP.

## Быстрый старт

### Один клик деплой
```powershell
.\deploy\deploy_vps.ps1
```

### С кастомными параметрами
```powershell
.\deploy\deploy_vps.ps1 -SshUser root -SshHost your-domain.com -DestDir /app/your-app
```

## Что делает скрипт

| Этап | Описание |
|------|----------|
| 1 | Фильтрует файлы (исключает .git, .venv, __pycache__, crm.db, .env) |
| 2 | Создает ZIP-архив проекта |
| 3 | Загружает архив на VPS через SCP |
| 4 | Распаковывает и запускает `docker compose up -d --build` |
| 5 | Очищает временные файлы |

## Требования

- PowerShell 7+
- SSH-ключи настроены для доступа к VPS
- Docker + Docker Compose установлены на VPS
- Порт 80/443 проброшены на VPS

## Файлы, исключаемые из деплоя

- `.git/` — репозиторий
- `.venv/` — виртуальное окружение
- `__pycache__/` — кеш Python
- `.vscode/` — настройки VS Code
- `crm.db` — база данных (сохраняется на VPS)
- `.env` — производственные переменные (не перезаписываются)
- `yc-sa-key.json` — сервисный аккаунт Яндекса
- `logs*.txt` — логи

## Проверка после деплоя

```bash
# Проверить API
curl https://156-67-63-13.nip.io/health

# Проверить контейнеры на VPS
ssh root@156-67-63-13.nip.io "docker compose ps"

# Логи сервиса
ssh root@156-67-63-13.nip.io "docker compose logs web --tail 50"
```

## SSH-настройка (один раз)

```bash
# Скопировать публичный ключ на VPS
ssh-copy-id root@156-67-63-13.nip.io

# Или добавить вручную
cat ~/.ssh/id_rsa.pub | ssh root@156-67-63-13.nip.io "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

## Автоматизация (опционально)

### Git hook для автодеплоя
```bash
# .git/hooks/pre-push
#!/bin/sh
pwsh -ExecutionPolicy Bypass -File deploy/deploy_vps.ps1
```

### Планировщик (Cron на VPS)
```bash
# Автобэкап базы
0 3 * * * /app/crm-backend/backup.sh
```

## Troubleshooting

| Проблема | Решение |
|----------|---------|
| Permission denied | Проверить SSH-ключ, добавить `ssh-copy-id` |
| Port already in use | `docker compose down` перед деплоем |
| .env не обновляется | Удалить `.env` из исключений или вручную скопировать |

## Структура проекта

```
├── main.py              # Точка входа FastAPI
├── requirements.txt       # Python зависимости
├── Dockerfile           # Docker образ (python:3.11-slim)
├── docker-compose.yml     # web (8080) + uptime-kuma (3001)
├── api/                 # API роутеры
├── services/            # Бизнес-логика
├── core/                # Утилиты
├── knowledge_base/      # RAG база знаний
├── prompts/             # Системные промпты
└── static/              # Веб-интерфейс
```

## Переменные окружения (.env)

| Переменная | Описание |
|-----------|----------|
| `YANDEX_API_KEY` | API ключ YandexGPT |
| `TELEGRAM_BOT_TOKEN` | Токен Telegram бота |
| `BITRIX24_WEBHOOK_URL` | Webhook Bitrix24 |
| `PHOENIX_API_KEY` | Ключ Phoenix (observability) |

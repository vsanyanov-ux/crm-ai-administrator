# Skill: VPS Deployment (российский VPS, 152-ФЗ)

Регламент выкладки AI Admin на боевой VPS в юрисдикции РФ: сборка ZIP → SCP → `docker compose build/up` → проверка.

> ⚠️ Этот файл — справочник для человека. Для агента тот же регламент зарегистрирован как навык
> [`.agents/skills/vps-deployment/SKILL.md`](.agents/skills/vps-deployment/SKILL.md).
> Прежняя версия этого документа описывала турецкий VPS (`156-67-63-13.nip.io`) — инфраструктура переехала, см. ниже.

## 1. Целевая инфраструктура

| Параметр | Значение |
|---|---|
| Хост | `185.149.147.251` (РФ, локализация ПДн по 152-ФЗ) |
| SSH | `ubuntu@185.149.147.251` (ключ, без пароля) |
| Каталог проекта на сервере | `/app/crm-backend` |
| Домены | `aidaplatform.ru`, `aida-platform.ru` (+ `www`), тех.домен `185-149-147-251.nip.io` |
| Nginx | [`deploy/crm-nginx-ru.conf`](deploy/crm-nginx-ru.conf) — `listen 127.0.0.1:9443 ssl http2`, проксирует на `127.0.0.1:8003` (контейнер `web:8080`) и `127.0.0.1:10086` (xray) |
| Базы данных | SQLite-файлы в `/app/crm-backend` (`crm.db`, `gladkaya.db`, `test.db`), монтируются в контейнер как volumes |
| Проверка живости | `GET https://aida-platform.ru/api/system-health` → `200` (эндпоинта `/health` нет — отдаёт 404) |
| Бэкапы | [`deploy/backup.sh`](deploy/backup.sh): hot-copy через `sqlite3 .backup` → tar.gz → `rclone` в Google Drive (`gdrive:/`), хранение 7 дней в `/app/crm-backend/backups` |

## 2. Боевой деплой

```powershell
# Полный цикл с quality gate (рекомендуется)
pwsh -NoProfile -ExecutionPolicy Bypass -File .\deploy\deploy_ru_vps.ps1

# Кастомные параметры
pwsh -File .\deploy\deploy_ru_vps.ps1 -SshUser ubuntu -SshHost 185.149.147.251 -DestDir /app/crm-backend

# Аварийный деплой без прогонов (только если тесты уже прогонялись вручную)
pwsh -File .\deploy\deploy_ru_vps.ps1 -SkipEvals
```

> ℹ️ [`deploy/deploy_vps.ps1`](deploy/deploy_vps.ps1) — **legacy-скрипт для прежнего (турецкого) сервера**. Для прода в РФ не использовать; оставлен только для истории. Оба скрипта содержали дефект с несуществующим сервисом `whatsapp-bridge-forma` в команде сборки — исправлено в обоих.

### Что делает скрипт

| Этап | Действие |
|---|---|
| 0 | Quality gate: `python -m core.doctor --strict`, затем `python evals/run_regression_evals.py --mock --threshold 85`. Любой ненулевой код → деплой блокируется |
| 1 | Фильтрация файлов по `$excludePatterns` (см. §3) |
| 2 | Сборка staging-каталога и ZIP (`deploy_temp_ru.zip`) |
| 3 | `ssh mkdir -p $DestDir/tenants`, `scp` архива как `deploy_temp.zip`, синк `.env` |
| 4 | На сервере: `bash deploy/backup.sh` → `unzip -o` → `docker compose build web whatsapp-bridge max-bridge-test` → `docker compose up -d` → `import_cosmetics_from_excel.py` → `init_test_tenant.py` |
| 5 | Удаление локального ZIP |

Удалённый блок команд выполняется с `set -e`: падение любой команды (включая `docker compose build`) останавливает деплой и возвращает ошибку. Раньше этого не было — сборка молча падала, а `up -d` поднимал **старый** образ.

## 3. Что НЕ попадает в архив

`.git`, `.venv`, `__pycache__`, `.vscode`, `node_modules`, `max_sessions`, `tenants/`, `deploy_staging`, `artifacts`, `media_29036565`, `scratch`, `logs*.txt`, `yc-sa-key.json`, `.wwebjs_auth`, `deploy_temp*.zip`, `.env` и **все `*.db`**.

Следствия:
- **Базы данных на VPS не перезаписываются** деплоем — продовые данные (записи, клиенты) сохраняются.
- `.env` не в архиве, но копируется отдельно: сначала `deploy_staging/.env.vps`, иначе локальный `.env`.
- `-SyncDbs` **перезапишет продовые БД локальными снапшотами** из `deploy_staging/db_snapshot/`. Использовать только осознанно при первичной инициализации/миграции.

## 4. Проверка после деплоя

```bash
# Контейнеры
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose ps"

# Новый код реально в образе (не только на хосте!)
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose exec -T web grep -c '_is_reschedule_order' core/db/repositories/orders.py"

# Логи старта
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose logs web --tail 30"

# Публичная проверка
curl -s -o /dev/null -w "%{http_code}\n" https://aida-platform.ru/api/system-health   # ожидаем 200
```

Ожидаемые контейнеры: `crm-backend-web-1`, `whatsapp-bridge` (healthy), `max-bridge-test` (healthy), `uptime-kuma`, `phoenix`.

## 5. Известные ловушки

| Симптом | Причина | Решение |
|---|---|---|
| `🚨 DEPLOYMENT BLOCKED! System Doctor reported critical errors` | `core.doctor --strict` проверяет доступность `web.whatsapp.com:443` и `api.telegram.org` **с машины-деплоера**. Из корпоративной сети/РФ-провайдера они часто таймаутят — это не дефект кода | Прогнать `python evals/run_regression_evals.py --mock --threshold 95` вручную, затем деплой с `-SkipEvals` |
| `no such service: whatsapp-bridge-forma` и контейнер на старом коде | В команде `docker compose build` было имя сервиса, которого нет в [`docker-compose.yml`](docker-compose.yml) → compose падает целиком, а `up -d` берёт прежний образ | Исправлено: сервис убран, добавлен `set -e`. Всегда проверяйте образ через `grep` маркера нового кода (§4) |
| `attribute 'version' is obsolete` | Устаревший ключ в compose | Косметика, игнорируется |
| `Found orphan containers (whatsapp-bridge-forma)` | Остался контейнер от прежней версии compose | `docker compose up -d --remove-orphans` |
| После деплоя исчезли тестовые записи | `scripts/init_test_tenant.py` чистит демо-данные тестового ЛК (Денисова, Колдомасова) в `test.db` | Ожидаемо; продовые ЛК не затрагиваются |
| `Permission denied (publickey)` | Нет SSH-ключа для `ubuntu@185.149.147.251` | `ssh-copy-id ubuntu@185.149.147.251` |
| Порт занят / контейнер не поднимается | Старый процесс держит `8003` | `docker compose down && docker compose up -d` |

## 6. Откат

1. Архив БД: `/app/crm-backend/backups/db_backup_<timestamp>.tar.gz` (создаётся автоматически перед каждым деплоем), копия в Google Drive через rclone.
2. Код: `git` на сервере не используется как источник истины — откат выполняется деплоем предыдущего коммита с локальной машины (`git checkout <tag>` → `deploy_ru_vps.ps1`).
3. Релизы: [`deploy/create_release.ps1`](deploy/create_release.ps1).

## 7. Операционные скрипты на сервере

```bash
cd /app/crm-backend

# Восстановить потерянную запись клиента (dry-run по умолчанию)
docker compose exec -T web python scripts/restore_booking.py --business-type test --name "Алла"

# Создать запись
docker compose exec -T web python scripts/restore_booking.py --business-type test \
  --name "Алла" --date 2026-11-28 --time 12:00 --service "Пилинг Джесснера срединный" --apply

# Удалить клиента по телефону
docker compose exec -T web python scripts/delete_client.py --phone 79XXXXXXXXX
```

## 8. Первичная настройка сервера (однократно)

```bash
scp deploy/setup_ru_vps.sh ubuntu@185.149.147.251:~/
ssh ubuntu@185.149.147.251 "bash ~/setup_ru_vps.sh"
```

[`deploy/setup_ru_vps.sh`](deploy/setup_ru_vps.sh) ставит Docker CE + compose plugin, nginx, certbot, создаёт `/app/crm-backend` с владельцем `ubuntu`. Далее — nginx-конфиг из [`deploy/crm-nginx-ru.conf`](deploy/crm-nginx-ru.conf), сертификаты Let's Encrypt через certbot и cron на `deploy/backup.sh`.

## 9. Обязательные переменные `.env` на сервере

`LLM/AI` ключи (`YANDEX_API_KEY` / AITunnel/DeepSeek), `TELEGRAM_BOT_TOKEN`, `MAX_BOT_TOKEN`, `PHOENIX_API_KEY`, `WHATSAPP_PROXY`, `PORT` (по умолчанию `8003`), токены Green-API. `.env` живёт только на сервере и в `deploy_staging/.env.vps` — в git не попадает.

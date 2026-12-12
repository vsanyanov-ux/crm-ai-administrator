---
name: vps-deployment
description: >-
  Проектный регламент выкладки AI Admin на боевой российский VPS (185.149.147.251, /app/crm-backend, 152-ФЗ).
  Используй этот навык ВСЕГДА, когда пользователь просит выложить/задеплоить/обновить прод
  ("выложи на vps", "задеплой", "обнови сервер", "выкати на прод", "залей на 185.149.147.251",
  "почему на сервере старый код", "откати деплой", "не поднимается контейнер после деплоя").
---

# VPS Deployment (российский VPS)

Цель: выкладка на прод без сюрпризов — с обязательной проверкой, что **новый код реально попал в образ**, а не только на хост.

## 1. Целевая инфраструктура

| Параметр | Значение |
|---|---|
| Хост / SSH | `ubuntu@185.149.147.251` (ключ, без пароля) |
| Каталог | `/app/crm-backend` |
| Домены | `aidaplatform.ru`, `aida-platform.ru` (+ `www`), `185-149-147-251.nip.io` |
| Проверка живости | `GET https://aida-platform.ru/api/system-health` → `200` (эндпоинта `/health` нет) |
| Nginx | [`deploy/crm-nginx-ru.conf`](deploy/crm-nginx-ru.conf): `127.0.0.1:9443` → `127.0.0.1:8003` (web) и `:10086` (xray) |
| БД | SQLite-файлы в `/app/crm-backend`, монтируются volumes — деплой их **не перезаписывает** |
| Бэкапы | [`deploy/backup.sh`](deploy/backup.sh) → `/app/crm-backend/backups` + rclone `gdrive:/`, retention 7 дней |

## 2. Порядок действий

### Шаг 1. Предполётная проверка (обязательно)
```powershell
git status --porcelain   # Должно быть пусто (нельзя деплоить незакоммиченный код)
git push origin main     # Синхронизация с GitHub перед выкаткой
# Быстрая проверка (тихий режим, без лишнего вывода и токенов):
python -m pytest tests -q -p no:warnings --tb=line --ignore=tests/test_vladimir_booking.py --ignore=tests/test_vladimir_reschedule.py
python evals/run_regression_evals.py --mock --threshold 95
```
Если правился код — сначала [`bugfix-flywheel`](../bugfix-flywheel/SKILL.md) (тест на баг, чеклист).

### Шаг 2. Деплой
```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\deploy\deploy_ru_vps.ps1
```
Скрипт: автоматический quality gate (`core.doctor --strict` + `pytest -q` + `evals --mock --threshold 85`) → ZIP без `*.db`/`.env` → SCP → на сервере `backup.sh` → `unzip` → `docker compose build web whatsapp-bridge max-bridge-test` → `up -d` → `import_cosmetics_from_excel.py` → `init_test_tenant.py`.

### Шаг 3. Проверка (не пропускать!)
```bash
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose ps"
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose exec -T web grep -c '<маркер из правки>' core/db/repositories/orders.py"
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose logs web --tail 30"
curl -s -o /dev/null -w "%{http_code}\n" https://aida-platform.ru/api/system-health
```
Ожидаемо: `web` в статусе `Up`, маркер нового кода найден (`>0`), в логах `Application startup complete`, health `200`.

**Живой функциональный Smoke-тест (обязательно):**
- Не ограничиваться проверкой `Up` и `/api/system-health`: сразу после выкладки прогнать живой пользовательский сценарий из текущего релиза/бага на боевом контуре (например, для правки `max-bridge-test` — привязка QR-кода/SMS и достижение статуса `READY`, для правок диалога/CRM — реальное тестовое сообщение и проверка записи/уведомления).

Если маркер не найден — **деплой не применился**, образ старый. Пересобрать точечно:
```bash
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose build web && docker compose up -d web"
```

### Шаг 4. Фиксация релиза на GitHub
После успешной проверки на проде:
1. Обновить `CHANGELOG.md` (описание изменений) и `README.md` (если менялась архитектура, команды или конфиги).
2. Закоммитить, поставить тег и создать релиз на GitHub:
```powershell
git add CHANGELOG.md README.md
git commit -m "chore(release): prod-YYYY-MM-DD-HHMM"
git tag prod-YYYY-MM-DD-HHMM
git push origin main --follow-tags
gh release create prod-YYYY-MM-DD-HHMM --generate-notes
```

## 3. Жёсткие правила

1. **Никогда не использовать `-SyncDbs`** на проде: он перезаписывает продовые `crm.db`/`gladkaya.db`/`test.db` локальными снапшотами из `deploy_staging/db_snapshot/`.
2. **Всегда проверять образ через `grep`** (§Шаг 3). Хост-файлы обновляются `unzip`-ом даже при провалившейся сборке — это уже приводило к «задеплоили, а поведение старое».
3. **Не добавлять в `docker compose build` несуществующие сервисы.** Ранее там был `whatsapp-bridge-forma`, из-за чего сборка падала целиком (`no such service`), а `up -d` поднимал старый образ. Актуальные сервисы: `web`, `whatsapp-bridge`, `max-bridge-test`.
4. **`core.doctor --strict` проверяет внешнюю сеть с машины-деплоера** (`web.whatsapp.com:443`, `api.telegram.org`). Таймаут = блокировка деплоя, хотя код в порядке. Тогда: прогнать evals вручную и деплоить `-SkipEvals`, зафиксировав причину в ответе.
5. `scripts/init_test_tenant.py` при каждом деплое чистит демо-записи тестового ЛК (Денисова, Колдомасова) в `test.db` — это ожидаемо.
6. После деплоя убирать orphan-контейнеры: `docker compose up -d --remove-orphans` (исторически остаётся `whatsapp-bridge-forma`).

## 4. Типовые инциденты

| Симптом | Причина | Действие |
|---|---|---|
| `DEPLOYMENT BLOCKED! System Doctor` | Нет доступа к `web.whatsapp.com` / `api.telegram.org` с локальной машины | evals вручную → `-SkipEvals` |
| `no such service: <name>` | Опечатка/удалённый сервис в `docker compose build` | Убрать сервис, добавить `set -e`, пересобрать `web` |
| Контейнер `Up`, но поведение старое | `up -d` на старом образе после провалившейся сборки | `docker compose build web && docker compose up -d web` |
| `Permission denied (publickey)` | Нет SSH-ключа | `ssh-copy-id ubuntu@185.149.147.251` |
| Health `301`/`404` на `/health` | Эндпоинта нет | Проверять `/api/system-health` |

## 5. Откат и восстановление данных

- БД: `/app/crm-backend/backups/db_backup_<timestamp>.tar.gz` (создаётся перед каждым деплоем) + копия в Google Drive.
- Код: `git checkout <tag>` локально → повторный `deploy_ru_vps.ps1`.
- Потерянная запись клиента: [`scripts/restore_booking.py`](scripts/restore_booking.py) (dry-run по умолчанию, `--apply` для создания):
```bash
ssh ubuntu@185.149.147.251 "cd /app/crm-backend && docker compose exec -T web python scripts/restore_booking.py --business-type test --name 'Алла'"
```

## 6. Связанные файлы

[`deploy/deploy_ru_vps.ps1`](deploy/deploy_ru_vps.ps1) · [`deploy/setup_ru_vps.sh`](deploy/setup_ru_vps.sh) · [`deploy/backup.sh`](deploy/backup.sh) · [`deploy/crm-nginx-ru.conf`](deploy/crm-nginx-ru.conf) · [`docker-compose.yml`](docker-compose.yml) · [`Dockerfile`](Dockerfile) · [`VPS_DEPLOYMENT_SKILL.md`](VPS_DEPLOYMENT_SKILL.md)

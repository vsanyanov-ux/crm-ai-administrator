# GitHub Release Skill - СКРИПТ ВЫПУСКА ВЕРСИЙ

## Как использовать

### Базовая версия (`deploy/create_release.ps1`)

Простой скрипт для создания релиза:

```powershell
.\deploy\create_release.ps1 -Version "2.7.3"
```

Или с кастомными параметрами:

```powershell
.\deploy\create_release.ps1 -Version "2.7.3" -ReleaseTitle "Release v2.7.3" -CommitMessage "release: v2.7.3 - description"
```

### Расширенная версия (`create_release_advanced.ps1`)

Скрипт с автоматическим обновлением CHANGELOG.md и README.md:

```powershell
$changelog = @"
### Добавлено
* Новая фича A

### Исправлено
* Исправлен баг B
"@

.\create_release_advanced.ps1 -Version "2.7.3" -ChangelogContent $changelog
```

## Что делает скрипт

1. **Regression Quality Gate (`agents-cli eval`)** - автоматический прогон траекторных эвалов и проверка прохождения порога качества (>=95%). Блокирует релиз при регрессиях. Можно пропустить флагом `-SkipEvals`.
2. **Проверка версии** - автоматически добавляет префикс `v` если нужно
3. **Обновление README.md** - обновляет версию в badge
4. **Обновление CHANGELOG.md** - добавляет новую версию с датой
5. **Git commit** - коммитит все изменения
6. **Git tag** - создает аннотированный тег
7. **Git push** - пушит на GitHub с тегами
8. **GitHub Release** - создает релиз через gh CLI

## Пример использования для следующего релиза

```powershell
# Подготовьте changelog контент
$changes = @"
### Добавлено
* **Новая функция X**: описание
* **Новая функция Y**: описание

### Исправлено
* **Исправлен баг Z**: описание исправления

### Изменено
* Обновлена конфигурация для совместимости
"@

# Запустите скрипт
.\create_release_advanced.ps1 -Version "2.7.3" -ChangelogContent $changes
```

## Требования

- Git установлен и настроен
- GitHub CLI (`gh`) установлен и авторизован (`gh auth login`)
- PowerShell 7+ (для Windows)

## Проверка

После выполнения:
- https://github.com/vsanyanov-ux/crm-ai-administrator/releases - проверить наличие релиза
- https://github.com/vsanyanov-ux/crm-ai-administrator/tags - проверить наличие тега
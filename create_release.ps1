# GitHub Release Automation Script
# Автоматизация создания релизов на GitHub

param(
    [Parameter(Mandatory=$true)]
    [string]$Version,
    
    [string]$ReleaseTitle = "",
    [string]$CommitMessage = ""
)

if (-not $Version.StartsWith("v")) {
    $Version = "v$Version"
}

if (-not $ReleaseTitle) {
    $ReleaseTitle = "Release $Version"
}

if (-not $CommitMessage) {
    $CommitMessage = "release: $Version"
}

Write-Host "🚀 Создание релиза $Version..." -ForegroundColor Green

# 1. Добавляем все изменения
Write-Host "📦 Добавляем изменения в git..." -ForegroundColor Cyan
git add -A

# 2. Получаем текущие изменения
$changes = git status --short
if ($changes) {
    Write-Host "📝 Создаем коммит..." -ForegroundColor Cyan
    git commit -m "$CommitMessage"
} else {
    Write-Host "⚠️ Нет изменений для коммита" -ForegroundColor Yellow
}

# 3. Создаем тег
Write-Host "🏷️ Создаем тег $Version..." -ForegroundColor Cyan
git tag -a $Version -m "Release $Version"

# 4. Пушим на GitHub
Write-Host "⬆️ Пушим на GitHub..." -ForegroundColor Cyan
git push origin main --tags

# 5. Создаем релиз на GitHub
Write-Host "🎉 Создаем релиз на GitHub..." -ForegroundColor Cyan
$releaseNotes = @"
## 🚀 Release $Version (2026-07-29)

### 🌟 Мультиагентная архитектура и поддержка 3 клиентов:
- 🚀 **IT-школа «Новое Поколение»** (`new_generation`)
- 🌸 **Салон красоты и здоровья «Форма»** (`forma`)
- ✨ **Косметология «ИП Гладкая»** (`gladkaya`)

См. [CHANGELOG.md](https://github.com/vsanyanov-ux/crm-ai-administrator/blob/main/CHANGELOG.md) для подробного списка изменений.
"@

gh release create $Version --title "$ReleaseTitle" --notes "$releaseNotes"
Write-Host "✅ Релиз $Version успешно создан!" -ForegroundColor Green
Write-Host "🔗 https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version" -ForegroundColor Blue

Write-Host "✨ Готово!" -ForegroundColor Green
# GitHub Release Automation Script
# Автоматизация создания релизов на GitHub

param(
    [Parameter(Mandatory=$true)]
    [string]$Version,
    
    [string]$ReleaseTitle = "Release $Version",
    [string]$CommitMessage = "release: $Version"
)

# Проверяем, что версия передана в правильном формате
if (-not $Version.StartsWith("v")) {
    $Version = "v$Version"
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

# 5. Генерируем changelog из git
Write-Host "📝 Генерируем changelog для релиза..." -ForegroundColor Cyan
$previousTag = git describe --tags --abbrev=0 $Version 2>$null
if ($previousTag) {
    $previousTag = $previousTag.Split("`n")[1].Trim()
} else {
    $previousTag = ""
}

# 6. Создаем релиз на GitHub
Write-Host "🎉 Создаем релиз на GitHub..." -ForegroundColor Cyan
$releaseNotes = @"
## 🚀 Release $Version

Автоматически сгенерированный changelog.

### Изменения
$(git log --oneline ${previousTag}..HEAD 2>$null | ForEach-Object { "• $_" })
"@

# Проверяем, существует ли уже релиз
$existingRelease = gh release view $Version 2>$null
if (-not $existingRelease) {
    gh release create $Version --title "$ReleaseTitle" --notes "$releaseNotes"
    Write-Host "✅ Релиз $Version успешно создан!" -ForegroundColor Green
    Write-Host "🔗 https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version" -ForegroundColor Blue
} else {
    Write-Host "⚠️ Релиз $Version уже существует" -ForegroundColor Yellow
}

Write-Host "✨ Готово!" -ForegroundColor Green
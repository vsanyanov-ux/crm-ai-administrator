# GitHub Release Automation Script (Advanced)
# Автоматическое создание релизов с обновлением changelog и readme

param(
    [Parameter(Mandatory=$true)]
    [string]$Version,
    
    [string]$ReleaseTitle = "",
    [string]$ChangelogContent = ""
)

# Проверяем, что версия передана в правильном формате
if (-not $Version.StartsWith("v")) {
    $Version = "v$Version"
}

if (-not $ReleaseTitle) {
    $ReleaseTitle = "Release $Version"
}

# Дата релиза
$releaseDate = Get-Date -Format "yyyy-MM-dd"

Write-Host "🚀 Создание релиза $Version ($releaseDate)..." -ForegroundColor Green

# 1. Обновляем VERSION в README.md если есть (поиск badge)
$readmePath = "README.md"
$readmeContent = Get-Content $readmePath -Raw
if ($readmeContent -match "version-([\d\.]+)-blue") {
    $oldVersion = $matches[1]
    $readmeContent = $readmeContent -replace "version-$oldVersion-blue", "version-$($Version.Trim('v'))-blue"
    Set-Content $readmePath $readmeContent
    Write-Host "📝 Обновлена версия в README.md: $oldVersion -> $($Version.Trim('v'))" -ForegroundColor Cyan
}

# 2. Добавляем запись в CHANGELOG.md если передан контент
if ($ChangelogContent -and (Test-Path "CHANGELOG.md")) {
    $newChangelogEntry = "

## [$($Version.Trim('v'))] — $releaseDate

$ChangelogContent

---

"
    $changelogContent = Get-Content "CHANGELOG.md" -Raw
    # Вставляем после первого заголовка
    $changelogContent = $changelogContent -replace "(# История изменений.*?\n)", "`$1$newChangelogEntry"
    Set-Content "CHANGELOG.md" $changelogContent
    Write-Host "📝 Обновлен CHANGELOG.md" -ForegroundColor Cyan
}

# 3. Добавляем все изменения в git
Write-Host "📦 Добавляем изменения в git..." -ForegroundColor Cyan
git add -A

# 4. Создаем коммит если есть изменения
$changes = git status --short
if ($changes) {
    Write-Host "📝 Создаем коммит..." -ForegroundColor Cyan
    git commit -m "release: $Version"
} else {
    Write-Host "⚠️ Нет изменений для коммита" -ForegroundColor Yellow
}

# 5. Создаем тег
Write-Host "🏷️ Создаем тег $Version..." -ForegroundColor Cyan
git tag -a $Version -m "Release $Version"

# 6. Пушим на GitHub
Write-Host "⬆️ Пушим на GitHub..." -ForegroundColor Cyan
git push origin main --tags

# 7. Создаем релиз на GitHub
if ($ChangelogContent) {
    $changesText = $ChangelogContent
} else {
    $changesText = "См. CHANGELOG.md для подробностей"
}

$releaseNotes = "## 🚀 Release $Version ($releaseDate)

### Изменения в этом релизе

$changesText

[Ссылка на релиз](https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version)"

Write-Host "🎉 Создаем релиз на GitHub..." -ForegroundColor Cyan
gh release create $Version --title "$ReleaseTitle" --notes "$releaseNotes"

Write-Host "✅ Релиз $Version успешно создан!" -ForegroundColor Green
Write-Host "🔗 https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version" -ForegroundColor Blue
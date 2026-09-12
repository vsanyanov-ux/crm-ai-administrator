# GitHub Release Automation Script
param(
    [Parameter(Mandatory=$true)]
    [string]$Version,
    
    [string]$ReleaseTitle = "",
    [string]$ChangelogContent = "",
    [string]$CommitMessage = "",
    [switch]$SkipEvals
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

$releaseDate = Get-Date -Format "yyyy-MM-dd"
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
Set-Location $ProjectRoot

Write-Host "Creating release $Version ($releaseDate)..." -ForegroundColor Green

# 0. Pre-Release Regression Quality Gate & System Doctor
if (-not $SkipEvals) {
    $pyExe = if (Test-Path "$ProjectRoot\.venv\Scripts\python.exe") { "$ProjectRoot\.venv\Scripts\python.exe" } else { "python" }
    
    Write-Host "🩺 Running Pre-Release System Doctor Diagnostics..." -ForegroundColor Cyan
    & $pyExe -m core.doctor --strict
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 Release blocked! System Doctor reported critical errors." -ForegroundColor Red
        exit 1
    }
    Write-Host "✅ System Doctor passed! Proceeding with regression evals..." -ForegroundColor Green

    Write-Host "Running Pre-Release Regression Quality Gate (agents-cli eval)..." -ForegroundColor Yellow
    & $pyExe "$ProjectRoot\evals\run_regression_evals.py" --mock --threshold 85
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 Release blocked! Regression tests failed. Fix errors or run with -SkipEvals for emergency hotfixes." -ForegroundColor Red
        exit 1
    }
    Write-Host "✅ Regression Quality Gate passed! Proceeding with release." -ForegroundColor Green
} else {
    Write-Host "⚠️ Skipping regression evals (-SkipEvals flag set)..." -ForegroundColor Yellow
}

# 1. Update README.md version
$readmePath = Join-Path $ProjectRoot "README.md"
if (Test-Path $readmePath) {
    $readmeContent = [System.IO.File]::ReadAllText($readmePath, [System.Text.Encoding]::UTF8)
    if ($readmeContent -match "version-([\d\.]+)-blue") {
        $oldVersion = $matches[1]
        $readmeContent = $readmeContent -replace "version-$oldVersion-blue", "version-$($Version.Trim('v'))-blue"
        [System.IO.File]::WriteAllText($readmePath, $readmeContent, [System.Text.Encoding]::UTF8)
        Write-Host "Updated version in README.md: $oldVersion -> $($Version.Trim('v'))" -ForegroundColor Cyan
    }
}

# 2. Add to git
Write-Host "Staging files in git..." -ForegroundColor Cyan
git add -A

# 3. Commit
$changes = git status --short
if ($changes) {
    Write-Host "Creating commit: $CommitMessage" -ForegroundColor Cyan
    git commit -m "$CommitMessage"
} else {
    Write-Host "No changes to commit" -ForegroundColor Yellow
}

# 4. Tag
Write-Host "Creating git tag $Version..." -ForegroundColor Cyan
git tag -a $Version -m "Release $Version"

# 5. Push
Write-Host "Pushing to GitHub..." -ForegroundColor Cyan
git push origin main --tags

# 6. GitHub Release
if ($ChangelogContent) {
    $changesText = $ChangelogContent
} else {
    $changesText = "See [CHANGELOG.md](https://github.com/vsanyanov-ux/crm-ai-administrator/blob/main/CHANGELOG.md) for full change log."
}

$releaseNotes = "## Release $Version ($releaseDate)`n`n### Changes:`n`n$changesText`n`n[Release Link](https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version)"

Write-Host "Creating GitHub Release via gh CLI..." -ForegroundColor Cyan
gh release create $Version --title "$ReleaseTitle" --notes "$releaseNotes"

Write-Host "Release $Version created successfully!" -ForegroundColor Green
Write-Host "https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version" -ForegroundColor Blue
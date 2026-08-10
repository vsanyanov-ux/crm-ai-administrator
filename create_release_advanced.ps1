# GitHub Release Automation Script (Advanced)
param(
    [Parameter(Mandatory=$true)]
    [string]$Version,
    
    [string]$ReleaseTitle = "",
    [string]$ChangelogContent = ""
)

if (-not $Version.StartsWith("v")) {
    $Version = "v$Version"
}

if (-not $ReleaseTitle) {
    $ReleaseTitle = "Release $Version"
}

$releaseDate = Get-Date -Format "yyyy-MM-dd"

Write-Host "Creating release $Version ($releaseDate)..." -ForegroundColor Green

# 1. Update README.md version
$readmePath = "README.md"
if (Test-Path $readmePath) {
    $readmeContent = Get-Content $readmePath -Raw
    if ($readmeContent -match "version-([\d\.]+)-blue") {
        $oldVersion = $matches[1]
        $readmeContent = $readmeContent -replace "version-$oldVersion-blue", "version-$($Version.Trim('v'))-blue"
        Set-Content $readmePath $readmeContent -Encoding UTF8
        Write-Host "Updated README.md version: $oldVersion -> $($Version.Trim('v'))" -ForegroundColor Cyan
    }
}

# 2. Update CHANGELOG.md
if ($ChangelogContent -and (Test-Path "CHANGELOG.md")) {
    $verClean = $Version.Trim('v')
    $newChangelogEntry = "`n`n## [$verClean] - $releaseDate`n`n$ChangelogContent`n`n---`n`n"
    $changelogContent = Get-Content "CHANGELOG.md" -Raw -Encoding UTF8
    $changelogContent = $changelogContent -replace "(# История изменений.*?\n)", "`$1$newChangelogEntry"
    Set-Content "CHANGELOG.md" $changelogContent -Encoding UTF8
    Write-Host "Updated CHANGELOG.md" -ForegroundColor Cyan
}

# 3. Add to git
Write-Host "Adding files to git..." -ForegroundColor Cyan
git add -A

# 4. Commit
$changes = git status --short
if ($changes) {
    Write-Host "Creating commit..." -ForegroundColor Cyan
    git commit -m "release: $Version"
} else {
    Write-Host "No changes to commit" -ForegroundColor Yellow
}

# 5. Tag
Write-Host "Creating tag $Version..." -ForegroundColor Cyan
git tag -a $Version -m "Release $Version"

# 6. Push
Write-Host "Pushing to GitHub..." -ForegroundColor Cyan
git push origin main --tags

# 7. GitHub Release
if ($ChangelogContent) {
    $changesText = $ChangelogContent
} else {
    $changesText = "See CHANGELOG.md for details"
}

$releaseNotes = "## Release $Version ($releaseDate)`n`n### Changes in this release`n`n$changesText`n`n[Release Link](https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version)"

Write-Host "Creating release on GitHub..." -ForegroundColor Cyan
gh release create $Version --title "$ReleaseTitle" --notes "$releaseNotes"

Write-Host "Release $Version successfully created!" -ForegroundColor Green
Write-Host "https://github.com/vsanyanov-ux/crm-ai-administrator/releases/tag/$Version" -ForegroundColor Blue
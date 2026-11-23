param(
    [string]$SshUser = "root",
    [string]$SshHost = "156-67-63-13.nip.io", # Primary platform VPS host
    [string]$DestDir = "/app/crm-backend",

    [switch]$SkipEvals,
    [switch]$ForceDeployToOldTurkey
)

$ErrorActionPreference = "Stop"

if (-not $ForceDeployToOldTurkey) {
    Write-Host "🛑 ДЕПЛОЙ НА ТУРЕЦКИЙ СЕРВЕР ЗАБЛОКИРОВАН!" -ForegroundColor Red
    Write-Host "Проект Аида перенесен на российский сервер." -ForegroundColor Yellow
    Write-Host "👉 Для актуального деплоя используйте: .\deploy\deploy_ru_vps.ps1" -ForegroundColor Green
    Write-Host "(Если вам действительно нужен деплой на старый турецкий сервер, передайте флаг -ForceDeployToOldTurkey)" -ForegroundColor DarkGray
    exit 1
}

$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

Write-Output "=== Starting VPS Deployment ==="
Write-Output "Target: ${SshUser}@${SshHost}:${DestDir}"

# 0. Pre-Deploy Quality Gate: Regression Testing & System Doctor
if (-not $SkipEvals) {
    $pyExe = if (Test-Path "$ProjectRoot\.venv\Scripts\python.exe") { "$ProjectRoot\.venv\Scripts\python.exe" } else { "python" }
    
    Write-Host "🩺 Quality Gate: Running Pre-Deploy System Doctor Diagnostics..." -ForegroundColor Cyan
    & $pyExe -m core.doctor --strict
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 DEPLOYMENT BLOCKED! System Doctor reported critical errors." -ForegroundColor Red
        Write-Host "Fix issues or use 'deploy_vps.ps1 -SkipEvals' for emergency deployment." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ System Doctor passed! Proceeding to regression tests..." -ForegroundColor Green

    Write-Host "🛡️ Quality Gate: Running pre-deploy regression tests (Adjudge / Evals)..." -ForegroundColor Cyan
    & $pyExe "$ProjectRoot\evals\run_regression_evals.py" --mock --threshold 85
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 DEPLOYMENT BLOCKED! Regression tests failed." -ForegroundColor Red
        Write-Host "Fix issues or use 'deploy_vps.ps1 -SkipEvals' for emergency deployment." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ Quality Gate passed (Score >= 85%). Proceeding with VPS deployment!" -ForegroundColor Green
} else {
    Write-Host "⚠️ Skipping regression tests (-SkipEvals flag active)..." -ForegroundColor Yellow
}

$tempZip = Join-Path $ProjectRoot "deploy_temp.zip"
if (Test-Path $tempZip) { Remove-Item $tempZip -Force }

# 1. Gather files to include (excluding large/local/sensitive files)
Write-Output "Filtering project files..."
$excludePatterns = @(
    "\.git",
    "\.venv",
    "__pycache__",
    "\.vscode",
    "crm\.db",
    "forma\.db",
    "gladkaya\.db",
    "it_school\.db",
    "test\.db",
    "\.db$",
    "deploy_temp\.zip",
    "yc-sa-key\.json",
    "node_modules",
    "\.wwebjs_auth",
    "max_sessions",
    "^tenants[\\/]",
    "logs.*\.txt$",
    "scratch",
    "deploy_staging",
    "media_29036565",
    "artifacts",
    "^\.env$"
)

$files = Get-ChildItem -Path $ProjectRoot -Recurse | Where-Object {
    $relativePath = $_.FullName.Substring($ProjectRoot.Length + 1)
    $exclude = $false
    foreach ($pattern in $excludePatterns) {
        if ($relativePath -match $pattern) {
            $exclude = $true
            break
        }
    }
    return -not $exclude -and -not $_.PSIsContainer
}

# Create temp staging folder to compress files from correct relative paths
$stagingDir = Join-Path ([System.IO.Path]::GetTempPath()) "ai_admin_staging_$([Guid]::NewGuid().ToString('N').Substring(0,8))"
if (Test-Path $stagingDir) { Remove-Item $stagingDir -Recurse -Force }
New-Item -ItemType Directory -Path $stagingDir | Out-Null

Write-Output "Staging files..."
foreach ($file in $files) {
    $relPath = $file.FullName.Substring($ProjectRoot.Length + 1)
    $destFile = Join-Path $stagingDir $relPath
    $parentDir = Split-Path $destFile -Parent
    if (-not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir | Out-Null
    }
    Copy-Item $file.FullName $destFile
}

# 2. Compress the staging folder
Write-Output "Creating deployment package..."
Compress-Archive -Path "$stagingDir\*" -DestinationPath $tempZip

# Cleanup staging dir
Remove-Item $stagingDir -Recurse -Force

# 3. Create dest folder on VPS and copy the zip file
Write-Output "Uploading deployment package to VPS..."
ssh -o StrictHostKeyChecking=no "${SshUser}@${SshHost}" "mkdir -p $DestDir"
scp -o StrictHostKeyChecking=no $tempZip "${SshUser}@${SshHost}:${DestDir}/deploy_temp.zip"

# 4. Unzip, build and run on VPS
Write-Output "Extracting files and rebuilding Docker containers on VPS..."
$remoteCommands = @"
cd $DestDir
mkdir -p tenants
touch test.db
unzip -o deploy_temp.zip
rm deploy_temp.zip
docker compose build web whatsapp-bridge max-bridge-test
docker compose up -d
sleep 3
docker compose exec -T web python scripts/import_cosmetics_from_excel.py || true
docker compose exec -T web python scripts/init_test_tenant.py
"@

ssh -o StrictHostKeyChecking=no "${SshUser}@${SshHost}" $remoteCommands

# 5. Synchronize RSI version history and prompt backups to VPS SQLite
Write-Output "Synchronizing RSI prompt version history to VPS..."
$pyExe = if (Test-Path "$ProjectRoot\.venv\Scripts\python.exe") { "$ProjectRoot\.venv\Scripts\python.exe" } else { "python" }
& $pyExe "$ProjectRoot\scripts\sync_rsi_to_vps.py"

# 6. Clean up local zip
if (Test-Path $tempZip) { Remove-Item $tempZip -Force }

Write-Output "=== Deployment Successfully Completed! ==="

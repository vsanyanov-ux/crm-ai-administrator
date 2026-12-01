param(
    [string]$SshUser = "ubuntu",
    [string]$SshHost = "185.149.147.251",
    [string]$DestDir = "/app/crm-backend",

    [switch]$SkipEvals,
    [switch]$SyncDbs,
    [switch]$SyncEnv
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

Write-Output "=== Starting Russian VPS Deployment ==="
Write-Output "Target: ${SshUser}@${SshHost}:${DestDir}"

# 0. Pre-Deploy Quality Gate: Regression Testing & System Doctor
if (-not $SkipEvals) {
    $pyExe = if (Test-Path "$ProjectRoot\.venv\Scripts\python.exe") { "$ProjectRoot\.venv\Scripts\python.exe" } else { "python" }

    Write-Host "🩺 Quality Gate: Running Pre-Deploy System Doctor Diagnostics..." -ForegroundColor Cyan
    & $pyExe -m core.doctor --strict
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 DEPLOYMENT BLOCKED! System Doctor reported critical errors." -ForegroundColor Red
        Write-Host "Fix issues or use 'deploy_ru_vps.ps1 -SkipEvals' for emergency deployment." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ System Doctor passed! Proceeding to unit tests..." -ForegroundColor Green

    Write-Host "🧪 Quality Gate: Running unit tests (pytest fast suite)..." -ForegroundColor Cyan
    & $pyExe -m pytest "$ProjectRoot\tests" -q -p no:warnings --tb=line --ignore="$ProjectRoot\tests\test_vladimir_booking.py" --ignore="$ProjectRoot\tests\test_vladimir_reschedule.py" --ignore="$ProjectRoot\tests\test_catalog_recommendation_rule.py"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 DEPLOYMENT BLOCKED! Unit tests failed." -ForegroundColor Red
        Write-Host "Fix issues or use 'deploy_ru_vps.ps1 -SkipEvals' for emergency deployment." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ Unit tests passed! Proceeding to regression tests..." -ForegroundColor Green

    Write-Host "🛡️ Quality Gate: Running pre-deploy regression tests (Adjudge / Evals)..." -ForegroundColor Cyan
    & $pyExe "$ProjectRoot\evals\run_regression_evals.py" --mock --threshold 85
    if ($LASTEXITCODE -ne 0) {
        Write-Host "🚨 DEPLOYMENT BLOCKED! Regression tests failed." -ForegroundColor Red
        Write-Host "Fix issues or use 'deploy_ru_vps.ps1 -SkipEvals' for emergency deployment." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "✅ Quality Gate passed (Score >= 85%). Proceeding with VPS deployment!" -ForegroundColor Green
} else {
    Write-Host "⚠️ Skipping regression tests (-SkipEvals flag active)..." -ForegroundColor Yellow
}

$tempZip = Join-Path $ProjectRoot "deploy_temp_ru.zip"
if (Test-Path $tempZip) { Remove-Item $tempZip -Force }

# 1. Gather files to include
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
    "\.db-wal$",
    "\.db-shm$",
    "deploy_temp.*\.zip",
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
    "backups",
    "Tatyana",
    "^exports[\\/]",
    "^promo video[\\/]",
    "^docs & pics[\\/]",
    "^Роскомнадзор",
    "\.vcf$",
    "\.xls$",
    "\.xlsx$",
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

# Create temp staging folder
$stagingDir = Join-Path ([System.IO.Path]::GetTempPath()) "ai_admin_staging_ru_$([Guid]::NewGuid().ToString('N').Substring(0,8))"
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
Remove-Item $stagingDir -Recurse -Force

# 3. Upload package
Write-Output "Uploading deployment package to Russian VPS..."
ssh -o StrictHostKeyChecking=no "${SshUser}@${SshHost}" "mkdir -p $DestDir/tenants"
scp -o StrictHostKeyChecking=no $tempZip "${SshUser}@${SshHost}:${DestDir}/deploy_temp.zip"

if ($SyncEnv) {
    if (Test-Path "$ProjectRoot\deploy_staging\.env.vps") {
        Write-Output "Syncing production .env to Russian VPS..."
        scp -o StrictHostKeyChecking=no "$ProjectRoot\deploy_staging\.env.vps" "${SshUser}@${SshHost}:${DestDir}/.env"
    } elseif (Test-Path "$ProjectRoot\.env") {
        Write-Output "Syncing local .env to Russian VPS..."
        scp -o StrictHostKeyChecking=no "$ProjectRoot\.env" "${SshUser}@${SshHost}:${DestDir}/.env"
    }
}

if ($SyncDbs -and (Test-Path "$ProjectRoot\deploy_staging\db_snapshot")) {
    Write-Output "Syncing SQLite snapshot databases to Russian VPS (-SyncDbs)..."
    scp -o StrictHostKeyChecking=no "$ProjectRoot\deploy_staging\db_snapshot\*.db" "${SshUser}@${SshHost}:${DestDir}/"
}

# 4. Backup, unzip, build and run on VPS
Write-Output "Backing up DBs, extracting files and rebuilding Docker containers on Russian VPS..."
$remoteCommands = @"
set -e
cd $DestDir
mkdir -p tenants prompts knowledge_base media_29036565 backups
touch test.db
if [ -f deploy/backup.sh ]; then bash deploy/backup.sh || true; fi
unzip -o deploy_temp.zip
rm deploy_temp.zip
docker compose build web whatsapp-bridge max-bridge-test
docker compose up -d --remove-orphans
sleep 3
docker compose exec -T web python scripts/import_cosmetics_from_excel.py || true
docker compose exec -T web python scripts/init_test_tenant.py
docker compose exec -T web python scripts/seed_admin_user.py
"@

ssh -o StrictHostKeyChecking=no "${SshUser}@${SshHost}" $remoteCommands
if ($LASTEXITCODE -ne 0) {
    throw "Remote deployment failed with exit code $LASTEXITCODE"
}

# 5. Clean up local zip
if (Test-Path $tempZip) { Remove-Item $tempZip -Force }

Write-Output "=== Russian VPS Deployment Successfully Completed! ==="

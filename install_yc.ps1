$YC_PATH = [System.Environment]::GetFolderPath('UserProfile') + '\yandex-cloud\bin'
New-Item -ItemType Directory -Path $YC_PATH -Force | Out-Null

Write-Host "Downloading Yandex CLI 1.12.0..."
Invoke-WebRequest -Uri "https://storage.yandexcloud.net/yandexcloud-yc/release/1.12.0/windows/amd64/yc.exe" -OutFile "$YC_PATH\yc.exe"

Write-Host "Adding to PATH..."
$currentPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($currentPath -notlike "*$YC_PATH*") {
    [Environment]::SetEnvironmentVariable('Path', $currentPath + ';' + $YC_PATH, 'User')
}

# Update current session PATH
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')

Write-Host "Yandex CLI installed successfully!"
yc --version
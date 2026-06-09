$p = "$env:USERPROFILE\yandex-cloud\bin\yc.exe"
if (Test-Path $p) {
    Write-Host "FOUND: $p"
} else {
    Write-Host "NOT_FOUND: $p"
}

# Try wider search
$all = Get-ChildItem -Path $env:USERPROFILE -Recurse -Filter "yc.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($all) {
    Write-Host "FOUND_ALT: $($all.FullName)"
}

# Check system PATH
$paths = $env:Path -split ';'
foreach ($path in $paths) {
    if (Test-Path "$path\yc.exe") {
        Write-Host "FOUND_IN_PATH: $path\yc.exe"
    }
}
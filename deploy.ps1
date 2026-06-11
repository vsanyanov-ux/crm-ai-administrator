# Deploy script for CRM DeepSeek to Yandex Cloud Serverless Containers
param(
    [string]$ImageTag = "v1.7.0-deepseek"
)

$ErrorActionPreference = "Stop"

# 1. Get IAM token from service account
Write-Output "Getting IAM token..."
$iamToken = yc iam create-token --profile crm-profile 2>&1 | Out-String
$iamToken = $iamToken.Trim()
Write-Output "Token obtained (length: $($iamToken.Length))"

# 2. Get serverless container ID
Write-Output "Listing serverless containers..."
$containersRaw = yc serverless container list --folder-id b1gvqa8acrmdattvcvlm --format json 2>&1 | Out-String
Write-Output "Raw output: $containersRaw"

# Try to parse
try {
    $containers = $containersRaw | ConvertFrom-Json
    $backendContainer = $containers | Where-Object { $_.name -eq "crm-backend-container" }
    if (-not $backendContainer) {
        Write-Output "Container crm-backend-container not found!"
        exit 1
    }
    $containerId = $backendContainer.id
    Write-Output "Container ID: $containerId"
    $containerName = $backendContainer.name
    Write-Output "Container Name: $containerName"
} catch {
    Write-Output "Failed to parse containers list: $_"
    exit 1
}

# 3. Get image digest
$registryUrl = "cr.yandex/crpml1unhi0on09qr6vu/crm-backend"
$imageRef = "$registryUrl`:$ImageTag"

Write-Output "Using image: $imageRef"

# 4. Deploy new revision
Write-Output "Deploying new serverless container revision..."
$deployArgs = @(
    "serverless", "container", "revision", "deploy",
    "--container-id", $containerId,
    "--image", $imageRef,
    "--folder-id", "b1gvqa8acrmdattvcvlm",
    "--cores", "1",
    "--memory", "1024MB",
    "--concurrency", "1",
    "--execution-timeout", "120s",
    "--service-account-id", "aje4ege0te09iu6aeu32"
)

# Load environment variables from .env
if (Test-Path ".env") {
    Write-Output "Loading environment variables from .env..."
    $envContent = Get-Content ".env"
    foreach ($line in $envContent) {
        $line = $line.Trim()
        if ($line.StartsWith("#") -or $line -eq "") {
            continue
        }
        $parts = $line.Split("=", 2)
        if ($parts.Length -eq 2) {
            $key = $parts[0].Trim()
            $val = $parts[1].Trim()
            # Strip quotes if present
            if ($val.StartsWith('"') -and $val.EndsWith('"')) { $val = $val.Substring(1, $val.Length - 2) }
            if ($val.StartsWith("'") -and $val.EndsWith("'")) { $val = $val.Substring(1, $val.Length - 2) }
            
            # Skip transient YDB token, container will use SA MetadataUrlCredentials
            if ($key -ne "YDB_TOKEN") {
                if ($key -eq "DATABASE_URL") {
                    $val = "ydb"
                }
                $deployArgs += "--environment"
                $deployArgs += "$key=$val"
            }
        }
    }
}

Write-Output "Deploying..."
yc @deployArgs 2>&1

Write-Output "Deploy completed!"
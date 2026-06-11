# Get IAM token and check SA info
$tokenOutput = & yc iam create-token 2>&1
$token = $tokenOutput.Trim()

$headers = @{
    "Authorization" = "Bearer $token"
}

# Try to list the SA
try {
    $r = Invoke-RestMethod -Method GET -Uri "https://iam.api.cloud.yandex.net/iam/v1/serviceAccounts/aje4ege0te09iu6aeu32" -Headers $headers
    Write-Output "SA Info:"
    $r | ConvertTo-Json -Depth 5
} catch {
    Write-Output "Error getting SA: $($_.Exception.Message)"
    if ($_.Exception.Response) {
        $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        Write-Output "Body: $($reader.ReadToEnd())"
    }
}

# Try to list access bindings on folder
try {
    $r2 = Invoke-RestMethod -Method GET -Uri "https://resource-manager.api.cloud.yandex.net/resource-manager/v1/folders/b1gvqa8acrmdattvcvlm:accessBindings" -Headers $headers
    Write-Output "`nFolder Access Bindings:"
    $r2 | ConvertTo-Json -Depth 10
} catch {
    Write-Output "`nError getting folder bindings: $($_.Exception.Message)"
    if ($_.Exception.Response) {
        $reader2 = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        Write-Output "Body: $($reader2.ReadToEnd())"
    }
}
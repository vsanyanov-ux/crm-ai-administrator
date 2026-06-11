# Get IAM token from OAuth token
$body = @"
{
  "yandexPassportOauthToken": "y0__wgBEIWtgBIYwd0TIIGNke8XMMr6-p8I-75JR8vqNIdGl5BO2DXTA0SAYb8"
}
"@

try {
    $response = Invoke-RestMethod -Method POST -Uri "https://iam.api.cloud.yandex.net/iam/v1/tokens" -Body $body -ContentType "application/json"
    Write-Output "IAM_TOKEN: $($response.iamToken)"
    Write-Output "EXPIRES: $($response.expiresAt)"
} catch {
    Write-Output "ERROR: $($_.Exception.Message)"
    if ($_.Exception.Response) {
        $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        $reader.BaseStream.Position = 0
        $reader.DiscardBufferedData()
        $errorBody = $reader.ReadToEnd()
        Write-Output "Response: $errorBody"
    }
}
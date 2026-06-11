# Grant serverless-containers.editor role to service account
$token = "y0__wgBEIWtgBIYwd0TIIGNke8XMMr6-p8I-75JR8vqNIdGl5BO2DXTA0SAYb8"
$headers = @{
    "Authorization" = "Bearer $token"
    "Content-Type" = "application/json"
}
$body = @"
{
  "accessBindingDeltas": [
    {
      "action": "ADD",
      "accessBinding": {
        "roleId": "serverless-containers.editor",
        "subject": {
          "id": "aje4ege0te09iu6aeu32",
          "type": "serviceAccount"
        }
      }
    }
  ]
}
"@

try {
    $response = Invoke-RestMethod -Method POST -Uri "https://resource-manager.api.cloud.yandex.net/resource-manager/v1/folders/b1gvqa8acrmdattvcvlm:updateAccessBindings" -Headers $headers -Body $body -ContentType "application/json"
    Write-Output "SUCCESS: $($response | ConvertTo-Json)"
} catch {
    Write-Output "ERROR: $($_.Exception.Message)"
    Write-Output "Status code: $($_.Exception.Response.StatusCode.value__)"
    $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
    $reader.BaseStream.Position = 0
    $reader.DiscardBufferedData()
    $errorBody = $reader.ReadToEnd()
    Write-Output "Response body: $errorBody"
}
# Grant containerregistry.images.pusher role to service account on the folder
$token = "t1.9euelZqWjZ6XlZTGlZeMk46TipGcl-3rnpWay5qYms-Lms_GlorJnpqKzM3l9PdTTF8u-e8JIn3t3fT3E3tcLvnvCSJ97c3n9euelZqJms6ei56NlpSPx5CUmZqKku_8zef1656VmpmXypGMzZGOlIuTlZGZkM-J7_3F656Vmomazp6Lno2WlI_HkJSZmoqS.yhulPn6wwIFMw4NQaOhJmiY0lyiu5EQEOInrUTypC2fXlIshiAkjhrV-qWR_smkgUzq3hyvx1hAmz9golQ_ECg"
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
        "roleId": "containerregistry.images.pusher",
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
    if ($_.Exception.Response) {
        $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        $reader.BaseStream.Position = 0
        $reader.DiscardBufferedData()
        $errorBody = $reader.ReadToEnd()
        Write-Output "Response body: $errorBody"
    }
}
# Get IAM token from OAuth token
IAM_TOKEN=$(yc iam create-token --profile deepseek-deploy 2>/dev/null)

# Grant serverless-containers.editor role to the service account
curl -X POST \
  -H "Authorization: Bearer $IAM_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "accessBindingDeltas": [{
      "action": "ADD",
      "accessBinding": {
        "roleId": "serverless-containers.editor",
        "subject": {
          "id": "aje4ege0te09iu6aeu32",
          "type": "serviceAccount"
        }
      }
    }]
  }' \
  "https://resource-manager.api.cloud.yandex.net/resource-manager/v1/folders/b1gvqa8acrmdattvcvlm:updateAccessBindings"
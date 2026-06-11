import json
import requests
import subprocess
import os

# Get IAM token from yc
result = subprocess.run(
    ["yc", "iam", "create-token", "--profile", "deepseek-deploy"],
    capture_output=True, text=True
)
iam_token = result.stdout.strip()
print(f"Got IAM token (len={len(iam_token)})")

# Check access bindings on folder
headers = {
    "Authorization": f"Bearer {iam_token}",
    "Content-Type": "application/json"
}

resp = requests.post(
    "https://resource-manager.api.cloud.yandex.net/resource-manager/v1/folders/b1gvqa8acrmdattvcvlm:getAccessBindings",
    headers=headers,
    json={"pageSize": 100}
)
print(f"Status: {resp.status_code}")
data = resp.json()
if "accessBindings" in data:
    for binding in data["accessBindings"]:
        subject = binding.get("subject", {})
        role = binding.get("roleId", "")
        sid = subject.get("id", "")
        stype = subject.get("type", "")
        if sid == "aje4ege0te09iu6aeu32" or stype == "serviceAccount":
            print(f"  SA: {sid} ({stype}) -> {role}")
else:
    print(json.dumps(data, indent=2))
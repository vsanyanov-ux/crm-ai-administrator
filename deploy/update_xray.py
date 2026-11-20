import json

path = "/usr/local/etc/xray/config.json"
with open(path, "r") as f:
    cfg = json.load(f)

if not any(ib.get("tag") == "http-local" for ib in cfg.get("inbounds", [])):
    cfg["inbounds"].append({
        "tag": "http-local",
        "listen": "0.0.0.0",
        "port": 10809,
        "protocol": "http"
    })
    for rule in cfg.get("routing", {}).get("rules", []):
        if rule.get("outboundTag") == "turkey-exit":
            if "http-local" not in rule["inboundTag"]:
                rule["inboundTag"].append("http-local")

with open(path, "w") as f:
    json.dump(cfg, f, indent=2)

print("Xray config updated successfully!")

import os
import requests
from dotenv import load_dotenv

load_dotenv()

def check_green_api_webhook():
    """Проверяет настройки вебхука Green-API"""
    id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
    token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()
    
    if not id_instance or not token_instance:
        print("❌ ERROR: GREEN_API_ID_INSTANCE или GREEN_API_TOKEN_INSTANCE не заданы!")
        return
    
    print(f"📋 Checking Green-API instance: {id_instance}")
    
    # 1. Проверяем статус подключения
    url = f"https://api.green-api.com/waInstance{id_instance}/getStateInstance/{token_instance}"
    try:
        res = requests.get(url, timeout=10)
        print(f"📊 getStateInstance: {res.status_code}")
        if res.status_code == 200:
            data = res.json()
            print(f"   State: {data.get('state', 'unknown')}")
            print(f"   Status: {data.get('status', 'unknown')}")
        else:
            print(f"   Response: {res.text}")
    except Exception as e:
        print(f"❌ getStateInstance error: {e}")
    
    # 2. Проверяем настройки вебхука
    url = f"https://api.green-api.com/waInstance{id_instance}/getWebHookUrl/{token_instance}"
    try:
        res = requests.get(url, timeout=10)
        print(f"\n📊 getWebHookUrl: {res.status_code}")
        if res.status_code == 200:
            data = res.json()
            webhook_url = data.get("webhookUrl", "")
            print(f"   Webhook URL: {webhook_url}")
            expected = "https://156-67-63-13.nip.io/api/whatsapp/webhook"
            if webhook_url == expected:
                print(f"   ✅ Webhook URL верный!")
            else:
                print(f"   ⚠️ Webhook URL отличается от ожидаемого: {expected}")
        else:
            print(f"   Response: {res.text}")
    except Exception as e:
        print(f"❌ getWebHookUrl error: {e}")

if __name__ == "__main__":
    check_green_api_webhook()
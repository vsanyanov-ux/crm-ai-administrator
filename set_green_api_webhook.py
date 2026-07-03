import os
import requests
from dotenv import load_dotenv

load_dotenv()

def set_green_api_webhook():
    """Устанавливает вебхук в Green-API"""
    id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
    token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()
    webhook_url = "https://156-67-63-13.nip.io/api/whatsapp/webhook"
    
    print(f"Instance ID: {id_instance}")
    print(f"Token (first 10 chars): {token_instance[:10]}...")
    print(f"Webhook URL: {webhook_url}")
    print()
    
    # Проверяем статус
    state_url = f"https://api.green-api.com/waInstance{id_instance}/getStateInstance/{token_instance}"
    print(f"Checking state: {state_url}")
    try:
        res = requests.get(state_url, timeout=10)
        print(f"State response: {res.status_code} - {res.text}")
    except Exception as e:
        print(f"State error: {e}")
    
    # Устанавливаем вебхук (GET метод)
    set_webhook_url = f"https://api.green-api.com/waInstance{id_instance}/setWebHookUrl/{token_instance}"
    params = {
        "webhookUrl": webhook_url,
        "ackNotifications": "true",
        "chatDenyList": "[]",
        "messageReceivedWebhook": "true"
    }
    print(f"\nSetting webhook via GET: {set_webhook_url}")
    try:
        res = requests.get(set_webhook_url, params=params, timeout=10)
        print(f"Set webhook response: {res.status_code} - {res.text}")
    except Exception as e:
        print(f"Set webhook error: {e}")
    
    # Проверяем результат
    check_url = f"https://api.green-api.com/waInstance{id_instance}/getWebHookUrl/{token_instance}"
    print(f"\nChecking webhook: {check_url}")
    try:
        res = requests.get(check_url, timeout=10)
        print(f"Check response: {res.status_code} - {res.text}")
    except Exception as e:
        print(f"Check error: {e}")

if __name__ == "__main__":
    set_green_api_webhook()
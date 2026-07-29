import os
import sys
import json
import urllib.request
import urllib.parse
import logging
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("register_webhooks")

def main():
    if len(sys.argv) < 2:
        print("Использование: python register_webhooks.py <ВАШ_HTTPS_URL>")
        print("Пример: python register_webhooks.py https://rnno...a.free.pinggy.link")
        sys.exit(1)
        
    tunnel_url = sys.argv[1].rstrip('/')
    if not tunnel_url.startswith('https://'):
        print("Ошибка: URL должен начинаться с https://")
        sys.exit(1)

    load_dotenv()

    businesses = ["new_generation", "forma", "gladkaya", "cyberschool", "salon"]
    tokens = {}
    maxbot_tokens = {}

    for b in businesses:
        t = os.getenv(f"TELEGRAM_BOT_TOKEN_{b.upper()}")
        if not t: t = os.getenv("TELEGRAM_BOT_TOKEN")
        if t and "your_telegram" not in t: tokens[b] = t
            
        mt = os.getenv(f"MAXBOT_TOKEN_{b.upper()}")
        if not mt: mt = os.getenv("MAXBOT_TOKEN")
        if mt and "your_maxbot" not in mt: maxbot_tokens[b] = mt

    print(f"Регистрация вебхуков на базовый URL: {tunnel_url}\n")

    # Регистрация в Telegram
    for b_type, t_token in tokens.items():
        webhook_url = f"{tunnel_url}/api/telegram/{b_type}/webhook"
        api_url = f"https://api.telegram.org/bot{t_token}/setWebhook?url={webhook_url}"
        print(f"Telegram ({b_type}): Регистрация {webhook_url}")
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                if res_data.get('ok'):
                    print(f"✅ Telegram ({b_type}) успешно!")
                else:
                    print(f"❌ Telegram ({b_type}) ошибка: {res_data}")
        except Exception as e:
            print(f"❌ Ошибка Telegram ({b_type}): {e}")

    print("-" * 30)

    # Регистрация в MaxBot (VK MAX)
    for b_type, m_token in maxbot_tokens.items():
        webhook_url = f"{tunnel_url}/api/maxbot/{b_type}/webhook"
        api_url = "https://platform-api.max.ru/subscriptions"
        print(f"MAX Bot ({b_type}): Регистрация {webhook_url}")
        try:
            payload = json.dumps({
                "url": webhook_url,
                "update_types": ["message_created"]
            }).encode('utf-8')
            req = urllib.request.Request(api_url, data=payload, headers={
                "Authorization": m_token,
                "Content-Type": "application/json; charset=utf-8"
            }, method="POST")
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                print(f"✅ MAX Bot ({b_type}) успешно! Ответ: {res_data}")
        except Exception as e:
            if hasattr(e, 'read'):
                print(f"❌ Ошибка MAX Bot ({b_type}): {e.read().decode('utf-8')}")
            else:
                print(f"❌ Ошибка MAX Bot ({b_type}): {e}")

    print("-" * 30)

    # Регистрация WhatsApp (Green-API)
    id_instance = os.getenv("GREEN_API_ID_INSTANCE", "").strip()
    token_instance = os.getenv("GREEN_API_TOKEN_INSTANCE", "").strip()

    if id_instance and token_instance and "your_green" not in id_instance:
        webhook_url = f"{tunnel_url.rstrip('/')}/api/whatsapp/webhook"
        # Добавляем reqN=1 (outgoingMessageReceived) и ackN=1 (outgoingMessageStatus) для отслеживания ответов оператора
        api_url = f"https://api.green-api.com/waInstance{id_instance}/setWebhook/{token_instance}?webhookUrl={urllib.parse.quote(webhook_url, safe='')}&reqN=1&ackN=1"
        print(f"WhatsApp (Green-API): Регистрация {webhook_url}")
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                if res_data.get('stateWebhook') == 'ok' or res_data.get('save'):
                    print(f"✅ WhatsApp (Green-API) успешно!")
                else:
                    print(f"⚠️ WhatsApp (Green-API) ответ: {res_data}")
        except Exception as e:
            print(f"❌ Ошибка WhatsApp (Green-API): {e}")
    else:
        print("WhatsApp (Green-API): Пропущено (отсутствуют или незаполнены credentials в .env)")


if __name__ == "__main__":
    main()
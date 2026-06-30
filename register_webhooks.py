import os
import sys
import json
import urllib.request
from dotenv import load_dotenv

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

    businesses = ["cyberschool", "pizza", "realty", "salon", "assistant"]
    tokens = {}
    maxbot_tokens = {}

    for b in businesses:
        t = os.getenv(f"TELEGRAM_BOT_TOKEN_{b.upper()}")
        if not t: t = os.getenv("TELEGRAM_BOT_TOKEN")
        if t and "your_telegram" not in t: tokens[b] = t
            
        mt = os.getenv(f"MAXBOT_TOKEN_{b.upper()}")
        if not mt: mt = os.getenv("MAXBOT_TOKEN")
        if mt and "your_maxbot" not in mt: maxbot_tokens[b] = mt

    if not tokens and not maxbot_tokens:
        print("Ошибка: Токены ботов не найдены в .env файле.")
        sys.exit(1)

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

if __name__ == "__main__":
    main()

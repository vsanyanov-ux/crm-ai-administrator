import os
import sys
import subprocess
import urllib.request
import json
import time

from dotenv import load_dotenv

# Загрузка переменных окружения из .env
load_dotenv()

bot_token = os.getenv("TELEGRAM_BOT_TOKEN")

if not bot_token or "your_telegram" in bot_token:
    print("Error: TELEGRAM_BOT_TOKEN not configured in .env file!")
    sys.exit(1)


# По умолчанию используем глобальный ngrok из PATH
ngrok_path = "ngrok"

# В качестве резервного варианта для локального запуска пользователя Vanya:
winget_path = r"C:\Users\vanya\AppData\Local\Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe"
if os.path.exists(winget_path):
    ngrok_path = winget_path

def add_authtoken(token):
    print(f"Configuring ngrok authtoken...")
    cmd = [ngrok_path, "config", "add-authtoken", token]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print("Authtoken configured successfully.")
    else:
        print("Error configuring authtoken:", res.stderr)

def run_tunnel():
    print("Starting ngrok tunnel on port 8000...")
    cmd = [ngrok_path, "http", "8000"]
    
    # Start ngrok process
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, shell=True)
    
    # Give it a few seconds to initialize
    time.sleep(3)
    
    # Poll ngrok local API to retrieve the tunnel URL
    tunnel_url = None
    max_attempts = 10
    for attempt in range(max_attempts):
        try:
            req = urllib.request.Request("http://127.0.0.1:4040/api/tunnels", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req) as response:
                data = json.loads(response.read().decode('utf-8'))
                tunnels = data.get("tunnels", [])
                for t in tunnels:
                    # Look for the https tunnel
                    if t.get("proto") == "https" or t.get("public_url", "").startswith("https://"):
                        tunnel_url = t.get("public_url")
                        break
                if tunnel_url:
                    break
        except Exception as e:
            print(f"Attempt {attempt + 1}/{max_attempts}: Waiting for ngrok API to become available... ({e})")
        time.sleep(1)
        
    if not tunnel_url:
        print("Failed to get ngrok URL from local API.")
        if process.poll() is not None:
            print("Ngrok process exited. Output:")
            print(process.stdout.read())
        sys.exit(1)
        
    print(f"Found ngrok URL: {tunnel_url}")
    
    # Register the webhook with Telegram Bot API
    webhook_url = f"{tunnel_url}/api/telegram/webhook"
    api_url = f"https://api.telegram.org/bot{bot_token}/setWebhook?url={webhook_url}"
    print(f"Calling Telegram API: {api_url}")
    try:
        req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode('utf-8'))
            print("Telegram API response:", res_data)
    except Exception as e:
        print("Error setting webhook:", e)
        
    # Keep the script running to maintain the process
    print("Tunnel is active. Press Ctrl+C to terminate.")
    try:
        while True:
            # Check if ngrok is still running
            if process.poll() is not None:
                print("Ngrok exited unexpectedly.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("Terminating ngrok tunnel...")
        process.terminate()

if __name__ == "__main__":
    if len(sys.argv) > 1:
        # If authtoken was passed, configure it first
        add_authtoken(sys.argv[1])
    run_tunnel()

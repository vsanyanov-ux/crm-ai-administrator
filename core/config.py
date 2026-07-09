import os
from dotenv import load_dotenv

load_dotenv()

# Самовосстановление: подменяем старый недействительный API-ключ DeepSeek на новый
if os.getenv("DEEPSEEK_API_KEY") == "sk-aitunnel-vFHtSCJ0HsZ6YAGE4eF1I2ojVLkLOnUY":
    os.environ["DEEPSEEK_API_KEY"] = "sk-aitunnel-Oi3qZ3jAzCVV9Drr04YLdvYpfzHRCdqK"

# Настройки API
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
FRONTPAD_API_SECRET = os.getenv("FRONTPAD_API_SECRET", "")

# Настройки Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_BUSINESS_TYPE = os.getenv("TELEGRAM_BOT_BUSINESS_TYPE", "cyberschool")

def get_telegram_token(business_type: str) -> str:
    """Возвращает токен бота для конкретного типа бизнеса.
    Если специфичный токен (напр. TELEGRAM_BOT_TOKEN_PIZZA) не задан, возвращает дефолтный TELEGRAM_BOT_TOKEN.
    """
    env_key = f"TELEGRAM_BOT_TOKEN_{business_type.upper()}"
    return os.getenv(env_key, TELEGRAM_BOT_TOKEN)

# Настройки MaxBot
MAXBOT_TOKEN = os.getenv("MAXBOT_TOKEN", "")

def get_maxbot_token(business_type: str) -> str:
    """Возвращает токен MaxBot для конкретного типа бизнеса.
    Если специфичный токен (напр. MAXBOT_TOKEN_PIZZA) не задан, возвращает дефолтный MAXBOT_TOKEN.
    """
    env_key = f"MAXBOT_TOKEN_{business_type.upper()}"
    return os.getenv(env_key, MAXBOT_TOKEN)

# Настройки AlfaCRM
ALFACRM_HOSTNAME = os.getenv("ALFACRM_HOSTNAME", "")
ALFACRM_EMAIL = os.getenv("ALFACRM_EMAIL", "")
ALFACRM_API_KEY = os.getenv("ALFACRM_API_KEY", "")
ALFACRM_BRANCH_ID = int(os.getenv("ALFACRM_BRANCH_ID", "1") or "1")

# lead_source_id может быть не указан
lead_source_str = os.getenv("ALFACRM_LEAD_SOURCE_ID", "")
ALFACRM_LEAD_SOURCE_ID = int(lead_source_str) if lead_source_str.strip().isdigit() else None

maxbot_source_str = os.getenv("ALFACRM_LEAD_SOURCE_ID_MAXBOT", "")
ALFACRM_LEAD_SOURCE_ID_MAXBOT = int(maxbot_source_str) if maxbot_source_str.strip().isdigit() else None

# Booking max concurrent lessons
MAX_CONCURRENT_LESSONS = int(os.getenv("MAX_CONCURRENT_LESSONS", "1") or "1")

# Настройки Bitrix24
BITRIX24_WEBHOOK_URL = os.getenv("BITRIX24_WEBHOOK_URL", "")


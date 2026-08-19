import os
from dotenv import load_dotenv

load_dotenv()

# Самовосстановление: подменяем старый недействительный API-ключ DeepSeek на новый
if os.getenv("DEEPSEEK_API_KEY") == "sk-aitunnel-vFHtSCJ0HsZ6YAGE4eF1I2ojVLkLOnUY":
    os.environ["DEEPSEEK_API_KEY"] = "sk-aitunnel-Oi3qZ3jAzCVV9Drr04YLdvYpfzHRCdqK"

# Настройки API
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")

# Настройки Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_BUSINESS_TYPE = os.getenv("TELEGRAM_BOT_BUSINESS_TYPE", "gladkaya")

def get_telegram_token(business_type: str) -> str:
    """Возвращает токен бота для конкретного типа бизнеса.
    Если специфичный токен (напр. TELEGRAM_BOT_TOKEN_GLADKAYA) не задан, возвращает дефолтный TELEGRAM_BOT_TOKEN.
    """
    if not business_type:
        business_type = TELEGRAM_BOT_BUSINESS_TYPE
    
    b_upper = business_type.upper()
    env_key = f"TELEGRAM_BOT_TOKEN_{b_upper}"
    token = os.getenv(env_key)
    
    if not token and b_upper in ("SALON", "GLADKAYA", "FORMA"):
        token = os.getenv("TELEGRAM_BOT_TOKEN_GLADKAYA") or os.getenv("TELEGRAM_BOT_TOKEN_SALON") or os.getenv("TELEGRAM_BOT_TOKEN_FORMA")
        
    return token or TELEGRAM_BOT_TOKEN

# Настройки MaxBot
MAXBOT_TOKEN = os.getenv("MAXBOT_TOKEN", "")
MAXBOT_BOT_NAME = os.getenv("MAXBOT_BOT_NAME", "id614312877742_bot")
MAXBOT_BUSINESS_TYPE = os.getenv("MAXBOT_BUSINESS_TYPE", "gladkaya")

def get_maxbot_token(business_type: str) -> str:
    """Возвращает токен MaxBot для конкретного типа бизнеса.
    Если специфичный токен (напр. MAXBOT_TOKEN_GLADKAYA) не задан, возвращает дефолтный MAXBOT_TOKEN.
    """
    if not business_type:
        business_type = MAXBOT_BUSINESS_TYPE
    
    b_upper = business_type.upper()
    env_key = f"MAXBOT_TOKEN_{b_upper}"
    token = os.getenv(env_key)
    
    if not token and b_upper in ("SALON", "GLADKAYA", "FORMA"):
        token = os.getenv("MAXBOT_TOKEN_GLADKAYA") or os.getenv("MAXBOT_TOKEN_SALON") or os.getenv("MAXBOT_TOKEN_FORMA")
        
    return token or MAXBOT_TOKEN

def get_maxbot_bot_name(business_type: str) -> str:
    """Возвращает имя/ID бота MaxBot для конкретного бизнеса."""
    if not business_type:
        business_type = "gladkaya"
    b_upper = business_type.upper()
    env_key = f"MAXBOT_BOT_NAME_{b_upper}"
    return os.getenv(env_key, MAXBOT_BOT_NAME)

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


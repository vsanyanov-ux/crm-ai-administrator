import os
from dotenv import load_dotenv

load_dotenv()

# Самовосстановление: подменяем старый недействительный API-ключ DeepSeek на новый
if os.getenv("DEEPSEEK_API_KEY") == "sk-aitunnel-vFHtSCJ0HsZ6YAGE4eF1I2ojVLkLOnUY":
    os.environ["DEEPSEEK_API_KEY"] = "sk-aitunnel-Oi3qZ3jAzCVV9Drr04YLdvYpfzHRCdqK"

# Настройки AI Tunnel (STT Whisper & DeepSeek)
AITUNNEL_API_KEY = os.getenv("AITUNNEL_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")
AITUNNEL_BASE_URL = os.getenv("AITUNNEL_BASE_URL", "https://api.aitunnel.ru/v1").rstrip("/")

# Настройки API Yandex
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

# Настройки алертинга Composite Quality Gate
QUALITY_GATE_ALERT_THRESHOLD = float(os.getenv("QUALITY_GATE_ALERT_THRESHOLD", "90.0"))
PILLAR_ALERT_THRESHOLD = float(os.getenv("PILLAR_ALERT_THRESHOLD", "80.0"))
QUALITY_ALERT_WEBHOOK_URL = os.getenv("QUALITY_ALERT_WEBHOOK_URL", "")
QUALITY_ALERT_COOLDOWN_HOURS = int(os.getenv("QUALITY_ALERT_COOLDOWN_HOURS", "6"))

# Публичный URL приложения для внешних ссылок и вебхуков (сканирование QR, CRM)
APP_PUBLIC_URL = os.getenv(
    "APP_PUBLIC_URL", 
    os.getenv("CRM_PUBLIC_URL", os.getenv("PUBLIC_URL", "https://156-67-63-13.nip.io"))
).rstrip("/")

# Получатели алертов и критических уведомлений (администраторы и разработчики)
def get_alert_telegram_chat_ids() -> list:
    """
    Возвращает список уникальных chat_id (int/str) для рассылки системных алертов:
    отвал сессии WhatsApp, критические ошибки, уведомления админу.
    Поддерживает несколько ID через запятую/пробел в TELEGRAM_ADMIN_CHAT_ID, TELEGRAM_DEV_CHAT_ID и TELEGRAM_ALERT_CHAT_IDS.
    """
    raw_sources = [
        os.getenv("TELEGRAM_ADMIN_CHAT_ID", ""),
        os.getenv("TELEGRAM_DEV_CHAT_ID", ""),
        os.getenv("TELEGRAM_DEVELOPER_CHAT_ID", ""),
        os.getenv("TELEGRAM_ALERT_CHAT_IDS", ""),
    ]
    chat_ids = []
    for raw in raw_sources:
        if not raw:
            continue
        # Разделяем по запятой, точке с запятой или пробелу
        parts = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
        for part in parts:
            if not part:
                continue
            if part.lstrip("-").isdigit():
                val = int(part)
            else:
                val = part
            if val not in chat_ids:
                chat_ids.append(val)
    return chat_ids


def get_admin_telegram_chat_ids() -> list:
    """
    Возвращает список уникальных chat_id (int/str) для рассылки операционных уведомлений администраторам/мастерам:
    новые заказы, записи в салон, запросы связи с человеком [TRANSFER_TO_HUMAN], отмены записей, переводы в паузу.
    Поддерживает несколько ID через запятую, точку с запятой в TELEGRAM_ADMIN_CHAT_ID и TELEGRAM_ALERT_CHAT_IDS.
    """
    raw_sources = [
        os.getenv("TELEGRAM_ADMIN_CHAT_ID", ""),
        os.getenv("TELEGRAM_ALERT_CHAT_IDS", ""),
    ]
    chat_ids = []
    for raw in raw_sources:
        if not raw:
            continue
        parts = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
        for part in parts:
            if not part:
                continue
            if part.lstrip("-").isdigit():
                val = int(part)
            else:
                val = part
            if val not in chat_ids:
                chat_ids.append(val)
    return chat_ids



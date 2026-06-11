import os
import aiohttp
import logging
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Мы используем ключ DEEPSEEK_API_KEY, так как AI Tunnel предоставляет единый ключ
AI_TUNNEL_API_KEY = os.getenv("DEEPSEEK_API_KEY")
AI_TUNNEL_BASE_URL = "https://api.aitunnel.ru/v1/"

# Инициализируем клиент OpenAI, но направляем его в AI Tunnel
client = AsyncOpenAI(api_key=AI_TUNNEL_API_KEY, base_url=AI_TUNNEL_BASE_URL) if AI_TUNNEL_API_KEY else None

async def download_file(url: str, dest_path: str):
    """Асинхронно скачивает файл по URL."""
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status == 200:
                with open(dest_path, 'wb') as f:
                    f.write(await response.read())
            else:
                raise Exception(f"Failed to download file. Status: {response.status}")

async def transcribe_audio(file_path: str) -> str:
    """Отправляет аудиофайл в Whisper API (через AI Tunnel) и возвращает текст."""
    if not client:
        return "[Ошибка: DEEPSEEK_API_KEY не настроен. Расшифровка недоступна.]"
        
    try:
        with open(file_path, "rb") as audio_file:
            transcription = await client.audio.transcriptions.create(
                model="whisper-large-v3-turbo", 
                file=audio_file,
                language="ru"
            )
        return transcription.text
    except Exception as e:
        logger.error(f"Ошибка транскрибации: {e}")
        return f"[Ошибка транскрибации: не удалось распознать голос.]"

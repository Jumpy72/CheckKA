import os

try:
    from dotenv import load_dotenv
    load_dotenv()  # подтянет .env из текущей рабочей директории
except Exception:
    pass


def _req(name: str) -> str:
    v = os.getenv(name)
    if not v:
        raise RuntimeError(f"Environment variable {name} is required")
    return v

# обязательные секреты
TELEGRAM_TOKEN = _req("TELEGRAM_TOKEN")
GIGACHAT_AUTH_KEY = _req("GIGACHAT_AUTH_KEY")
IRBIS_TOKEN = _req("IRBIS_TOKEN")
KONTUR_API_KEY = _req("KONTUR_API_KEY")

# опции
CACHE_DIR = os.getenv("CACHE_DIR", "./cache")
# пока по умолчанию выключено — включим в одном из следующих этапов
GIGACHAT_VERIFY_SSL = os.getenv("GIGACHAT_VERIFY_SSL", "false").lower() == "true"

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "30"))
HTTP_RETRIES = int(os.getenv("HTTP_RETRIES", "3"))
HTTP_BACKOFF = float(os.getenv("HTTP_BACKOFF", "0.8"))

CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "604800"))
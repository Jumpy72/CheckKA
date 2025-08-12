import httpx
import asyncio
import logging

from config import KONTUR_API_KEY, HTTP_TIMEOUT, HTTP_RETRIES, HTTP_BACKOFF
import logconf  # noqa: F401

logger = logging.getLogger(__name__)

BASE_URL = "https://focus-api.kontur.ru/api3"

async def get_brief_report(inn: str) -> bytes:
    """Получение PDF-отчёта (briefReport) из Контур.Фокус по ИНН"""
    url = f"{BASE_URL}/briefReport"
    params = {
        "key": KONTUR_API_KEY,
        "inn": inn,
        "pdf": True
    }

    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        for attempt in range(HTTP_RETRIES):
            try:
                r = await client.get(url, params=params)
                r.raise_for_status()
                logger.info("Kontur briefReport ok for inn=%s size=%d", inn, len(r.content))
                return r.content
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 500, 502, 503, 504) and attempt < HTTP_RETRIES - 1:
                    wait = HTTP_BACKOFF * (2 ** attempt)
                    logger.warning("Kontur %s, retry in %.1fs", e, wait)
                    await asyncio.sleep(wait)
                    continue
                raise
            except httpx.RequestError as e:
                if attempt < HTTP_RETRIES - 1:
                    wait = HTTP_BACKOFF * (2 ** attempt)
                    logger.warning("Kontur network error %s, retry in %.1fs", e, wait)
                    await asyncio.sleep(wait)
                    continue
                raise


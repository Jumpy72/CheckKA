import httpx
import asyncio
import logging
from config import IRBIS_TOKEN, HTTP_TIMEOUT, HTTP_RETRIES, HTTP_BACKOFF
import logconf  # noqa: F401


logger = logging.getLogger(__name__)


BASE_URL = "https://irbis.plus/ru/base/-/services"


async def start_request(inn: str) -> str:
    """Запрос UUID по ИНН"""
    url = f"{BASE_URL}/org-check.json"
    params = {"token": IRBIS_TOKEN, "inn": inn}

    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        for attempt in range(HTTP_RETRIES):
            try:
                r = await client.get(url, params=params)
                r.raise_for_status()
                data = r.json()
                uuid = data.get("uuid")
                if not uuid:
                    raise ValueError(f"UUID не найден в ответе IRBIS: {data}")
                logger.info("IRBIS start_request ok for inn=%s uuid=%s", inn, uuid)
                return uuid
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 403:
                    raise RuntimeError("Запросы пробного ключа закончились")
                # ретраим только временные коды
                if e.response.status_code in (429, 500, 502, 503, 504) and attempt < HTTP_RETRIES - 1:
                    wait = HTTP_BACKOFF * (2 ** attempt)
                    logger.warning("IRBIS %s, retry in %.1fs", e, wait)
                    await asyncio.sleep(wait)
                    continue
                raise
            except httpx.RequestError as e:
                if attempt < HTTP_RETRIES - 1:
                    wait = HTTP_BACKOFF * (2 ** attempt)
                    logger.warning("IRBIS network error %s, retry in %.1fs", e, wait)
                    await asyncio.sleep(wait)
                    continue
                raise


async def get_pdf_report(uuid: str) -> bytes:
    """Получение PDF отчёта org-print-form по UUID"""
    url = f"{BASE_URL}/report/{uuid}/report.pdf"
    params = {
        "token": IRBIS_TOKEN,
        "report_name": "org-print-form",
        "timeout": "PT2M"
    }

    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        for poll in range(30): # до ~30 сек ожидания готовности
            try:
                r = await client.get(url, params=params)
                if r.status_code == 200:
                    if r.headers.get("Content-Type", "").startswith("application/pdf"):
                        logger.info("IRBIS pdf ready uuid=%s size=%d", uuid, len(r.content))
                        return r.content
                    logger.warning("IRBIS 200, но не PDF: %s", r.headers.get("Content-Type"))
                    return r.content
                if r.status_code == 204:
                    await asyncio.sleep(1)
                    continue
                r.raise_for_status()
            except httpx.RequestError as e:
                # сеть споткнулась — подождём и продолжим polling
                if poll < 29:
                    logger.warning("IRBIS poll net error %s, continue...", e)
                    await asyncio.sleep(HTTP_BACKOFF)
                    continue
                raise
        raise TimeoutError("Не удалось получить PDF-отчёт (timeout ожидания готовности).")
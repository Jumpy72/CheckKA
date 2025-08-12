import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from bot import start_bot


@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.create_task(start_bot())  # запуск Telegram-бота в фоне
    yield  # обязательно, иначе FastAPI не стартует корректно

app = FastAPI(lifespan=lifespan)

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
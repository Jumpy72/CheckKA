import httpx
import logging
import logconf  # noqa: F401
import asyncio
import os
import traceback
from aiogram import Bot, Dispatcher, types
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.utils.chat_action import ChatActionSender

from irbis_api import start_request, get_pdf_report as get_irbis_pdf
from kontur_api import get_brief_report as get_kontur_pdf
from giga_chat import analyze_pdf_with_gigachat, get_system_prompt, set_system_prompt
from whitelist.manager import is_admin, add_user, remove_user, is_user_allowed
from config import TELEGRAM_TOKEN, CACHE_DIR, HTTP_TIMEOUT, CACHE_TTL_SECONDS
from validators import is_valid_inn
import time

logger = logging.getLogger(__name__)
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

bot_started = False  # Глобальный флаг для предотвращения повторного запуска
user_source = {}  # Словарь: user_id -> "irbis" / "kontur"
awaiting_prompt_from_user = set() # Временное хранилище ожидания установки промта

os.makedirs(CACHE_DIR, exist_ok=True)


async def clear_telegram_webhook(token: str):
    url = f"https://api.telegram.org/bot{token}/deleteWebhook"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        try:
            await client.post(url)
            logger.info("Webhook cleared")
        except Exception as e:
            logger.warning("Failed to clear webhook: %s", e)

async def safe_delete(msg: types.Message):
    try:
        await msg.delete()
    except TelegramBadRequest:
        # уже удалено/нельзя удалить — молча игнорируем
       pass
    except Exception as e:
        logger.warning("Failed to delete message: %s", e)

def format_inn_hint() -> str:
    return (
        "Отправьте ИНН (10 или 12 цифр) — например:\n"
        "• 7707083893 (организация, 10)\n"
        "• 500100732259 (физ. лицо/ИП, 12)"
    )


@dp.message(CommandStart())
async def start_cmd(message: Message):
    await message.answer(
        "Привет! Я проверяю контрагентов по ИНН (IRBIS или Контур.Фокус) и анализирую отчёт через ИИ.\n\n"
        "Доступные команды:\n"
        "/source — выбрать источник данных\n"
        "/prompt — показать текущий system prompt\n\n"
        + format_inn_hint()
    )

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "Как пользоваться:\n"
        "1) /source — выберите IRBIS или Контур.Фокус.\n"
        "2) Отправьте ИНН (10 или 12 цифр) — я сформирую PDF и проанализирую его через ИИ.\n\n"
        + format_inn_hint()
    )

@dp.message(Command("myid"))
async def my_id(message: Message):
    await message.answer(f"🆔 Ваш user_id: <code>{message.from_user.id}</code>")


@dp.message(Command("adduser"))
async def cmd_add_user(message: Message):
    if not is_admin(message.from_user.id):
        await message.reply("❌ У вас нет прав на выполнение этой команды.")
        return

    if not message.reply_to_message:
        await message.reply("⚠️ Ответьте на сообщение пользователя, которого хотите добавить.")
        return

    target_user = message.reply_to_message.from_user
    if add_user(target_user.id):
        await message.reply(f"✅ Пользователь @{target_user.username or target_user.full_name} добавлен в whitelist.")
    else:
        await message.reply("ℹ️ Пользователь уже есть в whitelist.")


@dp.message(Command("removeuser"))
async def cmd_remove_user(message: Message):
    if not is_admin(message.from_user.id):
        await message.reply("❌ У вас нет прав на выполнение этой команды.")
        return

    if not message.reply_to_message:
        await message.reply("⚠️ Ответьте на сообщение пользователя, которого хотите удалить.")
        return

    target_user = message.reply_to_message.from_user
    if remove_user(target_user.id):
        await message.reply(f"✅ Пользователь @{target_user.username or target_user.full_name} удалён из whitelist.")
    else:
        await message.reply("ℹ️ Пользователь не найден в whitelist.")


@dp.message(Command("source"))
async def choose_source(message: Message):
    if not is_user_allowed(message.from_user.id):
        return
    builder = InlineKeyboardBuilder()
    builder.button(text="IRBIS", callback_data="source_irbis")
    builder.button(text="Контур.Фокус", callback_data="source_kontur")
    builder.adjust(2)
    current = user_source.get(message.from_user.id, "kontur").upper()
    await message.answer(f"Выберите источник данных (сейчас: {current}):", reply_markup=builder.as_markup())

@dp.callback_query()
async def handle_callback(query: CallbackQuery):
    user_id = query.from_user.id
    if not is_user_allowed(user_id):
        return
    if query.data.startswith("source_"):
        source = query.data.split("_")[1]
        user_source[user_id] = source
        await query.answer()
        await query.message.edit_text(f"✅ Источник данных установлен: {source.upper()}")

@dp.message(Command("prompt"))
async def show_prompt(message: Message):
    if not is_user_allowed(message.from_user.id):
        return
    await message.answer(f"Текущий system_prompt:\n\n{get_system_prompt()}")

@dp.message(Command("setprompt"))
async def start_prompt_edit(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("❌ Только админ может изменить prompt.")
        return
    awaiting_prompt_from_user.add(message.from_user.id)
    await message.answer("Отправьте новый system_prompt одной строкой.")

def _read_cache_if_fresh(path: str, ttl: int) -> bytes | None:
    try:
        if os.path.exists(path):
            age = time.time() - os.path.getmtime(path)
            if age <= ttl:
                with open(path, "rb") as f:
                    return f.read()
    except Exception:
        pass
    return None

def purge_cache(dir_path: str, ttl: int) -> int:
    """Удаляет файлы старше ttl секунд. Возвращает кол-во удалённых."""
    removed = 0
    now = time.time()
    try:
        for entry in os.scandir(dir_path):
            if not entry.is_file():
                continue
            # чистим только PDF из нашего кеша
            if not entry.name.endswith(".pdf"):
                continue
            try:
                age = now - entry.stat().st_mtime
                if age > ttl:
                    os.remove(entry.path)
                    removed += 1
            except FileNotFoundError:
                # могли удалить параллельно
                continue
    except FileNotFoundError:
        os.makedirs(dir_path, exist_ok=True)
    return removed

async def periodic_cache_cleanup():
    """Фоновая задача: периодически чистит кеш от старых файлов."""
    # разумный интервал: четверть TTL, но не реже часа
    interval = max(3600, CACHE_TTL_SECONDS // 4)
    while True:
        try:
            cnt = purge_cache(CACHE_DIR, CACHE_TTL_SECONDS)
            if cnt:
                logger.info("Cache cleanup: removed %d stale files", cnt)
        except Exception as e:
            logger.warning("Cache cleanup failed: %s", e)
        await asyncio.sleep(interval)

@dp.message()
async def handle_messages(message: Message):
    if not message.text or not is_user_allowed(message.from_user.id):
        return
    user_id = message.from_user.id
    text = message.text.strip() if message.text else ""

    if user_id in awaiting_prompt_from_user:
        awaiting_prompt_from_user.remove(user_id)
        if not text:
            await message.answer("❌ Пустой prompt не принят.")
        else:
            set_system_prompt(text)
            await message.answer("✅ Новый system_prompt установлен.")
        return

    # обработка ИНН в личных сообщениях
    inn = text
    source = user_source.get(user_id, "kontur")

    if not is_valid_inn(inn):
        await message.answer(
                    "Похоже, это не ИНН (должно быть 10 или 12 цифр).\n" + format_inn_hint()
        )
        return

    try:
        async with ChatActionSender(bot=bot, chat_id=message.chat.id, action="typing"):
            processing_msg = await message.answer(f"⏳ Формирую PDF-отчёт через {source.upper()}...")

        cached_path = os.path.join(CACHE_DIR, f"{source}_report_{inn}.pdf")
        pdf_data = _read_cache_if_fresh(cached_path, CACHE_TTL_SECONDS)
        if pdf_data:
            logger.info("Using fresh cache: %s", cached_path)
        else:
            if source == "irbis":
                uuid = await start_request(inn)
                pdf_data = await get_irbis_pdf(uuid)
            elif source == "kontur":
                pdf_data = await get_kontur_pdf(inn)
            else:
                await message.answer("❌ Неизвестный источник данных.")
                return
            try:
                with open(cached_path, "wb") as f:
                    f.write(pdf_data)
                logger.info("Saved to cache: %s", cached_path)
            except Exception as e:
                logger.warning("Failed to write cache %s: %s", cached_path, e)

        await message.answer_document(
            types.BufferedInputFile(pdf_data, filename=f"report_{inn}.pdf"),
            caption="PDF-отчёт готов."
        )
        await safe_delete(processing_msg)
        async with ChatActionSender(bot=bot, chat_id=message.chat.id, action="typing"):
            processing_msg = await message.answer("🤖 Анализирую отчёт через ИИ...")
            analysis = await asyncio.to_thread(analyze_pdf_with_gigachat, pdf_data)
            await message.answer(f"Результат анализа от ИИ:\n{analysis}")
        await safe_delete(processing_msg)

    except Exception as e:
        logger.exception("Unhandled error while processing inn=%s", inn)
        await message.answer(f"❌ Ошибка: {e}")

async def start_bot():
    global bot_started
    if bot_started:
        return
    bot_started = True
    await clear_telegram_webhook(TELEGRAM_TOKEN)
    # фоновая чистка кеша
    asyncio.create_task(periodic_cache_cleanup())
    await dp.start_polling(bot)

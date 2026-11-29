import asyncio
import os
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)

# ================= НАСТРОЙКИ =================
# Вставь сюда токен от @BotFather (или задай через переменную окружения BOT_TOKEN)
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬ_СЮДА_ТОКЕН_БОТА")

# Вставь сюда HTTPS-ссылку на твой хостинг (например, https://my-clicker.onrender.com)
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://ТВОЙ-ДОМЕН.onrender.com")

PORT = int(os.getenv("PORT", "8080"))
BASE_DIR = Path(__file__).resolve().parent

PACKS = {
    "pack_100": {"title": "100 Кристаллов 💎", "crystals": 100, "stars": 10},
    "pack_500": {"title": "500 Кристаллов 💎", "crystals": 500, "stars": 45},
    "pack_1000": {"title": "1000 Кристаллов 💎", "crystals": 1000, "stars": 80},
}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# ================= КОМАНДЫ БОТА =================
@dp.message(CommandStart())
async def cmd_start(message: Message):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎮 Играть в кликер",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ]
        ]
    )
    await message.answer(
        "Привет! Жми кнопку ниже, чтобы открыть кликер 👇",
        reply_markup=kb,
    )


@dp.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery):
    # Обязательно подтверждаем платёж в течение 10 секунд
    await query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message):
    stars = message.successful_payment.total_amount
    await message.answer(
        f"✅ Спасибо за покупку ({stars} ⭐️)! Кристаллы начислены в игре."
    )


# ================= ВЕБ-СЕРВЕР (ИГРА + API) =================
async def handle_create_invoice(request: web.Request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Неверный JSON"}, status=400)

    pack_id = body.get("pack_id")
    user_id = body.get("user_id", 0)
    pack = PACKS.get(pack_id)

    if not pack:
        return web.json_response({"error": "Неизвестный пакет"}, status=400)

    try:
        invoice_link = await bot.create_invoice_link(
            title=pack["title"],
            description=f"Пополнение баланса на {pack['crystals']} кристаллов в кликере",
            payload=f"{pack_id}:{user_id}",
            provider_token="",  # Для Telegram Stars обязательно пустая строка!
            currency="XTR",     # Валюта Telegram Stars
            prices=[LabeledPrice(label=pack["title"], amount=pack["stars"])],
        )
        return web.json_response({"invoice_link": invoice_link})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_index(request: web.Request):
    return web.FileResponse(BASE_DIR / "index.html")


async def main():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_post("/api/create-invoice", handle_create_invoice)
    # Раздаём все картинки и звуки из текущей папки
    app.router.add_static("/", path=str(BASE_DIR), show_index=False)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"Сервер запущен на порту {PORT}")

    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())

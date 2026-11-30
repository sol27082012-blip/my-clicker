import asyncio
import json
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

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://my-clicker-production.up.railway.app")
PORT = int(os.getenv("PORT", "8080"))

BASE_DIR = Path(__file__).resolve().parent
LEADERBOARD_FILE = BASE_DIR / "leaderboard.json"

STARS_PACKS = {
    "pack_100": {"title": "100 кристаллов", "crystals": 100, "stars": 10},
    "pack_500": {"title": "500 кристаллов", "crystals": 500, "stars": 45},
    "pack_1000": {"title": "1000 кристаллов", "crystals": 1000, "stars": 80},
}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def load_leaderboard() -> dict:
    if LEADERBOARD_FILE.exists():
        try:
            return json.loads(LEADERBOARD_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_leaderboard(data: dict) -> None:
    try:
        LEADERBOARD_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


leaderboard_data = load_leaderboard()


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
        "Добро пожаловать в Мемный Кликер! Тапай, открывай фоны и соревнуйся в таблице лидеров 👇",
        reply_markup=kb,
    )


@dp.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message):
    await message.answer("💎 Спасибо за покупку! Кристаллы уже начислены в игре.")


async def handle_index(request: web.Request):
    return web.FileResponse(
        BASE_DIR / "index.html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


async def handle_create_invoice(request: web.Request):
    try:
        data = await request.json()
        pack_id = data.get("pack_id")
        pack = STARS_PACKS.get(pack_id)
        if not pack:
            return web.json_response({"error": "Неизвестный пакет"}, status=400)

        invoice_link = await bot.create_invoice_link(
            title=pack["title"],
            description=f"Пополнение баланса на {pack['crystals']} кристаллов в Мемном Кликера",
            payload=f"{pack_id}:{data.get('user_id', 0)}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=pack["title"], amount=pack["stars"])],
        )
        return web.json_response({"invoice_link": invoice_link})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_post_score(request: web.Request):
    try:
        data = await request.json()
        user_id = str(data.get("user_id", "")).strip()
        username = str(data.get("username", "")).strip()[:32]
        if not user_id or not username:
            return web.json_response({"error": "invalid data"}, status=400)

        rebirths = max(0, int(data.get("rebirths", 0)))
        money = max(0, int(data.get("money", 0)))
        gold = bool(data.get("gold", False))

        leaderboard_data[user_id] = {
            "user_id": user_id,
            "username": username,
            "rebirths": rebirths,
            "money": money,
            "gold": gold,
        }
        save_leaderboard(leaderboard_data)
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_get_leaderboard(request: web.Request):
    players = sorted(
        leaderboard_data.values(),
        key=lambda p: (p.get("rebirths", 0), p.get("money", 0)),
        reverse=True,
    )[:50]
    return web.json_response(
        {"players": players},
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_post("/api/create-invoice", handle_create_invoice)
    app.router.add_post("/api/score", handle_post_score)
    app.router.add_get("/api/leaderboard", handle_get_leaderboard)
    app.router.add_static("/", path=BASE_DIR, show_index=False)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"Сервер запущен на порту {PORT}")


async def main():
    await start_web_server()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from urllib.parse import parse_qsl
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

ADMIN_TG_ID = 5469467101


def verify_admin_init_data(init_data: str) -> bool:
    if not init_data or not BOT_TOKEN:
        return False
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return False

        auth_date = int(parsed.get("auth_date", 0))
        if abs(time.time() - auth_date) > 86400:
            return False

        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return False

        user_data = json.loads(parsed.get("user", "{}"))
        return int(user_data.get("id", 0)) == ADMIN_TG_ID
    except Exception:
        return False
admin_event = {
    "global_mult": 1.0,
    "mult_until": 0.0,
    "disco_until": 0.0,
    "music_id": 0,
    "music_track": 1,
    "music_until": 0.0,
    "image_until": 0.0,
    "announcement": "",
    "announce_until": 0.0,
    "gift_id": 0,
    "gift_crystals": 0,
    "gift_money": 0,
    "gift_rebirths": 0,
}
personal_gifts = {}
personal_gift_seq = 0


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


async def handle_get_event(request: web.Request):
    now = time.time()
    mult = admin_event["global_mult"] if now < admin_event["mult_until"] else 1.0
    disco = now < admin_event["disco_until"]
    music_active = now < admin_event["music_until"]
    image_active = now < admin_event["image_until"]
    ann = admin_event["announcement"] if now < admin_event["announce_until"] else ""

    username = request.query.get("username", "").strip().lstrip("@").lower()
    my_gifts = personal_gifts.get(username, []) if username else []

    return web.json_response(
        {
            "global_mult": mult,
            "disco_active": disco,
            "music_active": music_active,
            "music_id": admin_event["music_id"],
            "music_track": admin_event["music_track"],
            "image_active": image_active,
            "announcement": ann,
            "gift_id": admin_event["gift_id"],
            "gift_crystals": admin_event["gift_crystals"],
            "gift_money": admin_event["gift_money"],
            "gift_rebirths": admin_event["gift_rebirths"],
            "personal_gifts": my_gifts,
        },
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


async def handle_admin_abuse(request: web.Request):
    try:
        data = await request.json()
        if not verify_admin_init_data(str(data.get("init_data", ""))):
            return web.json_response({"error": "Forbidden: invalid Telegram signature"}, status=403)

        action = data.get("action")
        now = time.time()

        if action == "custom_mult":
            mult = max(1.0, min(100000.0, float(data.get("mult", 10))))
            duration = max(5, min(3600, int(data.get("duration", 60))))
            admin_event["global_mult"] = mult
            admin_event["mult_until"] = now + duration
            mult_str = int(mult) if mult.is_integer() else mult
            admin_event["announcement"] = f"🔥 АДМИН-АБЬЮЗ: x{mult_str} ДОХОД ДЛЯ ВСЕХ НА {duration} СЕК!"
            admin_event["announce_until"] = now + duration
        elif action == "gift_crystals":
            global personal_gift_seq
            amt = max(1, int(data.get("amount", 100)))
            target = str(data.get("target", "")).strip().lstrip("@")
            if target:
                personal_gift_seq += 1
                key = target.lower()
                personal_gifts.setdefault(key, []).append(
                    {"id": personal_gift_seq, "crystals": amt, "money": 0, "rebirths": 0}
                )
                personal_gifts[key] = personal_gifts[key][-20:]
                admin_event["announcement"] = f"💎 АДМИН ВЫДАЛ {target} +{amt:,} КРИСТАЛЛОВ!".replace(",", " ")
                admin_event["announce_until"] = now + 12
            else:
                admin_event["gift_id"] += 1
                admin_event["gift_crystals"] = amt
                admin_event["gift_money"] = 0
                admin_event["gift_rebirths"] = 0
                admin_event["announcement"] = f"💎 АДМИН РАЗДАЛ ВСЕМ +{amt:,} КРИСТАЛЛОВ!".replace(",", " ")
                admin_event["announce_until"] = now + 15
        elif action in ("gift_money", "take_money"):
            amt = max(1, int(data.get("amount", 1000000)))
            signed = -amt if action == "take_money" else amt
            target = str(data.get("target", "")).strip().lstrip("@")
            if target:
                personal_gift_seq += 1
                key = target.lower()
                personal_gifts.setdefault(key, []).append(
                    {"id": personal_gift_seq, "crystals": 0, "money": signed, "rebirths": 0}
                )
                personal_gifts[key] = personal_gifts[key][-20:]
                verb = "ЗАБРАЛ У" if signed < 0 else "ВЫДАЛ"
                sign_str = "-" if signed < 0 else "+"
                admin_event["announcement"] = f"💰 АДМИН {verb} {target} {sign_str}{amt:,} ₽!".replace(",", " ")
                admin_event["announce_until"] = now + 12
            else:
                admin_event["gift_id"] += 1
                admin_event["gift_crystals"] = 0
                admin_event["gift_money"] = signed
                admin_event["gift_rebirths"] = 0
                admin_event["announcement"] = f"💰 АДМИН РАЗДАЛ ВСЕМ +{amt:,} ₽!".replace(",", " ")
                admin_event["announce_until"] = now + 15
        elif action in ("gift_rebirths", "take_rebirths"):
            amt = max(1, int(data.get("amount", 5)))
            signed = -amt if action == "take_rebirths" else amt
            target = str(data.get("target", "")).strip().lstrip("@")
            if target:
                personal_gift_seq += 1
                key = target.lower()
                personal_gifts.setdefault(key, []).append(
                    {"id": personal_gift_seq, "crystals": 0, "money": 0, "rebirths": signed}
                )
                personal_gifts[key] = personal_gifts[key][-20:]
                verb = "СНЯЛ У" if signed < 0 else "ВЫДАЛ"
                sign_str = "-" if signed < 0 else "+"
                admin_event["announcement"] = f"🔄 АДМИН {verb} {target} {sign_str}{amt} ПЕРЕРОЖД.!"
                admin_event["announce_until"] = now + 12
            else:
                admin_event["gift_id"] += 1
                admin_event["gift_crystals"] = 0
                admin_event["gift_money"] = 0
                admin_event["gift_rebirths"] = signed
                admin_event["announcement"] = f"🔄 АДМИН РАЗДАЛ ВСЕМ +{amt} ПЕРЕРОЖДЕНИЙ!"
                admin_event["announce_until"] = now + 15
        elif action == "music":
            track = int(data.get("track", 1))
            if track not in (1, 2):
                track = 1
            admin_event["music_id"] += 1
            admin_event["music_track"] = track
            admin_event["music_until"] = now + 60
            track_name = "Turist" if track == 1 else "Фиди Миди (Бассбустед)"
            admin_event["announcement"] = f"🎵 АДМИН ВРУБИЛ: {track_name}!"
            admin_event["announce_until"] = now + 20
        elif action == "popup_image":
            admin_event["image_until"] = now + 10
            admin_event["announcement"] = "🖼️ АДМИН ПОКАЗАЛ КАРТИНКУ!"
            admin_event["announce_until"] = now + 10
        elif action == "disco":
            duration = max(3, min(300, int(data.get("duration", 15))))
            admin_event["disco_until"] = now + duration
            admin_event["announcement"] = f"🌪️ АДМИН ВКЛЮЧИЛ РЕЖИМ ХАОСА НА {duration} СЕК!"
            admin_event["announce_until"] = now + duration
        elif action == "announce":
            txt = str(data.get("text", "")).strip()[:100]
            admin_event["announcement"] = f"📢 АДМИН: {txt}"
            admin_event["announce_until"] = now + 20
        elif action == "clear_lb":
            leaderboard_data.clear()
            save_leaderboard(leaderboard_data)
            admin_event["announcement"] = "🗑️ АДМИН ОБНУЛИЛ ТАБЛИЦУ ЛИДЕРОВ!"
            admin_event["announce_until"] = now + 12
        elif action == "stop_events":
            admin_event["global_mult"] = 1.0
            admin_event["mult_until"] = 0.0
            admin_event["disco_until"] = 0.0
            admin_event["music_until"] = 0.0
            admin_event["image_until"] = 0.0
            admin_event["announcement"] = ""
            admin_event["announce_until"] = 0.0
        else:
            return web.json_response({"error": "Unknown action"}, status=400)

        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_abuse_music(request: web.Request):
    track = request.query.get("track", "1").strip()
    if track == "2":
        for fname in ("abuse_music_2.mp3", "Я как фиди миди бассбустед.mp3"):
            p = BASE_DIR / fname
            if p.exists():
                return web.FileResponse(p)
        for p in BASE_DIR.glob("*.mp3"):
            nl = p.name.lower()
            if "фиди" in nl or "бассбуст" in nl or "fidi" in nl or "music_2" in nl:
                return web.FileResponse(p)
        return web.Response(status=404, text="Track 2 not found")

    for fname in ("abuse_music_1.mp3", "abuse_music.mp3"):
        p = BASE_DIR / fname
        if p.exists():
            return web.FileResponse(p)
    for p in BASE_DIR.glob("*.mp3"):
        nl = p.name.lower()
        if "turist" in nl or "снима" in nl or "abuse" in nl:
            return web.FileResponse(p)
    return web.Response(status=404, text="Track 1 not found")


async def handle_abuse_image(request: web.Request):
    for fname in ("abuse_image.png", "abuse_image.jpg", "image_53d9ac.png", "input_file_9.png"):
        p = BASE_DIR / fname
        if p.exists():
            return web.FileResponse(p)
    return web.Response(status=404, text="Abuse image not found")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_post("/api/create-invoice", handle_create_invoice)
    app.router.add_post("/api/score", handle_post_score)
    app.router.add_get("/api/leaderboard", handle_get_leaderboard)
    app.router.add_get("/api/event", handle_get_event)
    app.router.add_post("/api/admin/abuse", handle_admin_abuse)
    app.router.add_get("/api/abuse-music", handle_abuse_music)
    app.router.add_get("/api/abuse-image", handle_abuse_image)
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

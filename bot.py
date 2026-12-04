import os
import time
import logging

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL_ID = os.environ["CHANNEL_ID"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])
SECRET = os.environ.get("WEBHOOK_SECRET", "change-me")
BASE_URL = (os.environ.get("BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
WEBHOOK_PATH = "/webhook"

MAX_LEN = 3500
COOLDOWN_SEC = 60
_last_sent: dict[int, float] = {}

router = Router()


def mod_keyboard(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Опубликовать", callback_data=f"ok:{uid}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"no:{uid}"),
        ],
        [InlineKeyboardButton(text="✏️ Как править?", callback_data=f"help:{uid}")],
    ])


@router.message(F.chat.id == ADMIN_CHAT_ID, F.reply_to_message, F.text)
async def admin_edit(m: Message):
    src = m.reply_to_message
    if not (src.from_user and src.from_user.is_bot and src.reply_markup):
        return
        head = (src.text or "").split("\n\n", 1)[0]
    await src.edit_text(f"{head}\n\n{m.text}", reply_markup=src.reply_markup)
    try:
        await m.delete()
    except Exception:
        pass


@router.callback_query(F.data.regexp(r"^(ok|no|help):\d+$"))
async def moderate(cb: CallbackQuery, bot: Bot):
    if cb.message is None or cb.message.chat.id != ADMIN_CHAT_ID:
        return await cb.answer()

    action, uid = cb.data.split(":")
    uid = int(uid)
    text = (cb.message.text or "").split("\n\n", 1)[-1]

    if action == "help":
        return await cb.answer(
            "Ответь (Reply) на это сообщение исправленным текстом — "
            "заявка заменится, потом жми «Опубликовать».",
            show_alert=True,
        )

    if action == "ok":
        await bot.send_message(CHANNEL_ID, text)
        await cb.message.edit_text(text + "\n\n✅ Опубликовано", reply_markup=None)
        note = "✅ Твоё сообщение опубликовано в канале."
    else:
        await cb.message.edit_text(text + "\n\n❌ Отклонено", reply_markup=None)
        note = "❌ Твоё сообщение не прошло модерацию."

    try:
        await bot.send_message(uid, note)
    except Exception:
        pass
    await cb.answer("Готово")


@router.message(CommandStart())
async def start(m: Message):
    if m.chat.id == ADMIN_CHAT_ID:
        return await m.answer("Ты админ. Заявки будут приходить сюда с кнопками.")
    await m.answer(
        "Привет! Отправь сюда текст — после проверки он анонимно появится в канале. "
        "Твой ник никому не показывается."
    )


@router.message(F.chat.type == "private")
async def submit(m: Message, bot: Bot):
    if m.chat.id == ADMIN_CHAT_ID:
        return
    if not m.text:
        return await m.answer("Принимаю только текст 🙂")
    if len(m.text) > MAX_LEN:
        return await m.answer(f"Слишком длинно, максимум {MAX_LEN} символов.")

    now = time.time()
    wait = COOLDOWN_SEC - (now - _last_sent.get(m.from_user.id, 0))
    if wait > 0:
        return await m.answer(f"Подожди ещё {int(wait)} сек. перед следующим сообщением.")
    _last_sent[m.from_user.id] = now

        u = m.from_user
    who = f"@{u.username}" if u.username else f"без юзернейма (ID {u.id})"
    await bot.send_message(
        ADMIN_CHAT_ID,
        f"От: {who}\n\n{m.text}",
        reply_markup=mod_keyboard(m.from_user.id),
    )
    await m.answer("Отправлено на модерацию ✅")


async def on_startup(bot: Bot):
    await bot.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}", secret_token=SECRET)


def main():
    bot = Bot(TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    dp.startup.register(on_startup)

    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="ok"))
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=SECRET).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", "10000")))


if __name__ == "__main__":
    main()

"""
«Подслушано»-бот: люди пишут боту -> сообщение прилетает тебе с кнопками ->
ты публикуешь / правишь / отклоняешь -> пост уходит в канал.

Бот БЕЗ базы данных: текст заявки хранится в самом сообщении у админа,
поэтому его не страшно перезапускать/усыплять на бесплатном хостинге.

Переменные окружения:
  BOT_TOKEN       токен от @BotFather
  CHANNEL_ID      @username канала или -100xxxxxxxxxx
  ADMIN_CHAT_ID   твой Telegram ID (или ID группы модераторов)
  WEBHOOK_SECRET  любая строка из букв/цифр/_/-
  RENDER_EXTERNAL_URL  Render подставляет сам (или задай BASE_URL вручную)
"""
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

TOKEN = os.environ["9133290576:AAHYScFmJu12VDcTyEUElMRy1Ed4AWuLJz8"]
CHANNEL_ID = os.environ["-1005996232477"]
ADMIN_CHAT_ID = int(os.environ["8444701946"])
SECRET = os.environ.get("WEBHOOK_SECRET", "change-me")
BASE_URL = (os.environ.get("BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
WEBHOOK_PATH = "/webhook"

MAX_LEN = 3500          # лимит Telegram 4096, оставляем запас
COOLDOWN_SEC = 60       # антиспам: одно сообщение в минуту с человека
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


# ---------- админская часть ----------

@router.message(F.chat.id == ADMIN_CHAT_ID, F.reply_to_message, F.text)
async def admin_edit(m: Message):
    """Ответь (reply) на сообщение с кнопками новым текстом — заявка перепишется."""
    src = m.reply_to_message
    if not (src.from_user and src.from_user.is_bot and src.reply_markup):
        return
    await src.edit_text(m.text, reply_markup=src.reply_markup)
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
    text = cb.message.text or ""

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

    try:  # человек мог заблокировать бота — это нормально
        await bot.send_message(uid, note)
    except Exception:
        pass
    await cb.answer("Готово")


@router.message(F.chat.id == ADMIN_CHAT_ID)
async def admin_other(m: Message):
    if m.text and m.text.startswith("/start"):
        await m.answer("Ты админ. Заявки будут приходить сюда с кнопками.")


# ---------- пользовательская часть ----------

@router.message(CommandStart())
async def start(m: Message):
    await m.answer(
        "Привет! Отправь сюда текст — после проверки он анонимно появится в канале. "
        "Твой ник никому не показывается."
    )


@router.message(F.chat.type == "private")
async def submit(m: Message, bot: Bot):
    if not m.text:
        return await m.answer("Принимаю только текст 🙂")
    if len(m.text) > MAX_LEN:
        return await m.answer(f"Слишком длинно, максимум {MAX_LEN} символов.")

    now = time.time()
    wait = COOLDOWN_SEC - (now - _last_sent.get(m.from_user.id, 0))
    if wait > 0:
        return await m.answer(f"Подожди ещё {int(wait)} сек. перед следующим сообщением.")
    _last_sent[m.from_user.id] = now

    await bot.send_message(ADMIN_CHAT_ID, m.text, reply_markup=mod_keyboard(m.from_user.id))
    await m.answer("Отправлено на модерацию ✅")


# ---------- запуск (webhook) ----------

async def on_startup(bot: Bot):
    await bot.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}", secret_token=SECRET)


def main():
    bot = Bot(TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    dp.startup.register(on_startup)

    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="ok"))  # для пингов
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=SECRET).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", "10000")))


if __name__ == "__main__":
    main()

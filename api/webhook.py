"""Vercel serverless Telegram webhook for SaveMate.

Deploy the repository root on Vercel (not only web_ui) so this function can
import the existing bot handlers and database modules.
"""
import hmac
import logging
import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Update

from database.db import init_db
from core.ai_client import init_ai_client
from bot.middlewares import DatabaseMiddleware, UserMiddleware, ThrottlingMiddleware
from bot.handlers import (
    start,
    help as help_handler,
    links,
    media_tools,
    ai_chat,
    history,
    favorites,
    settings,
    admin,
)

logger = logging.getLogger("savemate.webhook")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()

app = FastAPI(title="SaveMate Telegram Webhook", docs_url=None, redoc_url=None)
dp = Dispatcher(storage=MemoryStorage())

# Keep the same handler and middleware setup as the polling entry point.
for observer in (dp.message, dp.callback_query):
    observer.middleware(DatabaseMiddleware())
    observer.middleware(UserMiddleware())
    observer.middleware(ThrottlingMiddleware())

for router in (
    start.router,
    help_handler.router,
    links.router,
    media_tools.router,
    ai_chat.router,
    history.router,
    favorites.router,
    settings.router,
    admin.router,
):
    dp.include_router(router)

init_ai_client()


@app.get("/")
@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "savemate-telegram-webhook"}


@app.post("/")
@app.post("/webhook")
@app.post("/{path:path}")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(
        default=None, alias="X-Telegram-Bot-Api-Secret-Token"
    ),
) -> dict[str, bool]:
    if not BOT_TOKEN:
        raise HTTPException(status_code=503, detail="BOT_TOKEN is not configured")

    if WEBHOOK_SECRET and not hmac.compare_digest(
        x_telegram_bot_api_secret_token or "", WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")

    try:
        payload: dict[str, Any] = await request.json()
        await init_db()
        bot = Bot(
            token=BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        try:
            update = Update.model_validate(payload, context={"bot": bot})
            await dp.feed_update(bot, update)
        finally:
            await bot.session.close()
        return {"ok": True}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to process Telegram webhook update")
        raise HTTPException(status_code=500, detail="Webhook processing failed")

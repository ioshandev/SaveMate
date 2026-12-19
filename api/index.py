"""SaveMate on Vercel: Telegram webhook and admin dashboard API in one function."""
import asyncio
import hashlib
import hmac
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Update
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request

from bot.handlers import admin, ai_chat, favorites, history, links, media_tools, settings, start
from bot.handlers import help as help_handler
from bot.middlewares import DatabaseMiddleware, ThrottlingMiddleware, UserMiddleware
from core.ai_client import init_ai_client
from database.db import close_db, get_db, init_db

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("savemate")

app = FastAPI(title="SaveMate", docs_url=None, redoc_url=None, openapi_url=None)

dp = Dispatcher(storage=MemoryStorage())
for observer in (dp.message, dp.callback_query):
    observer.middleware(DatabaseMiddleware())
    observer.middleware(UserMiddleware())
    observer.middleware(ThrottlingMiddleware())
for module in (start, help_handler, links, media_tools, ai_chat, history, favorites, settings, admin):
    dp.include_router(module.router)

_db_ready = False


def env(name: str) -> str:
    return os.getenv(name, "").strip()


def admin_password() -> str:
    return env("ADMIN_PASSWORD") or env("WEB_API_KEY")


def webhook_secret() -> str:
    """Explicit secret, or one derived from the bot token so the webhook is never open."""
    return env("TELEGRAM_WEBHOOK_SECRET") or hashlib.sha256(env("BOT_TOKEN").encode()).hexdigest()


def new_bot() -> Bot:
    if not env("BOT_TOKEN"):
        raise HTTPException(503, "BOT_TOKEN is not set in Vercel environment variables.")
    return Bot(token=env("BOT_TOKEN"), default=DefaultBotProperties(parse_mode=ParseMode.HTML))


async def require_admin(authorization: str = Header(default="")) -> None:
    password = admin_password()
    if not password:
        raise HTTPException(503, "ADMIN_PASSWORD is not set in Vercel environment variables.")
    supplied = authorization.removeprefix("Bearer ")
    if not hmac.compare_digest(supplied.encode(), password.encode()):
        await asyncio.sleep(1)  # slow down password guessing
        raise HTTPException(401, "Wrong password.")


def db_hint(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    password = env("DATABASE_URL").split("@")[0].split(":")[-1] if "@" in env("DATABASE_URL") else ""
    if len(password) > 3:
        text = text.replace(password, "***")
    low = text.lower()
    if not env("DATABASE_URL"):
        advice = "DATABASE_URL is not set. Add it in Vercel and redeploy."
    elif "tenant or user not found" in low:
        advice = "The username must be postgres.YOUR_PROJECT_REF. Copy the Transaction pooler URI again."
    elif "password authentication failed" in low:
        advice = "Wrong database password. Reset it in Supabase and update DATABASE_URL."
    elif "unreachable" in low or "gaierror" in low or "name or service" in low:
        advice = "Use the Transaction pooler URI (host contains pooler.supabase.com), not the Direct connection."
    else:
        advice = "Check DATABASE_URL."
    return f"{advice} [{text[:200]}]"


async def database():
    global _db_ready
    try:
        if not _db_ready:
            await init_db()
            _db_ready = True
        db = await get_db()
    except Exception as exc:
        logger.exception("Database connection failed")
        raise HTTPException(503, "Cannot connect to the database. " + db_hint(exc))
    try:
        yield db
    finally:
        await close_db(db)


async def rows(db, sql: str, params: tuple = ()) -> list[dict]:
    cursor = await db.execute(sql, params)
    return [dict(row) for row in await cursor.fetchall()]


async def scalar(db, sql: str, params: tuple = ()) -> int:
    return int((await rows(db, sql, params))[0]["n"] or 0)


@app.get("/api/health")
async def health() -> dict:
    """Public: tells the login page which settings are still missing."""
    return {
        "bot_token": bool(env("BOT_TOKEN")),
        "admin_password": bool(admin_password()),
        "database": bool(env("DATABASE_URL")),
    }


@app.get("/api/stats", dependencies=[Depends(require_admin)])
async def stats(db=Depends(database)) -> dict:
    today = datetime.now(timezone.utc).date()
    daily = {(today - timedelta(days=i)).isoformat(): 0 for i in range(13, -1, -1)}
    for row in await rows(
        db,
        "SELECT DATE(created_at) AS day, COUNT(*) AS n FROM history "
        "WHERE created_at >= datetime('now', '-14 days') GROUP BY DATE(created_at)",
    ):
        day = str(row["day"])
        if day in daily:
            daily[day] = row["n"]
    return {
        "users": await scalar(db, "SELECT COUNT(*) AS n FROM users"),
        "active_7d": await scalar(
            db, "SELECT COUNT(*) AS n FROM users WHERE last_activity >= datetime('now', '-7 days')"
        ),
        "processed": await scalar(db, "SELECT SUM(total_processed) AS n FROM users"),
        "favorites": await scalar(db, "SELECT COUNT(*) AS n FROM favorites"),
        "daily": [{"date": d, "count": n} for d, n in daily.items()],
        "platforms": await rows(
            db,
            "SELECT platform, COUNT(*) AS count FROM history WHERE platform IS NOT NULL "
            "GROUP BY platform ORDER BY count DESC LIMIT 10",
        ),
    }


@app.get("/api/users", dependencies=[Depends(require_admin)])
async def users(page: int = Query(0, ge=0), db=Depends(database)) -> dict:
    return {
        "total": await scalar(db, "SELECT COUNT(*) AS n FROM users"),
        "items": await rows(
            db,
            "SELECT id, username, first_name, last_name, language, total_processed, "
            "registered_at, last_activity FROM users ORDER BY registered_at DESC LIMIT 20 OFFSET ?",
            (page * 20,),
        ),
    }


@app.get("/api/history", dependencies=[Depends(require_admin)])
async def activity(db=Depends(database)) -> list[dict]:
    return await rows(
        db,
        "SELECT id, user_id, platform, file_name, original_url, result_status, created_at "
        "FROM history ORDER BY created_at DESC LIMIT 100",
    )


@app.get("/api/bot", dependencies=[Depends(require_admin)])
async def bot_info() -> dict:
    bot = new_bot()
    try:
        me = await bot.get_me()
        webhook = await bot.get_webhook_info()
        return {
            "username": me.username,
            "webhook_url": webhook.url,
            "pending": webhook.pending_update_count,
            "last_error": webhook.last_error_message,
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Telegram request failed")
        raise HTTPException(502, "Telegram rejected the request. Check BOT_TOKEN.")
    finally:
        await bot.session.close()


@app.post("/api/setup-webhook", dependencies=[Depends(require_admin)])
async def setup_webhook(request: Request) -> dict:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    url = f"https://{host}/api/webhook"
    bot = new_bot()
    try:
        await bot.set_webhook(url, secret_token=webhook_secret(), allowed_updates=["message", "callback_query"])
    except Exception:
        logger.exception("setWebhook failed")
        raise HTTPException(502, "Telegram rejected the webhook. Check BOT_TOKEN and use the production domain.")
    finally:
        await bot.session.close()
    return {"webhook_url": url}


@app.post("/api/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(default=""),
    _db=Depends(database),
) -> dict:
    bot = new_bot()
    try:
        if not hmac.compare_digest(x_telegram_bot_api_secret_token.encode(), webhook_secret().encode()):
            raise HTTPException(403, "Invalid webhook secret")
        client = init_ai_client()
        try:
            await dp.feed_update(bot, Update.model_validate(await request.json(), context={"bot": bot}))
        except Exception:
            # Answer 200 anyway, otherwise Telegram re-sends the same update for hours.
            logger.exception("Failed to process update")
        finally:
            await client.close()
        return {"ok": True}
    finally:
        await bot.session.close()

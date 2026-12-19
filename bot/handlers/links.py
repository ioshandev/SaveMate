import logging
import html
from typing import Any, Dict, List

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.fsm.context import FSMContext

from core.security import is_valid_url, validate_url_security, URLValidationError
from services.platform_adapters.registry import adapter_registry
from utils.texts import get_text
from bot.keyboards.inline import (
    get_media_assistant_keyboard,
    get_media_result_keyboard,
    get_back_keyboard,
)
from bot.keyboards.callbacks import MediaActionCallback
from database.repositories.history import HistoryRepository
from database.repositories.users import UserRepository
from services.media_downloader import download_direct_media, MediaDownloadError
from bot.filters.link import LinkFilter

logger = logging.getLogger(__name__)

router = Router(name="links")


@router.message(F.text, LinkFilter())
async def handle_text_message(message: Message, urls: List[str], db: Any, user: Any, lang: str, **kwargs) -> None:
    """Handle messages containing URLs."""
    if not urls:
        return

    # Process each URL
    for url in urls:
        await process_url(message, url, db, user, lang)


async def process_url(message: Message, url: str, db: Any, user: Any, lang: str) -> None:
    """Process a single URL through platform adapters."""
    try:
        # Validate URL
        if not is_valid_url(url):
            raise URLValidationError("Invalid URL format")
        safe, security_error = await validate_url_security(url)
        if not safe:
            raise URLValidationError(security_error or "Unsafe URL")
    except URLValidationError as e:
        await message.reply(get_text("error_invalid_url", lang).format(error=html.escape(str(e))))
        logger.warning("Invalid URL from user %d: %s - %s", user.id, url, e)
        return

    # Show processing message
    processing_msg = await message.reply(get_text("processing_url", lang))

    try:
        # Get metadata from platform adapter
        metadata = await adapter_registry.fetch_metadata(url)

        if not metadata:
            await processing_msg.edit_text(
                get_text("error_unsupported_platform", lang),
                reply_markup=get_back_keyboard("media", lang)
            )
            return

        # Save to history
        history_repo = HistoryRepository(db)
        await history_repo.add(
            user_id=user.id,
            platform=metadata.platform,
            url=url,
            title=metadata.title or url,
            action_type="url_processed",
            media_type=metadata.file_type or "unknown",
            thumbnail_url=metadata.thumbnail_url,
        )

        await UserRepository(db).increment_processed(user.id)

        # Format response
        response = format_metadata(metadata, lang)
        # Keep the source URL in a Telegram text-link entity, not callback_data
        # (Telegram limits callback payloads to 64 bytes).
        response += f'\n\n<a href="{html.escape(url, quote=True)}">Open original media</a>'
        keyboard = get_media_result_keyboard(
            platform=metadata.platform,
            url=url,
            download_allowed=metadata.download_allowed,
            lang=lang
        )

        await processing_msg.edit_text(response, reply_markup=keyboard, parse_mode="HTML")

    except Exception as e:
        logger.error("Error processing URL %s for user %d: %s", url, user.id, e)
        await processing_msg.edit_text(
            get_text("error_processing", lang).format(error=html.escape(str(e))),
            reply_markup=get_back_keyboard("media", lang)
        )


def format_metadata(metadata: Any, lang: str) -> str:
    """Format metadata for display."""
    lines = [
        f"<b>{get_text('media_found', lang)}</b>",
        f"🌐 <b>Platform:</b> {metadata.platform.title()}",
    ]

    if metadata.title:
        lines.append(f"📝 <b>Title:</b> {html.escape(metadata.title[:100])}")

    if metadata.author:
        lines.append(f"👤 <b>Author:</b> {html.escape(metadata.author)}")

    if metadata.duration:
        lines.append(f"⏱ <b>Duration:</b> {format_duration(metadata.duration)}")

    if metadata.file_type:
        lines.append(f"📎 <b>Type:</b> {metadata.file_type}")

    return "\n".join(lines)


def format_duration(seconds: int) -> str:
    """Format duration in seconds to human readable."""
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60

    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


@router.callback_query(MediaActionCallback.filter(F.action == "download"))
async def cb_media_download(callback: CallbackQuery, callback_data: MediaActionCallback, lang: str, **kwargs) -> None:
    """Download a public direct-media URL supplied by the user."""
    if callback_data.platform != "direct":
        await callback.answer("Downloads are only enabled for direct media links.", show_alert=True)
        return

    message = callback.message
    if message is None:
        await callback.answer("The source message is unavailable.", show_alert=True)
        return

    source_url = next(
        (entity.url for entity in (message.entities or []) if entity.type == "text_link" and entity.url),
        None,
    )
    if not source_url:
        await callback.answer("The original media link could not be found. Send it again.", show_alert=True)
        return

    await callback.answer("Preparing your media…")
    try:
        async for path, filename, mime_type, size in download_direct_media(source_url):
            await callback.bot.send_document(
                chat_id=callback.from_user.id,
                document=FSInputFile(path, filename=filename),
                caption=f"Downloaded by SaveMate • {size / (1024 * 1024):.1f} MB",
            )
    except MediaDownloadError as exc:
        await callback.message.answer(str(exc))
    except Exception:
        logger.exception("Unexpected direct-media download failure")
        await callback.message.answer("Download failed unexpectedly. Please try again later.")
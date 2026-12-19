"""Image and video tools.

The file is taken from the message the keyboard replies to, so nothing has to be
remembered between requests (required on serverless hosting).
"""
import html
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot.keyboards.callbacks import MainMenuCallback
from bot.keyboards.inline import (
    get_back_keyboard,
    get_image_tools_keyboard,
    get_video_tools_keyboard,
)
from core.media import detect_file_type, ffmpeg, images
from utils.tempfiles import temp_dir
from utils.texts import get_text

logger = logging.getLogger(__name__)
router = Router(name="media_tools")

MAX_INPUT = 20 * 1024 * 1024  # Telegram Bot API download limit


@router.callback_query(MainMenuCallback.filter(F.section.in_({"image_tools", "video_tools"})))
async def cb_tools_help(callback: CallbackQuery, callback_data: MainMenuCallback, lang: str, **kwargs) -> None:
    title = f"{callback_data.section}_title"
    await callback.message.edit_text(get_text(title, lang), reply_markup=get_back_keyboard("main", lang))
    await callback.answer()


def _source(message: Message | None):
    """Return (kind, file object, file name) for a media message."""
    if message is None:
        return None
    if message.photo:
        return "img", message.photo[-1], "photo.jpg"
    if message.video:
        return "vid", message.video, message.video.file_name or "video.mp4"
    if message.document:
        doc = message.document
        kind = {"image": "img", "video": "vid"}.get(detect_file_type(doc.mime_type or "", doc.file_name or ""))
        return (kind, doc, doc.file_name or "file") if kind else None
    return None


@router.message(F.photo | F.video | F.document)
async def handle_media_file(message: Message, lang: str, **kwargs) -> None:
    source = _source(message)
    if not source:
        await message.reply(get_text("error_unsupported_file_type", lang))
        return
    kind, _, name = source
    if kind == "img":
        text, keyboard = get_text("image_received", lang), get_image_tools_keyboard(lang)
    else:
        text, keyboard = get_text("video_received", lang), get_video_tools_keyboard(lang)
    await message.reply(text.replace("{filename}", html.escape(name)), reply_markup=keyboard)


@router.callback_query(F.data.startswith("img:") | F.data.startswith("vid:"))
async def cb_run_tool(callback: CallbackQuery, bot: Bot, lang: str, **kwargs: Any) -> None:
    kind, operation, option = callback.data.split(":", 2)
    original = getattr(callback.message, "reply_to_message", None)
    source = _source(original)
    if not source or source[0] != kind:
        await callback.answer("Please send the file again.", show_alert=True)
        return
    _, media, name = source
    if (media.file_size or 0) > MAX_INPUT:
        await callback.answer("The file is larger than 20 MB (Telegram limit).", show_alert=True)
        return
    if kind == "vid" and not (await ffmpeg.check_ffmpeg())[0]:
        await callback.answer("Video tools need FFmpeg, which this server does not have.", show_alert=True)
        return

    await callback.answer(get_text("processing", lang)[:190])
    reply = callback.message
    try:
        async with temp_dir() as folder:
            path = folder / f"input{('.' + name.rsplit('.', 1)[-1]) if '.' in name else ''}"
            await bot.download(media, destination=path)

            if operation == "info":
                info = images.get_image_info_detailed(path) if kind == "img" else await ffmpeg.get_video_info(path)
                lines = [f"{key}: {value}" for key, value in (info or {}).items() if key != "exif"]
                await reply.answer("\n".join(lines)[:4000] or "No information", parse_mode=None)
                return

            if kind == "img":
                target = "JPEG" if operation == "compress" else option
                output = folder / f"result.{'jpg' if target == 'JPEG' else target.lower()}"
                if operation == "compress":
                    ok, error = images.compress_image(path, output, option)
                else:
                    ok, error = images.convert_image(path, output, target)
            elif operation == "compress":
                output = folder / "compressed.mp4"
                ok, error = await ffmpeg.compress_video(path, output, option)
            elif operation == "convert":
                output = folder / f"converted.{option}"
                ok, error = await ffmpeg.convert_video(path, output, option, "medium")
            else:
                output = folder / f"audio.{option}"
                ok, error = await ffmpeg.extract_audio(path, output, option, "medium")

            if not ok or not output.exists():
                raise RuntimeError(error or "Processing failed")

            await reply.answer_document(FSInputFile(output, filename=output.name))
    except Exception:
        logger.exception("Media tool %s failed", callback.data)
        await reply.answer("❌ Processing failed. Try another file or format.")

import logging
from typing import Any, Dict

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from utils.texts import get_text
from bot.keyboards.inline import (
    get_main_menu_keyboard,
    get_help_keyboard,
)
from bot.keyboards.callbacks import BackCallback, MainMenuCallback
from bot.keyboards.inline import get_back_keyboard, get_settings_keyboard
from bot.handlers.favorites import show_favorites_page
from bot.handlers.history import show_history_page

logger = logging.getLogger(__name__)

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, lang: str, user: Any, **kwargs) -> None:
    """Handle /start command."""
    await state.clear()

    text = get_text("welcome", lang).format(name=user.first_name or "User")
    keyboard = get_main_menu_keyboard(lang)

    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    logger.info("User %d started the bot", user.id)


@router.message(Command("help"))
async def cmd_help(message: Message, lang: str, **kwargs) -> None:
    """Handle /help command."""
    text = get_text("help_message", lang)
    keyboard = get_help_keyboard(lang)

    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(MainMenuCallback.filter(F.section == "help"))
async def cb_help(callback: CallbackQuery, lang: str, **kwargs) -> None:
    """Handle help menu callback."""
    text = get_text("help_message", lang)
    keyboard = get_help_keyboard(lang)

    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


@router.callback_query(MainMenuCallback.filter(F.section == "main"))
async def cb_main_menu(callback: CallbackQuery, lang: str, **kwargs) -> None:
    """Handle back to main menu callback."""
    text = get_text("main_menu_title", lang)
    keyboard = get_main_menu_keyboard(lang)

    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()

async def _show(event, text: str, keyboard) -> None:
    """Edit the menu message for buttons, send a new one for commands."""
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=keyboard)
        await event.answer()
    else:
        await event.answer(text, reply_markup=keyboard)


async def _open(section: str, event, db: Any, user: Any, lang: str) -> None:
    if section == "history":
        await show_history_page(event, db, user, page=0, lang=lang)
    elif section == "favorites":
        await show_favorites_page(event, db, user, page=0, lang=lang)
    elif section == "settings":
        await _show(event, get_text("settings_title", lang), get_settings_keyboard(lang))
    elif section == "media":
        await _show(event, get_text("send_link", lang), get_back_keyboard("main", lang))
    else:
        await _show(event, get_text("main_menu_title", lang), get_main_menu_keyboard(lang))


@router.message(Command("settings", "history", "favorites", "cancel"))
async def cmd_section(message: Message, state: FSMContext, db: Any, user: Any, lang: str, **kwargs) -> None:
    await state.clear()
    await _open(message.text.split()[0][1:].split("@")[0].lower(), message, db, user, lang)


@router.callback_query(BackCallback.filter())
async def cb_back(callback: CallbackQuery, callback_data: BackCallback, state: FSMContext,
                  db: Any, user: Any, lang: str, **kwargs) -> None:
    await state.clear()
    await _open(callback_data.target, callback, db, user, lang)


@router.callback_query(MainMenuCallback.filter(F.section == "media"))
async def cb_media(callback: CallbackQuery, db: Any, user: Any, lang: str, **kwargs) -> None:
    await _open("media", callback, db, user, lang)

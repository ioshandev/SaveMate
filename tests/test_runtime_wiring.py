from datetime import datetime, timezone

import pytest
from types import SimpleNamespace
from aiogram import F
from aiogram.types import Chat, Message

from bot.keyboards.callbacks import MainMenuCallback
from bot.filters.link import LinkFilter


@pytest.mark.asyncio
async def test_callback_filter_injects_parsed_data():
    callback = SimpleNamespace(data='{"a":"navigate","section":"media"}')
    result = await MainMenuCallback.filter(F.section == "media")(callback)
    assert result["callback_data"].section == "media"


def make_message(text):
    return Message(
        message_id=1,
        date=datetime.now(timezone.utc),
        chat=Chat(id=1, type="private"),
        text=text,
    )


@pytest.mark.asyncio
async def test_link_filter_returns_extracted_urls():
    result = await LinkFilter(validate=False)(make_message("Here is https://example.com/photo.jpg"))
    assert result["urls"] == ["https://example.com/photo.jpg"]


@pytest.mark.asyncio
async def test_link_filter_ignores_messages_without_links():
    assert await LinkFilter(validate=False)(make_message("hello there")) is False

import pytest
from types import SimpleNamespace
from aiogram import F

from bot.keyboards.callbacks import MainMenuCallback
from bot.filters.link import LinkFilter


@pytest.mark.asyncio
async def test_callback_filter_injects_parsed_data():
    callback = SimpleNamespace(data='{"a":"navigate","section":"media"}')
    result = await MainMenuCallback.filter(F.section == "media")(callback)
    assert result["callback_data"].section == "media"


@pytest.mark.asyncio
async def test_link_filter_returns_extracted_urls():
    message = SimpleNamespace(text="Here is https://example.com/photo.jpg", caption=None)
    result = await LinkFilter(validate=False)(message)
    assert result["urls"] == ["https://example.com/photo.jpg"]


@pytest.mark.asyncio
async def test_link_filter_ignores_messages_without_links():
    message = SimpleNamespace(text="hello there", caption=None)
    assert await LinkFilter(validate=False)(message) is False

"""Safe downloader for user-provided, publicly accessible direct media URLs.

This intentionally does not scrape social platforms, bypass logins, or defeat DRM.
"""
import asyncio
import mimetypes
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import aiohttp

from config import config
from core.security import validate_url_security
from utils.tempfiles import temp_file

MAX_REDIRECTS = 4
CHUNK_SIZE = 64 * 1024
TELEGRAM_UPLOAD_LIMIT = 49 * 1024 * 1024
MEDIA_TYPES = ("image/", "video/", "audio/")


class MediaDownloadError(Exception):
    """A safe, user-facing media download failure."""


def _safe_filename(url: str, content_type: str) -> tuple[str, str]:
    parsed = urlparse(url)
    name = unquote(Path(parsed.path).name or "media")
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:100] or "media"
    guessed, _ = mimetypes.guess_type(name)
    mime = (content_type or guessed or "application/octet-stream").split(";")[0].lower()
    if not Path(name).suffix:
        extension = mimetypes.guess_extension(mime) or ".bin"
        name += extension
    return name, mime


async def download_direct_media(url: str):
    """Yield a temporary file and its metadata after a bounded safe download."""
    max_bytes = min(int(config.max_download_size), TELEGRAM_UPLOAD_LIMIT)
    if max_bytes <= 0:
        raise MediaDownloadError("Downloads are disabled by the server configuration.")

    timeout = aiohttp.ClientTimeout(total=90, connect=15, sock_read=30)
    current_url = url
    async with aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": "SaveMate/1.0"}) as session:
        response = None
        for redirect_count in range(MAX_REDIRECTS + 1):
            valid, error = await validate_url_security(current_url)
            if not valid:
                raise MediaDownloadError(error or "This URL is not safe to download.")
            try:
                response = await session.get(current_url, allow_redirects=False)
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                raise MediaDownloadError("Could not connect to the media host.") from exc

            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                response.release()
                if not location or redirect_count >= MAX_REDIRECTS:
                    raise MediaDownloadError("The media host redirected too many times.")
                current_url = str(response.url.join(aiohttp.client_reqrep.URL(location)))
                continue
            break

        if response is None:
            raise MediaDownloadError("Could not start the download.")

        async with response:
            if response.status != 200:
                raise MediaDownloadError(f"Media host returned HTTP {response.status}.")
            content_type = response.headers.get("Content-Type", "").lower()
            if not content_type.startswith(MEDIA_TYPES):
                raise MediaDownloadError("This link does not point directly to an image, video, or audio file.")
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise MediaDownloadError("This file is too large for Telegram.")
            filename, mime = _safe_filename(current_url, content_type)

            suffix = Path(filename).suffix[:12] or ".bin"
            async with temp_file(suffix=suffix) as path:
                total = 0
                try:
                    with path.open("wb") as output:
                        async for chunk in response.content.iter_chunked(CHUNK_SIZE):
                            total += len(chunk)
                            if total > max_bytes:
                                raise MediaDownloadError("This file is too large for Telegram.")
                            output.write(chunk)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                    raise MediaDownloadError("The media download was interrupted.") from exc
                if total == 0:
                    raise MediaDownloadError("The media file is empty.")
                yield path, filename, mime, total

"""Download product images from URLs into memory."""

from __future__ import annotations

import mimetypes
import re
from dataclasses import dataclass
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DISPIMG_PATTERN = re.compile(r'(?:_xlfn\.)?DISPIMG\s*\(\s*"([^"]+)"', re.IGNORECASE)

DEFAULT_TIMEOUT = 30
USER_AGENT = "Mozilla/5.0 (compatible; ProductImageBot/1.0)"


@dataclass
class ImageFetchResult:
    data: bytes
    mime_type: str


def is_dispimg_formula(value: object) -> bool:
    return bool(DISPIMG_PATTERN.search(str(value or "")))


def is_image_url(value: object) -> bool:
    text = str(value or "").strip().lower()
    return text.startswith(("http://", "https://"))


def _guess_mime_from_url(url: str) -> str:
    guessed, _ = mimetypes.guess_type(url)
    return guessed or "image/jpeg"


def fetch_image(url: str, timeout: int = DEFAULT_TIMEOUT) -> ImageFetchResult:
    """Download image bytes from URL. Raises on network/HTTP errors."""
    if not url or not str(url).strip():
        raise ValueError("图片 URL 为空")

    cleaned = url.strip()
    if is_dispimg_formula(cleaned):
        raise ValueError("检测到 Excel 嵌入图片公式 DISPIMG，请使用嵌入图片而非 URL 下载")
    if not is_image_url(cleaned):
        raise ValueError(f"无效图片 URL: {cleaned[:80]}")

    request = Request(cleaned, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = response.read()
            content_type: Optional[str] = response.headers.get("Content-Type", "")
            if content_type and "image" in content_type.lower():
                mime_type = content_type.split(";")[0].strip()
            else:
                mime_type = _guess_mime_from_url(url)
    except HTTPError as e:
        raise RuntimeError(f"图片下载失败 HTTP {e.code}: {url}") from e
    except URLError as e:
        raise RuntimeError(f"图片下载失败: {e.reason} ({url})") from e

    if not data:
        raise RuntimeError(f"图片内容为空: {url}")

    return ImageFetchResult(data=data, mime_type=mime_type)

"""Resolve product reference images from local path or URL."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from src.listing.copy_analysis.embedded_images import is_image_url
from src.listing.copy_analysis.image_client import fetch_image
from src.listing.image_generation.dto import MAX_REFERENCE_IMAGES, MAX_STYLE_REFERENCE_IMAGES


@dataclass
class ResolvedImage:
    data: bytes
    mime_type: str
    source: str


def _resolve_single_path(source: str) -> ResolvedImage:
    if is_image_url(source):
        result = fetch_image(source)
        return ResolvedImage(data=result.data, mime_type=result.mime_type, source=source)

    path = Path(source)
    if not path.is_absolute():
        from src.core.settings import resolve_path

        path = resolve_path(source)
    if not path.exists():
        raise FileNotFoundError(f"商品参考图不存在: {source}")

    data = path.read_bytes()
    suffix = path.suffix.lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    mime_type = mime_map.get(suffix, "image/jpeg")
    return ResolvedImage(data=data, mime_type=mime_type, source=str(path))


def resolve_product_image(product_image: Optional[str]) -> Optional[ResolvedImage]:
    """Load a single product image from local path or HTTP URL."""
    if not product_image or not str(product_image).strip():
        return None
    return _resolve_single_path(str(product_image).strip())


def resolve_product_images(product_images: Optional[List[str]]) -> List[ResolvedImage]:
    """Load multiple reference images; raises if empty or exceeds limit."""
    if not product_images:
        return []

    cleaned = [str(p).strip() for p in product_images if p and str(p).strip()]
    if not cleaned:
        return []
    if len(cleaned) > MAX_REFERENCE_IMAGES:
        raise ValueError(f"参考图最多上传 {MAX_REFERENCE_IMAGES} 张，当前 {len(cleaned)} 张")

    return [_resolve_single_path(source) for source in cleaned]


def resolve_style_images(style_images: Optional[List[str]]) -> List[ResolvedImage]:
    """Load style reference images; raises if exceeds style limit."""
    if not style_images:
        return []

    cleaned = [str(p).strip() for p in style_images if p and str(p).strip()]
    if not cleaned:
        return []
    if len(cleaned) > MAX_STYLE_REFERENCE_IMAGES:
        raise ValueError(
            f"风格参考图最多上传 {MAX_STYLE_REFERENCE_IMAGES} 张，当前 {len(cleaned)} 张"
        )

    return [_resolve_single_path(source) for source in cleaned]

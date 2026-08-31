"""Resolve API canvas size from target delivery dimensions (backward-compatible wrapper)."""

from __future__ import annotations

from typing import Tuple

from backend.app.domain.image_generation.size.provider_capability_loader import (
    DEFAULT_MAX_PIXELS,
    DEFAULT_MAX_SIDE,
    DEFAULT_MIN_PIXELS,
)
from backend.app.domain.image_generation.size.size_models import compute_generation_canvas

# Re-export for backward compatibility
DEFAULT_SEEDREAM_MIN_PIXELS = DEFAULT_MIN_PIXELS


def resolve_api_canvas(
    target_width: int,
    target_height: int,
    *,
    min_pixels: int = DEFAULT_SEEDREAM_MIN_PIXELS,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    max_side: int = DEFAULT_MAX_SIDE,
) -> Tuple[int, int, str, bool]:
    """Return (api_w, api_h, 'WxH', needs_crop) for provider + post-process."""
    api_w, api_h, needs_crop = compute_generation_canvas(
        target_width,
        target_height,
        min_pixels=min_pixels,
        max_pixels=max_pixels,
        max_side=max_side,
    )
    return api_w, api_h, f"{api_w}x{api_h}", needs_crop

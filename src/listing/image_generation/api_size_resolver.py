"""Resolve API canvas size from target delivery dimensions (Seedream constraints)."""

from __future__ import annotations

import math
from typing import Tuple

DEFAULT_SEEDREAM_MIN_PIXELS = 921_600
DEFAULT_MAX_PIXELS = 4096 * 4096
DEFAULT_MAX_SIDE = 4096


def _align_dimension(value: float) -> int:
    aligned = max(8, int(math.ceil(value / 8)) * 8)
    return aligned


def resolve_api_canvas(
    target_width: int,
    target_height: int,
    *,
    min_pixels: int = DEFAULT_SEEDREAM_MIN_PIXELS,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    max_side: int = DEFAULT_MAX_SIDE,
) -> Tuple[int, int, str, bool]:
    """Return (api_w, api_h, 'WxH', needs_crop) for provider + post-process.

    Keeps target aspect ratio, scales up minimally until pixel area meets API minimum.
    """
    target_w = int(target_width)
    target_h = int(target_height)
    if target_w <= 0 or target_h <= 0:
        raise ValueError("target width/height must be positive integers")

    aspect = target_w / target_h
    api_w = float(target_w)
    api_h = float(target_h)

    if api_w * api_h < min_pixels:
        scale = (min_pixels / (api_w * api_h)) ** 0.5
        api_w *= scale
        api_h *= scale

    api_w = _align_dimension(api_w)
    api_h = _align_dimension(api_h)

    while api_w * api_h < min_pixels:
        api_w = _align_dimension(api_w + 8)
        api_h = _align_dimension(api_w / aspect)

    while api_w > max_side or api_h > max_side or api_w * api_h > max_pixels:
        shrink = 0.98
        api_w = _align_dimension(api_w * shrink)
        api_h = _align_dimension(api_w / aspect)
        if api_w < target_w or api_h < target_h:
            raise ValueError(
                f"无法在 Seedream 限制内为 {target_w}x{target_h} 构造合法 API 画布"
            )
        if api_w <= 8 or api_h <= 8:
            raise ValueError(
                f"无法在 Seedream 限制内为 {target_w}x{target_h} 构造合法 API 画布"
            )

    while api_w < target_w or api_h < target_h:
        api_w = _align_dimension(api_w + 8)
        api_h = _align_dimension(api_w / aspect)
        if api_w * api_h < min_pixels:
            while api_w * api_h < min_pixels:
                api_w = _align_dimension(api_w + 8)
                api_h = _align_dimension(api_w / aspect)

    needs_crop = api_w != target_w or api_h != target_h
    return api_w, api_h, f"{api_w}x{api_h}", needs_crop

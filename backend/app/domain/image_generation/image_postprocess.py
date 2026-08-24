"""Post-process generated images (crop to trim API canvas; pad to expand delivery size)."""

from __future__ import annotations

import io
import re


class ImagePostprocessError(ValueError):
    """Raised when post-processing cannot produce target dimensions."""


_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _parse_fill_rgb(fill: str) -> tuple[int, int, int]:
    match = _HEX_COLOR_RE.match((fill or "").strip())
    if not match:
        raise ImagePostprocessError(f"unsupported fill color: {fill!r}")
    hex_value = match.group(1)
    return (
        int(hex_value[0:2], 16),
        int(hex_value[2:4], 16),
        int(hex_value[4:6], 16),
    )


def center_crop_to_size(image_bytes: bytes, target_w: int, target_h: int) -> bytes:
    """Center-crop to exact target size. Never upscales or downscales."""
    target_w = int(target_w)
    target_h = int(target_h)
    if target_w <= 0 or target_h <= 0:
        raise ImagePostprocessError("target width/height must be positive")

    try:
        from PIL import Image
    except ImportError as exc:
        raise ImagePostprocessError("PIL is required for image cropping") from exc

    with Image.open(io.BytesIO(image_bytes)) as img:
        src_w, src_h = img.size
        if src_w < target_w or src_h < target_h:
            raise ImagePostprocessError(
                f"API 返回尺寸 {src_w}x{src_h} 小于目标 {target_w}x{target_h}，无法裁剪"
            )
        if src_w == target_w and src_h == target_h:
            return image_bytes

        left = (src_w - target_w) // 2
        top = (src_h - target_h) // 2
        cropped = img.crop((left, top, left + target_w, top + target_h))
        buf = io.BytesIO()
        cropped.save(buf, format="PNG")
        return buf.getvalue()


def center_pad_to_size(
    image_bytes: bytes,
    target_w: int,
    target_h: int,
    *,
    fill: str = "#FFFFFF",
) -> bytes:
    """Center content on a larger canvas with solid fill. Never upscales or downscales."""
    target_w = int(target_w)
    target_h = int(target_h)
    if target_w <= 0 or target_h <= 0:
        raise ImagePostprocessError("target width/height must be positive")

    try:
        from PIL import Image
    except ImportError as exc:
        raise ImagePostprocessError("PIL is required for image padding") from exc

    fill_rgb = _parse_fill_rgb(fill)

    with Image.open(io.BytesIO(image_bytes)) as img:
        src_w, src_h = img.size
        if src_w > target_w or src_h > target_h:
            raise ImagePostprocessError(
                f"内容尺寸 {src_w}x{src_h} 大于目标 {target_w}x{target_h}，无法白边填充"
            )
        if src_w == target_w and src_h == target_h:
            return image_bytes

        canvas = Image.new("RGB", (target_w, target_h), fill_rgb)
        left = (target_w - src_w) // 2
        top = (target_h - src_h) // 2
        if img.mode == "RGBA":
            canvas.paste(img, (left, top), img)
        else:
            canvas.paste(img.convert("RGB"), (left, top))
        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        return buf.getvalue()


def fit_and_pad_to_size(
    image_bytes: bytes,
    target_w: int,
    target_h: int,
    *,
    fill: str = "#FFFFFF",
) -> bytes:
    """Fit content into target without cropping: scale down if larger, pad if smaller."""
    target_w = int(target_w)
    target_h = int(target_h)
    if target_w <= 0 or target_h <= 0:
        raise ImagePostprocessError("target width/height must be positive")

    try:
        from PIL import Image
    except ImportError as exc:
        raise ImagePostprocessError("PIL is required for image fit/pad") from exc

    with Image.open(io.BytesIO(image_bytes)) as img:
        src_w, src_h = img.size
        if src_w == target_w and src_h == target_h:
            return image_bytes

        working = img
        if src_w > target_w or src_h > target_h:
            scale = min(target_w / src_w, target_h / src_h)
            new_w = max(1, int(round(src_w * scale)))
            new_h = max(1, int(round(src_h * scale)))
            working = img.resize((new_w, new_h), Image.LANCZOS)

        buf = io.BytesIO()
        working.save(buf, format="PNG")
        return center_pad_to_size(buf.getvalue(), target_w, target_h, fill=fill)


def scale_to_size(image_bytes: bytes, target_w: int, target_h: int) -> bytes:
    """Pure LANCZOS resize to exact target WxH (no pad, no crop)."""
    target_w = int(target_w)
    target_h = int(target_h)
    if target_w <= 0 or target_h <= 0:
        raise ImagePostprocessError("target width/height must be positive")

    try:
        from PIL import Image
    except ImportError as exc:
        raise ImagePostprocessError("PIL is required for image scaling") from exc

    with Image.open(io.BytesIO(image_bytes)) as img:
        src_w, src_h = img.size
        if src_w == target_w and src_h == target_h:
            return image_bytes
        resized = img.resize((target_w, target_h), Image.LANCZOS)
        buf = io.BytesIO()
        if resized.mode not in ("RGB", "RGBA"):
            resized = resized.convert("RGB")
        resized.save(buf, format="PNG")
        return buf.getvalue()


def contain_on_canvas(
    image_bytes: bytes,
    target_w: int,
    target_h: int,
    *,
    fill: str = "#C8C8C8",
) -> bytes:
    """Fit full image into target canvas with neutral pad (outpaint seed, not final delivery)."""
    return fit_and_pad_to_size(image_bytes, target_w, target_h, fill=fill)


def aspects_match(
    width_a: int,
    height_a: int,
    width_b: int,
    height_b: int,
    *,
    relative_tolerance: float = 0.01,
) -> bool:
    """Return True when aspect ratios are within relative_tolerance."""
    ha = int(height_a)
    hb = int(height_b)
    wa = int(width_a)
    wb = int(width_b)
    if ha <= 0 or hb <= 0 or wa <= 0 or wb <= 0:
        return False
    ratio_a = wa / ha
    ratio_b = wb / hb
    denom = max(ratio_a, ratio_b)
    if denom <= 0:
        return False
    return abs(ratio_a - ratio_b) / denom <= relative_tolerance

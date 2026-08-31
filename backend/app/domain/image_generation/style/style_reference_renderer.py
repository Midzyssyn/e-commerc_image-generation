"""Render 1024x1024 style reference boards from palette edit state."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.dto import StyleConfig, StyleReferenceEditState
from backend.app.domain.image_generation.style.style_loader import normalize_hex_color, normalize_palette, palette_color_description

if TYPE_CHECKING:
    from backend.app.domain.image_generation.dto import ProductImageRequest

STYLE_REFERENCE_SIZE = 1024
STYLE_REFERENCES_DIR = "data/style_references"
_FALLBACK_PALETTE = [
    "#FFFFFF",
    "#E5E7EB",
    "#111827",
    "#2563EB",
    "#16A34A",
    "#F97316",
]
_FORBIDDEN_STYLE_TEXT_PATTERN = re.compile(
    r"amazon|brand|logo|price|discount|coupon|qr|barcode|review|rating|stars?|sale|\$|¥|€|£|\d+\s*%",
    re.IGNORECASE,
)
_CJK_PATTERN = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uff00-\uffef]")

DEFAULT_STYLE_REFERENCE_EDIT_STATE = StyleReferenceEditState(
    title="自定义风格",
    palette=list(_FALLBACK_PALETTE),
    typography="简洁无衬线编辑风",
    lighting="柔和均衡棚拍光",
    material="光滑产品级表面",
    density="rich",
)


def _style_references_root() -> Path:
    root = resolve_path(STYLE_REFERENCES_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_style_reference_text(value: str | None, fallback: str) -> str:
    cleaned = (value or "").replace("\n", " ")
    cleaned = _FORBIDDEN_STYLE_TEXT_PATTERN.sub(" ", cleaned)
    # Keep CJK / Latin word chars; drop other control / decorative symbols.
    cleaned = re.sub(r"[^\w\s.,:/#&+\-，。；：、·]", " ", cleaned, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned or fallback)[:96]


def sanitize_style_reference_edit_state(
    value: StyleReferenceEditState | Dict[str, Any] | None,
) -> StyleReferenceEditState:
    if isinstance(value, StyleReferenceEditState):
        raw = value.to_dict()
    elif isinstance(value, dict):
        raw = value
    else:
        raw = {}
    palette_source = raw.get("palette") if isinstance(raw.get("palette"), list) else []
    extracted: List[str] = []
    for item in palette_source:
        hex_value = normalize_hex_color(str(item), "")
        if hex_value.startswith("#"):
            extracted.append(hex_value)
    text_raw = raw.get("text_colors") if isinstance(raw.get("text_colors"), list) else []
    comp_raw = raw.get("component_colors") if isinstance(raw.get("component_colors"), list) else []
    text_colors = [
        hex_value
        for hex_value in (normalize_hex_color(str(c), "") for c in text_raw)
        if hex_value.startswith("#")
    ]
    component_colors = [
        hex_value
        for hex_value in (normalize_hex_color(str(c), "") for c in comp_raw)
        if hex_value.startswith("#")
    ]
    background = normalize_hex_color(str(raw.get("background") or ""), "")
    if not background.startswith("#"):
        background = extracted[0] if extracted else ""

    pad_source = extracted or list(_FALLBACK_PALETTE)
    density = str(raw.get("density") or "rich").strip().lower()
    return StyleReferenceEditState(
        title=sanitize_style_reference_text(
            str(raw.get("title") or ""),
            DEFAULT_STYLE_REFERENCE_EDIT_STATE.title,
        ),
        palette=[pad_source[index % len(pad_source)] for index in range(6)],
        typography=sanitize_style_reference_text(
            str(raw.get("typography") or ""),
            DEFAULT_STYLE_REFERENCE_EDIT_STATE.typography,
        ),
        lighting=sanitize_style_reference_text(
            str(raw.get("lighting") or ""),
            DEFAULT_STYLE_REFERENCE_EDIT_STATE.lighting,
        ),
        material=sanitize_style_reference_text(
            str(raw.get("material") or ""),
            DEFAULT_STYLE_REFERENCE_EDIT_STATE.material,
        ),
        density="minimal" if density == "minimal" else "rich",
        background=background,
        text_colors=text_colors,
        component_colors=component_colors,
        extraction_source=str(raw.get("extraction_source") or "").strip(),
        source_image_path=str(raw.get("source_image_path") or "").strip(),
    )


def build_edit_state_from_style_config(config: StyleConfig) -> StyleReferenceEditState:
    ref = config.style_reference
    return sanitize_style_reference_edit_state(
        StyleReferenceEditState(
            title=ref.title or config.display_name,
            palette=list(config.palette or ref.palette),
            typography=ref.typography,
            lighting=ref.lighting or config.lighting,
            material=ref.material,
            density=ref.density,
        )
    )


def _edit_state_cache_key(edit_state: StyleReferenceEditState) -> str:
    payload = sanitize_style_reference_edit_state(edit_state).to_dict()
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return digest[:16]


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    fonts_dir = windir / "Fonts"
    cjk_candidates = [
        fonts_dir / ("msyhbd.ttc" if bold else "msyh.ttc"),
        fonts_dir / "msyh.ttc",
        fonts_dir / "simhei.ttf",
        fonts_dir / "simsun.ttc",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
    ]
    latin_candidates = [
        "arialbd.ttf" if bold else "arial.ttf",
        "segoeuib.ttf" if bold else "segoeui.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for candidate in [*cjk_candidates, *latin_candidates]:
        try:
            return ImageFont.truetype(str(candidate), size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    normalized = normalize_hex_color(value, "#FFFFFF")
    return (
        int(normalized[1:3], 16),
        int(normalized[3:5], 16),
        int(normalized[5:7], 16),
    )


def _text_units(text: str) -> List[str]:
    """Split for wrapping: space-separated tokens, or per-char when CJK / no spaces."""
    stripped = (text or "").strip()
    if not stripped:
        return []
    if " " in stripped and not _CJK_PATTERN.search(stripped):
        return stripped.split()
    if " " in stripped:
        units: List[str] = []
        for part in stripped.split(" "):
            if not part:
                continue
            if _CJK_PATTERN.search(part):
                units.extend(list(part))
            else:
                units.append(part)
        return units
    return list(stripped)


def _draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    *,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    max_width: int,
    line_height: int,
) -> int:
    units = _text_units(text)
    line = ""
    line_y = y
    for unit in units:
        joiner = "" if (not line or _CJK_PATTERN.search(unit) or _CJK_PATTERN.search(line[-1:])) else " "
        test_line = f"{line}{joiner}{unit}" if line else unit
        bbox = draw.textbbox((0, 0), test_line, font=font)
        if bbox[2] - bbox[0] > max_width and line:
            draw.text((x, line_y), line, font=font, fill=fill)
            line = unit
            line_y += line_height
        else:
            line = test_line
    if line:
        draw.text((x, line_y), line, font=font, fill=fill)
        line_y += line_height
    return line_y


def render_style_reference_image(edit_state: StyleReferenceEditState) -> Image.Image:
    safe = sanitize_style_reference_edit_state(edit_state)
    image = Image.new("RGB", (STYLE_REFERENCE_SIZE, STYLE_REFERENCE_SIZE), _hex_to_rgb(safe.palette[0]))
    draw = ImageDraw.Draw(image)

    background, soft, accent, ink, muted, highlight = safe.palette
    bg_rgb = _hex_to_rgb(background)
    soft_rgb = _hex_to_rgb(soft)
    accent_rgb = _hex_to_rgb(accent)
    ink_rgb = _hex_to_rgb(ink)
    muted_rgb = _hex_to_rgb(muted)
    highlight_rgb = _hex_to_rgb(highlight)

    for y in range(STYLE_REFERENCE_SIZE):
        ratio = y / max(STYLE_REFERENCE_SIZE - 1, 1)
        if ratio <= 0.55:
            blend = ratio / 0.55
            color = tuple(
                int(bg_rgb[i] * (1 - blend) + soft_rgb[i] * blend)
                for i in range(3)
            )
        else:
            blend = (ratio - 0.55) / 0.45
            color = tuple(
                int(soft_rgb[i] * (1 - blend) + accent_rgb[i] * blend)
                for i in range(3)
            )
        draw.line([(0, y), (STYLE_REFERENCE_SIZE, y)], fill=color)

    title_font = _load_font(54, bold=True)
    subtitle_font = _load_font(28)
    label_font = _load_font(25, bold=True)
    body_font = _load_font(25)
    swatch_label_font = _load_font(22, bold=True)
    headline_font = _load_font(44, bold=True)

    draw.rounded_rectangle((72, 72, 952, 242), radius=8, fill=(245, 247, 250))
    draw.text((112, 110), "风格参考板", font=title_font, fill=ink_rgb)
    _draw_wrapped_text(
        draw,
        safe.title,
        114,
        160,
        font=subtitle_font,
        fill=ink_rgb,
        max_width=720,
        line_height=34,
    )

    swatch_width = 132
    for index, color in enumerate(safe.palette):
        x = 72 + index * 148
        draw.rectangle((x, 292, x + swatch_width, 442), fill=_hex_to_rgb(color), outline=(17, 24, 39), width=2)
        label_color = bg_rgb if index in (2, 3) else ink_rgb
        draw.text((x + 18, 314), f"C{index + 1}", font=swatch_label_font, fill=label_color)

    draw.rounded_rectangle((72, 488, 488, 702), radius=8, fill=(245, 247, 250))
    draw.text((108, 520), "字体样例", font=label_font, fill=ink_rgb)
    draw.text((108, 570), "特性清晰", font=headline_font, fill=ink_rgb)
    _draw_wrapped_text(
        draw,
        safe.typography,
        108,
        630,
        font=body_font,
        fill=ink_rgb,
        max_width=340,
        line_height=30,
    )

    draw.rounded_rectangle((536, 488, 952, 702), radius=8, fill=(245, 247, 250))
    draw.rectangle((576, 536, 694, 654), fill=accent_rgb)
    draw.rectangle((634, 572, 802, 666), fill=highlight_rgb)
    draw.rectangle((746, 524, 872, 674), fill=muted_rgb)
    draw.text((576, 680), "材质气质", font=label_font, fill=ink_rgb)

    draw.rounded_rectangle((72, 746, 952, 952), radius=8, fill=(245, 247, 250))
    draw.text((112, 780), "光照气质", font=label_font, fill=ink_rgb)
    _draw_wrapped_text(
        draw,
        safe.lighting,
        112,
        822,
        font=body_font,
        fill=ink_rgb,
        max_width=340,
        line_height=30,
    )
    density_label = "信息精简" if safe.density == "minimal" else "信息丰富"
    draw.text((548, 780), density_label, font=label_font, fill=ink_rgb)
    _draw_wrapped_text(
        draw,
        safe.material,
        548,
        822,
        font=body_font,
        fill=ink_rgb,
        max_width=330,
        line_height=30,
    )

    return image


def render_style_reference_png(
    edit_state: StyleReferenceEditState,
    output_path: Path | None = None,
) -> str:
    safe = sanitize_style_reference_edit_state(edit_state)
    cache_key = _edit_state_cache_key(safe)
    target = output_path or (_style_references_root() / f"{cache_key}.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    image = render_style_reference_image(safe)
    image.save(target, format="PNG")
    return str(target.resolve())


def ensure_style_reference_path(
    edit_state: StyleReferenceEditState,
    *,
    output_path: Path | None = None,
) -> str:
    safe = sanitize_style_reference_edit_state(edit_state)
    cache_key = _edit_state_cache_key(safe)
    default_path = output_path or (_style_references_root() / f"{cache_key}.png")
    if default_path.exists() and default_path.stat().st_size > 0:
        return str(default_path.resolve())
    return render_style_reference_png(safe, default_path)


def ensure_style_reference_for_style_id(style_id: str) -> str:
    from backend.app.domain.image_generation.style.style_loader import get_style

    config = get_style(style_id)
    edit_state = build_edit_state_from_style_config(config)
    return ensure_style_reference_path(edit_state)


def resolve_request_style_reference_paths(
    request: "ProductImageRequest",
    *,
    edit_state: StyleReferenceEditState | None = None,
) -> List[str]:
    explicit = [
        str(path).strip()
        for path in (request.style_reference_images or [])
        if path and str(path).strip()
    ]
    if explicit:
        return explicit[:1]
    if edit_state is not None:
        return [ensure_style_reference_path(edit_state)]
    raw = request.style_edit_state or {}
    if isinstance(raw, dict) and raw:
        from backend.app.domain.image_generation.style.style_loader import has_uploaded_brand_palette

        state = StyleReferenceEditState.from_dict(raw)
        if has_uploaded_brand_palette(state):
            return [ensure_style_reference_path(state)]
    style_ids = [str(sid).strip() for sid in (request.selected_style_ids or []) if str(sid).strip()]
    if style_ids:
        return [ensure_style_reference_for_style_id(style_ids[0])]
    return []


def get_custom_style_reference_description(edit_state: StyleReferenceEditState) -> str:
    safe = sanitize_style_reference_edit_state(edit_state)
    return f"{safe.typography} / {safe.lighting} / {safe.material}"


__all__ = [
    "DEFAULT_STYLE_REFERENCE_EDIT_STATE",
    "build_edit_state_from_style_config",
    "ensure_style_reference_for_style_id",
    "ensure_style_reference_path",
    "get_custom_style_reference_description",
    "palette_color_description",
    "render_style_reference_image",
    "render_style_reference_png",
    "resolve_request_style_reference_paths",
    "sanitize_style_reference_edit_state",
    "sanitize_style_reference_text",
]

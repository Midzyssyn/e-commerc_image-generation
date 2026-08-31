"""Load and merge style definitions from config/styles/."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.dto import (
    PALETTE_ROLE_LABELS,
    StyleConfig,
    StyleProfile,
    StyleReferenceEditState,
)

STYLES_DIR = "config/styles"
DEFAULT_SHOP_STEM = "shop_a"
_SHOP_STEM_PATTERN = re.compile(r"^shop_([a-z])$", re.IGNORECASE)
_HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-F]{6}$")
_FALLBACK_PALETTE = [
    "#FFFFFF",
    "#E5E7EB",
    "#111827",
    "#2563EB",
    "#16A34A",
    "#F97316",
]


def _styles_root() -> Path:
    return resolve_path(STYLES_DIR)


def shop_label_from_stem(stem: str) -> str:
    """Map shop_a -> 店铺A, shop_b -> 店铺B, etc."""
    match = _SHOP_STEM_PATTERN.match((stem or "").strip())
    if not match:
        return stem
    return f"店铺{match.group(1).upper()}"


def _shop_label_from_path(path: Path) -> str:
    return shop_label_from_stem(path.stem)


def normalize_hex_color(value: str | None, fallback: str) -> str:
    text = (value or "").strip()
    if _HEX_COLOR_PATTERN.match(text.upper()):
        return text.upper()
    if re.match(r"^[0-9A-Fa-f]{6}$", text):
        return f"#{text.upper()}"
    return fallback


def normalize_palette(values: Optional[List[str]]) -> List[str]:
    source = list(values or [])
    return [
        normalize_hex_color(source[index] if index < len(source) else None, _FALLBACK_PALETTE[index])
        for index in range(6)
    ]


def palette_color_description(palette: List[str]) -> str:
    normalized = normalize_palette(palette)
    parts = [
        f"C{index + 1} {PALETTE_ROLE_LABELS[index]} {normalized[index]}"
        for index in range(6)
    ]
    return ", ".join(parts)


def _parse_style_reference(data: dict, *, config: StyleConfig) -> StyleReferenceEditState:
    ref_raw = data.get("style_reference") if isinstance(data.get("style_reference"), dict) else {}
    palette = normalize_palette(data.get("palette") if isinstance(data.get("palette"), list) else [])
    density = str(ref_raw.get("density") or "rich").strip().lower()
    return StyleReferenceEditState(
        title=str(ref_raw.get("title") or config.display_name or config.style_id),
        palette=palette,
        typography=str(ref_raw.get("typography") or "简洁无衬线编辑风"),
        lighting=str(ref_raw.get("lighting") or config.lighting or "Soft balanced studio light"),
        material=str(ref_raw.get("material") or "Smooth product-grade surfaces"),
        density="minimal" if density == "minimal" else "rich",
    )


def _parse_style(data: dict, *, shop_label: str = "") -> StyleConfig:
    style_id = str(data.get("style_id") or "")
    display_name = str(data.get("display_name") or style_id or "")
    lighting = str(data.get("lighting") or "")
    color_palette = str(data.get("color_palette") or "")
    config = StyleConfig(
        style_id=style_id,
        display_name=display_name,
        shop_label=shop_label,
        lighting=lighting,
        color_palette=color_palette,
        mood=str(data.get("mood") or ""),
        background=str(data.get("background") or ""),
        composition=str(data.get("composition") or ""),
        keywords=[str(k) for k in (data.get("keywords") or [])],
    )
    palette = normalize_palette(data.get("palette") if isinstance(data.get("palette"), list) else [])
    config.palette = palette
    config.style_reference = _parse_style_reference(data, config=config)
    if not config.color_palette.strip():
        config.color_palette = palette_color_description(palette)
    return config


def list_styles() -> List[StyleConfig]:
    root = _styles_root()
    styles: List[StyleConfig] = []
    for path in sorted(root.glob("*.yaml")):
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        if isinstance(data, dict) and data.get("style_id"):
            styles.append(_parse_style(data, shop_label=_shop_label_from_path(path)))
    return styles


def default_shop_style_id() -> str:
    """Return style_id from the default shop config (shop_a.yaml)."""
    path = _styles_root() / f"{DEFAULT_SHOP_STEM}.yaml"
    if not path.exists():
        styles = list_styles()
        if styles:
            return styles[0].style_id
        return ""
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if isinstance(data, dict) and data.get("style_id"):
        return str(data["style_id"])
    return ""


def get_style(style_id: str) -> StyleConfig:
    normalized = (style_id or "").strip()
    for style in list_styles():
        if style.style_id == normalized:
            return style
    raise KeyError(f"Style not found: {style_id}")


def _join_field(values: List[str]) -> str:
    parts = [v.strip() for v in values if v and v.strip()]
    return "; ".join(parts)


def _merge_palettes(configs: List[StyleConfig]) -> List[str]:
    if not configs:
        return []
    if len(configs) == 1:
        return list(configs[0].palette)
    merged: List[str] = []
    for index in range(6):
        merged.append(configs[-1].palette[index] if configs[-1].palette else _FALLBACK_PALETTE[index])
    return normalize_palette(merged)


def merge_styles(style_ids: List[str]) -> StyleProfile:
    if not style_ids:
        return StyleProfile()

    configs: List[StyleConfig] = []
    for style_id in style_ids:
        try:
            configs.append(get_style(style_id))
        except KeyError:
            continue

    if not configs:
        return StyleProfile()

    merged_palette = _merge_palettes(configs)
    structured_palette = palette_color_description(merged_palette)
    legacy_palette = _join_field([c.color_palette for c in configs if c.color_palette.strip()])
    color_palette = structured_palette
    if legacy_palette and legacy_palette != structured_palette:
        color_palette = f"{structured_palette}; {legacy_palette}"

    return StyleProfile(
        style_ids=[c.style_id for c in configs],
        display_names=[c.display_name for c in configs],
        lighting=_join_field([c.lighting for c in configs]),
        color_palette=color_palette,
        mood=_join_field([c.mood for c in configs]),
        background=_join_field([c.background for c in configs]),
        composition=_join_field([c.composition for c in configs]),
        palette_hex=merged_palette,
    )


def _brand_ui_palette_description(edit_state: StyleReferenceEditState) -> str:
    """Describe extracted text/component colors with a hard lock instruction."""
    from backend.app.domain.image_generation.style.palette_from_image import (
        BrandUiPaletteExtraction,
        brand_ui_color_palette_description,
        build_palette_from_roles,
    )

    background = normalize_hex_color(edit_state.background or "", "")
    palette = list(edit_state.palette or [])
    if not background.startswith("#"):
        background = normalize_hex_color(palette[0] if palette else None, _FALLBACK_PALETTE[0])
    text_colors = [
        normalize_hex_color(str(c), "")
        for c in (edit_state.text_colors or [])
        if normalize_hex_color(str(c), "").startswith("#")
    ]
    component_colors = [
        normalize_hex_color(str(c), "")
        for c in (edit_state.component_colors or [])
        if normalize_hex_color(str(c), "").startswith("#")
    ]
    if not text_colors and len(palette) > 1:
        text_colors = [normalize_hex_color(palette[1], _FALLBACK_PALETTE[3])]
    if not component_colors and len(palette) > 2:
        component_colors = [
            normalize_hex_color(c, _FALLBACK_PALETTE[2]) for c in palette[2:5] if c
        ]
    merged = build_palette_from_roles(
        background=background,
        text_colors=text_colors or [normalize_hex_color(palette[min(1, len(palette) - 1)] if palette else None, _FALLBACK_PALETTE[3])],
        component_colors=component_colors or text_colors or [background],
    )
    extraction = BrandUiPaletteExtraction(
        background=background,
        text_colors=text_colors,
        component_colors=component_colors,
        palette=merged,
    )
    return brand_ui_color_palette_description(extraction)


def has_uploaded_brand_palette(edit_state: StyleReferenceEditState | None) -> bool:
    if edit_state is None:
        return False
    if str(edit_state.extraction_source or "").strip():
        return True
    if str(edit_state.source_image_path or "").strip():
        return True
    if edit_state.text_colors or edit_state.component_colors:
        return True
    return False


def merge_styles_with_edit_state(
    style_ids: List[str],
    edit_state: StyleReferenceEditState | None,
) -> StyleProfile:
    profile = merge_styles(style_ids)
    if edit_state is None:
        return profile
    if edit_state.text_colors or edit_state.component_colors or edit_state.background:
        from backend.app.domain.image_generation.style.palette_from_image import build_palette_from_roles

        background = normalize_hex_color(
            edit_state.background or (edit_state.palette[0] if edit_state.palette else ""),
            _FALLBACK_PALETTE[0],
        )
        palette = build_palette_from_roles(
            background=background,
            text_colors=edit_state.text_colors or [],
            component_colors=edit_state.component_colors or [],
        )
        profile.palette_hex = palette
        profile.color_palette = _brand_ui_palette_description(edit_state)
    else:
        palette = normalize_palette(edit_state.palette)
        profile.palette_hex = palette
        profile.color_palette = palette_color_description(palette)
    if edit_state.lighting.strip():
        profile.lighting = edit_state.lighting.strip()
    if edit_state.typography.strip():
        profile.typography = edit_state.typography.strip()
    return profile


def style_catalog_for_prompt() -> List[Dict[str, object]]:
    return [
        {
            "style_id": s.style_id,
            "display_name": s.display_name,
            "shop_label": s.shop_label,
            "keywords": s.keywords,
            "lighting": s.lighting,
            "color_palette": s.color_palette,
            "palette": list(s.palette),
            "mood": s.mood,
        }
        for s in list_styles()
    ]

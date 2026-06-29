"""Load and merge style definitions from config/styles/."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

import yaml

from src.core.settings import resolve_path
from src.listing.image_generation.dto import StyleConfig, StyleProfile

STYLES_DIR = "config/styles"
DEFAULT_SHOP_STEM = "shop_a"
_SHOP_STEM_PATTERN = re.compile(r"^shop_([a-z])$", re.IGNORECASE)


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


def _parse_style(data: dict, *, shop_label: str = "") -> StyleConfig:
    return StyleConfig(
        style_id=str(data.get("style_id") or ""),
        display_name=str(data.get("display_name") or data.get("style_id") or ""),
        shop_label=shop_label,
        lighting=str(data.get("lighting") or ""),
        color_palette=str(data.get("color_palette") or ""),
        mood=str(data.get("mood") or ""),
        background=str(data.get("background") or ""),
        composition=str(data.get("composition") or ""),
        keywords=[str(k) for k in (data.get("keywords") or [])],
    )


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

    return StyleProfile(
        style_ids=[c.style_id for c in configs],
        display_names=[c.display_name for c in configs],
        lighting=_join_field([c.lighting for c in configs]),
        color_palette=_join_field([c.color_palette for c in configs]),
        mood=_join_field([c.mood for c in configs]),
        background=_join_field([c.background for c in configs]),
        composition=_join_field([c.composition for c in configs]),
    )


def style_catalog_for_prompt() -> List[Dict[str, object]]:
    return [
        {
            "style_id": s.style_id,
            "display_name": s.display_name,
            "shop_label": s.shop_label,
            "keywords": s.keywords,
            "lighting": s.lighting,
            "color_palette": s.color_palette,
            "mood": s.mood,
        }
        for s in list_styles()
    ]

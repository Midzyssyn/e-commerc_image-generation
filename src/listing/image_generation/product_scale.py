"""Scene-relative product scale presets and prompt snippets for lifestyle image types."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from src.core.settings import resolve_path
from src.listing.image_generation.mode_registry import APLUS_IMAGE_TYPES

PRESETS_PATH = "config/image_scale_presets.yaml"

LIFESTYLE_IMAGE_TYPES: Tuple[str, ...] = (
    "usage_scenario",
    "product_scene",
)

MAIN_IMAGE_TYPES: Tuple[str, ...] = (
    "white_bg",
)


@dataclass(frozen=True)
class ScalePreset:
    image_type: str
    frame_height_min: int
    frame_height_max: int
    scene_hint: str
    scale_anchors: Tuple[str, ...]


def _presets_file() -> Path:
    return resolve_path(PRESETS_PATH)


def _parse_preset(image_type: str, data: dict) -> ScalePreset:
    anchors_raw = data.get("scale_anchors") or []
    anchors = tuple(str(a).strip() for a in anchors_raw if str(a).strip())
    return ScalePreset(
        image_type=image_type,
        frame_height_min=int(data.get("frame_height_min") or 0),
        frame_height_max=int(data.get("frame_height_max") or 0),
        scene_hint=str(data.get("scene_hint") or "").strip(),
        scale_anchors=anchors,
    )


def load_scale_presets() -> Dict[str, ScalePreset]:
    path = _presets_file()
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    presets: Dict[str, ScalePreset] = {}
    if not isinstance(raw, dict):
        return presets

    for image_type, data in raw.items():
        if not isinstance(data, dict):
            continue
        preset = _parse_preset(str(image_type), data)
        if preset.frame_height_min > 0 and preset.frame_height_max >= preset.frame_height_min:
            presets[preset.image_type] = preset
    return presets


_SCALE_PRESETS: Optional[Dict[str, ScalePreset]] = None


def get_scale_presets() -> Dict[str, ScalePreset]:
    global _SCALE_PRESETS
    if _SCALE_PRESETS is None:
        _SCALE_PRESETS = load_scale_presets()
    return _SCALE_PRESETS


def get_scale_preset(image_type: str) -> Optional[ScalePreset]:
    normalized = (image_type or "").strip().lower()
    if not normalized:
        return None
    return get_scale_presets().get(normalized)


def is_lifestyle_image_type(image_type: str) -> bool:
    return (image_type or "").strip().lower() in LIFESTYLE_IMAGE_TYPES


def is_main_image_type(image_type: str) -> bool:
    return (image_type or "").strip().lower() in MAIN_IMAGE_TYPES


def is_aplus_image_type(image_type: str) -> bool:
    return (image_type or "").strip().lower() in APLUS_IMAGE_TYPES


def main_image_scale_prompt_for_image_type(image_type: str) -> str:
    """Return MAIN IMAGE SCALE LOCK paragraph for white-background main image types."""
    if not is_main_image_type(image_type):
        return ""
    preset = get_scale_preset(image_type)
    if preset is None:
        return ""
    height_range = f"{preset.frame_height_min}-{preset.frame_height_max}%"
    lines = [
        "MAIN IMAGE SCALE LOCK (CRITICAL):",
        (
            "- Product appearance must match reference images exactly on a pure white "
            "#FFFFFF background."
        ),
        (
            f"- Product bounding box should occupy approximately {height_range} of frame height."
        ),
        "- Do NOT include lifestyle props, human figures, or environmental context.",
        f"- Scene context: {preset.scene_hint}.",
    ]
    return "\n".join(lines)


def aplus_banner_scale_prompt_for_image_type(image_type: str) -> str:
    """Return A+ BANNER SCALE LOCK paragraph for A+ module image types."""
    if not is_aplus_image_type(image_type):
        return ""
    preset = get_scale_preset(image_type)
    if preset is None:
        return ""
    height_range = f"{preset.frame_height_min}-{preset.frame_height_max}%"
    lines = [
        "A+ BANNER SCALE LOCK (CRITICAL):",
        "- Horizontal Amazon A+ Content banner composition.",
        (
            f"- Product bounding box should occupy approximately {height_range} of frame height."
        ),
        "- Do NOT fill the entire banner with the product; preserve layout space for copy zones.",
        (
            "- When the product sits on a desk, table, or shelf, it must appear at realistic "
            "physical scale relative to the surface, monitor, keyboard, mug, or hands."
        ),
        "- Do NOT copy close-up reference framing or make the product dominate the scene.",
        f"- Scene context: {preset.scene_hint}.",
    ]
    return "\n".join(lines)


def scale_prompt_for_image_type(image_type: str) -> str:
    """Return scale lock paragraph for scene, main image, or A+ banner types."""
    main_image = main_image_scale_prompt_for_image_type(image_type)
    if main_image:
        return main_image
    aplus_banner = aplus_banner_scale_prompt_for_image_type(image_type)
    if aplus_banner:
        return aplus_banner
    preset = get_scale_preset(image_type)
    if preset is None:
        return ""

    anchor_text = ", ".join(preset.scale_anchors) if preset.scale_anchors else "furniture, hands, props"
    height_range = f"{preset.frame_height_min}-{preset.frame_height_max}%"
    lines = [
        "SCENE SCALE LOCK (CRITICAL):",
        (
            "- Product appearance must match reference images exactly, but DO NOT copy "
            "reference framing, crop, or close-up composition from product-only reference shots."
        ),
        (
            "- Reference images may be close-up product photos; in the final scene the product "
            "must appear at realistic physical scale relative to furniture, hands, props, and room depth."
        ),
        (
            f"- Product bounding box should occupy approximately {height_range} of frame height "
            "(not 60%+). Scene context: "
            f"{preset.scene_hint}."
        ),
        f"- Include environmental scale anchors ({anchor_text}) consistent with real-world proportions.",
        (
            "- When the product is on a desk, table, or counter, keep it small relative to the "
            "desktop surface, monitor, keyboard, chair, and room depth."
        ),
        "- Do NOT copy close-up reference framing or crop ratios from product-only reference shots.",
        "- Primary visual focus does NOT mean the product should fill the frame.",
    ]
    return "\n".join(lines)


def append_scale_rule_to_prompt(prompt: str, image_type: str) -> str:
    """Append scale lock block when image_type has a scale preset."""
    scale_text = scale_prompt_for_image_type(image_type)
    if not scale_text:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if not base:
        return scale_text
    return f"{base}\n\n{scale_text}"

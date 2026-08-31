"""Scene-relative product scale presets and prompt snippets for lifestyle image types."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

import yaml

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.registry.mode_registry import APLUS_IMAGE_TYPES
from backend.app.domain.image_generation.planning.plan_description_format import (
    migrate_plan_description_labels,
    normalize_plan_description,
)
from backend.app.domain.image_generation.generation.reference_image_router import ReferencePromptMode

PRESETS_PATH = "config/image_scale_presets.yaml"

LIFESTYLE_IMAGE_TYPES: Tuple[str, ...] = (
    "usage_scenario",
    "product_scene",
)

MAIN_IMAGE_TYPES: Tuple[str, ...] = (
    "white_bg",
)

COMPOSITION_LIFESTYLE_TYPES: Tuple[str, ...] = (
    "usage_scenario",
    "product_scene",
    "aplus_usage_scene",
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


def _uses_composition_reference(reference_mode: ReferencePromptMode) -> bool:
    return reference_mode in ("composition", "composition_with_detail")


def _camera_and_hard_cap_lines(
    preset: ScalePreset,
    *,
    reference_mode: ReferencePromptMode,
) -> Tuple[str, ...]:
    lines = [
        (
            "- Camera: medium-wide or wide shot; camera distance 1.5–3 meters; "
            "NOT macro, NOT close-up, NOT product filling the frame."
        ),
        (
            f"- Product height MUST NOT exceed {preset.frame_height_max}% of frame height "
            "under any circumstance."
        ),
    ]
    if not _uses_composition_reference(reference_mode):
        lines.append(
            "- Reference images define product APPEARANCE ONLY; ignore their crop, zoom, "
            "and framing."
        )
    lines.append(
        "- Show full human torso or full desk setup as scale anchor; partial cropped "
        "hands alone are insufficient."
    )
    return tuple(lines)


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


def aplus_banner_scale_prompt_for_image_type(
    image_type: str,
    *,
    reference_mode: ReferencePromptMode = "detail",
) -> str:
    """Return A+ BANNER SCALE LOCK paragraph for A+ module image types."""
    if not is_aplus_image_type(image_type):
        return ""
    preset = get_scale_preset(image_type)
    if preset is None:
        return ""
    height_range = f"{preset.frame_height_min}-{preset.frame_height_max}%"
    uses_composition = _uses_composition_reference(reference_mode)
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
    ]
    if uses_composition:
        lines.append(
            "- Follow composition reference image(s) for banner framing and product-to-frame ratio."
        )
    else:
        lines.append(
            "- Do NOT copy close-up reference framing or make the product dominate the scene."
        )
    lines.append(f"- Scene context: {preset.scene_hint}.")
    if (image_type or "").strip().lower() in COMPOSITION_LIFESTYLE_TYPES:
        lines.extend(_camera_and_hard_cap_lines(preset, reference_mode=reference_mode))
    if reference_mode == "detail_fallback":
        lines.extend(
            [
                (
                    "- No composition reference was provided; detail-only references were used. "
                    "Recompose as medium-wide lifestyle shot; do NOT copy close-up crop ratio."
                ),
            ]
        )
    return "\n".join(lines)


def _scene_scale_lock_composition_mode(preset: ScalePreset) -> str:
    anchor_text = (
        ", ".join(preset.scale_anchors) if preset.scale_anchors else "furniture, hands, props"
    )
    height_range = f"{preset.frame_height_min}-{preset.frame_height_max}%"
    lines = [
        "SCENE SCALE LOCK (CRITICAL):",
        (
            "- Composition reference image(s) define scene framing, camera distance, and "
            "product-to-frame ratio — follow them closely."
        ),
        (
            "- Product appearance (shape, color, material, logo) must match visual identity / "
            "PRODUCT FIDELITY exactly."
        ),
        (
            f"- Product bounding box should occupy approximately {height_range} of frame height, "
            "aligned with composition reference when present. Scene context: "
            f"{preset.scene_hint}."
        ),
        f"- Include environmental scale anchors ({anchor_text}) consistent with real-world proportions.",
        (
            "- When the product is on a desk, table, or counter, keep realistic scale relative to "
            "the desktop surface, monitor, keyboard, chair, and room depth."
        ),
        "- Primary visual focus does NOT mean the product should fill the frame.",
    ]
    lines.extend(_camera_and_hard_cap_lines(preset, reference_mode="composition"))
    return "\n".join(lines)


def _scene_scale_lock_detail_fallback_mode(preset: ScalePreset) -> str:
    anchor_text = (
        ", ".join(preset.scale_anchors) if preset.scale_anchors else "furniture, hands, props"
    )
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
    lines.extend(_camera_and_hard_cap_lines(preset, reference_mode="detail_fallback"))
    lines.append(
        "- No composition reference was provided; detail-only references were used. "
        "Recompose as medium-wide lifestyle shot per this SCENE SCALE LOCK."
    )
    return "\n".join(lines)


def scale_prompt_for_image_type(
    image_type: str,
    *,
    reference_mode: ReferencePromptMode = "detail",
) -> str:
    """Return scale lock paragraph for scene, main image, or A+ banner types."""
    main_image = main_image_scale_prompt_for_image_type(image_type)
    if main_image:
        return main_image
    aplus_banner = aplus_banner_scale_prompt_for_image_type(
        image_type,
        reference_mode=reference_mode,
    )
    if aplus_banner:
        return aplus_banner
    preset = get_scale_preset(image_type)
    if preset is None:
        return ""

    if reference_mode == "detail_fallback":
        return _scene_scale_lock_detail_fallback_mode(preset)
    if _uses_composition_reference(reference_mode):
        return _scene_scale_lock_composition_mode(preset)
    return _scene_scale_lock_detail_fallback_mode(preset)


def composition_reference_role_prompt(*, reference_mode: ReferencePromptMode) -> str:
    if reference_mode == "composition_with_detail":
        return "\n".join(
            [
                "COMPOSITION REFERENCE ROLE (CRITICAL):",
                (
                    "- Composition reference image(s) define scene framing, camera distance, "
                    "and product-to-frame ratio — follow them."
                ),
                (
                    "- Detail reference image(s) define product appearance only "
                    "(shape, color, material, logo) — match exactly."
                ),
                (
                    "- Do NOT let detail-reference close-up crop override "
                    "composition-reference framing."
                ),
            ]
        )
    if reference_mode == "composition":
        return "\n".join(
            [
                "COMPOSITION REFERENCE ROLE (CRITICAL):",
                (
                    "- Composition reference image(s) define scene framing, camera distance, "
                    "and product-to-frame ratio — follow them."
                ),
                (
                    "- Product appearance must match visual identity / PRODUCT FIDELITY "
                    "in the prompt exactly."
                ),
            ]
        )
    return ""


def _layout_geometry_reference_role(*, has_coordinate_grid: bool) -> str:
    del has_coordinate_grid  # geometry always from LAYOUT REQUIREMENTS / GRID text
    return "\n".join(
        [
            "REFERENCE IMAGE ROLE (CRITICAL):",
            "- Reference image(s) lock product APPEARANCE ONLY "
            "(shape, color, material, logo).",
            "- Composition, framing, and product placement MUST follow "
            "COORDINATE GRID / LAYOUT REQUIREMENTS product regions "
            "— do NOT invent a different crop.",
            "- Do NOT recompose as a conflicting medium-wide lifestyle shot that "
            "violates the layout geometry.",
        ]
    )


def _layout_geometry_scale_lock(*, has_coordinate_grid: bool) -> str:
    if has_coordinate_grid:
        return "\n".join(
            [
                "SCENE SCALE LOCK (LAYOUT GRID ACTIVE):",
                "- Product must fit inside its assigned product region from COORDINATE GRID.",
                "- COORDINATE GRID / LAYOUT REQUIREMENTS override any conflicting "
                "lifestyle recomposition rules.",
                "- Keep realistic scale within the assigned region; do not let the product "
                "spill outside its bbox.",
            ]
        )
    return "\n".join(
        [
            "SCENE SCALE LOCK (LAYOUT REQUIREMENTS ACTIVE):",
            "- Product scale and placement must follow LAYOUT REQUIREMENTS regions.",
            "- LAYOUT REQUIREMENTS override any conflicting lifestyle recomposition rules.",
        ]
    )


def reference_image_role_prompt(
    *,
    reference_mode: ReferencePromptMode,
    layout_geometry_active: bool = False,
    has_coordinate_grid: bool = False,
) -> str:
    """Append reference role block based on how refs were routed for this slot."""
    if layout_geometry_active:
        return _layout_geometry_reference_role(has_coordinate_grid=has_coordinate_grid)
    if reference_mode == "detail_fallback":
        return "\n".join(
            [
                "REFERENCE IMAGE ROLE (CRITICAL):",
                "- Reference images define product APPEARANCE ONLY (shape, color, material, logo).",
                "- DO NOT copy reference crop, zoom, framing, or product-to-frame ratio.",
                "- Recompose as medium-wide lifestyle shot per SCENE SCALE LOCK.",
            ]
        )
    composition_role = composition_reference_role_prompt(reference_mode=reference_mode)
    if composition_role:
        return composition_role
    return ""


def append_scale_rule_to_prompt(
    prompt: str,
    image_type: str,
    *,
    reference_mode: ReferencePromptMode = "detail",
    layout_geometry_active: bool = False,
    has_coordinate_grid: bool = False,
) -> str:
    """Append scale lock block when image_type has a scale preset."""
    if layout_geometry_active:
        scale_text = _layout_geometry_scale_lock(has_coordinate_grid=has_coordinate_grid)
    else:
        scale_text = scale_prompt_for_image_type(image_type, reference_mode=reference_mode)
    if not scale_text:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if not base:
        return scale_text
    return f"{base}\n\n{scale_text}"


def append_reference_role_to_prompt(
    prompt: str,
    image_type: str,
    *,
    reference_mode: ReferencePromptMode,
    layout_geometry_active: bool = False,
    has_coordinate_grid: bool = False,
) -> str:
    """Append reference-image role block for composition or detail-fallback slots."""
    del image_type
    role_text = reference_image_role_prompt(
        reference_mode=reference_mode,
        layout_geometry_active=layout_geometry_active,
        has_coordinate_grid=has_coordinate_grid,
    )
    if not role_text:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if not base:
        return role_text
    return f"{base}\n\n{role_text}"


def layout_template_role_prompt(
    *,
    has_layout_template: bool,
    has_coordinate_grid: bool = False,
) -> str:
    """Legacy role text for a multimodal layout template image (no longer attached).

    Generation uses LAYOUT REQUIREMENTS / COORDINATE GRID text only; this returns
    empty unless a caller explicitly opts into the old Image-1 template path.
    """
    del has_coordinate_grid
    if not has_layout_template:
        return ""
    return "\n".join(
        [
            "LAYOUT TEMPLATE REFERENCE (CRITICAL):",
            "- A layout template image is attached as Image 1 — match its grid, panels, "
            "vignette count, whitespace, and information hierarchy only.",
            "- Do NOT copy product identity, logos, on-image copy, props, or scene "
            "content from the template image.",
            "- Product appearance comes ONLY from product reference images after Image 1.",
        ]
    )


def append_layout_template_role_to_prompt(
    prompt: str,
    *,
    has_layout_template: bool,
    has_coordinate_grid: bool = False,
) -> str:
    role_text = layout_template_role_prompt(
        has_layout_template=has_layout_template,
        has_coordinate_grid=has_coordinate_grid,
    )
    if not role_text:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if not base:
        return role_text
    return f"{base}\n\n{role_text}"


def style_reference_role_prompt() -> str:
    return "\n".join(
        [
            "HIDDEN BRAND UI COLOR BOARD (CRITICAL):",
            "- The LAST reference image is a brand UI color board extracted from a finished main/A+ image.",
            "- On-image text, callouts, badges, panels, bars, and other UI components MUST use ONLY the hex colors on that board.",
            "- Do NOT invent new brand/UI colors outside the board. Product body appearance still follows product reference images.",
            "- DO NOT copy placeholder text, fixed layout, product placement, or board titles (风格参考板 / STYLE REFERENCE) from that board.",
            "- NEVER render color-code markers into the final image: no C1–C6 / C1 background labels, no #RRGGBB hex strings, no swatch legends, color-bar captions, or color-card instruction UI.",
            "- Apply the board colors only; do not paint the color codes themselves.",
        ]
    )


def append_style_reference_role_to_prompt(prompt: str) -> str:
    role_text = style_reference_role_prompt()
    base = (prompt or "").strip()
    if not base:
        return role_text
    return f"{base}\n\n{role_text}"


def iteration_edit_role_prompt(*, human_revision_active: bool = False) -> str:
    if human_revision_active:
        return "\n".join(
            [
                "ITERATION EDIT (CRITICAL):",
                "- The FIRST reference image is the previous generated output; treat it as the canvas to edit.",
                (
                    "- HUMAN REVISION REQUIREMENTS (above) take priority over canvas preservation "
                    "and all other instructions."
                ),
                "- Apply the human revision changes visibly on the canvas.",
                (
                    "- Replace ALL on-image text on the canvas with ON-IMAGE TEXT verbatim; "
                    "do NOT preserve text from the previous canvas when language or wording conflicts."
                ),
                "- Subsequent reference images define product APPEARANCE ONLY (shape, color, material, logo).",
                "- DO NOT copy reference crop, zoom, or product-to-frame ratio from product reference images.",
            ]
        )
    return "\n".join(
        [
            "ITERATION EDIT (CRITICAL):",
            "- The FIRST reference image is the previous generated output; treat it as the canvas to edit.",
            (
                "- When CREATIVE PLAN UPDATE (below) conflicts with the canvas, "
                "follow CREATIVE PLAN UPDATE first."
            ),
            (
                "- Otherwise preserve overall composition, layout, and framing "
                "unless this prompt explicitly requests a change."
            ),
            (
                "- Replace ALL on-image text on the canvas with ON-IMAGE TEXT verbatim; "
                "do NOT preserve text from the previous canvas when language or wording conflicts."
            ),
            "- Subsequent reference images define product APPEARANCE ONLY (shape, color, material, logo).",
            "- DO NOT copy reference crop, zoom, or product-to-frame ratio from product reference images.",
        ]
    )


def append_iteration_edit_role_to_prompt(
    prompt: str,
    *,
    human_revision_active: bool = False,
) -> str:
    role_text = iteration_edit_role_prompt(human_revision_active=human_revision_active)
    base = (prompt or "").strip()
    if not base:
        return role_text
    return f"{base}\n\n{role_text}"


def append_creative_plan_update_to_prompt(prompt: str, plan_description: str) -> str:
    description = normalize_plan_description(
        migrate_plan_description_labels((plan_description or "").strip())
    )
    if not description:
        return (prompt or "").strip()
    block = "\n".join(
        [
            "CREATIVE PLAN UPDATE (CRITICAL):",
            (
                "Apply the following creative direction to the canvas. "
                "This section takes priority over preserving the previous composition when they conflict."
            ),
            description,
        ]
    )
    base = (prompt or "").strip()
    if not base:
        return block
    return f"{base}\n\n{block}"

"""Per-slot image dimensions for product image generation."""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Sequence, Tuple

if TYPE_CHECKING:
    from backend.app.domain.image_generation.dto import ImagePlanItem, SizeProfile

_FALLBACK_DIMENSIONS: Tuple[int, int] = (1200, 1500)

_MAIN_PORTRAIT: Tuple[int, int] = (1200, 1500)
_APLUS_BANNER: Tuple[int, int] = (1464, 600)

DEFAULT_SLOT_DIMENSIONS: dict[str, Tuple[int, int]] = {
    "white_bg": _MAIN_PORTRAIT,
    "product_dimensions": _MAIN_PORTRAIT,
    "usage_scenario": _MAIN_PORTRAIT,
    "features_attributes": _MAIN_PORTRAIT,
    "product_material": _MAIN_PORTRAIT,
    "operation_steps": _MAIN_PORTRAIT,
    "product_purpose": _MAIN_PORTRAIT,
    "product_scene": _MAIN_PORTRAIT,
    "aplus_brand_story": _APLUS_BANNER,
    "aplus_selling_points": _APLUS_BANNER,
    "aplus_product_details": _APLUS_BANNER,
    "aplus_advantage_comparison": _APLUS_BANNER,
    "aplus_usage_scene": _APLUS_BANNER,
    "aplus_operation_steps": _APLUS_BANNER,
}


def default_dimensions_for_type(image_type: str) -> Tuple[int, int]:
    normalized = (image_type or "").strip().lower()
    return DEFAULT_SLOT_DIMENSIONS.get(normalized, _FALLBACK_DIMENSIONS)


def resolve_aplus_content_dimensions(profiles: Sequence["SizeProfile"]) -> Tuple[int, int]:
    """Return max-area profile WxH as the single generation master canvas."""
    if not profiles:
        raise ValueError("A+ size_profiles 不能为空")
    master = max(profiles, key=lambda p: int(p.width) * int(p.height))
    width = int(master.width)
    height = int(master.height)
    if width <= 0 or height <= 0:
        raise ValueError("A+ size_profiles 的 width/height 必须为正整数")
    return width, height


def resolve_slot_dimensions(
    plan_item: "ImagePlanItem",
    size_profile: Optional["SizeProfile"] = None,
) -> Tuple[int, int, str]:
    """Return (width, height, api_size) for a plan slot."""
    if size_profile is not None:
        width = int(size_profile.width)
        height = int(size_profile.height)
        if width > 0 and height > 0:
            return width, height, f"{width}x{height}"

    width = int(plan_item.width or 0)
    height = int(plan_item.height or 0)
    if width <= 0 or height <= 0:
        width, height = default_dimensions_for_type(plan_item.image_type)
    return width, height, f"{width}x{height}"

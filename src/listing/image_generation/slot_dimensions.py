"""Per-slot image dimensions for product image generation."""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Sequence, Tuple

if TYPE_CHECKING:
    from src.listing.image_generation.dto import ImagePlanItem, SizeProfile

_FALLBACK_DIMENSIONS: Tuple[int, int] = (1024, 1024)

_APLUS_BANNER: Tuple[int, int] = (970, 600)

DEFAULT_SLOT_DIMENSIONS: dict[str, Tuple[int, int]] = {
    "white_bg": (1024, 1024),
    "product_dimensions": (1536, 864),
    "usage_scenario": (1536, 864),
    "features_attributes": (1536, 864),
    "product_material": (1536, 864),
    "operation_steps": (1536, 864),
    "product_purpose": (1536, 864),
    "product_scene": (1536, 864),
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
    """Smallest width/height among profiles = full-content canvas (no content crop)."""
    if not profiles:
        raise ValueError("A+ size_profiles 不能为空")
    widths = [int(p.width) for p in profiles if int(p.width) > 0]
    heights = [int(p.height) for p in profiles if int(p.height) > 0]
    if not widths or not heights:
        raise ValueError("A+ size_profiles 的 width/height 必须为正整数")
    return min(widths), min(heights)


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

"""Unified delivery-size normalization and tier/ratio calculation for image generation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.listing.image_generation.provider_capability_loader import (
    DEFAULT_MAX_PIXELS,
    DEFAULT_MAX_SIDE,
)
from src.listing.image_generation.dto import SizeProfile
from src.listing.image_generation.size_profile_loader import load_default_aplus_size_profiles
from src.listing.image_generation.slot_dimensions import default_dimensions_for_type

SIZE_MODE_AUTO = "auto"
SIZE_MODE_TIER_RATIO = "tier_ratio"
SIZE_MODE_CUSTOM = "custom"
RATIO_PRESET_CUSTOM = "__custom__"

TIER_PIXEL_BUDGETS: Dict[str, int] = {
    "1k": 1_572_864,
    "2k": 4_194_304,
    "4k": 8_294_400,
}

PRESET_RATIOS: Tuple[str, ...] = (
    "1:1",
    "3:2",
    "2:3",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "21:9",
    "3:1",
)

APLUS_PRESET_RATIOS: Tuple[str, ...] = (
    "970:600",
    "1:1",
    "16:9",
    "4:3",
    "3:2",
)

MAX_ASPECT_RATIO = 3.0
RATIO_TOLERANCE = 0.01
ALIGN_STEP = 8


@dataclass
class NormalizedSize:
    width: int
    height: int
    adjusted: bool
    original_width: int
    original_height: int


@dataclass
class SlotSizeResult:
    width: int
    height: int
    size_profiles: List[SizeProfile]
    content_width: int
    content_height: int
    display_label: str
    was_normalized: bool
    size_mode: str
    size_tier: str
    size_ratio: str


def _align_up(value: float) -> int:
    return max(ALIGN_STEP, int(math.ceil(value / ALIGN_STEP)) * ALIGN_STEP)


def _align_down(value: float) -> int:
    aligned = int(math.floor(value / ALIGN_STEP)) * ALIGN_STEP
    return max(ALIGN_STEP, aligned)


def parse_ratio(ratio: str) -> Tuple[int, int]:
    raw = (ratio or "").strip().replace("×", ":").replace("x", ":").replace("X", ":")
    if ":" not in raw:
        raise ValueError(f"无效比例: {ratio!r}")
    left, right = raw.split(":", 1)
    w = int(left.strip())
    h = int(right.strip())
    if w <= 0 or h <= 0:
        raise ValueError(f"无效比例: {ratio!r}")
    return w, h


def ratio_label(ratio_w: int, ratio_h: int) -> str:
    return f"{ratio_w}:{ratio_h}"


def normalize_tier(tier: str) -> str:
    normalized = (tier or "2k").strip().lower()
    if normalized not in TIER_PIXEL_BUDGETS:
        raise ValueError(f"未知分辨率档位: {tier!r}")
    return normalized


def normalize_delivery_size(
    width: int,
    height: int,
    *,
    min_pixels: Optional[int] = None,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    max_side: int = DEFAULT_MAX_SIDE,
) -> NormalizedSize:
    """Snap delivery dimensions to alignment and upper-bound constraints."""
    orig_w = int(width)
    orig_h = int(height)
    if orig_w <= 0 or orig_h <= 0:
        raise ValueError("width/height 必须为正整数")

    w = _align_up(orig_w)
    h = _align_up(orig_h)
    aspect = w / h

    if aspect > MAX_ASPECT_RATIO:
        h = _align_up(w / MAX_ASPECT_RATIO)
    elif aspect < 1 / MAX_ASPECT_RATIO:
        w = _align_up(h / MAX_ASPECT_RATIO)

    if min_pixels is not None and min_pixels > 0:
        while w * h < min_pixels:
            scale = (min_pixels / (w * h)) ** 0.5
            w = _align_up(w * scale)
            h = _align_up(w / aspect)

    while w > max_side or h > max_side or w * h > max_pixels:
        shrink = 0.98
        w = _align_down(w * shrink)
        h = _align_down(w / aspect)
        if w < ALIGN_STEP or h < ALIGN_STEP:
            raise ValueError(f"无法在限制内规整尺寸 {orig_w}x{orig_h}")

    adjusted = w != orig_w or h != orig_h
    return NormalizedSize(
        width=w,
        height=h,
        adjusted=adjusted,
        original_width=orig_w,
        original_height=orig_h,
    )


def calculate_image_size(
    tier: str,
    ratio: str,
    *,
    min_pixels: Optional[int] = None,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    max_side: int = DEFAULT_MAX_SIDE,
) -> Tuple[int, int]:
    """Pick the largest valid WxH within tier pixel budget for the given aspect ratio."""
    tier_key = normalize_tier(tier)
    budget = TIER_PIXEL_BUDGETS[tier_key]
    ratio_w, ratio_h = parse_ratio(ratio)
    target_aspect = ratio_w / ratio_h

    best: Optional[Tuple[int, int, int]] = None
    max_dim = min(max_side, int(math.sqrt(max_pixels)))

    for w in range(ALIGN_STEP, max_dim + 1, ALIGN_STEP):
        h = _align_up(w / target_aspect)
        if h > max_side:
            continue
        area = w * h
        if area > budget or area > max_pixels:
            continue
        if min_pixels is not None and min_pixels > 0 and area < min_pixels:
            continue
        actual_aspect = w / h
        rel_err = abs(actual_aspect - target_aspect) / target_aspect
        if rel_err > RATIO_TOLERANCE:
            continue
        if best is None or area > best[2]:
            best = (w, h, area)

    if best is None:
        raise ValueError(f"无法在 {tier_key} 档位下为比例 {ratio} 计算合法尺寸")

    normalized = normalize_delivery_size(
        best[0],
        best[1],
        min_pixels=min_pixels,
        max_pixels=max_pixels,
        max_side=max_side,
    )
    return normalized.width, normalized.height


def _fit_within_box(width: int, height: int, max_w: int, max_h: int) -> Tuple[int, int]:
    """Scale down (keeping aspect) so width <= max_w and height <= max_h."""
    w, h = float(width), float(height)
    if w <= max_w and h <= max_h:
        return int(width), int(height)
    scale = min(max_w / w, max_h / h)
    return (
        _align_down(w * scale),
        _align_down(h * scale),
    )


def _default_aplus_profiles() -> Tuple[SizeProfile, SizeProfile]:
    profiles = load_default_aplus_size_profiles()
    return profiles[0], profiles[1]


def resolve_aplus_profiles(
    mode: str,
    *,
    tier: str = "2k",
    ratio: str = "970:600",
    content_w: int = 0,
    content_h: int = 0,
    size_b_w: int = 0,
    size_b_h: int = 0,
    min_pixels: Optional[int] = None,
) -> List[SizeProfile]:
    """Resolve A+ dual delivery profiles; profile[0] always equals content canvas."""
    size_mode = (mode or SIZE_MODE_AUTO).strip().lower()
    default_a, default_b = _default_aplus_profiles()

    if size_mode == SIZE_MODE_AUTO:
        first_w, first_h = int(default_a.width), int(default_a.height)
        second_w, second_h = int(default_b.width), int(default_b.height)
    elif size_mode == SIZE_MODE_TIER_RATIO:
        first_w, first_h = calculate_image_size(
            tier,
            ratio,
            min_pixels=min_pixels,
        )
        second_w, second_h = int(default_b.width), int(default_b.height)
        first_w, first_h = _fit_within_box(first_w, first_h, second_w, second_h)
        first_norm = normalize_delivery_size(first_w, first_h)
        first_w, first_h = first_norm.width, first_norm.height
    elif size_mode == SIZE_MODE_CUSTOM:
        if content_w <= 0 or content_h <= 0:
            raise ValueError("自定义模式需提供内容画布宽高")
        first_norm = normalize_delivery_size(content_w, content_h)
        first_w, first_h = first_norm.width, first_norm.height
        second_w, second_h = int(default_b.width), int(default_b.height)
        if size_b_w > 0 and size_b_h > 0:
            second_norm = normalize_delivery_size(size_b_w, size_b_h)
            second_w, second_h = second_norm.width, second_norm.height
            if second_w < first_w or second_h < first_h:
                raise ValueError(
                    f"第二档交付尺寸 {second_w}x{second_h} 不能小于内容画布 {first_w}x{first_h}"
                )
    else:
        raise ValueError(f"未知 size_mode: {mode!r}")

    return [
        SizeProfile(
            profile_id=default_a.profile_id or "size_a",
            label=f"{first_w}×{first_h}",
            width=first_w,
            height=first_h,
        ),
        SizeProfile(
            profile_id=default_b.profile_id or "size_b",
            label=f"{second_w}×{second_h}",
            width=second_w,
            height=second_h,
        ),
    ]


def resolve_main_slot_size(
    image_type: str,
    mode: str,
    *,
    tier: str = "2k",
    ratio: str = "16:9",
    width: int = 0,
    height: int = 0,
    min_pixels: Optional[int] = None,
) -> Tuple[int, int, bool]:
    """Resolve main-image slot delivery size."""
    size_mode = (mode or SIZE_MODE_AUTO).strip().lower()
    was_normalized = False

    if size_mode == SIZE_MODE_AUTO:
        w, h = default_dimensions_for_type(image_type)
    elif size_mode == SIZE_MODE_TIER_RATIO:
        w, h = calculate_image_size(tier, ratio, min_pixels=min_pixels)
    elif size_mode == SIZE_MODE_CUSTOM:
        if width <= 0 or height <= 0:
            raise ValueError("自定义模式需提供 width/height")
        norm = normalize_delivery_size(width, height, min_pixels=min_pixels)
        w, h = norm.width, norm.height
        was_normalized = norm.adjusted
    else:
        raise ValueError(f"未知 size_mode: {mode!r}")

    if size_mode != SIZE_MODE_CUSTOM:
        norm = normalize_delivery_size(w, h, min_pixels=min_pixels)
        w, h = norm.width, norm.height
        was_normalized = was_normalized or norm.adjusted

    return w, h, was_normalized


def _is_aplus_image_type(image_type: str) -> bool:
    return (image_type or "").strip().lower().startswith("aplus_")


def infer_size_mode_from_item(item: Dict[str, Any], image_type: str) -> str:
    explicit = str(item.get("size_mode") or "").strip().lower()
    if explicit in {SIZE_MODE_AUTO, SIZE_MODE_TIER_RATIO, SIZE_MODE_CUSTOM}:
        return explicit
    if _is_aplus_image_type(image_type):
        raw_profiles = item.get("size_profiles")
        if isinstance(raw_profiles, list) and raw_profiles:
            return SIZE_MODE_CUSTOM
        if int(item.get("width") or 0) > 0 or int(item.get("height") or 0) > 0:
            return SIZE_MODE_CUSTOM
    if int(item.get("width") or 0) > 0 and int(item.get("height") or 0) > 0:
        defaults = default_dimensions_for_type(image_type)
        if (int(item["width"]), int(item["height"])) != defaults:
            return SIZE_MODE_CUSTOM
    return SIZE_MODE_AUTO


def format_size_label(width: int, height: int) -> str:
    return f"{int(width)}×{int(height)}"


def format_aplus_display_label(profiles: Sequence[SizeProfile]) -> str:
    if len(profiles) < 2:
        if profiles:
            return format_size_label(profiles[0].width, profiles[0].height)
        return "—"
    return f"{format_size_label(profiles[0].width, profiles[0].height)} → {format_size_label(profiles[1].width, profiles[1].height)}"


def resolve_slot_size_from_item(item: Dict[str, Any], image_type: str) -> SlotSizeResult:
    """Compute effective dimensions from a plan item dict."""
    size_mode = infer_size_mode_from_item(item, image_type)
    size_tier = str(item.get("size_tier") or "2k").strip().lower()
    size_ratio = str(item.get("size_ratio") or ("970:600" if _is_aplus_image_type(image_type) else "16:9"))

    if _is_aplus_image_type(image_type):
        profiles = resolve_aplus_profiles(
            size_mode,
            tier=size_tier,
            ratio=size_ratio,
            content_w=int(item.get("width") or 0),
            content_h=int(item.get("height") or 0),
            size_b_w=int(item.get("size_b_width") or 0),
            size_b_h=int(item.get("size_b_height") or 0),
        )
        first = profiles[0]
        content_w = min(p.width for p in profiles)
        content_h = min(p.height for p in profiles)
        return SlotSizeResult(
            width=first.width,
            height=first.height,
            size_profiles=list(profiles),
            content_width=content_w,
            content_height=content_h,
            display_label=format_aplus_display_label(profiles),
            was_normalized=False,
            size_mode=size_mode,
            size_tier=size_tier,
            size_ratio=size_ratio,
        )

    width, height, was_normalized = resolve_main_slot_size(
        image_type,
        size_mode,
        tier=size_tier,
        ratio=size_ratio,
        width=int(item.get("width") or 0),
        height=int(item.get("height") or 0),
    )
    return SlotSizeResult(
        width=width,
        height=height,
        size_profiles=[],
        content_width=width,
        content_height=height,
        display_label=format_size_label(width, height),
        was_normalized=was_normalized,
        size_mode=size_mode,
        size_tier=size_tier,
        size_ratio=size_ratio,
    )


def apply_slot_size_to_item(item: Dict[str, Any], result: SlotSizeResult) -> Dict[str, Any]:
    """Merge resolved size fields into a plan item dict."""
    updated = dict(item)
    updated["size_mode"] = result.size_mode
    updated["size_tier"] = result.size_tier
    updated["size_ratio"] = result.size_ratio
    updated["width"] = int(result.width)
    updated["height"] = int(result.height)
    if result.size_profiles:
        updated["size_profiles"] = [profile.to_dict() for profile in result.size_profiles]
        if result.size_mode == SIZE_MODE_CUSTOM and len(result.size_profiles) >= 2:
            updated["size_b_width"] = int(result.size_profiles[1].width)
            updated["size_b_height"] = int(result.size_profiles[1].height)
    return updated


def build_size_draft_from_item(item: Dict[str, Any], image_type: str) -> Dict[str, Any]:
    """Initialize dialog draft state from plan item."""
    resolved = resolve_slot_size_from_item(item, image_type)
    ratio = resolved.size_ratio or "16:9"
    preset_pool = APLUS_PRESET_RATIOS if (image_type or "").startswith("aplus_") else PRESET_RATIOS
    draft: Dict[str, Any] = {
        "size_mode": resolved.size_mode,
        "size_tier": resolved.size_tier or "2k",
        "size_ratio": ratio,
        "ratio_preset": ratio if ratio in preset_pool else RATIO_PRESET_CUSTOM,
        "width": resolved.width,
        "height": resolved.height,
    }
    if resolved.size_profiles:
        draft["size_profiles"] = [p.to_dict() for p in resolved.size_profiles]
        if len(resolved.size_profiles) >= 2:
            draft["size_b_width"] = int(resolved.size_profiles[1].width)
            draft["size_b_height"] = int(resolved.size_profiles[1].height)
    return draft


def resolve_from_draft(draft: Dict[str, Any], image_type: str) -> SlotSizeResult:
    """Resolve slot size from dialog draft dict."""
    item = dict(draft)
    item.setdefault("image_type", image_type)
    return resolve_slot_size_from_item(item, image_type)


def normalize_plan_item_dimensions(
    item: Dict[str, Any],
) -> Dict[str, Any]:
    """Normalize dimensions on a single plan item before generation."""
    if not isinstance(item, dict):
        return item
    image_type = str(item.get("image_type") or "")
    if not image_type:
        return item

    result = resolve_slot_size_from_item(item, image_type)
    from src.listing.image_generation.size_models import DeliveryConfig, ImageUsage
    from src.listing.image_generation.size_planner import SizePlanner

    usage = ImageUsage.from_context(
        generation_mode=str(item.get("generation_mode") or ""),
        image_type=image_type,
    )
    delivery = DeliveryConfig.from_slot_result(usage, result)
    SizePlanner.with_default_capability().validate_delivery(delivery)
    return apply_slot_size_to_item(item, result)


def normalize_plan_dimensions(plan_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize all image_plan items in a planning dict."""
    if not isinstance(plan_dict, dict):
        return plan_dict
    updated = dict(plan_dict)
    items: List[dict] = []
    for raw in plan_dict.get("image_plan") or []:
        if isinstance(raw, dict):
            items.append(normalize_plan_item_dimensions(raw))
        else:
            items.append(raw)
    updated["image_plan"] = items
    return updated

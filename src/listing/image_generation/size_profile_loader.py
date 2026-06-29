"""Load and validate A+ size profiles."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import yaml

from src.core.settings import resolve_path
from src.listing.image_generation.dto import SizeProfile

APLUS_SIZE_PROFILES_PATH = "config/aplus_size_profiles.yaml"
EXPECTED_APLUS_PROFILE_COUNT = 2
_APLUS_BANNER_WIDTHS = frozenset({970, 1464})
_APLUS_BANNER_HEIGHT = 600


def _correct_square_banner_height(width: int, height: int) -> int:
    """Fix misconfigured square A+ profiles (970×970) back to banner height."""
    if height == width and width in _APLUS_BANNER_WIDTHS:
        return _APLUS_BANNER_HEIGHT
    return height


def _normalize_aplus_banner_profiles(profiles: List[SizeProfile]) -> List[SizeProfile]:
    """Ensure A+ banner profiles share height and are not square misconfigs."""
    if not profiles:
        return profiles

    corrected: List[SizeProfile] = []
    for profile in profiles:
        width = int(profile.width)
        height = _correct_square_banner_height(width, int(profile.height))
        corrected.append(
            SizeProfile(
                profile_id=profile.profile_id,
                label=profile.label,
                width=width,
                height=height,
            )
        )

    canonical_heights = {profile.height for profile in corrected}
    canonical_height = (
        _APLUS_BANNER_HEIGHT if len(canonical_heights) > 1 else corrected[0].height
    )

    normalized: List[SizeProfile] = []
    for profile in corrected:
        height = canonical_height
        width = int(profile.width)
        normalized.append(
            SizeProfile(
                profile_id=profile.profile_id,
                label=f"{width}×{height}",
                width=width,
                height=height,
            )
        )
    return normalized


def _parse_profile(raw: dict, index: int) -> SizeProfile:
    profile_id = str(raw.get("profile_id") or f"size_{index}").strip()
    label = str(raw.get("label") or profile_id).strip()
    width = int(raw.get("width") or 0)
    height = int(raw.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ValueError(f"尺寸规格 {profile_id} 的 width/height 必须为正整数")
    return SizeProfile(
        profile_id=profile_id,
        label=label or f"{width}×{height}",
        width=width,
        height=height,
    )


def _validate_profiles(profiles: List[SizeProfile]) -> List[SizeProfile]:
    if len(profiles) != EXPECTED_APLUS_PROFILE_COUNT:
        raise ValueError(
            f"A+ 尺寸规格必须为 {EXPECTED_APLUS_PROFILE_COUNT} 条，当前 {len(profiles)} 条"
        )
    seen: set[str] = set()
    for profile in profiles:
        if profile.profile_id in seen:
            raise ValueError(f"重复的 profile_id: {profile.profile_id}")
        seen.add(profile.profile_id)
    return _normalize_aplus_banner_profiles(profiles)


def load_default_aplus_size_profiles() -> List[SizeProfile]:
    path = resolve_path(APLUS_SIZE_PROFILES_PATH)
    if not path.exists():
        raise FileNotFoundError(f"A+ size profiles config not found: {path}")
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    raw_list = data.get("size_profiles") or []
    if not isinstance(raw_list, list):
        raise ValueError("aplus_size_profiles.yaml: size_profiles 必须为列表")
    profiles = [_parse_profile(item, index) for index, item in enumerate(raw_list) if isinstance(item, dict)]
    return _validate_profiles(profiles)


def parse_size_profiles(raw: Any) -> List[SizeProfile]:
    if not raw:
        return load_default_aplus_size_profiles()
    if not isinstance(raw, list):
        raise ValueError("size_profiles 必须为列表")
    profiles = [
        SizeProfile.from_dict(item) if isinstance(item, dict) else item
        for item in raw
    ]
    profiles = [p for p in profiles if isinstance(p, SizeProfile)]
    return _validate_profiles(profiles)


def resolve_size_profiles_for_request(
    generation_mode: str | None,
    size_profiles: Optional[List[SizeProfile]] = None,
) -> List[SizeProfile]:
    from src.listing.image_generation.mode_registry import normalize_generation_mode

    if normalize_generation_mode(generation_mode) != "aplus":
        return []
    if size_profiles:
        return _validate_profiles(list(size_profiles))
    return load_default_aplus_size_profiles()


def size_profile_at_index(
    profiles: List[SizeProfile],
    variant_index: int,
) -> Optional[SizeProfile]:
    if variant_index < 0 or variant_index >= len(profiles):
        return None
    return profiles[variant_index]


def _is_aplus_image_type(image_type: str) -> bool:
    return (image_type or "").strip().lower().startswith("aplus_")


def _ensure_profile_ids(profiles: List[SizeProfile]) -> List[SizeProfile]:
    defaults = load_default_aplus_size_profiles()
    normalized: List[SizeProfile] = []
    for index, profile in enumerate(profiles):
        profile_id = profile.profile_id or (
            defaults[index].profile_id if index < len(defaults) else f"size_{chr(97 + index)}"
        )
        label = profile.label or f"{profile.width}×{profile.height}"
        normalized.append(
            SizeProfile(
                profile_id=profile_id,
                label=label,
                width=int(profile.width),
                height=int(profile.height),
            )
        )
    return normalized


def normalize_item_size_profiles(
    item_dict: dict,
    image_type: str,
) -> List[SizeProfile]:
    """Normalize per-slot A+ size profiles from plan item dict."""
    if not _is_aplus_image_type(image_type):
        return []

    raw_profiles = item_dict.get("size_profiles")
    if isinstance(raw_profiles, list) and raw_profiles:
        profiles: List[SizeProfile] = []
        for index, raw in enumerate(raw_profiles):
            if isinstance(raw, SizeProfile):
                profiles.append(raw)
            elif isinstance(raw, dict):
                profiles.append(SizeProfile.from_dict(raw))
        if profiles:
            return _validate_profiles(_ensure_profile_ids(profiles))

    defaults = load_default_aplus_size_profiles()
    width = int(item_dict.get("width") or 0)
    height = int(item_dict.get("height") or 0)
    if width > 0 and height > 0:
        first = SizeProfile(
            profile_id=defaults[0].profile_id,
            label=f"{width}×{height}",
            width=width,
            height=height,
        )
        return _validate_profiles([first, defaults[1]])

    return list(defaults)


def profiles_for_plan_item(plan_item: "ImagePlanItem") -> List[SizeProfile]:
    from src.listing.image_generation.dto import ImagePlanItem as PlanItem

    if not isinstance(plan_item, PlanItem):
        return []
    if plan_item.size_profiles:
        return _validate_profiles(_ensure_profile_ids(list(plan_item.size_profiles)))
    return normalize_item_size_profiles(plan_item.to_dict(), plan_item.image_type)


def seed_aplus_size_profiles_in_plan(plan_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure each A+ plan item has normalized size_profiles."""
    seeded = dict(plan_dict)
    updated_items: List[dict] = []
    for item in plan_dict.get("image_plan") or []:
        if not isinstance(item, dict):
            continue
        image_type = str(item.get("image_type") or "")
        updated = dict(item)
        if _is_aplus_image_type(image_type):
            profiles = normalize_item_size_profiles(updated, image_type)
            updated["size_profiles"] = [profile.to_dict() for profile in profiles]
            if not int(updated.get("width") or 0):
                updated["width"] = profiles[0].width
            if not int(updated.get("height") or 0):
                updated["height"] = profiles[0].height
        updated_items.append(updated)
    seeded["image_plan"] = updated_items
    return seeded

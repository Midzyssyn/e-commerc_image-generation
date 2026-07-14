"""Unit tests for image_size module."""

from __future__ import annotations

import pytest

from src.listing.image_generation.image_size import (
    SIZE_MODE_AUTO,
    SIZE_MODE_CUSTOM,
    SIZE_MODE_TIER_RATIO,
    calculate_image_size,
    infer_size_mode_from_item,
    normalize_delivery_size,
    normalize_plan_item_dimensions,
    resolve_aplus_profiles,
    resolve_main_slot_size,
    resolve_slot_size_from_item,
)
from src.listing.image_generation.slot_dimensions import resolve_aplus_content_dimensions


def test_normalize_delivery_size_aligns_to_eight() -> None:
    result = normalize_delivery_size(1537, 865)
    assert result.width % 8 == 0
    assert result.height % 8 == 0
    assert result.adjusted is True


def test_normalize_delivery_size_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        normalize_delivery_size(0, 1024)


def test_calculate_image_size_2k_16_9() -> None:
    width, height = calculate_image_size("2k", "16:9")
    assert width % 8 == 0
    assert height % 8 == 0
    assert width * height <= 4_194_304
    ratio = width / height
    assert abs(ratio - 16 / 9) / (16 / 9) <= 0.01


def test_calculate_image_size_aplus_banner_ratio() -> None:
    width, height = calculate_image_size("2k", "970:600")
    assert width >= 970
    assert height >= 600
    assert width % 8 == 0
    assert height % 8 == 0


def test_resolve_main_slot_size_auto_white_bg() -> None:
    width, height, _ = resolve_main_slot_size("white_bg", SIZE_MODE_AUTO)
    assert (width, height) == (1024, 1024)


def test_resolve_main_slot_size_custom() -> None:
    width, height, adjusted = resolve_main_slot_size(
        "product_scene",
        SIZE_MODE_CUSTOM,
        width=1500,
        height=850,
    )
    assert width % 8 == 0
    assert height % 8 == 0
    assert adjusted is True


def test_resolve_aplus_profiles_auto_defaults() -> None:
    profiles = resolve_aplus_profiles(SIZE_MODE_AUTO)
    assert len(profiles) == 2
    assert profiles[0].width == 970
    assert profiles[0].height == 600
    assert profiles[1].width == 1464
    assert profiles[1].height == 600


def test_resolve_aplus_profiles_tier_ratio_first_follows_content() -> None:
    profiles = resolve_aplus_profiles(
        SIZE_MODE_TIER_RATIO,
        tier="2k",
        ratio="970:600",
    )
    assert profiles[0].width >= 960
    assert profiles[0].height >= 600
    assert profiles[1].width == 1464
    assert profiles[1].height == 600
    content_w, content_h = resolve_aplus_content_dimensions(profiles)
    assert content_w == profiles[0].width
    assert content_h == profiles[0].height


def test_resolve_aplus_profiles_custom_second_editable() -> None:
    profiles = resolve_aplus_profiles(
        SIZE_MODE_CUSTOM,
        content_w=970,
        content_h=600,
        size_b_w=1800,
        size_b_h=1800,
    )
    assert profiles[0].width % 8 == 0
    assert profiles[0].height == 600
    assert profiles[1].width == 1800
    assert profiles[1].height == 1800


def test_resolve_aplus_profiles_custom_rejects_smaller_second() -> None:
    with pytest.raises(ValueError, match="第二档"):
        resolve_aplus_profiles(
            SIZE_MODE_CUSTOM,
            content_w=970,
            content_h=600,
            size_b_w=800,
            size_b_h=800,
        )


def test_infer_size_mode_legacy_custom() -> None:
    item = {
        "width": 1200,
        "height": 800,
        "size_profiles": [{"profile_id": "size_a", "label": "a", "width": 1200, "height": 800}],
    }
    assert infer_size_mode_from_item(item, "aplus_selling_points") == SIZE_MODE_CUSTOM


def test_resolve_slot_size_from_item_main_per_slot_independent() -> None:
    item_a = {"size_mode": SIZE_MODE_TIER_RATIO, "size_tier": "2k", "size_ratio": "1:1"}
    item_b = {"size_mode": SIZE_MODE_AUTO}
    result_a = resolve_slot_size_from_item(item_a, "white_bg")
    result_b = resolve_slot_size_from_item(item_b, "product_scene")
    assert result_a.width == result_a.height
    assert (result_b.width, result_b.height) == (1536, 864)


def test_normalize_plan_item_dimensions_aplus() -> None:
    item = {
        "image_type": "aplus_brand_story",
        "size_mode": SIZE_MODE_AUTO,
    }
    normalized = normalize_plan_item_dimensions(item)
    assert normalized["width"] == 970
    assert normalized["height"] == 600
    assert len(normalized["size_profiles"]) == 2

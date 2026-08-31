"""Unit tests for A+ size profiles."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.dto import ImagePlanItem, SizeProfile
from backend.app.domain.image_generation.size.size_profile_loader import (
    EXPECTED_APLUS_PROFILE_COUNT,
    load_default_aplus_size_profiles,
    normalize_item_size_profiles,
    parse_size_profiles,
    profiles_for_plan_item,
    resolve_size_profiles_for_request,
    seed_aplus_size_profiles_in_plan,
    size_profile_at_index,
)
from backend.app.domain.image_generation.size.slot_dimensions import resolve_slot_dimensions


def test_load_default_aplus_size_profiles():
    profiles = load_default_aplus_size_profiles()
    assert len(profiles) == EXPECTED_APLUS_PROFILE_COUNT
    assert profiles[0].profile_id == "size_a"
    assert profiles[0].width == 600
    assert profiles[0].height == 450
    assert profiles[1].profile_id == "size_b"
    assert profiles[1].width == 1464
    assert profiles[1].height == 600


def test_parse_size_profiles_from_dicts():
    raw = [
        {"profile_id": "custom_a", "label": "A", "width": 800, "height": 400},
        {"profile_id": "custom_b", "label": "B", "width": 1200, "height": 400},
    ]
    profiles = parse_size_profiles(raw)
    assert len(profiles) == 2
    assert profiles[0].width == 800


def test_parse_size_profiles_rejects_wrong_count():
    with pytest.raises(ValueError, match="必须为"):
        parse_size_profiles([{"profile_id": "only", "label": "X", "width": 100, "height": 100}])


def test_resolve_size_profiles_for_main_image_returns_empty():
    assert resolve_size_profiles_for_request("main_image", []) == []


def test_resolve_size_profiles_for_aplus_uses_request():
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=900, height=500),
        SizeProfile(profile_id="size_b", label="B", width=1400, height=500),
    ]
    resolved = resolve_size_profiles_for_request("aplus", profiles)
    assert resolved[0].width == 900


def test_size_profile_at_index():
    profiles = load_default_aplus_size_profiles()
    assert size_profile_at_index(profiles, 0) is not None
    assert size_profile_at_index(profiles, 99) is None


def test_resolve_slot_dimensions_with_size_profile():
    plan_item = ImagePlanItem(image_type="aplus_selling_points", persona="", scene="")
    profile = SizeProfile(profile_id="size_b", label="宽版", width=1464, height=600)
    width, height, size = resolve_slot_dimensions(plan_item, size_profile=profile)
    assert (width, height, size) == (1464, 600, "1464x600")


def test_resolve_slot_dimensions_without_profile_uses_plan_defaults():
    plan_item = ImagePlanItem(
        image_type="aplus_selling_points",
        persona="",
        scene="",
        width=970,
        height=600,
    )
    width, height, size = resolve_slot_dimensions(plan_item)
    assert (width, height) == (970, 600)


def test_normalize_item_size_profiles_from_legacy_width_height():
    item = {"width": 900, "height": 500}
    profiles = normalize_item_size_profiles(item, "aplus_selling_points")
    assert len(profiles) == 2
    assert profiles[0].width == 900
    assert profiles[0].height == 500
    assert profiles[1].width == 1464
    assert profiles[1].height == 600


def test_normalize_item_size_profiles_returns_empty_for_main_image():
    assert normalize_item_size_profiles({"width": 1024, "height": 1024}, "white_bg") == []


def test_profiles_for_plan_item_uses_size_profiles_field():
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=800, height=400),
        SizeProfile(profile_id="size_b", label="B", width=1200, height=400),
    ]
    plan_item = ImagePlanItem(
        image_type="aplus_selling_points",
        persona="",
        scene="",
        size_profiles=profiles,
    )
    resolved = profiles_for_plan_item(plan_item)
    assert resolved[0].width == 800


def test_seed_aplus_size_profiles_in_plan():
    plan = {
        "image_plan": [
            {"image_type": "aplus_selling_points", "persona": "p", "scene": "s"},
        ]
    }
    seeded = seed_aplus_size_profiles_in_plan(plan)
    item = seeded["image_plan"][0]
    assert len(item["size_profiles"]) == 2
    assert item["width"] == 600
    assert item["size_mode"] == "auto"
    assert (item["size_profiles"][0]["width"], item["size_profiles"][0]["height"]) == (600, 450)
    assert (item["size_profiles"][1]["width"], item["size_profiles"][1]["height"]) == (1464, 600)


def test_normalize_corrects_only_banner_square_misconfig():
    raw = [
        {"profile_id": "size_a", "label": "A", "width": 600, "height": 600},
        {"profile_id": "size_b", "label": "B", "width": 1464, "height": 1464},
    ]
    profiles = parse_size_profiles(raw)
    assert profiles[0].width == 600
    assert profiles[0].height == 450
    assert profiles[1].width == 1464
    assert profiles[1].height == 1464


def test_normalize_preserves_independent_heights():
    raw = [
        {"profile_id": "size_a", "label": "A", "width": 970, "height": 600},
        {"profile_id": "size_b", "label": "B", "width": 1464, "height": 1464},
    ]
    profiles = parse_size_profiles(raw)
    assert profiles[0].height == 600
    assert profiles[1].height == 1464


def test_main_auto_resolve_defaults_to_1200x1500():
    from backend.app.domain.image_generation.size.image_size import resolve_slot_size_from_item

    result = resolve_slot_size_from_item({"image_type": "white_bg"}, "white_bg")
    assert result.size_mode == "auto"
    assert (result.width, result.height) == (1200, 1500)
    assert result.display_label == "1200×1500"


def test_aplus_auto_resolve_defaults_to_dual_profiles():
    from backend.app.domain.image_generation.size.image_size import resolve_slot_size_from_item

    result = resolve_slot_size_from_item(
        {"image_type": "aplus_selling_points"},
        "aplus_selling_points",
    )
    assert result.size_mode == "auto"
    assert len(result.size_profiles) == 2
    assert (result.size_profiles[0].width, result.size_profiles[0].height) == (600, 450)
    assert (result.size_profiles[1].width, result.size_profiles[1].height) == (1464, 600)
    assert "600×450" in result.display_label
    assert "1464×600" in result.display_label


def test_normalize_plan_dimensions_writes_main_and_aplus_defaults():
    from backend.app.domain.image_generation.size.image_size import normalize_plan_dimensions

    plan = {
        "image_plan": [
            {"image_type": "features_attributes", "persona": "p", "scene": "s"},
            {"image_type": "aplus_brand_story", "persona": "p", "scene": "s"},
        ]
    }
    seeded = seed_aplus_size_profiles_in_plan(plan)
    normalized = normalize_plan_dimensions(seeded)
    main = normalized["image_plan"][0]
    aplus = normalized["image_plan"][1]
    assert main["size_mode"] == "auto"
    assert (main["width"], main["height"]) == (1200, 1500)
    assert len(aplus["size_profiles"]) == 2
    assert (aplus["size_profiles"][0]["width"], aplus["size_profiles"][0]["height"]) == (600, 450)
    assert (aplus["size_profiles"][1]["width"], aplus["size_profiles"][1]["height"]) == (1464, 600)

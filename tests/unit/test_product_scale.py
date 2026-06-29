"""Unit tests for product scale presets and prompt injection."""

from __future__ import annotations

from src.listing.image_generation.product_scale import (
    append_scale_rule_to_prompt,
    get_scale_preset,
    is_aplus_image_type,
    is_lifestyle_image_type,
    is_main_image_type,
    scale_prompt_for_image_type,
)


class TestProductScale:
    def test_get_scale_preset_white_bg(self) -> None:
        preset = get_scale_preset("white_bg")
        assert preset is not None
        assert preset.frame_height_min == 60
        assert preset.frame_height_max == 75

    def test_get_scale_preset_usage_scenario(self) -> None:
        preset = get_scale_preset("usage_scenario")
        assert preset is not None
        assert preset.frame_height_min == 12
        assert preset.frame_height_max == 22
        assert preset.scale_anchors

    def test_get_scale_preset_product_scene(self) -> None:
        preset = get_scale_preset("product_scene")
        assert preset is not None
        assert preset.frame_height_min == 12
        assert preset.frame_height_max == 20

    def test_get_scale_preset_unknown_returns_none(self) -> None:
        assert get_scale_preset("product_material") is None
        assert get_scale_preset("operation_steps") is None
        assert get_scale_preset("") is None

    def test_is_lifestyle_image_type(self) -> None:
        assert is_lifestyle_image_type("usage_scenario") is True
        assert is_lifestyle_image_type("product_scene") is True
        assert is_lifestyle_image_type("white_bg") is False
        assert is_lifestyle_image_type("product_material") is False

    def test_is_main_image_type(self) -> None:
        assert is_main_image_type("white_bg") is True
        assert is_main_image_type("usage_scenario") is False

    def test_scale_prompt_for_lifestyle_types(self) -> None:
        for image_type in ("usage_scenario", "product_scene"):
            text = scale_prompt_for_image_type(image_type)
            assert "SCENE SCALE LOCK (CRITICAL):" in text
            assert "DO NOT copy reference framing" in text
            assert "not 60%+" in text
            assert "desk, table, or counter" in text
            assert "monitor, keyboard" in text

    def test_scale_prompt_for_white_bg(self) -> None:
        text = scale_prompt_for_image_type("white_bg")
        assert "MAIN IMAGE SCALE LOCK (CRITICAL):" in text
        assert "60-75%" in text
        assert "#FFFFFF" in text

    def test_scale_prompt_for_infographic_types_is_empty(self) -> None:
        assert scale_prompt_for_image_type("product_material") == ""
        assert scale_prompt_for_image_type("operation_steps") == ""

    def test_append_scale_rule_to_prompt_lifestyle(self) -> None:
        result = append_scale_rule_to_prompt("Base prompt.", "usage_scenario")
        assert result.startswith("Base prompt.")
        assert "SCENE SCALE LOCK (CRITICAL):" in result

    def test_append_scale_rule_to_prompt_main_image(self) -> None:
        result = append_scale_rule_to_prompt("Base prompt.", "white_bg")
        assert "MAIN IMAGE SCALE LOCK (CRITICAL):" in result

    def test_append_scale_rule_skips_non_scaled_types(self) -> None:
        base = "Base prompt."
        assert append_scale_rule_to_prompt(base, "product_material") == base
        assert append_scale_rule_to_prompt(base, "operation_steps") == base

    def test_append_scale_rule_empty_base(self) -> None:
        result = append_scale_rule_to_prompt("", "usage_scenario")
        assert result.startswith("SCENE SCALE LOCK (CRITICAL):")

    def test_get_scale_preset_aplus_selling_points(self) -> None:
        preset = get_scale_preset("aplus_selling_points")
        assert preset is not None
        assert preset.frame_height_min == 20
        assert preset.frame_height_max == 32

    def test_get_scale_preset_aplus_usage_scene(self) -> None:
        preset = get_scale_preset("aplus_usage_scene")
        assert preset is not None
        assert preset.frame_height_min == 15
        assert preset.frame_height_max == 25

    def test_is_aplus_image_type(self) -> None:
        assert is_aplus_image_type("aplus_selling_points") is True
        assert is_aplus_image_type("white_bg") is False

    def test_scale_prompt_for_aplus_types(self) -> None:
        text = scale_prompt_for_image_type("aplus_selling_points")
        assert "A+ BANNER SCALE LOCK (CRITICAL):" in text
        assert "20-32%" in text
        assert "970" not in text
        assert "DELIVERY FRAME" not in text
        assert "desk, table, or shelf" in text
        assert "monitor, keyboard" in text

    def test_scale_prompt_for_aplus_usage_scene(self) -> None:
        text = scale_prompt_for_image_type("aplus_usage_scene")
        assert "15-25%" in text

    def test_append_scale_rule_to_prompt_aplus(self) -> None:
        result = append_scale_rule_to_prompt("Base prompt.", "aplus_brand_story")
        assert "A+ BANNER SCALE LOCK (CRITICAL):" in result
        assert "20-35%" in result

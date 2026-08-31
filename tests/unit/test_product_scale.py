"""Unit tests for product scale presets and prompt injection."""

from __future__ import annotations

from backend.app.domain.image_generation.prompt.product_scale import (
    append_creative_plan_update_to_prompt,
    append_iteration_edit_role_to_prompt,
    append_reference_role_to_prompt,
    append_scale_rule_to_prompt,
    get_scale_preset,
    iteration_edit_role_prompt,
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
        assert preset.frame_height_min == 10
        assert preset.frame_height_max == 18
        assert preset.scale_anchors

    def test_get_scale_preset_product_purpose(self) -> None:
        preset = get_scale_preset("product_purpose")
        assert preset is not None
        assert preset.frame_height_min == 30
        assert preset.frame_height_max == 40
        assert preset.scale_anchors
        assert "pure white" not in (preset.scene_hint or "").lower() or "never pure white" in (
            preset.scene_hint or ""
        ).lower()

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

    def test_scale_prompt_composition_mode_no_anti_copy(self) -> None:
        for image_type in ("usage_scenario", "product_scene"):
            text = scale_prompt_for_image_type(image_type, reference_mode="composition")
            assert "SCENE SCALE LOCK (CRITICAL):" in text
            assert "DO NOT copy reference framing" not in text
            assert "Composition reference image(s) define scene framing" in text
            assert "medium-wide or wide shot" in text
            assert "MUST NOT exceed 18%" in text

    def test_scale_prompt_detail_fallback_keeps_anti_copy(self) -> None:
        text = scale_prompt_for_image_type("usage_scenario", reference_mode="detail_fallback")
        assert "DO NOT copy reference framing" in text
        assert "No composition reference was provided" in text

    def test_scale_prompt_for_white_bg(self) -> None:
        text = scale_prompt_for_image_type("white_bg")
        assert "MAIN IMAGE SCALE LOCK (CRITICAL):" in text
        assert "60-75%" in text
        assert "#FFFFFF" in text

    def test_scale_prompt_for_infographic_types_is_empty(self) -> None:
        assert scale_prompt_for_image_type("product_material") == ""
        assert scale_prompt_for_image_type("operation_steps") == ""

    def test_append_scale_rule_to_prompt_lifestyle(self) -> None:
        result = append_scale_rule_to_prompt(
            "Base prompt.",
            "usage_scenario",
            reference_mode="composition",
        )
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
        result = append_scale_rule_to_prompt("", "usage_scenario", reference_mode="composition")
        assert result.startswith("SCENE SCALE LOCK (CRITICAL):")

    def test_get_scale_preset_aplus_selling_points(self) -> None:
        preset = get_scale_preset("aplus_selling_points")
        assert preset is not None
        assert preset.frame_height_min == 20
        assert preset.frame_height_max == 32

    def test_get_scale_preset_aplus_usage_scene(self) -> None:
        preset = get_scale_preset("aplus_usage_scene")
        assert preset is not None
        assert preset.frame_height_min == 12
        assert preset.frame_height_max == 20

    def test_is_aplus_image_type(self) -> None:
        assert is_aplus_image_type("aplus_selling_points") is True
        assert is_aplus_image_type("white_bg") is False

    def test_scale_prompt_for_aplus_types(self) -> None:
        text = scale_prompt_for_image_type("aplus_selling_points")
        assert "A+ BANNER SCALE LOCK (CRITICAL):" in text
        assert "20-32%" in text

    def test_scale_prompt_for_aplus_usage_scene_composition_mode(self) -> None:
        text = scale_prompt_for_image_type("aplus_usage_scene", reference_mode="composition")
        assert "12-20%" in text
        assert "Follow composition reference image(s)" in text
        assert "DO NOT copy close-up reference framing" not in text

    def test_scale_prompt_detail_fallback_for_aplus_usage_scene(self) -> None:
        text = scale_prompt_for_image_type("aplus_usage_scene", reference_mode="detail_fallback")
        assert "No composition reference was provided" in text

    def test_append_reference_role_on_detail_fallback(self) -> None:
        result = append_reference_role_to_prompt(
            "Base prompt.",
            "usage_scenario",
            reference_mode="detail_fallback",
        )
        assert "REFERENCE IMAGE ROLE (CRITICAL):" in result
        assert "APPEARANCE ONLY" in result

    def test_append_composition_reference_role_with_detail(self) -> None:
        result = append_reference_role_to_prompt(
            "Base prompt.",
            "product_scene",
            reference_mode="composition_with_detail",
        )
        assert "COMPOSITION REFERENCE ROLE (CRITICAL):" in result
        assert "Detail reference image(s) define product appearance only" in result

    def test_append_composition_reference_role_composition_only(self) -> None:
        result = append_reference_role_to_prompt(
            "Base prompt.",
            "product_scene",
            reference_mode="composition",
        )
        assert "COMPOSITION REFERENCE ROLE (CRITICAL):" in result

    def test_append_reference_role_skipped_for_detail_mode(self) -> None:
        base = "Base prompt."
        assert append_reference_role_to_prompt(base, "white_bg", reference_mode="detail") == base

    def test_append_iteration_edit_role_to_prompt(self) -> None:
        result = append_iteration_edit_role_to_prompt("Base prompt.")
        assert "ITERATION EDIT (CRITICAL):" in result
        assert "FIRST reference image is the previous generated output" in result
        assert "CREATIVE PLAN UPDATE" in iteration_edit_role_prompt()
        assert "Replace ALL on-image text on the canvas with ON-IMAGE TEXT verbatim" in result
        assert "Subsequent reference images define product APPEARANCE ONLY" in result

    def test_iteration_edit_role_human_revision_priority(self) -> None:
        role = iteration_edit_role_prompt(human_revision_active=True)
        assert "HUMAN REVISION REQUIREMENTS (above) take priority" in role
        assert "Replace ALL on-image text on the canvas with ON-IMAGE TEXT verbatim" in role
        assert "CREATIVE PLAN UPDATE" not in role

    def test_append_creative_plan_update_to_prompt(self) -> None:
        result = append_creative_plan_update_to_prompt(
            "Base prompt.",
            "【主体位置】\n居中展示",
        )
        assert "CREATIVE PLAN UPDATE (CRITICAL):" in result
        assert "居中展示" in result
        assert result.startswith("Base prompt.")

    def test_append_creative_plan_update_skips_empty_description(self) -> None:
        assert append_creative_plan_update_to_prompt("Base prompt.", "") == "Base prompt."

    def test_append_scale_rule_to_prompt_aplus(self) -> None:
        result = append_scale_rule_to_prompt("Base prompt.", "aplus_brand_story")
        assert "A+ BANNER SCALE LOCK (CRITICAL):" in result
        assert "20-35%" in result

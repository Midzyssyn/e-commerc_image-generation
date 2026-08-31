"""Unit tests for template_loader."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.template.template_loader import (
    extract_fixed_layout_preview,
    get_template,
    list_templates,
    list_templates_for_image_type,
    render_prompt_template,
    resolve_base_layout_rules,
    resolve_effective_layout_rules,
    resolve_for_image_type,
    sanitize_layout_rules_text,
    strip_empty_copy_headers,
    strip_layout_section,
)


class TestTemplateLoader:
    def test_list_templates_loads_yaml_files(self) -> None:
        templates = list_templates()
        ids = {t.template_id for t in templates}
        assert "white_background_banner" in ids
        assert "product_scene_banner" in ids
        assert "aplus_selling_points_banner" in ids
        assert len(templates) == 14

    def test_layout_variant_from_yaml(self) -> None:
        scene = get_template("product_scene_banner")
        assert scene.layout_variant == "lifestyle_scene_atmosphere"
        steps = get_template("operation_steps_banner")
        assert steps.layout_variant == "step_by_step_instruction"
        white = get_template("white_background_banner")
        assert white.layout_variant == "pure_white_studio"

    def test_resolve_for_image_type_aplus_mode(self) -> None:
        template = resolve_for_image_type("aplus_selling_points", generation_mode="aplus")
        assert template.template_id == "aplus_selling_points_banner"

    def test_resolve_for_image_type_uses_defaults(self) -> None:
        template = resolve_for_image_type("white_bg")
        assert template.template_id == "white_background_banner"
        scene = resolve_for_image_type("product_scene")
        assert scene.template_id == "product_scene_banner"

    def test_resolve_for_image_type_with_override(self) -> None:
        template = resolve_for_image_type("white_bg", "product_purpose_banner")
        assert template.template_id == "product_purpose_banner"

    def test_resolve_for_image_type_raises_without_default(self) -> None:
        with pytest.raises(ValueError, match="未配置默认模板"):
            resolve_for_image_type("nonexistent_slot_xyz")

    def test_list_templates_for_image_type_filters(self) -> None:
        scene_templates = list_templates_for_image_type("product_scene")
        scene_ids = {t.template_id for t in scene_templates}
        assert "product_scene_banner" in scene_ids
        assert len(scene_templates) == 1

    def test_render_prompt_template_replaces_placeholders(self) -> None:
        template = get_template("product_scene_banner")
        rendered = render_prompt_template(
            template,
            {
                "headline": "Morning Made Better",
                "emotional_selling_points": ["Love", "Gratitude"],
            },
        )
        assert "Morning Made Better" in rendered
        assert "- Love" in rendered
        assert "Layout Requirements" in rendered

    def test_extract_fixed_layout_preview(self) -> None:
        template = get_template("product_scene_banner")
        preview = extract_fixed_layout_preview(template.prompt_template)
        assert "Layout Requirements" in preview
        assert "lifestyle" in preview.lower() or "atmosphere" in preview.lower()

    def test_get_template_raises_for_unknown(self) -> None:
        with pytest.raises(KeyError, match="not found"):
            get_template("nonexistent_template_xyz")

    def test_strip_layout_section_removes_layout_block(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "Ready for Every Moment", "scene_labels": ["Commute", "Desk"]},
        )
        stripped = strip_layout_section(rendered)
        assert "Ready for Every Moment" in stripped
        assert "Layout Requirements" not in stripped

    def test_strip_empty_copy_headers_removes_blank_sections(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "", "scene_labels": []},
        )
        stripped = strip_empty_copy_headers(rendered)
        assert "Headline:" not in stripped
        assert "Scene Labels:" not in stripped
        assert "Layout Requirements" in stripped

    def test_strip_empty_copy_headers_keeps_filled_sections(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "Ready for Every Moment", "scene_labels": []},
        )
        stripped = strip_empty_copy_headers(rendered)
        assert "Ready for Every Moment" in stripped
        assert "Scene Labels:" not in stripped

    def test_resolve_effective_layout_rules_uses_brief_when_present(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "Ready", "scene_labels": ["A", "B"]},
        )
        brief = "Custom grid layout from reference image."
        rules, copy_context = resolve_effective_layout_rules(rendered, brief)
        assert rules == brief
        assert "Layout Requirements" not in copy_context
        assert "Ready" in copy_context

    def test_resolve_effective_layout_rules_falls_back_to_template(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "Ready", "scene_labels": ["A", "B"]},
        )
        rules, copy_context = resolve_effective_layout_rules(rendered, "")
        assert "Layout Requirements" in rules
        assert copy_context == strip_empty_copy_headers(rendered)

    def test_resolve_effective_layout_rules_strips_empty_headers(self) -> None:
        template = get_template("usage_scenario_banner")
        rendered = render_prompt_template(
            template,
            {"headline": "", "scene_labels": []},
        )
        _, copy_context = resolve_effective_layout_rules(rendered, "")
        assert "Headline:" not in copy_context

    def test_white_bg_has_no_copy_fields(self) -> None:
        template = get_template("white_background_banner")
        assert template.fields == []
        rendered = render_prompt_template(template, {})
        assert "Shooting Angle" not in rendered
        assert "Shadow Style" not in rendered

    def test_resolve_base_layout_rules_prefers_zh_brief(self) -> None:
        template = get_template("white_background_banner")
        builtin = extract_fixed_layout_preview(template.prompt_template)
        result = resolve_base_layout_rules(
            layout_reference_brief_zh="中文排版描述",
            layout_reference_brief="English layout brief",
            template_prompt=template.prompt_template,
        )
        assert result == "中文排版描述"
        assert result != builtin

    def test_resolve_base_layout_rules_falls_back_to_template(self) -> None:
        template = get_template("white_background_banner")
        result = resolve_base_layout_rules(template_prompt=template.prompt_template)
        assert "Layout Requirements" in result

    def test_resolve_base_layout_rules_uses_layout_variant_zh(self) -> None:
        template = get_template("white_background_banner")
        builtin_en = extract_fixed_layout_preview(template.prompt_template)
        result = resolve_base_layout_rules(
            template_prompt=template.prompt_template,
            layout_variant="pure_white_studio",
        )
        assert result
        assert "Layout Requirements" not in result
        assert result != builtin_en
        assert "布局" in result or "版式" in result or "白" in result

    @pytest.mark.parametrize(
        "template_id",
        [
            "aplus_brand_story_banner",
            "aplus_selling_points_banner",
            "aplus_product_details_banner",
            "aplus_usage_scene_banner",
            "aplus_advantage_comparison_banner",
            "aplus_operation_steps_banner",
        ],
    )
    def test_aplus_banner_layout_preview_has_no_pixel_dimensions(
        self, template_id: str
    ) -> None:
        template = get_template(template_id)
        preview = extract_fixed_layout_preview(template.prompt_template)
        assert preview
        assert "970" not in preview
        assert "1464" not in preview
        assert "×600" not in preview and "x600" not in preview.lower()

    @pytest.mark.parametrize(
        "layout_variant",
        [
            "aplus_brand_story_layout",
            "aplus_selling_points_layout",
            "aplus_product_details_layout",
            "aplus_usage_scene_layout",
            "aplus_advantage_comparison_layout",
            "aplus_operation_steps_layout",
        ],
    )
    def test_resolve_base_layout_rules_aplus_variant_no_pixels(
        self, layout_variant: str
    ) -> None:
        template = get_template("aplus_brand_story_banner")
        result = resolve_base_layout_rules(
            template_prompt=template.prompt_template,
            layout_variant=layout_variant,
        )
        assert result
        assert "970" not in result
        assert "1464" not in result

    def test_sanitize_layout_rules_text_strips_pixel_phrases(self) -> None:
        raw = "Amazon A+ 品牌故事横幅，970×600 横版比例。\n产品区：左侧 30%"
        cleaned = sanitize_layout_rules_text(raw)
        assert "970" not in cleaned
        assert "600" not in cleaned
        assert "横版" in cleaned
        assert "30%" in cleaned

    def test_resolve_base_layout_rules_strips_pixels_from_user_brief(self) -> None:
        template = get_template("aplus_brand_story_banner")
        result = resolve_base_layout_rules(
            layout_reference_brief_zh="横版 970×600 布局，产品区居中",
            template_prompt=template.prompt_template,
        )
        assert "970" not in result
        assert "600" not in result
        assert "产品区居中" in result

    def test_resolve_effective_layout_rules_strips_pixels_from_brief(self) -> None:
        template = get_template("aplus_brand_story_banner")
        rendered = render_prompt_template(template, {"headline": "H", "brand_tagline": "T", "story_points": ["A"]})
        brief = "横版 1464×600 信息图，文字区在右侧"
        rules, _ = resolve_effective_layout_rules(rendered, brief)
        assert "1464" not in rules
        assert "600" not in rules
        assert "文字区在右侧" in rules

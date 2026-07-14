"""Unit tests for plan description parse/compose."""

from __future__ import annotations

from src.listing.image_generation.plan_description_format import (
    DESCRIPTION_SECTIONS,
    apply_layout_brief_to_description,
    compose_plan_description,
    layout_brief_for_subject_position,
    migrate_plan_description_labels,
    normalize_plan_description,
    parse_plan_description,
    sanitize_plan_description,
    strip_pixel_dimensions,
)


class TestComposePlanDescription:
    def test_compose_includes_section_headers(self) -> None:
        result = compose_plan_description(
            {
                "subject_position": "产品居中偏左，45° 俯拍",
                "atmosphere": "暖色侧光",
            }
        )
        assert "【主体位置】" in result
        assert "【氛围】" in result
        assert "产品居中偏左" in result
        assert "暖色侧光" in result
        assert "【背景元素】" not in result

    def test_compose_omits_empty_sections(self) -> None:
        assert compose_plan_description({}) == ""
        assert compose_plan_description({"subject_position": "  "}) == ""


class TestParsePlanDescription:
    def test_parse_structured_sections(self) -> None:
        text = (
            "【主体位置】\n"
            "产品居中\n"
            "\n"
            "【氛围】\n"
            "暖色侧光"
        )
        sections = parse_plan_description(text)
        assert sections["subject_position"] == "产品居中"
        assert sections["atmosphere"] == "暖色侧光"
        assert sections["background_elements"] == ""

    def test_parse_legacy_section_labels(self) -> None:
        text = (
            "【构图与机位】\n"
            "产品居中\n"
            "\n"
            "【光线与氛围】\n"
            "暖色侧光"
        )
        sections = parse_plan_description(text)
        assert sections["subject_position"] == "产品居中"
        assert sections["atmosphere"] == "暖色侧光"

    def test_roundtrip(self) -> None:
        original = {
            key: f"{label}内容"
            for key, label in DESCRIPTION_SECTIONS
        }
        composed = compose_plan_description(original)
        parsed = parse_plan_description(composed)
        assert parsed == original

    def test_legacy_plain_text_falls_back_to_subject_position(self) -> None:
        legacy = "这是一段没有小标题的旧版整段创意描述。"
        sections = parse_plan_description(legacy)
        assert sections["subject_position"] == legacy
        assert sections["atmosphere"] == ""

    def test_empty_input(self) -> None:
        sections = parse_plan_description("")
        assert all(value == "" for value in sections.values())


class TestMigratePlanDescriptionLabels:
    def test_migrates_all_legacy_headers(self) -> None:
        legacy = (
            "【构图与机位】\n位置\n\n"
            "【产品摆放】\n角度\n\n"
            "【背景与色彩】\n背景\n\n"
            "【光线与氛围】\n氛围\n\n"
            "【人物与动作】\n无"
        )
        migrated = migrate_plan_description_labels(legacy)
        assert "【主体位置】" in migrated
        assert "【产品展示角度】" in migrated
        assert "【背景元素】" in migrated
        assert "【氛围】" in migrated
        assert "【人物】" in migrated
        assert "构图与机位" not in migrated
        assert "人物与动作" not in migrated


class TestNormalizePlanDescription:
    def test_unescapes_literal_newlines(self) -> None:
        raw = "【主体位置】\\n产品居中\\n\\n【氛围】\\n暖色侧光"
        result = normalize_plan_description(raw)
        assert "【主体位置】\n产品居中" in result
        assert "【氛围】\n暖色侧光" in result
        assert "\\n" not in result

    def test_migrates_legacy_labels(self) -> None:
        raw = "【构图与机位】\\n产品居中\\n\\n【光线与氛围】\\n暖色侧光"
        result = normalize_plan_description(raw)
        assert "【主体位置】\n产品居中" in result
        assert "【氛围】\n暖色侧光" in result
        assert "构图与机位" not in result

    def test_inserts_newline_after_section_header(self) -> None:
        raw = "【主体位置】产品居中偏左"
        result = normalize_plan_description(raw)
        assert result == "【主体位置】\n产品居中偏左"

    def test_preserves_already_formatted_text(self) -> None:
        raw = "【主体位置】\n产品居中\n\n【氛围】\n暖色侧光"
        assert normalize_plan_description(raw) == raw

    def test_empty_input(self) -> None:
        assert normalize_plan_description("") == ""
        assert normalize_plan_description("   ") == ""


class TestStripPixelDimensions:
    def test_strip_wxH_from_text(self) -> None:
        raw = "970×600 横版 A+ 卖点横幅，产品居中偏左"
        assert "970" not in strip_pixel_dimensions(raw)
        assert "600" not in strip_pixel_dimensions(raw)
        assert "横版" in strip_pixel_dimensions(raw)

    def test_strip_from_structured_description(self) -> None:
        raw = (
            "【主体位置】\\n970×600 横版，产品居中\\n\\n"
            "【氛围】\\n1464 x 600 宽版光线"
        )
        result = sanitize_plan_description(raw)
        assert "970" not in result
        assert "1464" not in result
        assert "产品居中" in result
        assert "宽版光线" in result


class TestApplyLayoutBriefToDescription:
    def test_injects_layout_into_subject_position(self) -> None:
        layout_brief = (
            "布局要求：\n\n"
            "横版左右分屏，展示同一产品在两种不同运用环境中的使用方式。\n\n"
            "ON-IMAGE 文案策略（关键）：\n"
            "- 禁止编造占位文案。"
        )
        description = (
            "【主体位置】\n"
            "产品居中\n\n"
            "【氛围】\n"
            "暖色侧光"
        )
        result = apply_layout_brief_to_description(description, layout_brief)
        assert "【主体位置】" in result
        assert "左右分屏" in result
        assert "ON-IMAGE" not in result
        assert "【氛围】\n暖色侧光" in result

    def test_layout_brief_for_subject_position_strips_policy_and_prefix(self) -> None:
        layout_brief = "布局要求：\n\n编辑风单场景构图。\n\nON-IMAGE 文案策略（关键）：\n- 禁止占位"
        cleaned = layout_brief_for_subject_position(layout_brief)
        assert cleaned == "编辑风单场景构图。"
        assert "布局要求" not in cleaned
        assert "ON-IMAGE" not in cleaned

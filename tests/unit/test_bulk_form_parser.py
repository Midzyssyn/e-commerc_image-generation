"""Unit tests for global bulk form parser."""

from __future__ import annotations

from src.listing.image_generation.bulk_form_parser import (
    SlotFormContext,
    build_bulk_form_text,
    build_format_example,
    build_slot_form_contexts,
    inputs_map_digest,
    parse_global_bulk_form,
)
from src.listing.image_generation.dto import TemplateField


def _white_bg_slot() -> SlotFormContext:
    return SlotFormContext(
        image_type="white_bg",
        slot_label="白底图",
        template_id="white_background_banner",
        fields=[
            TemplateField(key="shooting_angle", label="拍摄角度", type="text"),
            TemplateField(key="shadow_style", label="阴影风格", type="text", required=True),
        ],
    )


def _operation_steps_slot() -> SlotFormContext:
    return SlotFormContext(
        image_type="operation_steps",
        slot_label="解析产品操作步骤",
        template_id="operation_steps_banner",
        fields=[
            TemplateField(key="steps_title", label="步骤标题", type="text", required=True),
            TemplateField(key="operation_steps", label="操作步骤", type="list"),
        ],
    )


class TestBulkFormParser:
    def test_build_format_example_includes_sections(self) -> None:
        example = build_format_example([_white_bg_slot(), _operation_steps_slot()])
        assert "=== 白底图 ===" in example
        assert "拍摄角度" in example
        assert "=== 解析产品操作步骤 ===" in example
        assert "（必填）" not in example

    def test_parse_label_with_required_suffix(self) -> None:
        text = """=== 白底图 ===
阴影风格（必填）：轻微接触阴影
"""
        inputs_map, errors, _ = parse_global_bulk_form(text, [_white_bg_slot()])
        assert not errors
        assert inputs_map["white_bg"]["shadow_style"] == "轻微接触阴影"

    def test_parse_global_bulk_form_success(self) -> None:
        text = """=== 白底图 ===
拍摄角度：正面 15° 俯拍
阴影风格：轻微接触阴影

=== 解析产品操作步骤 ===
步骤标题：三步使用指南
操作步骤：打开盖子, 倒入饮品, 拧紧杯盖
"""
        inputs_map, errors, warnings = parse_global_bulk_form(
            text,
            [_white_bg_slot(), _operation_steps_slot()],
        )
        assert not errors
        assert inputs_map["white_bg"]["shooting_angle"] == "正面 15° 俯拍"
        assert inputs_map["white_bg"]["shadow_style"] == "轻微接触阴影"
        assert inputs_map["operation_steps"]["operation_steps"] == ["打开盖子", "倒入饮品", "拧紧杯盖"]

    def test_parse_missing_required_field(self) -> None:
        text = """=== 白底图 ===
拍摄角度：正面
"""
        _, errors, warnings = parse_global_bulk_form(text, [_white_bg_slot()])
        assert not errors
        assert any("阴影风格" in w for w in warnings)

    def test_parse_empty_bulk_text_succeeds(self) -> None:
        inputs_map, errors, warnings = parse_global_bulk_form("", [_white_bg_slot()])
        assert not errors
        assert "white_bg" in inputs_map
        assert inputs_map["white_bg"]["shadow_style"] == ""
        assert any("空文案" in w for w in warnings)

    def test_parse_chinese_comma_list(self) -> None:
        text = """=== 解析产品操作步骤 ===
步骤标题：三步指南
操作步骤：步骤一，步骤二，步骤三
"""
        inputs_map, errors, _ = parse_global_bulk_form(text, [_operation_steps_slot()])
        assert not errors
        assert inputs_map["operation_steps"]["operation_steps"] == ["步骤一", "步骤二", "步骤三"]

    def test_parse_bracket_section_header(self) -> None:
        text = """【白底图】
阴影风格：轻微阴影
"""
        inputs_map, errors, _ = parse_global_bulk_form(text, [_white_bg_slot()])
        assert not errors
        assert inputs_map["white_bg"]["shadow_style"] == "轻微阴影"

    def test_skipped_slot_not_required_in_text(self) -> None:
        skipped = SlotFormContext(
            image_type="product_scene",
            slot_label="产品场景",
            template_id="",
            skipped=True,
        )
        inputs_map, errors, warnings = parse_global_bulk_form(
            "=== 白底图 ===\n阴影风格：轻微阴影",
            [_white_bg_slot(), skipped],
        )
        assert not errors
        assert "white_bg" in inputs_map
        assert not any("产品场景" in w for w in warnings)

    def test_build_bulk_form_text_round_trip(self) -> None:
        slots = [_white_bg_slot(), _operation_steps_slot()]
        inputs_map = {
            "white_bg": {
                "shooting_angle": "Front 15°",
                "shadow_style": "Soft contact shadow",
            },
            "operation_steps": {
                "steps_title": "Three-Step Guide",
                "operation_steps": ["Open lid", "Pour drink", "Close lid"],
            },
        }
        bulk = build_bulk_form_text(slots, inputs_map)
        parsed, errors, _ = parse_global_bulk_form(bulk, slots)
        assert not errors
        assert parsed["white_bg"]["shooting_angle"] == "Front 15°"
        assert parsed["white_bg"]["shadow_style"] == "Soft contact shadow"
        assert parsed["operation_steps"]["operation_steps"] == ["Open lid", "Pour drink", "Close lid"]

    def test_build_slot_form_contexts_skips_empty_binding(self) -> None:
        bindings = {"white_bg": "white_background_banner", "usage_scenario": ""}
        slots = build_slot_form_contexts(bindings, {})
        white_bg = next(s for s in slots if s.image_type == "white_bg")
        usage = next(s for s in slots if s.image_type == "usage_scenario")
        assert not white_bg.skipped
        assert white_bg.template_id == "white_background_banner"
        assert len(white_bg.fields) >= 2
        assert usage.skipped
        assert usage.skip_reason == "未选择模板"

    def test_build_slot_form_contexts_includes_product_scene_banner(self) -> None:
        bindings = {"product_scene": "product_scene_banner"}
        slots = build_slot_form_contexts(bindings, {})
        scene = next(s for s in slots if s.image_type == "product_scene")
        assert not scene.skipped
        assert scene.template_id == "product_scene_banner"
        assert scene.slot_label == "产品场景"
        field_keys = {f.key for f in scene.fields}
        assert field_keys == {"scene_description", "atmosphere", "emotional_selling_points"}

    def test_build_bulk_form_text_includes_product_scene_section(self) -> None:
        bindings = {"product_scene": "product_scene_banner"}
        slots = build_slot_form_contexts(bindings, {})
        inputs_map = {
            "product_scene": {
                "scene_description": "Warm family living room",
                "atmosphere": "Cozy evening",
                "emotional_selling_points": ["Love", "Gratitude"],
            }
        }
        bulk = build_bulk_form_text(slots, inputs_map)
        assert "=== 产品场景 ===" in bulk
        assert "场景描述：Warm family living room" in bulk
        assert "人物氛围：Cozy evening" in bulk
        assert "情感卖点：Love, Gratitude" in bulk

    def test_build_slot_form_contexts_respects_override(self) -> None:
        bindings = {"white_bg": "white_background_banner"}
        slots = build_slot_form_contexts(bindings, {"white_bg": "white_background_banner"})
        white_bg = next(s for s in slots if s.image_type == "white_bg")
        assert white_bg.template_id == "white_background_banner"

    def test_build_slot_form_contexts_skips_unselected_image_types(self) -> None:
        bindings = {"white_bg": "white_background_banner", "product_material": "product_material_banner"}
        slots = build_slot_form_contexts(
            bindings,
            {},
            selected_image_types=["white_bg"],
        )
        white_bg = next(s for s in slots if s.image_type == "white_bg")
        material = next(s for s in slots if s.image_type == "product_material")
        assert not white_bg.skipped
        assert material.skipped
        assert material.skip_reason == "未勾选生成"

    def test_inputs_map_digest_stable_for_same_content(self) -> None:
        left = {"white_bg": {"shooting_angle": "A", "shadow_style": "B"}}
        right = {"white_bg": {"shadow_style": "B", "shooting_angle": "A"}}
        assert inputs_map_digest(left) == inputs_map_digest(right)
        assert inputs_map_digest(left) != inputs_map_digest({"white_bg": {"shooting_angle": "Changed"}})

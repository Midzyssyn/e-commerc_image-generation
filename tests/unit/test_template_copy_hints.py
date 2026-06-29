"""Unit tests for template copy Chinese hint helpers."""

from __future__ import annotations

from src.listing.image_generation.bulk_form_parser import SlotFormContext
from src.listing.image_generation.dto import TemplateField
from src.listing.image_generation.template_copy_hints import (
    extract_zh_hints_map,
    field_value_unchanged,
    is_zh_hint_eligible_field,
    should_show_template_copy_zh_hint,
)
from src.listing.image_generation.template_loader import get_default_template_id, get_template


def _features_slot() -> SlotFormContext:
    template = get_template(get_default_template_id("features_attributes") or "")
    return SlotFormContext(
        image_type="features_attributes",
        slot_label=template.display_name,
        template_id=template.template_id,
        fields=list(template.fields),
    )


def _white_bg_slot() -> SlotFormContext:
    template = get_template(get_default_template_id("white_bg") or "")
    return SlotFormContext(
        image_type="white_bg",
        slot_label=template.display_name,
        template_id=template.template_id,
        fields=list(template.fields),
    )


def _dimensions_slot() -> SlotFormContext:
    template = get_template(get_default_template_id("product_dimensions") or "")
    return SlotFormContext(
        image_type="product_dimensions",
        slot_label=template.display_name,
        template_id=template.template_id,
        fields=list(template.fields),
    )


def _aplus_selling_points_slot() -> SlotFormContext:
    template = get_template(get_default_template_id("aplus_selling_points", "aplus") or "")
    return SlotFormContext(
        image_type="aplus_selling_points",
        slot_label=template.display_name,
        template_id=template.template_id,
        fields=list(template.fields),
    )


class TestTemplateCopyHints:
    def test_all_template_field_types_are_eligible(self) -> None:
        for image_type in ("white_bg", "product_dimensions", "features_attributes"):
            template = get_template(get_default_template_id(image_type) or "")
            for field in template.fields:
                assert is_zh_hint_eligible_field(field), field.label

    def test_is_zh_hint_eligible_field_by_type(self) -> None:
        assert is_zh_hint_eligible_field(TemplateField(key="headline", label="主标题", type="text"))
        assert is_zh_hint_eligible_field(
            TemplateField(key="shooting_angle", label="拍摄角度", type="text")
        )
        assert is_zh_hint_eligible_field(TemplateField(key="unit", label="单位", type="text"))
        assert is_zh_hint_eligible_field(
            TemplateField(key="holiday", label="节日", type="select", options=["A"])
        )
        assert not is_zh_hint_eligible_field(
            TemplateField(key="meta", label="元数据", type="unknown")
        )

    def test_field_value_unchanged_list_and_text(self) -> None:
        assert field_value_unchanged(["A", "B"], ["A", "B"])
        assert field_value_unchanged("A, B", ["A", "B"])
        assert not field_value_unchanged("A", "B")

    def test_should_show_when_unchanged_foreign_site(self) -> None:
        assert should_show_template_copy_zh_hint(
            field_type="list",
            language_code="en",
            baseline=["Leak-proof lid", "12-hour heat"],
            current=["Leak-proof lid", "12-hour heat"],
            zh_hint="防漏杯盖，12小时保温",
        )

    def test_should_show_for_technical_text_field(self) -> None:
        assert should_show_template_copy_zh_hint(
            field_type="text",
            language_code="en",
            baseline="45-degree front view",
            current="45-degree front view",
            zh_hint="正面45度视角",
        )

    def test_should_hide_when_edited(self) -> None:
        assert not should_show_template_copy_zh_hint(
            field_type="text",
            language_code="en",
            baseline="Heat Retention Mug",
            current="Edited Title",
            zh_hint="保温马克杯",
        )

    def test_should_hide_for_chinese_marketplace(self) -> None:
        assert not should_show_template_copy_zh_hint(
            field_type="text",
            language_code="zh",
            baseline="标题",
            current="标题",
            zh_hint="标题",
        )

    def test_extract_zh_hints_map_includes_all_slot_fields(self) -> None:
        slot = _features_slot()
        inputs_map = {
            "features_attributes": {
                "headline": "Built for Daily Performance",
                "feature_points": ["Leak-proof lid", "12-hour heat retention"],
                "attribute_specs": ["316 stainless steel", "BPA-free lid"],
            }
        }
        raw = {
            "features_attributes": {
                "headline": "为日常表现而生",
                "feature_points": "防漏杯盖，12小时保温",
                "attribute_specs": "316不锈钢，不含BPA杯盖",
            }
        }
        hints = extract_zh_hints_map(raw, [slot], inputs_map)
        assert len(hints["features_attributes"]) == 3

    def test_extract_zh_hints_map_white_bg_technical_fields(self) -> None:
        slot = _white_bg_slot()
        inputs_map = {
            "white_bg": {
                "shooting_angle": "45-degree front view",
                "shadow_style": "Subtle contact shadow",
            }
        }
        raw = {
            "white_bg": {
                "shooting_angle": "正面45度视角",
                "shadow_style": "轻微接触阴影",
            }
        }
        hints = extract_zh_hints_map(raw, [slot], inputs_map)
        assert hints["white_bg"]["shooting_angle"] == "正面45度视角"
        assert hints["white_bg"]["shadow_style"] == "轻微接触阴影"

    def test_extract_zh_hints_map_dimensions_unit_and_reference(self) -> None:
        slot = _dimensions_slot()
        inputs_map = {
            "product_dimensions": {
                "dimension_labels": ["Height 8 in", "Diameter 3 in"],
                "unit": "inches",
                "reference_object": "Smartphone for scale",
            }
        }
        raw = {
            "product_dimensions": {
                "dimension_labels": "高度8英寸，直径3英寸",
                "unit": "英寸",
                "reference_object": "手机参照物",
            }
        }
        hints = extract_zh_hints_map(raw, [slot], inputs_map)
        assert hints["product_dimensions"]["unit"] == "英寸"
        assert hints["product_dimensions"]["reference_object"] == "手机参照物"

    def test_extract_zh_hints_map_aplus_selling_points(self) -> None:
        slot = _aplus_selling_points_slot()
        inputs_map = {
            "aplus_selling_points": {
                "headline": "Built for Daily Performance",
                "subheadline": "Stay hot all day",
                "selling_points": ["Leak-proof lid", "12-hour heat retention"],
            }
        }
        raw = {
            "aplus_selling_points": {
                "headline": "为日常表现而生",
                "subheadline": "全天保温",
                "selling_points": "防漏杯盖，12小时保温",
            }
        }
        hints = extract_zh_hints_map(raw, [slot], inputs_map)
        assert len(hints["aplus_selling_points"]) == 3
        assert hints["aplus_selling_points"]["headline"] == "为日常表现而生"

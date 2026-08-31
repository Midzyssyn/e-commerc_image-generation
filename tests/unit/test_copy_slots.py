"""Unit tests for copy slot indexing and on-image placement formatting."""

from __future__ import annotations

from backend.app.domain.image_generation.template.copy_slots import (
    build_copy_slots,
    build_region_copy_assignments,
    description_has_copy_markers,
    expected_list_item_count,
    format_copy_slots_brief,
    value_for_slot,
)
from backend.app.domain.image_generation.dto import TemplateField
from backend.app.domain.image_generation.layout.layout_regions import render_regions_to_layout_en
from backend.app.domain.image_generation.template.template_copy import (
    COPY_PLACEMENT_MARKER,
    COPY_SECTION_HEADER,
    format_user_copy_section,
)
from backend.app.domain.image_generation.template.template_loader import get_template


class TestBuildCopySlots:
    def test_product_purpose_expands_headline_sub_and_four_use_cases(self) -> None:
        template = get_template("product_purpose_banner")
        slots = build_copy_slots("product_purpose", template.fields, panel_prefix="小景")
        assert len(slots) == 6
        assert slots[0].field_key == "headline" and slots[0].index == 1
        assert slots[1].field_key == "subheadline" and slots[1].index == 2
        assert [s.field_key for s in slots[2:]] == ["use_cases"] * 4
        assert [s.list_index for s in slots[2:]] == [0, 1, 2, 3]
        assert slots[2].module_hint == "小景1"
        assert slots[5].module_hint == "小景4"

    def test_product_purpose_clamps_use_cases_to_photo_panel_count(self) -> None:
        template = get_template("product_purpose_banner")
        slots = build_copy_slots(
            "product_purpose",
            template.fields,
            panel_prefix="小景",
            photo_panel_count=3,
        )
        assert len(slots) == 5
        use_cases = [s for s in slots if s.field_key == "use_cases"]
        assert len(use_cases) == 3
        assert use_cases[-1].module_hint == "小景3"
        assert expected_list_item_count(
            "product_purpose", "use_cases", photo_panel_count=3
        ) == 3

    def test_product_material_clamps_craft_details_to_panel_count(self) -> None:
        template = get_template("product_material_banner")
        slots = build_copy_slots(
            "product_material",
            template.fields,
            panel_prefix="细节",
            photo_panel_count=3,
        )
        craft = [s for s in slots if s.field_key == "craft_details"]
        assert len(craft) == 3
        assert expected_list_item_count(
            "product_material", "craft_details", photo_panel_count=3
        ) == 3

    def test_operation_steps_clamps_to_panel_count(self) -> None:
        template = get_template("operation_steps_banner")
        slots = build_copy_slots(
            "operation_steps",
            template.fields,
            panel_prefix="步骤",
            photo_panel_count=4,
        )
        step_slots = [s for s in slots if s.list_index is not None]
        assert len(step_slots) == 4
        assert step_slots[-1].module_hint == "步骤4"

    def test_product_material_craft_details_exactly_four(self) -> None:
        template = get_template("product_material_banner")
        slots = build_copy_slots("product_material", template.fields, panel_prefix="细节")
        craft = [s for s in slots if s.field_key == "craft_details"]
        assert len(craft) == 4
        assert craft[0].module_hint == "细节1"
        assert expected_list_item_count("product_material", "craft_details") == 4

    def test_operation_steps_exactly_three(self) -> None:
        template = get_template("operation_steps_banner")
        slots = build_copy_slots("operation_steps", template.fields, panel_prefix="步骤")
        step_slots = [s for s in slots if s.list_index is not None]
        assert len(step_slots) == 3
        assert step_slots[0].module_hint == "步骤1"

    def test_white_bg_has_no_copy_slots(self) -> None:
        template = get_template("white_background_banner")
        slots = build_copy_slots("white_bg", template.fields)
        assert slots == []

    def test_assigns_text_header_and_photo_panel_regions(self) -> None:
        fields = [
            TemplateField(key="headline", label="主标题", type="text"),
            TemplateField(key="use_cases", label="用途", type="list"),
        ]
        rules = {
            "canvas": {"orientation": "landscape"},
            "regions": [
                {
                    "id": "header_1",
                    "role": "text",
                    "content_type": "text_header",
                    "bbox": {"x": 5, "y": 2, "w": 90, "h": 10},
                    "z_index": 3,
                },
                {
                    "id": "center_product",
                    "role": "product",
                    "content_type": "photo_panel",
                    "bbox": {"x": 35, "y": 30, "w": 30, "h": 40},
                    "z_index": 1,
                    "text_style": "none",
                },
                {
                    "id": "vignette_1",
                    "role": "panel",
                    "content_type": "photo_panel",
                    "bbox": {"x": 5, "y": 20, "w": 25, "h": 25},
                    "z_index": 2,
                    "text_style": "dark_translucent_bar",
                },
                {
                    "id": "vignette_2",
                    "role": "panel",
                    "content_type": "photo_panel",
                    "bbox": {"x": 70, "y": 20, "w": 25, "h": 25},
                    "z_index": 2,
                    "text_style": "dark_translucent_bar",
                },
            ],
        }
        slots = build_copy_slots(
            "product_purpose",
            fields,
            rules,
            panel_prefix="小景",
        )
        # 3 photo_panels in rules → headline + 3 use_cases
        assert len(slots) == 4
        assert slots[0].region_id == "header_1"
        assert slots[1].region_id == "vignette_1"
        assert slots[2].region_id == "vignette_2"


class TestCopyMarkers:
    def test_description_has_copy_markers(self) -> None:
        text = "标题带（文案1）；小景1：厨房（文案2：备餐）；小景2（文案3）"
        assert description_has_copy_markers(text, 3) is True
        assert description_has_copy_markers(text, 4) is False

    def test_format_brief(self) -> None:
        template = get_template("product_purpose_banner")
        slots = build_copy_slots("product_purpose", template.fields, panel_prefix="小景")
        brief = format_copy_slots_brief(slots)
        assert "文案1→" in brief
        assert "小景1" in brief


class TestFormatUserCopySectionPlacement:
    def test_numbered_placement_lines(self) -> None:
        fields = [
            TemplateField(key="headline", label="主标题", type="text"),
            TemplateField(key="use_cases", label="用途场景标签", type="list"),
        ]
        rules = {
            "canvas": {"orientation": "landscape"},
            "regions": [
                {
                    "id": "header_1",
                    "role": "text",
                    "content_type": "text_header",
                    "bbox": {"x": 5, "y": 2, "w": 90, "h": 10},
                    "z_index": 2,
                },
                {
                    "id": "panel_a",
                    "role": "panel",
                    "content_type": "photo_panel",
                    "bbox": {"x": 5, "y": 20, "w": 40, "h": 40},
                    "z_index": 1,
                    "text_style": "overlay_plain",
                },
                {
                    "id": "panel_b",
                    "role": "panel",
                    "content_type": "photo_panel",
                    "bbox": {"x": 55, "y": 20, "w": 40, "h": 40},
                    "z_index": 1,
                    "text_style": "overlay_plain",
                },
            ],
        }
        inputs = {
            "headline": "Ready for Every Sip",
            "use_cases": ["Kitchen Prep", "Commute", "Desk", "Gym"],
        }
        block = format_user_copy_section(
            inputs,
            fields,
            image_type="product_purpose",
            layout_rules=rules,
        )
        assert COPY_SECTION_HEADER in block
        assert '文案1 [主标题 → header_1]: "Ready for Every Sip"' in block
        assert "文案2" in block and "Kitchen Prep" in block
        assert COPY_PLACEMENT_MARKER in block
        # Must not be the old comma-joined list-only form without numbers
        assert '- 用途场景标签: "Kitchen Prep"' not in block

    def test_region_grid_assigned_copy(self) -> None:
        fields = [
            TemplateField(key="headline", label="主标题", type="text"),
        ]
        rules = {
            "canvas": {"orientation": "landscape"},
            "regions": [
                {
                    "id": "header_1",
                    "role": "text",
                    "content_type": "text_header",
                    "bbox": {"x": 5, "y": 2, "w": 90, "h": 10},
                    "z_index": 2,
                },
                {
                    "id": "product_1",
                    "role": "product",
                    "content_type": "photo_panel",
                    "bbox": {"x": 30, "y": 30, "w": 40, "h": 40},
                    "z_index": 1,
                },
            ],
        }
        slots = build_copy_slots("usage_scenario", fields, rules)
        assignments = build_region_copy_assignments(
            slots, {"headline": "Stay Hydrated"}
        )
        assert "header_1" in assignments
        grid = render_regions_to_layout_en(rules, copy_assignments=assignments)
        assert 'assigned_copy=文案1: "Stay Hydrated"' in grid

    def test_value_for_slot_list(self) -> None:
        template = get_template("product_purpose_banner")
        slots = build_copy_slots("product_purpose", template.fields, panel_prefix="小景")
        use = slots[2]
        assert value_for_slot({"use_cases": ["A", "B", "C", "D"]}, use) == "A"

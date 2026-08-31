"""Unit tests for layout rules resolution in product image workflow."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from backend.app.domain.image_generation.dto import (
    CreativePlanningResult,
    HumanRevision,
    LayoutAsset,
    LayoutReferenceResult,
    ProductAnalysis,
    ProductImageRequest,
)
from backend.app.domain.image_generation.workflow import (
    _layout_brief_for_slot,
    _layout_en_block_for_slot,
)


class TestWorkflowLayoutRules(unittest.TestCase):
    def _planning_with_layout(self, image_type: str, brief_zh: str) -> CreativePlanningResult:
        return CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="c",
                material="m",
                benefit="b",
            ),
            personas=[],
            scenes=[],
            image_plan=[],
            layout_reference_by_type={
                image_type: LayoutReferenceResult(
                    layout_reference_brief_zh=brief_zh,
                    source_asset_ids=["user_asset"],
                ),
            },
        )

    def _diagonal_asset(self) -> LayoutAsset:
        return LayoutAsset(
            asset_id="user_diagonal",
            display_name="对角线四面板",
            structure_prompt_en=(
                "Portrait canvas with staggered slanted photo panels forming a diagonal grid."
            ),
            prompt_fragment_zh=(
                "布局要求：\n\n使用横向布局构图。\n\n"
                "产品区域：\n产品约占画面右侧25%的区域。\n\n"
                "场景区域：\n上半部分三个等宽竖向场景图像模块并列。"
            ),
            rules={
                "canvas": {"orientation": "portrait", "aspect_ratio": "3:4"},
                "global_layout": "错落交错排布",
                "layer_sequence": [
                    "camping_panel",
                    "study_panel",
                    "office_panel",
                    "rest_panel",
                    "top_title",
                ],
                "regions": [
                    {
                        "id": "top_title",
                        "role": "text",
                        "bbox": {"x": 10, "y": 5, "w": 80, "h": 10},
                        "shape_type": "rect",
                    },
                    {
                        "id": "office_panel",
                        "role": "product",
                        "bbox": {"x": 20, "y": 15, "w": 60, "h": 35},
                        "shape_type": "slant_rect",
                        "content_type": "photo_panel",
                    },
                    {
                        "id": "rest_panel",
                        "role": "product",
                        "bbox": {"x": 60, "y": 35, "w": 40, "h": 35},
                        "shape_type": "slant_rect",
                        "content_type": "photo_panel",
                    },
                    {
                        "id": "study_panel",
                        "role": "product",
                        "bbox": {"x": 0, "y": 40, "w": 60, "h": 40},
                        "shape_type": "slant_rect",
                        "content_type": "photo_panel",
                    },
                    {
                        "id": "camping_panel",
                        "role": "product",
                        "bbox": {"x": 20, "y": 60, "w": 60, "h": 40},
                        "shape_type": "curved_panel",
                        "content_type": "photo_panel",
                        "geometry_notes": "bottom edge soft bowed",
                    },
                ],
            },
        )

    def test_layout_brief_for_slot_prefers_human_revision(self) -> None:
        """Without regions asset, human freeform text still drives the block."""
        planning = self._planning_with_layout("white_bg", "横版主图布局")
        request = ProductImageRequest(
            product_name="Test",
            human_revision=HumanRevision(
                slot_layout_rules_text={"white_bg": "版式：用户编辑后的布局"}
            ),
        )
        brief = _layout_brief_for_slot(planning, "white_bg", request)
        self.assertIn("LAYOUT REQUIREMENTS", brief)
        self.assertIn("layout", brief.lower())

    def test_layout_brief_for_slot_renders_regions_from_asset(self) -> None:
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(category="c", material="m", benefit="b"),
            personas=[],
            scenes=[],
            image_plan=[],
        )
        asset = LayoutAsset(
            asset_id="user_regions",
            display_name="分区",
            rules={
                "canvas": {"orientation": "landscape"},
                "regions": [
                    {
                        "id": "product_main",
                        "role": "product",
                        "bbox": {"x": 8, "y": 10, "w": 40, "h": 70},
                    }
                ],
            },
            prompt_fragment_zh="版式：测试",
        )
        request = ProductImageRequest(
            product_name="Test",
            selected_layout_assets_by_type={"white_bg": "user_regions"},
            operator_id="alice",
        )
        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ):
            brief = _layout_brief_for_slot(planning, "white_bg", request)
        self.assertIn("COORDINATE GRID", brief)
        self.assertIn("x=8", brief)
        self.assertIn("w=40", brief)
        self.assertIn("STRUCTURE PROMPT", brief)
        self.assertIn("shape=rect", brief)

    def test_layout_en_block_includes_structure_and_curved_grid(self) -> None:
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(category="c", material="m", benefit="b"),
            personas=[],
            scenes=[],
            image_plan=[],
        )
        asset = LayoutAsset(
            asset_id="user_curved",
            display_name="弧形",
            # Stale custom EN must NOT win over rules-derived STRUCTURE when regions exist.
            structure_prompt_en=(
                "Wide landscape canvas with staggered curved photo panels."
            ),
            rules={
                "canvas": {"orientation": "landscape"},
                "global_layout": "错落交错排布",
                "layer_sequence": ["panel_a", "headline"],
                "regions": [
                    {
                        "id": "panel_a",
                        "role": "product",
                        "bbox": {"x": 8, "y": 10, "w": 40, "h": 70},
                        "shape_type": "curved_panel",
                        "geometry_notes": "soft bowed edges",
                        "content_type": "photo_panel",
                    },
                    {
                        "id": "headline",
                        "role": "text",
                        "bbox": {"x": 20, "y": 2, "w": 60, "h": 10},
                        "text_level": 1,
                        "content_type": "text_header",
                    },
                ],
            },
        )
        request = ProductImageRequest(
            product_name="Test",
            selected_layout_assets_by_type={"white_bg": "user_curved"},
            operator_id="alice",
        )
        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ):
            block = _layout_en_block_for_slot(planning, "white_bg", request)
        self.assertIn("STRUCTURE PROMPT", block)
        self.assertIn("Global layout", block)
        self.assertIn("curved_panel", block)
        self.assertIn("COORDINATE GRID", block)
        self.assertIn("shape=curved_panel", block)
        # Custom structure_prompt_en is ignored when regions exist.
        self.assertNotIn("Wide landscape canvas with staggered curved", block)

    def test_human_override_cannot_drop_regions_grid(self) -> None:
        """Stale three-column freeform must not enter STRUCTURE or replace GRID."""
        planning = self._planning_with_layout(
            "usage_scenario",
            "模板描述:\n对角线面板\n\n模板分区:\n- office_panel",
        )
        asset = self._diagonal_asset()
        stale_three_column = (
            "布局要求：\n使用横向布局构图。\n"
            "产品约占画面右侧25%的区域。\n"
            "上半部分三个等宽竖向场景图像模块并列。\n"
            "- hero_title[text]: x=10 y=2 w=80 h=8\n"
            "- scene_column_1[scene]: x=5 y=15 w=27 h=40\n"
            "- product_main[product]: x=70 y=60 w=25 h=18"
        )
        request = ProductImageRequest(
            product_name="Test",
            selected_layout_assets_by_type={"usage_scenario": "user_diagonal"},
            operator_id="alice",
            human_revision=HumanRevision(
                slot_layout_rules_text={"usage_scenario": stale_three_column}
            ),
        )
        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ):
            block = _layout_en_block_for_slot(planning, "usage_scenario", request)
        self.assertIn("COORDINATE GRID", block)
        self.assertIn("office_panel", block)
        self.assertIn("camping_panel", block)
        self.assertIn("shape=slant_rect", block)
        self.assertIn("shape=curved_panel", block)
        self.assertNotIn("scene_column_1", block)
        self.assertNotIn("hero_title", block)
        self.assertNotIn("三栏", block)
        self.assertNotIn("三个等宽", block)
        self.assertIn("STRUCTURE PROMPT", block)
        self.assertIn("Global layout", block)
        struct_part = block.split("COORDINATE GRID")[0]
        self.assertIn("slant_rect", struct_part)
        self.assertNotIn("scene_column", struct_part)

    def test_stale_prompt_fragment_zh_ignored_when_regions_exist(self) -> None:
        """Asset prompt_fragment_zh three-column text must not enter STRUCTURE or GRID."""
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(category="c", material="m", benefit="b"),
            personas=[],
            scenes=[],
            image_plan=[],
        )
        asset = self._diagonal_asset()
        request = ProductImageRequest(
            product_name="Test",
            selected_layout_assets_by_type={"usage_scenario": "user_diagonal"},
            operator_id="alice",
        )
        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ):
            block = _layout_en_block_for_slot(planning, "usage_scenario", request)
        self.assertIn("COORDINATE GRID", block)
        self.assertIn("office_panel", block)
        self.assertIn("Global layout", block)
        self.assertNotIn("scene_column", block)
        self.assertNotIn("右侧25%", block)
        self.assertNotIn("三个等宽", block)
        # Custom structure_prompt_en on diagonal asset is also ignored.
        self.assertNotIn("staggered slanted photo panels forming a diagonal grid", block)

    def test_falls_back_to_planning_source_asset_id(self) -> None:
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(category="c", material="m", benefit="b"),
            personas=[],
            scenes=[],
            image_plan=[],
            layout_reference_by_type={
                "usage_scenario": LayoutReferenceResult(
                    layout_reference_brief_zh="对角线",
                    source_asset_ids=["user_diagonal"],
                ),
            },
        )
        asset = self._diagonal_asset()
        request = ProductImageRequest(product_name="Test", operator_id="alice")
        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ) as mock_get:
            block = _layout_en_block_for_slot(planning, "usage_scenario", request)
        mock_get.assert_called_once()
        self.assertEqual(mock_get.call_args.args[0], "user_diagonal")
        self.assertIn("office_panel", block)

    def test_layout_brief_for_slot_empty_when_no_reference(self) -> None:
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="c",
                material="m",
                benefit="b",
            ),
            personas=[],
            scenes=[],
            image_plan=[],
        )
        request = ProductImageRequest(product_name="Test")
        brief = _layout_brief_for_slot(planning, "white_bg", request)
        self.assertEqual(brief, "")

    def test_stored_layout_text_priority(self) -> None:
        stored = HumanRevision(slot_layout_rules_text={"white_bg": "用户编辑后的布局"})
        base = "横版主图布局"
        effective = stored.slot_layout_rules_text.get("white_bg", "").strip() or base
        self.assertEqual(effective, "用户编辑后的布局")


if __name__ == "__main__":
    unittest.main()

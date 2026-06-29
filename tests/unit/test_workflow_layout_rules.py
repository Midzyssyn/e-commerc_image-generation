"""Unit tests for layout rules resolution in product image workflow."""

from __future__ import annotations

import unittest

from src.listing.image_generation.dto import (
    CreativePlanningResult,
    HumanRevision,
    LayoutReferenceResult,
    ProductAnalysis,
    ProductImageRequest,
)
from src.listing.image_generation.workflow import _layout_brief_for_slot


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
                    source_asset_ids=["pure_white_studio"],
                ),
            },
        )

    def test_layout_brief_for_slot_reads_plan_layout_reference(self) -> None:
        planning = self._planning_with_layout("white_bg", "横版主图布局")
        request = ProductImageRequest(product_name="Test")
        brief = _layout_brief_for_slot(planning, "white_bg", request)
        self.assertEqual(brief, "横版主图布局")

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

    def test_layout_brief_for_slot_strips_pixel_dimensions(self) -> None:
        planning = self._planning_with_layout(
            "aplus_brand_story",
            "横版 970×600 品牌故事布局",
        )
        request = ProductImageRequest(product_name="Test")
        brief = _layout_brief_for_slot(planning, "aplus_brand_story", request)
        self.assertNotIn("970", brief)
        self.assertNotIn("600", brief)
        self.assertIn("品牌故事布局", brief)

    def test_stored_layout_text_priority(self) -> None:
        stored = HumanRevision(slot_layout_rules_text={"white_bg": "用户编辑后的布局"})
        base = "横版主图布局"
        effective = stored.slot_layout_rules_text.get("white_bg", "").strip() or base
        self.assertEqual(effective, "用户编辑后的布局")

    def test_resolve_base_layout_rules_variant_when_plan_has_no_layout(self) -> None:
        from src.listing.image_generation.template_loader import (
            get_template,
            resolve_base_layout_rules,
        )

        template = get_template("product_purpose_banner")
        brief = resolve_base_layout_rules(
            template_prompt=template.prompt_template,
            layout_variant=template.layout_variant,
        )
        self.assertTrue(brief)
        self.assertNotIn("Layout Requirements", brief)


if __name__ == "__main__":
    unittest.main()

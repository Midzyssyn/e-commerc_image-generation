"""Unit tests for deterministic layout prompt rendering."""

from __future__ import annotations

import unittest

from src.listing.image_generation.layout_composer import compose_layout_from_variant
from src.listing.image_generation.layout_dsl_loader import get_layout_asset
from src.listing.image_generation.layout_prompt_renderer import (
    LAYOUT_SECTION_HEADER,
    append_layout_rule_to_prompt,
    render_layout_brief_to_en,
)


class TestRenderLayoutBriefToEn(unittest.TestCase):
    def test_product_left_30_percent(self) -> None:
        brief = "产品区：\n商品放左30%"
        result = render_layout_brief_to_en(brief)
        self.assertIn(LAYOUT_SECTION_HEADER, result)
        self.assertIn("30%", result)
        self.assertIn("left side", result)

    def test_builtin_variant_uses_english_prompt_fragment(self) -> None:
        asset = get_layout_asset("purpose_benefit_focus")
        composed = compose_layout_from_variant("purpose_benefit_focus")
        brief_zh = composed.layout_reference_brief_zh
        result = render_layout_brief_to_en(brief_zh, layout_variant="purpose_benefit_focus")
        self.assertTrue(result.startswith("Layout Requirements"))
        self.assertIn("multi-use", result.lower())
        self.assertIn("usage action", result.lower())
        self.assertIn("TEXT READABILITY", result)
        self.assertTrue(result.startswith(asset.prompt_fragment.strip()))

    def test_fallback_preserves_unmatched_line(self) -> None:
        brief = "其他说明：\n特殊定制网格排列方式"
        result = render_layout_brief_to_en(brief)
        self.assertIn("[layout] 特殊定制网格排列方式", result)

    def test_empty_brief_returns_empty(self) -> None:
        self.assertEqual(render_layout_brief_to_en(""), "")

    def test_builtin_variant_includes_text_readability(self) -> None:
        composed = compose_layout_from_variant("purpose_benefit_focus")
        result = render_layout_brief_to_en(
            composed.layout_reference_brief_zh,
            layout_variant="purpose_benefit_focus",
        )
        self.assertIn("TEXT READABILITY", result)
        self.assertIn("uncluttered background", result)

    def test_user_zh_text_readability_phrase(self) -> None:
        brief = "文字层级：\n文案后方不得有产品或道具，保证可读性"
        result = render_layout_brief_to_en(brief)
        self.assertIn("TEXT READABILITY", result)
        self.assertIn("uncluttered background", result)


class TestAppendLayoutRuleToPrompt(unittest.TestCase):
    def test_appends_layout_block(self) -> None:
        block = f"{LAYOUT_SECTION_HEADER}\n- Use a horizontal layout composition."
        result = append_layout_rule_to_prompt("Base prompt.", block)
        self.assertIn("Base prompt.", result)
        self.assertIn(LAYOUT_SECTION_HEADER, result)
        self.assertTrue(result.endswith("horizontal layout composition."))

    def test_skips_duplicate_layout_header(self) -> None:
        block = f"{LAYOUT_SECTION_HEADER}\n- Rule one."
        base = f"Base.\n\n{LAYOUT_SECTION_HEADER}\n- Existing."
        result = append_layout_rule_to_prompt(base, block)
        self.assertEqual(result.count(LAYOUT_SECTION_HEADER), 1)

    def test_empty_layout_returns_base(self) -> None:
        self.assertEqual(append_layout_rule_to_prompt("Base.", ""), "Base.")


if __name__ == "__main__":
    unittest.main()

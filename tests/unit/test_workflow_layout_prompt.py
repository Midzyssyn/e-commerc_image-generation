"""Unit tests for layout block appended in workflow final prompt assembly."""

from __future__ import annotations

import unittest

from backend.app.domain.image_generation.prompt.human_revision import resolve_final_prompt
from backend.app.domain.image_generation.prompt.dimension_annotation_rules import (
    DIMENSION_LOCK_HEADER,
    append_dimension_annotation_lock_to_prompt,
)
from backend.app.domain.image_generation.layout.layout_prompt_renderer import (
    LAYOUT_SECTION_HEADER,
    append_layout_rule_to_prompt,
    render_layout_brief_to_en,
)
from backend.app.domain.image_generation.template.template_loader import resolve_base_layout_rules
from backend.app.domain.image_generation.template.template_loader import get_template


class TestWorkflowLayoutPromptAssembly(unittest.TestCase):
    def test_final_prompt_includes_layout_block_after_revision(self) -> None:
        template = get_template("product_purpose_banner")
        layout_brief_zh = resolve_base_layout_rules(
            template_prompt=template.prompt_template,
            layout_variant=template.layout_variant,
        )
        layout_en = render_layout_brief_to_en(
            layout_brief_zh,
            layout_variant=template.layout_variant,
        )
        ai_prompt = "CRITICAL PRODUCT FIDELITY: lock.\n\nSCENE & COMPOSITION: lifestyle mood."
        merged = resolve_final_prompt(ai_prompt)
        final = append_layout_rule_to_prompt(merged, layout_en)
        self.assertIn("Layout Requirements", final)
        self.assertIn("multi-use", final.lower())
        self.assertIn("never pure white", final.lower())
        self.assertIn("usage action", final.lower())

    def test_stored_user_layout_renders_to_en(self) -> None:
        user_zh = "产品区：\n商品放左30%"
        layout_en = render_layout_brief_to_en(user_zh)
        final = append_layout_rule_to_prompt("AI body.", layout_en)
        self.assertIn("left side", final)
        self.assertIn("30%", final)

    def test_product_dimensions_final_prompt_includes_dimension_lock(self) -> None:
        from backend.app.domain.image_generation.template.template_copy import append_copy_rule_to_prompt

        template = get_template("product_dimensions_banner")
        inputs = {
            "dimension_labels": ["Height: 8 in", "Width: 3 in"],
            "unit": "inches",
        }
        ai_prompt = "CRITICAL PRODUCT FIDELITY: lock.\n\nSCENE & COMPOSITION: infographic."
        with_copy = append_copy_rule_to_prompt(ai_prompt, inputs, template.fields)
        final = append_dimension_annotation_lock_to_prompt(
            with_copy, "product_dimensions", inputs
        )
        self.assertIn(DIMENSION_LOCK_HEADER, final)
        self.assertIn("Do NOT swap axis placement", final)


if __name__ == "__main__":
    unittest.main()

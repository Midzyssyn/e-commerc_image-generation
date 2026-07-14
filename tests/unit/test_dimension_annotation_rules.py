"""Unit tests for product_dimensions dimension annotation lock rules."""

from __future__ import annotations

import unittest

from src.listing.image_generation.dimension_annotation_rules import (
    DIMENSION_LOCK_HEADER,
    append_dimension_annotation_lock_to_prompt,
    classify_dimension_axis,
    dimension_annotation_lock_prompt,
    parse_dimension_labels,
)


class TestDimensionAxisClassification(unittest.TestCase):
    def test_classify_vertical_height(self) -> None:
        self.assertEqual(classify_dimension_axis("Height: 8 in"), "vertical")
        self.assertEqual(classify_dimension_axis("高度：20cm"), "vertical")

    def test_classify_horizontal_width_depth(self) -> None:
        self.assertEqual(classify_dimension_axis("Width: 3 in"), "horizontal")
        self.assertEqual(classify_dimension_axis("深度：5cm"), "horizontal")
        self.assertEqual(classify_dimension_axis("长度 30cm"), "horizontal")

    def test_classify_diameter(self) -> None:
        self.assertEqual(classify_dimension_axis("Diameter: 3 in"), "diameter")
        self.assertEqual(classify_dimension_axis("直径 8cm"), "diameter")

    def test_classify_callout_capacity_weight(self) -> None:
        self.assertEqual(classify_dimension_axis("Capacity: 16 oz"), "callout")
        self.assertEqual(classify_dimension_axis("重量：500g"), "callout")

    def test_unknown_falls_back_to_callout_in_parse(self) -> None:
        parsed = parse_dimension_labels(["8 inches"])
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].axis, "callout")


class TestDimensionLabelDedup(unittest.TestCase):
    def test_dedupe_identical_labels(self) -> None:
        parsed = parse_dimension_labels(
            ["Height: 8 in", "Height: 8 in", "Width: 3 in"]
        )
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].text, "Height: 8 in")
        self.assertEqual(parsed[1].text, "Width: 3 in")


class TestDimensionLockPrompt(unittest.TestCase):
    def test_lock_prompt_includes_axis_binding_and_uniqueness(self) -> None:
        block = dimension_annotation_lock_prompt(
            {
                "dimension_labels": [
                    "Height: 8 in",
                    "Width: 3 in",
                    "Capacity: 16 oz",
                ],
                "unit": "inches",
                "reference_object": "Smartphone for scale",
            }
        )
        self.assertIn(DIMENSION_LOCK_HEADER, block)
        self.assertIn("exactly once", block.lower())
        self.assertIn("VERTICAL", block)
        self.assertIn("HORIZONTAL", block)
        self.assertIn("callout", block.lower())
        self.assertIn("Do NOT swap axis placement", block)
        self.assertIn("Height: 8 in", block)
        self.assertIn("Width: 3 in", block)
        self.assertIn("Smartphone for scale", block)

    def test_empty_dimension_labels_returns_empty(self) -> None:
        self.assertEqual(dimension_annotation_lock_prompt({"dimension_labels": []}), "")
        self.assertEqual(dimension_annotation_lock_prompt({}), "")

    def test_unit_legend_when_labels_embed_units(self) -> None:
        block = dimension_annotation_lock_prompt(
            {
                "dimension_labels": ["Height: 8 in", "Width: 3 in"],
                "unit": "inches",
            }
        )
        self.assertIn("for reference only", block)
        self.assertNotIn("may appear once in a small legend", block)


class TestAppendDimensionLock(unittest.TestCase):
    def test_append_only_for_product_dimensions(self) -> None:
        base = "SCENE body"
        inputs = {"dimension_labels": ["Height: 8 in", "Width: 3 in"]}
        other = append_dimension_annotation_lock_to_prompt(base, "white_bg", inputs)
        self.assertEqual(other, base)
        locked = append_dimension_annotation_lock_to_prompt(
            base, "product_dimensions", inputs
        )
        self.assertIn(DIMENSION_LOCK_HEADER, locked)
        self.assertTrue(locked.startswith("SCENE body"))

    def test_append_skips_when_no_labels(self) -> None:
        base = "SCENE body"
        result = append_dimension_annotation_lock_to_prompt(
            base, "product_dimensions", {"unit": "in"}
        )
        self.assertEqual(result, base)

    def test_append_idempotent_when_header_present(self) -> None:
        base = f"Prompt\n\n{DIMENSION_LOCK_HEADER}\n- existing"
        inputs = {"dimension_labels": ["Height: 8 in"]}
        result = append_dimension_annotation_lock_to_prompt(
            base, "product_dimensions", inputs
        )
        self.assertEqual(result, base)


class TestWorkflowPromptIntegration(unittest.TestCase):
    def test_final_prompt_chain_includes_dimension_lock(self) -> None:
        from src.listing.image_generation.template_copy import append_copy_rule_to_prompt
        from src.listing.image_generation.template_loader import get_template

        template = get_template("product_dimensions_banner")
        inputs = {
            "dimension_labels": ["Height: 8 in", "Width: 3 in"],
            "unit": "inches",
            "reference_object": "Coin for scale",
        }
        ai_prompt = "CRITICAL PRODUCT FIDELITY: lock.\n\nSCENE & COMPOSITION: clean studio."
        with_copy = append_copy_rule_to_prompt(ai_prompt, inputs, template.fields)
        final = append_dimension_annotation_lock_to_prompt(
            with_copy, "product_dimensions", inputs
        )
        self.assertIn(DIMENSION_LOCK_HEADER, final)
        self.assertIn("VERTICAL", final)
        self.assertIn("HORIZONTAL", final)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for human revision prompt merging."""

from __future__ import annotations

import unittest

from backend.app.domain.image_generation.dto import HumanRevision
from backend.app.domain.image_generation.prompt.human_revision import (
    REVISION_HEADER,
    append_revision_block,
    merge_slot_and_variant_notes,
    resolve_final_prompt,
)


class TestHumanRevisionMerge(unittest.TestCase):
    def test_merge_slot_and_variant_notes(self) -> None:
        merged = merge_slot_and_variant_notes("slot note", "variant note")
        self.assertIn("slot note", merged)
        self.assertIn("variant note", merged)

    def test_append_revision_block(self) -> None:
        result = append_revision_block("AI prompt body", "Change background to white")
        self.assertIn("AI prompt body", result)
        self.assertIn(REVISION_HEADER, result)
        self.assertIn("Change background to white", result)

    def test_resolve_final_prompt_full_override(self) -> None:
        result = resolve_final_prompt(
            "AI prompt",
            full_override="Employee full prompt",
        )
        self.assertEqual(result, "Employee full prompt")

    def test_resolve_final_prompt_full_override_with_notes(self) -> None:
        result = resolve_final_prompt(
            "AI prompt",
            variant_notes="warmer lighting",
            full_override="Employee full prompt",
        )
        self.assertIn("Employee full prompt", result)
        self.assertIn(REVISION_HEADER, result)
        self.assertIn("warmer lighting", result)

    def test_human_revision_active_for_variant(self) -> None:
        from backend.app.domain.image_generation.prompt.human_revision import human_revision_active_for_variant

        revision = HumanRevision(
            variant_revision_notes={"white_bg": {0: "warmer"}},
        )
        self.assertTrue(human_revision_active_for_variant(revision, "white_bg", 0))
        self.assertFalse(human_revision_active_for_variant(revision, "white_bg", 1))

    def test_resolve_final_prompt_append_notes(self) -> None:
        result = resolve_final_prompt(
            "AI prompt",
            slot_notes="white background",
            variant_notes="warmer lighting",
        )
        self.assertIn("AI prompt", result)
        self.assertIn(REVISION_HEADER, result)
        self.assertIn("white background", result)
        self.assertIn("warmer lighting", result)

    def test_human_revision_round_trip(self) -> None:
        revision = HumanRevision(
            slot_revision_notes={"white_bg": "pure white bg"},
            slot_layout_rules_text={"white_bg": "左产品右文案网格布局"},
            variant_revision_notes={"white_bg": {0: "45 degree angle"}},
            prompt_overrides={"white_bg": {1: "Full custom prompt"}},
            prompt_zh_overrides={"white_bg": {0: "中文 Prompt 编辑"}},
            variant_iteration_base={"white_bg": {0: "/tmp/generated.png"}},
        )
        restored = HumanRevision.from_dict(revision.to_dict())
        self.assertEqual(restored.slot_revision_notes["white_bg"], "pure white bg")
        self.assertEqual(restored.slot_layout_rules_text["white_bg"], "左产品右文案网格布局")
        self.assertEqual(restored.variant_revision_notes["white_bg"][0], "45 degree angle")
        self.assertEqual(restored.prompt_overrides["white_bg"][1], "Full custom prompt")
        self.assertEqual(restored.prompt_zh_overrides["white_bg"][0], "中文 Prompt 编辑")
        self.assertEqual(restored.variant_iteration_base["white_bg"][0], "/tmp/generated.png")


if __name__ == "__main__":
    unittest.main()

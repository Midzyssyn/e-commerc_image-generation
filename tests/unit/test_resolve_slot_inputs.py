"""Unit tests for resolve_slot_inputs."""

from __future__ import annotations

from backend.app.domain.image_generation.template.dynamic_form import resolve_slot_inputs
from backend.app.domain.image_generation.dto import TemplateField


class TestResolveSlotInputs:
    def test_empty_dict_does_not_fallback_to_defaults_only(self) -> None:
        fields = [
            TemplateField(key="title", label="Title", type="text"),
        ]
        result = resolve_slot_inputs("product_purpose", {"product_purpose": {}}, fields)
        assert "title" in result
        assert result["title"] == ""

    def test_merges_user_values_over_defaults(self) -> None:
        fields = [
            TemplateField(key="title", label="Title", type="text"),
            TemplateField(key="selling_points", label="Points", type="list"),
        ]
        result = resolve_slot_inputs(
            "product_purpose",
            {
                "product_purpose": {
                    "title": "A Gift Full of Love",
                    "selling_points": "Love, Gratitude",
                }
            },
            fields,
        )
        assert result["title"] == "A Gift Full of Love"
        assert result["selling_points"] == ["Love", "Gratitude"]

    def test_missing_slot_uses_defaults(self) -> None:
        fields = [TemplateField(key="title", label="Title", type="text", required=True)]
        result = resolve_slot_inputs("white_bg", {}, fields)
        assert result["title"] == ""

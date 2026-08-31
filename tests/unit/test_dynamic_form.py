"""Unit tests for dynamic_form."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.template.dynamic_form import default_inputs, validate_inputs
from backend.app.domain.image_generation.dto import TemplateField


class TestDynamicForm:
    def test_default_inputs_for_field_types(self) -> None:
        fields = [
            TemplateField(key="title", label="Title", type="text", required=True),
            TemplateField(key="holiday", label="Holiday", type="select", options=["Christmas"]),
            TemplateField(key="points", label="Points", type="list"),
        ]
        defaults = default_inputs(fields)
        assert defaults["title"] == ""
        assert defaults["holiday"] == "Christmas"
        assert defaults["points"] == []

    def test_validate_inputs_parses_list_from_string(self) -> None:
        fields = [
            TemplateField(key="title", label="Title", type="text", required=True),
            TemplateField(key="points", label="Points", type="list"),
        ]
        result = validate_inputs(fields, {"title": "Hello", "points": "A, B, C"})
        assert result["title"] == "Hello"
        assert result["points"] == ["A", "B", "C"]

    def test_validate_inputs_raises_for_missing_required(self) -> None:
        fields = [TemplateField(key="title", label="Title", type="text", required=True)]
        with pytest.raises(ValueError, match="必填"):
            validate_inputs(fields, {"title": ""})

    def test_validate_inputs_raises_for_invalid_select(self) -> None:
        fields = [
            TemplateField(
                key="holiday",
                label="Holiday",
                type="select",
                options=["Christmas"],
            )
        ]
        with pytest.raises(ValueError, match="可选项"):
            validate_inputs(fields, {"holiday": "Easter"})

    def test_validate_inputs_allows_empty_when_not_strict(self) -> None:
        fields = [TemplateField(key="title", label="Title", type="text", required=True)]
        result = validate_inputs(fields, {"title": ""}, strict=False)
        assert result["title"] == ""

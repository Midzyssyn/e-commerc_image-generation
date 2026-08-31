"""Unit tests for LLM JSON extraction helpers."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.utils.json_utils import extract_json_object


class TestExtractJsonObject:
    def test_parses_normal_json(self) -> None:
        result = extract_json_object('{"title": "主图", "subtitle": "舒适", "prompt": "hello world"}')
        assert result["title"] == "主图"
        assert result["prompt"] == "hello world"

    def test_parses_json_with_literal_newlines_in_prompt(self) -> None:
        raw = """{
  "title": "主图",
  "subtitle": "舒适支撑",
  "prompt": "CRITICAL PRODUCT FIDELITY: same product.
SCENE: modern office.
LIGHTING: soft daylight."
}"""
        result = extract_json_object(raw)
        assert result["title"] == "主图"
        assert "CRITICAL PRODUCT FIDELITY" in result["prompt"]
        assert "modern office" in result["prompt"]

    def test_parses_markdown_fenced_json(self) -> None:
        raw = """```json
{
  "title": "细节图",
  "subtitle": "匠心工艺",
  "prompt": "Paragraph one.\\nParagraph two with enough words to simulate a long prompt field."
}
```"""
        result = extract_json_object(raw)
        assert result["title"] == "细节图"

    def test_fallback_extracts_multiline_prompt_when_strict_parse_fails(self) -> None:
        raw = """{
  "title": "使用场景",
  "subtitle": "多场景适用",
  "prompt": "Line one
Line two
Line three"
}"""
        result = extract_json_object(raw)
        assert "Line one" in result["prompt"]
        assert "Line three" in result["prompt"]

    def test_raises_on_empty_input(self) -> None:
        with pytest.raises(ValueError, match="为空"):
            extract_json_object("")

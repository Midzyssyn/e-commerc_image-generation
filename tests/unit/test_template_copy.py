"""Unit tests for template_copy."""

from __future__ import annotations

from src.listing.image_generation.dto import TemplateField
from src.listing.image_generation.template_copy import (
    COPY_SECTION_HEADER,
    NO_COPY_MARKER,
    NO_COPY_SECTION_HEADER,
    append_copy_rule_to_prompt,
    build_copy_section,
    format_no_copy_section,
    format_user_copy_section,
    has_user_copy,
    merge_copy_into_prompt,
)


class TestHasUserCopy:
    def test_true_when_any_field_filled(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        assert has_user_copy({"headline": "Hello"}, fields) is True

    def test_false_when_all_empty(self) -> None:
        fields = [
            TemplateField(key="headline", label="Headline", type="text"),
            TemplateField(key="key_benefit", label="Benefit", type="text"),
        ]
        assert has_user_copy({"headline": "", "key_benefit": ""}, fields) is False


class TestBuildCopySection:
    def test_returns_prohibition_when_empty(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        block = build_copy_section({"headline": ""}, fields)
        assert NO_COPY_MARKER in block
        assert NO_COPY_SECTION_HEADER in block

    def test_returns_positive_when_filled(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        block = build_copy_section({"headline": "Stay Warm"}, fields)
        assert '"Stay Warm"' in block
        assert NO_COPY_MARKER not in block


class TestFormatNoCopySection:
    def test_contains_photography_only_and_ui_prohibition(self) -> None:
        block = format_no_copy_section()
        assert "clean product/scene photography ONLY" in block
        assert "infographic UI overlays" in block
        assert "completely blank" not in block
        assert "may appear WITHOUT captions" not in block


class TestFormatUserCopySection:
    def test_formats_text_select_and_list_fields(self) -> None:
        fields = [
            TemplateField(key="title", label="Main Title", type="text"),
            TemplateField(key="holiday", label="Holiday", type="select"),
            TemplateField(key="selling_points", label="Selling Points", type="list"),
        ]
        block = format_user_copy_section(
            {
                "title": "A Gift Full of Love",
                "holiday": "Father's Day",
                "selling_points": ["Love", "Gratitude"],
            },
            fields,
        )
        assert COPY_SECTION_HEADER in block
        assert 'Main Title: "A Gift Full of Love"' in block
        assert 'Holiday: "Father\'s Day"' in block
        assert '"Love"' in block
        assert '"Gratitude"' in block
        assert "uncluttered background" in block

    def test_skips_empty_values(self) -> None:
        fields = [TemplateField(key="title", label="Main Title", type="text")]
        assert format_user_copy_section({"title": ""}, fields) == ""


class TestMergeCopyIntoPrompt:
    def test_appends_when_copy_missing(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        inputs = {"headline": "Stay Warm All Day"}
        block = format_user_copy_section(inputs, fields)
        prompt = "CRITICAL PRODUCT FIDELITY: lock\n\nSCENE & COMPOSITION: scene"
        merged = merge_copy_into_prompt(prompt, block, inputs, fields)
        assert "Stay Warm All Day" in merged
        assert COPY_SECTION_HEADER in merged

    def test_does_not_duplicate_existing_copy(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        inputs = {"headline": "Stay Warm All Day"}
        block = format_user_copy_section(inputs, fields)
        prompt = "SCENE & COMPOSITION\nHeadline: Stay Warm All Day"
        merged = merge_copy_into_prompt(prompt, block, inputs, fields)
        assert merged.count("Stay Warm All Day") == 1

    def test_does_not_duplicate_no_copy_marker(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        inputs = {"headline": ""}
        block = build_copy_section(inputs, fields)
        prompt = f"SCENE\n{NO_COPY_MARKER}"
        merged = merge_copy_into_prompt(prompt, block, inputs, fields)
        assert merged.count(NO_COPY_MARKER) == 1


class TestAppendCopyRuleToPrompt:
    def test_appends_no_copy_block_at_end(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        result = append_copy_rule_to_prompt("Base prompt.", {"headline": ""}, fields)
        assert NO_COPY_MARKER in result
        assert result.endswith("or product label text.")

    def test_skips_duplicate_no_copy(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        base = f"Base.\n\n{format_no_copy_section()}"
        result = append_copy_rule_to_prompt(base, {"headline": ""}, fields)
        assert result.count(NO_COPY_MARKER) == 1

    def test_appends_user_copy_when_present(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        result = append_copy_rule_to_prompt(
            "Base prompt.",
            {"headline": "Premium Quality"},
            fields,
        )
        assert "Premium Quality" in result

    def test_appends_language_lock_when_language_provided(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        result = append_copy_rule_to_prompt(
            "Base prompt.",
            {"headline": "Premium Quality"},
            fields,
            on_image_copy_language="English",
        )
        assert "TEXT LANGUAGE LOCK (CRITICAL):" in result
        assert "MUST be in English only" in result

    def test_adds_language_lock_when_copy_already_present(self) -> None:
        fields = [TemplateField(key="headline", label="Headline", type="text")]
        base = "SCENE\nHeadline: Premium Quality"
        result = append_copy_rule_to_prompt(
            base,
            {"headline": "Premium Quality"},
            fields,
            on_image_copy_language="English",
        )
        assert "TEXT LANGUAGE LOCK (CRITICAL):" in result
        assert "MUST be in English only" in result
        assert result.startswith("SCENE\nHeadline: Premium Quality")

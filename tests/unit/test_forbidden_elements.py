"""Unit tests for forbidden_elements prompt append."""

from __future__ import annotations

from src.listing.image_generation.forbidden_elements import (
    FORBIDDEN_SECTION_HEADER,
    append_forbidden_elements_to_prompt,
    forbidden_elements_prompt,
)


def test_forbidden_elements_prompt_empty() -> None:
    assert forbidden_elements_prompt("") == ""
    assert forbidden_elements_prompt(None) == ""
    assert forbidden_elements_prompt("   ") == ""


def test_forbidden_elements_prompt_splits_items() -> None:
    text = forbidden_elements_prompt("竞品 logo; 水印\n二维码")
    assert FORBIDDEN_SECTION_HEADER in text
    assert "竞品 logo" in text
    assert "水印" in text
    assert "二维码" in text
    assert "MUST NOT appear" in text


def test_append_forbidden_elements_empty_unchanged() -> None:
    base = "BASE PROMPT"
    assert append_forbidden_elements_to_prompt(base, "") == base
    assert append_forbidden_elements_to_prompt(base, None) == base


def test_append_forbidden_elements_adds_header() -> None:
    result = append_forbidden_elements_to_prompt("BASE", "宠物")
    assert result.startswith("BASE")
    assert FORBIDDEN_SECTION_HEADER in result
    assert "宠物" in result

"""Unit tests for operator-facing stage impact hints."""

from __future__ import annotations

import re

import pytest

from src.listing.image_generation.dto import DEFAULT_IMAGE_TYPES
from src.listing.image_generation.mode_registry import APLUS_IMAGE_TYPES
from src.observability.dashboard.pages.image_gen.stage_impact_hints import (
    HINT_BOX_STYLE,
    all_page_hint_texts,
    all_slot_hint_texts,
    contains_english_letters,
    page_section_hint,
    slot_creative_hint,
    slot_overview_hint,
    slot_template_hint,
    _format_hint_html,
)

_OPERATOR_KEYWORDS = ("影响", "不影响", "图上", "版式", "氛围", "产品", "禁止")


def _assert_operator_text(text: str) -> None:
    assert text.strip()
    assert not contains_english_letters(text)
    assert any(keyword in text for keyword in _OPERATOR_KEYWORDS)


@pytest.mark.parametrize("key", list(all_page_hint_texts().keys()))
def test_page_section_hints_are_operator_chinese(key: str) -> None:
    _assert_operator_text(page_section_hint(key))


@pytest.mark.parametrize("image_type", DEFAULT_IMAGE_TYPES)
def test_main_image_slot_creative_hints(image_type: str) -> None:
    _assert_operator_text(slot_creative_hint(image_type))


@pytest.mark.parametrize("image_type", DEFAULT_IMAGE_TYPES)
def test_main_image_slot_template_hints(image_type: str) -> None:
    _assert_operator_text(slot_template_hint(image_type))


@pytest.mark.parametrize("image_type", DEFAULT_IMAGE_TYPES)
def test_main_image_slot_overview_hints(image_type: str) -> None:
    _assert_operator_text(slot_overview_hint(image_type))


@pytest.mark.parametrize("image_type", APLUS_IMAGE_TYPES)
def test_aplus_slot_hints_bundle(image_type: str) -> None:
    bundle = all_slot_hint_texts("aplus")[image_type]
    for text in bundle.values():
        _assert_operator_text(text)


def test_white_bg_creative_mentions_pure_white() -> None:
    text = slot_creative_hint("white_bg")
    assert "纯白" in text


def test_usage_scenario_creative_mentions_composition() -> None:
    text = slot_creative_hint("usage_scenario")
    assert "构图比例" in text


def test_aplus_selling_points_template_mentions_copy_on_image() -> None:
    text = slot_template_hint("aplus_selling_points")
    assert "原样" in text


def test_contains_english_letters_detects_ascii() -> None:
    assert contains_english_letters("影响 LIGHTING")
    assert not contains_english_letters("影响：光线和色调")
    assert not contains_english_letters(re.sub(r"[A-Za-z]", "", "亚马逊主图4张"))


def test_format_hint_html_uses_inline_blue_styles() -> None:
    html_out = _format_hint_html("影响：测试文案。不影响：其他内容。")
    assert "background:#eff6ff" in HINT_BOX_STYLE
    assert 'style="color:#3b82f6;font-weight:700;"' in html_out
    assert html_out.count("影响：") == 2
    assert "不影响：" in html_out
    assert "class=" not in html_out
    assert "@@HINT_LABEL_" not in html_out

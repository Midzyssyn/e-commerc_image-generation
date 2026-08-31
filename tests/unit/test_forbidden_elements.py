"""Unit tests for forbidden_elements prompt append."""

from __future__ import annotations

from backend.app.domain.image_generation.prompt.forbidden_elements import (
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


def test_resolve_forbidden_elements_prefers_analysis() -> None:
    from backend.app.domain.image_generation.dto import (
        CreativePlanningResult,
        ProductAnalysis,
        ProductImageRequest,
    )
    from backend.app.domain.image_generation.workflow import _resolve_forbidden_elements

    planning = CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="杯",
            material="钢",
            benefit="保温",
            forbidden_elements="竞品 logo；水印",
        ),
        personas=[],
        scenes=[],
        image_plan=[],
    )
    request = ProductImageRequest(
        product_name="Mug",
        product_images=["/tmp/a.png"],
        forbidden_elements="旧手工输入",
    )
    assert _resolve_forbidden_elements(planning, request) == "竞品 logo；水印"

    planning_empty = CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="杯",
            material="钢",
            benefit="保温",
            forbidden_elements="",
        ),
        personas=[],
        scenes=[],
        image_plan=[],
    )
    assert _resolve_forbidden_elements(planning_empty, request) == "旧手工输入"

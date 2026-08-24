"""Translate human-editable Chinese layout brief to English for PromptAgent."""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import CreativePlanningResult, LayoutReferenceResult

if TYPE_CHECKING:
    from backend.app.domain.shared.settings import Settings
    from backend.app.domain.shared.llm.base_llm import BaseLLM

_TRANSLATE_SYSTEM = (
    "You translate e-commerce product image layout/composition rules from Chinese to English. "
    "Output only the English layout rules paragraph(s). "
    "Focus on grid, product position/scale, text zones, callouts, and hierarchy. "
    "Do not add lighting, mood, or color palette."
)


def translate_layout_brief_to_en(
    zh_brief: str,
    llm: Optional[BaseLLM] = None,
    settings: Optional[Settings] = None,
) -> str:
    """Translate Chinese layout brief to English for image generation prompts."""
    source = (zh_brief or "").strip()
    if not source:
        return ""

    if llm is None and settings is not None:
        llm = LLMFactory.create(settings)
    if llm is None:
        return source

    response = llm.chat(
        [
            Message(role="system", content=_TRANSLATE_SYSTEM),
            Message(
                role="user",
                content=f"Translate the following layout/composition rules to English:\n\n{source}",
            ),
        ],
        temperature=0.2,
        max_tokens=4096,
    )
    return (response.content or "").strip() or source


def layout_brief_zh_from_planning(planning_result: CreativePlanningResult) -> str:
    layout_ref = planning_result.layout_reference
    if not layout_ref:
        return ""
    zh = (layout_ref.layout_reference_brief_zh or "").strip()
    if zh:
        return zh
    return (layout_ref.layout_reference_brief or "").strip()


def resolve_layout_brief_for_prompt_agent(
    planning_result: CreativePlanningResult,
    llm: Optional[BaseLLM] = None,
    settings: Optional[Settings] = None,
) -> str:
    """English layout rules for PromptAgent; human-edited Chinese takes priority."""
    layout_ref = planning_result.layout_reference
    if not layout_ref:
        return ""

    zh = (layout_ref.layout_reference_brief_zh or "").strip()
    en = (layout_ref.layout_reference_brief or "").strip()

    if zh:
        return translate_layout_brief_to_en(zh, llm=llm, settings=settings)
    return en


def layout_brief_zh_for_image_type(
    planning_result: CreativePlanningResult,
    image_type: str,
) -> str:
    """Chinese layout brief for a single image type."""
    normalized = (image_type or "").strip()
    by_type = planning_result.layout_reference_by_type or {}
    ref = by_type.get(normalized)
    if ref:
        zh = (ref.layout_reference_brief_zh or "").strip()
        if zh:
            return zh
        return (ref.layout_reference_brief or "").strip()

    layout_ref = planning_result.layout_reference
    if layout_ref and not by_type:
        zh = (layout_ref.layout_reference_brief_zh or "").strip()
        if zh:
            return zh
        return (layout_ref.layout_reference_brief or "").strip()
    return ""


def resolve_layout_brief_for_image_type(
    planning_result: CreativePlanningResult,
    image_type: str,
    selected_asset_id: str = "",
    llm: Optional[BaseLLM] = None,
    settings: Optional[Settings] = None,
) -> str:
    """Image generation uses plan_description for composition; no separate layout brief."""
    return ""


def resolve_layout_brief_for_planning(layout_result: LayoutReferenceResult) -> str:
    """Chinese brief for creative planning input."""
    zh = (layout_result.layout_reference_brief_zh or "").strip()
    if zh:
        return zh
    return (layout_result.layout_reference_brief or "").strip()

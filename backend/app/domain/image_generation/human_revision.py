"""Merge employee revision notes into AI-generated image prompts."""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from backend.app.domain.image_generation.dto import HumanRevision

REVISION_HEADER = "HUMAN REVISION REQUIREMENTS (MUST OVERRIDE ALL CONFLICTING INSTRUCTIONS):"


def merge_slot_and_variant_notes(slot_notes: str, variant_notes: str) -> str:
    """Combine slot-level and variant-level notes; variant notes take precedence when both exist."""
    parts: list[str] = []
    slot_text = (slot_notes or "").strip()
    variant_text = (variant_notes or "").strip()
    if slot_text:
        parts.append(slot_text)
    if variant_text:
        parts.append(variant_text)
    return "\n".join(parts)


def human_revision_active_for_variant(
    revision: "HumanRevision",
    image_type: str,
    variant_index: int,
) -> bool:
    """True when gallery/slot employee edits should drive iteration regen."""
    override = (revision.prompt_overrides.get(image_type, {}) or {}).get(variant_index)
    if str(override or "").strip():
        return True
    variant_notes = (revision.variant_revision_notes.get(image_type, {}) or {}).get(
        variant_index, ""
    )
    if str(variant_notes or "").strip():
        return True
    if str(revision.slot_revision_notes.get(image_type, "") or "").strip():
        return True
    return False


def append_revision_block(base_prompt: str, notes: str) -> str:
    """Append a high-priority human revision section to the end of the AI prompt."""
    base = (base_prompt or "").strip()
    revision = (notes or "").strip()
    if not revision:
        return base
    block = f"{REVISION_HEADER}\n{revision}"
    if not base:
        return block
    return f"{base}\n\n{block}"


def resolve_final_prompt(
    ai_prompt: str,
    *,
    slot_notes: str = "",
    variant_notes: str = "",
    full_override: Optional[str] = None,
) -> str:
    """Resolve the prompt sent to the image model.

    Priority (high → low):
    1. ``full_override`` — employee-edited full prompt text
    2. Append merged revision notes to AI prompt
    3. Raw AI prompt
    """
    override = (full_override or "").strip()
    merged_notes = merge_slot_and_variant_notes(slot_notes, variant_notes)
    if override:
        if merged_notes:
            return append_revision_block(override, merged_notes)
        return override

    if merged_notes:
        return append_revision_block(ai_prompt, merged_notes)
    return (ai_prompt or "").strip()

"""Deterministic FORBIDDEN ELEMENTS block for image generation prompts."""

from __future__ import annotations

import re
from typing import List, Optional

FORBIDDEN_SECTION_HEADER = "FORBIDDEN ELEMENTS (CRITICAL):"


def _normalize_forbidden_elements(text: Optional[str]) -> str:
    return str(text or "").strip()


def _split_forbidden_items(text: str) -> List[str]:
    raw = _normalize_forbidden_elements(text)
    if not raw:
        return []
    parts = re.split(r"[\n;；、,，]+", raw)
    items = [part.strip() for part in parts if part.strip()]
    return items or [raw]


def forbidden_elements_prompt(text: Optional[str]) -> str:
    """Build English FORBIDDEN ELEMENTS paragraph from user input."""
    normalized = _normalize_forbidden_elements(text)
    if not normalized:
        return ""

    items = _split_forbidden_items(normalized)
    lines = [
        FORBIDDEN_SECTION_HEADER,
        "- The following visual elements MUST NOT appear anywhere in the image:",
    ]
    for item in items:
        lines.append(f"  - {item}")
    lines.extend(
        [
            "- Do NOT include, imply, or partially render any forbidden element in "
            "background, props, people, overlays, reflections, or shadows.",
            "- If a forbidden element would naturally appear in the scene, omit it or "
            "replace it with a neutral alternative that does not violate this list.",
        ]
    )
    return "\n".join(lines)


def append_forbidden_elements_to_prompt(
    prompt: str,
    forbidden_elements: Optional[str],
) -> str:
    """Append FORBIDDEN ELEMENTS block when user provided constraints."""
    block = forbidden_elements_prompt(forbidden_elements)
    if not block:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if not base:
        return block
    return f"{base}\n\n{block}"

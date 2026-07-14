"""Format and merge user template copy into image generation prompts."""

from __future__ import annotations

from typing import Any, Dict, List

from src.listing.image_generation.dto import TemplateField

COPY_SECTION_HEADER = "ON-IMAGE TEXT / COPY REQUIREMENTS (MUST RENDER VERBATIM):"
NO_COPY_SECTION_HEADER = "ON-IMAGE TEXT PROHIBITION (CRITICAL):"
NO_COPY_MARKER = "No user copy fields were provided"
COPY_READABILITY_MARKER = "TEXT READABILITY (CRITICAL)"
COPY_READABILITY_LINE = (
    f"- {COPY_READABILITY_MARKER}: Each on-image text must sit on a clean, "
    "uncluttered background; do NOT place text over products, props, hands, "
    "or busy scene elements; ensure high contrast and full readability."
)
LANGUAGE_LOCK_HEADER = "TEXT LANGUAGE LOCK (CRITICAL):"


def _format_field_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if str(item).strip()]
        if not parts:
            return ""
        return ", ".join(f'"{part}"' for part in parts)
    text = str(value).strip()
    return f'"{text}"' if text else ""


def _field_has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(str(item).strip() for item in value)
    return bool(str(value).strip())


def has_user_copy(template_inputs: Dict[str, Any], fields: List[TemplateField]) -> bool:
    """Return True when at least one template field has non-empty user copy."""
    if not fields:
        return False
    for field in fields:
        if _field_has_value(template_inputs.get(field.key)):
            return True
    return False


def format_no_copy_section() -> str:
    """Deterministic prohibition block when no user copy fields are filled."""
    return (
        f"{NO_COPY_SECTION_HEADER}\n"
        f"- {NO_COPY_MARKER}. Render clean product/scene photography ONLY.\n"
        "- Do NOT render any letters, words, numbers, logos-as-text, lorem ipsum, "
        "or gibberish anywhere in the image.\n"
        "- Do NOT add circular callouts, zoom bubbles, pointer lines, icon rows, "
        "benefit pictograms, reserved text areas, empty label zones, bottom banners, "
        "or any infographic UI overlays.\n"
        "- Do NOT invent headlines, subheadlines, captions, or product label text."
    )


def format_language_lock_section(on_image_copy_language: str) -> str:
    """Hard constraint for on-image script/language at generation time."""
    language = (on_image_copy_language or "English").strip() or "English"
    return "\n".join(
        [
            LANGUAGE_LOCK_HEADER,
            f"- All on-image text MUST be in {language} only.",
            (
                f"- Do NOT render Japanese, Chinese, or other scripts unless "
                f"{language} explicitly requires them."
            ),
            (
                "- When editing from a previous canvas, replace ALL on-image text "
                "with ON-IMAGE TEXT verbatim; do NOT preserve text from the canvas "
                "when the language or wording conflicts."
            ),
        ]
    )


def format_user_copy_section(
    template_inputs: Dict[str, Any],
    fields: List[TemplateField],
    *,
    on_image_copy_language: str = "",
) -> str:
    """Build mandatory ON-IMAGE TEXT block from non-empty user template_inputs."""
    if not fields:
        return ""

    lines: List[str] = []
    for field in fields:
        formatted = _format_field_value(template_inputs.get(field.key))
        if formatted:
            lines.append(f"- {field.label}: {formatted}")

    if not lines:
        return ""

    lines.append(COPY_READABILITY_LINE)
    if (on_image_copy_language or "").strip():
        lines.append(format_language_lock_section(on_image_copy_language))
    return COPY_SECTION_HEADER + "\n" + "\n".join(lines)


def build_copy_section(
    template_inputs: Dict[str, Any],
    fields: List[TemplateField],
    *,
    on_image_copy_language: str = "",
) -> str:
    """Return positive copy block when user provided copy, else prohibition block."""
    if not fields:
        return ""
    if has_user_copy(template_inputs, fields):
        return format_user_copy_section(
            template_inputs,
            fields,
            on_image_copy_language=on_image_copy_language,
        )
    return format_no_copy_section()


def _copy_already_present(prompt: str, template_inputs: Dict[str, Any], fields: List[TemplateField]) -> bool:
    normalized = (prompt or "").lower()
    if NO_COPY_MARKER.lower() in normalized:
        return True
    for field in fields:
        raw = template_inputs.get(field.key)
        if raw is None:
            continue
        values: List[str] = []
        if isinstance(raw, list):
            values = [str(v).strip() for v in raw if str(v).strip()]
        else:
            text = str(raw).strip()
            if text:
                values = [text]
        for value in values:
            if len(value) >= 4 and value.lower() in normalized:
                return True
    return False


def merge_copy_into_prompt(
    prompt: str,
    copy_block: str,
    template_inputs: Dict[str, Any],
    fields: List[TemplateField],
) -> str:
    """Append user copy block if not already present in the LLM prompt."""
    base = (prompt or "").strip()
    block = (copy_block or "").strip()
    if not block:
        return base
    if _copy_already_present(base, template_inputs, fields):
        return base

    anchor = "SCENE & COMPOSITION"
    upper_base = base.upper()
    idx = upper_base.find(anchor)
    if idx >= 0:
        line_end = base.find("\n", idx)
        if line_end >= 0:
            return base[: line_end + 1] + "\n" + block + "\n" + base[line_end + 1 :].lstrip("\n")

    if base:
        return base + "\n\n" + block
    return block


def append_copy_rule_to_prompt(
    prompt: str,
    template_inputs: Dict[str, Any],
    fields: List[TemplateField],
    *,
    on_image_copy_language: str = "",
) -> str:
    """Append copy or no-copy block at end of final prompt before image generation."""
    if not fields:
        return (prompt or "").strip()
    block = build_copy_section(
        template_inputs,
        fields,
        on_image_copy_language=on_image_copy_language,
    )
    if not block:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if _copy_already_present(base, template_inputs, fields):
        if (on_image_copy_language or "").strip() and LANGUAGE_LOCK_HEADER not in base:
            lock = format_language_lock_section(on_image_copy_language)
            return f"{base}\n\n{lock}"
        return base
    if not base:
        return block
    return f"{base}\n\n{block}"

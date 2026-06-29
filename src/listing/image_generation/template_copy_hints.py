"""Helpers for gray Chinese reference hints under foreign template copy fields."""

from __future__ import annotations

from typing import Any

from src.listing.image_generation.dto import TemplateField

_ZH_HINT_FIELD_TYPES = frozenset({"text", "list", "select"})


def is_zh_hint_eligible_field(field: TemplateField) -> bool:
    return (field.type or "text").strip().lower() in _ZH_HINT_FIELD_TYPES


def normalize_template_field_value(value: Any) -> str:
    if isinstance(value, list):
        parts = [str(v).strip() for v in value if str(v).strip()]
    else:
        text = str(value or "").strip().replace("，", ",")
        parts = [p.strip() for p in text.split(",") if p.strip()]
    return "，".join(parts)


def field_value_unchanged(baseline: Any, current: Any) -> bool:
    return normalize_template_field_value(baseline) == normalize_template_field_value(current)


def should_show_template_copy_zh_hint(
    *,
    field_type: str,
    language_code: str,
    baseline: Any,
    current: Any,
    zh_hint: str,
) -> bool:
    if (language_code or "").strip().lower() == "zh":
        return False
    if (field_type or "text").strip().lower() not in _ZH_HINT_FIELD_TYPES:
        return False
    if not normalize_template_field_value(zh_hint):
        return False
    if not normalize_template_field_value(baseline):
        return False
    return field_value_unchanged(baseline, current)


def extract_zh_hints_map(
    raw_zh: Any,
    slot_contexts: list,
    inputs_map: dict[str, dict[str, Any]],
) -> dict[str, dict[str, str]]:
    """Parse template_inputs_zh for all copy-eligible fields present in inputs_map."""
    if not isinstance(raw_zh, dict):
        return {}

    slot_by_type = {s.image_type: s for s in slot_contexts if not getattr(s, "skipped", False)}
    hints_map: dict[str, dict[str, str]] = {}

    for image_type, slot in slot_by_type.items():
        if image_type not in inputs_map:
            continue
        raw_slot = raw_zh.get(image_type)
        if not isinstance(raw_slot, dict):
            continue
        slot_inputs = inputs_map[image_type]
        eligible_keys = {
            f.key
            for f in slot.fields
            if is_zh_hint_eligible_field(f) and f.key in slot_inputs
        }
        slot_hints: dict[str, str] = {}
        for key in eligible_keys:
            zh = normalize_template_field_value(raw_slot.get(key))
            if zh:
                slot_hints[key] = zh
        if slot_hints:
            hints_map[image_type] = slot_hints

    return hints_map

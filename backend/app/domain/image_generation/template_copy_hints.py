"""Helpers for Chinese reference captions under foreign template copy fields."""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Dict, List, Optional

from backend.app.domain.image_generation.dto import TemplateField

_ZH_HINT_FIELD_TYPES = frozenset({"text", "list", "select"})
_ZH_CAPTION_PREFIX = "中文对照："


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
    current: Any,
    zh_hint: str,
    baseline: Any = None,
) -> bool:
    """Return True when a Chinese caption should appear under the foreign copy field."""
    del baseline
    if (field_type or "text").strip().lower() not in _ZH_HINT_FIELD_TYPES:
        return False
    normalized_zh = normalize_template_field_value(zh_hint)
    if not normalized_zh:
        return False
    normalized_current = normalize_template_field_value(current)
    if not normalized_current:
        return False
    if (language_code or "").strip().lower() == "zh":
        return normalized_zh != normalized_current
    return True


def resolve_template_copy_zh_caption(
    *,
    field_type: str,
    language_code: str,
    current: Any,
    zh_hint: str,
) -> str:
    """Return full caption text or empty string when caption should be hidden."""
    if not should_show_template_copy_zh_hint(
        field_type=field_type,
        language_code=language_code,
        current=current,
        zh_hint=zh_hint,
    ):
        return ""
    normalized_zh = normalize_template_field_value(zh_hint)
    return f"{_ZH_CAPTION_PREFIX}{normalized_zh}"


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
            current = slot_inputs.get(key)
            if not normalize_template_field_value(current):
                continue
            zh = normalize_template_field_value(raw_slot.get(key))
            if zh:
                slot_hints[key] = zh
        if slot_hints:
            hints_map[image_type] = slot_hints

    return hints_map


def _field_translate_cache_key(image_type: str, field_key: str, source: str) -> str:
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    return f"{image_type}:{field_key}:{digest}"


def ensure_zh_hints_for_slot(
    image_type: str,
    slot_inputs: Dict[str, Any],
    hints_map: Dict[str, Dict[str, str]],
    fields: List[TemplateField],
    language_code: str,
    *,
    translate_fn: Optional[Callable[[str, str], str]] = None,
    cache: Optional[Dict[str, str]] = None,
) -> Dict[str, Dict[str, str]]:
    """Fill missing Chinese captions for non-empty copy fields (e.g. after history restore)."""
    updated = {image_type: dict(hints_map.get(image_type) or {})}
    slot_hints = updated[image_type]
    is_chinese_site = (language_code or "").strip().lower() == "zh"

    for field in fields:
        if not is_zh_hint_eligible_field(field):
            continue
        current = slot_inputs.get(field.key)
        if not normalize_template_field_value(current):
            continue
        if normalize_template_field_value(slot_hints.get(field.key)):
            continue

        if is_chinese_site:
            slot_hints[field.key] = normalize_template_field_value(current)
            continue

        if translate_fn is None:
            continue

        source = normalize_template_field_value(current).replace("，", ", ")
        cache_key = _field_translate_cache_key(image_type, field.key, source)
        if cache is not None and cache_key in cache:
            translated = cache[cache_key]
        else:
            translated = translate_fn(source, field.label or field.key)
            if cache is not None and translated:
                cache[cache_key] = translated
        if translated:
            slot_hints[field.key] = normalize_template_field_value(translated)

    if slot_hints:
        merged = dict(hints_map)
        merged[image_type] = slot_hints
        return merged
    return hints_map

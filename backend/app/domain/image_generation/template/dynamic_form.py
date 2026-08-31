"""Validate and default template form inputs."""

from __future__ import annotations

from typing import Any, Dict, List

from backend.app.domain.image_generation.dto import TemplateField


def default_inputs(fields: List[TemplateField]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for field in fields:
        if field.type == "list":
            result[field.key] = []
        elif field.type == "select" and field.options:
            result[field.key] = field.options[0]
        else:
            result[field.key] = ""
    return result


def _parse_list_value(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    text = str(raw).strip()
    if not text:
        return []
    return [part.strip() for part in text.replace("，", ",").split(",") if part.strip()]


def validate_inputs(
    fields: List[TemplateField],
    raw_dict: Dict[str, Any],
    *,
    strict: bool = True,
) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for field in fields:
        raw_value = raw_dict.get(field.key)
        if field.type == "list":
            value = _parse_list_value(raw_value)
        elif field.type == "select":
            text = str(raw_value or "").strip()
            if text and field.options and text not in field.options:
                raise ValueError(f"字段 {field.label} 的值不在可选项内: {text}")
            value = text or (field.options[0] if field.options else "")
        else:
            value = str(raw_value or "").strip()

        if strict:
            if field.required and not value and field.type != "list":
                raise ValueError(f"字段 {field.label} 为必填项")
            if field.required and field.type == "list" and not value:
                raise ValueError(f"字段 {field.label} 为必填项")

        result[field.key] = value
    return result


def resolve_slot_inputs(
    image_type: str,
    template_inputs_map: Dict[str, Dict[str, Any]],
    fields: List[TemplateField],
) -> Dict[str, Any]:
    """Merge stored slot inputs with field defaults; do not treat empty dict as missing."""
    raw = template_inputs_map.get(image_type)
    if raw is None:
        return default_inputs(fields)

    merged = default_inputs(fields)
    for field in fields:
        if field.key not in raw:
            continue
        raw_value = raw[field.key]
        if field.type == "list":
            merged[field.key] = _parse_list_value(raw_value)
        elif field.type == "select":
            text = str(raw_value or "").strip()
            if text:
                merged[field.key] = text
        else:
            merged[field.key] = str(raw_value or "").strip()
    return merged


def find_missing_required_fields(
    fields: List[TemplateField],
    inputs: Dict[str, Any],
) -> List[str]:
    missing: List[str] = []
    for field in fields:
        if not field.required:
            continue
        value = inputs.get(field.key)
        if field.type == "list":
            if not value:
                missing.append(field.label)
        elif not str(value or "").strip():
            missing.append(field.label)
    return missing

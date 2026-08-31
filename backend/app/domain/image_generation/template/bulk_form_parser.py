"""Parse global bulk paste text into per-slot template form inputs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Tuple

from backend.app.domain.image_generation.dto import TemplateField
from backend.app.domain.image_generation.registry.mode_registry import image_types_for_mode, labels_for_mode
from backend.app.domain.image_generation.template.dynamic_form import (
    _parse_list_value,
    default_inputs,
    find_missing_required_fields,
)
from backend.app.domain.image_generation.template.template_loader import get_template


@dataclass
class SlotFormContext:
    image_type: str
    slot_label: str
    template_id: str
    fields: List[TemplateField] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""


_SECTION_HEADER_RE = re.compile(
    r"^\s*(?:={2,}\s*(?P<label>.+?)\s*={2,}|"
    r"【(?P<bracket>.+?)】|"
    r"\[(?P<bracket2>.+?)\])\s*$"
)

_FIELD_LINE_RE = re.compile(r"^(.+?)[：:]\s*(.*)$")
_LABEL_SUFFIX_RE = re.compile(r"[（(][^）)]*[）)]")


def _normalize_field_label(raw: str) -> str:
    return _LABEL_SUFFIX_RE.sub("", raw).strip().lower()


def _build_label_to_type(generation_mode: str | None = None) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    labels = labels_for_mode(generation_mode)
    for image_type, label in labels.items():
        mapping[label.lower()] = image_type
        mapping[image_type.lower()] = image_type
    return mapping


def _resolve_section_image_type(header: str, generation_mode: str | None = None) -> str | None:
    label_to_type = _build_label_to_type(generation_mode)
    labels = labels_for_mode(generation_mode)
    normalized = (header or "").strip().lower()
    if not normalized:
        return None
    if normalized in label_to_type:
        return label_to_type[normalized]
    for label, image_type in labels.items():
        if label.lower() in normalized or normalized in label.lower():
            return image_type
    return None


def _split_sections(text: str) -> List[Tuple[str, List[str]]]:
    sections: List[Tuple[str, List[str]]] = []
    current_header = ""
    current_lines: List[str] = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        match = _SECTION_HEADER_RE.match(line)
        if match:
            if current_header or current_lines:
                sections.append((current_header, current_lines))
            current_header = (
                match.group("label") or match.group("bracket") or match.group("bracket2") or ""
            ).strip()
            current_lines = []
            continue
        if line.strip():
            current_lines.append(line)

    if current_header or current_lines:
        sections.append((current_header, current_lines))
    return sections


def _parse_list_from_lines(value_line: str, continuation: List[str]) -> List[str]:
    combined = value_line
    bullet_lines: List[str] = []
    for cont in continuation:
        stripped = cont.strip()
        if stripped.startswith("- "):
            bullet_lines.append(stripped[2:].strip())
        elif stripped.startswith("• "):
            bullet_lines.append(stripped[2:].strip())
        else:
            combined = f"{combined}\n{cont}"
    if bullet_lines:
        return [p for p in bullet_lines if p]
    return _parse_list_value(combined)


def _parse_section_fields(
    lines: List[str],
    fields: List[TemplateField],
) -> Tuple[Dict[str, Any], List[str]]:
    label_map = {f.label.strip().lower(): f for f in fields}
    key_map = {f.key.strip().lower(): f for f in fields}
    result: Dict[str, Any] = {}
    warnings: List[str] = []
    idx = 0

    while idx < len(lines):
        line = lines[idx]
        match = _FIELD_LINE_RE.match(line.strip())
        if not match:
            warnings.append(f"未识别行：{line.strip()}")
            idx += 1
            continue

        raw_label = match.group(1).strip()
        value_part = match.group(2).strip()
        normalized_label = _normalize_field_label(raw_label)
        field_def = (
            label_map.get(normalized_label)
            or key_map.get(normalized_label)
            or label_map.get(raw_label.lower())
            or key_map.get(raw_label.lower())
        )
        if not field_def:
            warnings.append(f"未知字段「{raw_label}」")
            idx += 1
            continue

        if field_def.type == "list":
            continuation: List[str] = []
            next_idx = idx + 1
            while next_idx < len(lines):
                nxt = lines[next_idx].strip()
                if _FIELD_LINE_RE.match(nxt) or _SECTION_HEADER_RE.match(lines[next_idx]):
                    break
                continuation.append(lines[next_idx])
                next_idx += 1
            result[field_def.key] = _parse_list_from_lines(value_part, continuation)
            idx = next_idx
            continue

        if field_def.type == "select":
            if value_part and field_def.options and value_part not in field_def.options:
                warnings.append(
                    f"「{field_def.label}」值「{value_part}」不在可选项 {field_def.options} 内"
                )
            result[field_def.key] = value_part
        else:
            result[field_def.key] = value_part
        idx += 1

    return result, warnings


def _format_field_value_for_bulk(field: TemplateField, value: Any) -> str:
    if field.type == "list":
        if isinstance(value, list):
            return ", ".join(str(v) for v in value if str(v).strip())
        return str(value or "").strip()
    return str(value or "").strip()


def build_bulk_form_text(
    slots: List[SlotFormContext],
    inputs_map: Dict[str, Dict[str, Any]],
) -> str:
    """Render filled bulk paste text from per-slot inputs (inverse of parse)."""
    lines: List[str] = []
    for slot in slots:
        if slot.skipped:
            continue
        lines.append(f"=== {slot.slot_label} ===")
        slot_inputs = inputs_map.get(slot.image_type) or {}
        for field in slot.fields:
            value = _format_field_value_for_bulk(field, slot_inputs.get(field.key))
            lines.append(f"{field.label}：{value}")
        lines.append("")
    return "\n".join(lines).strip()


def build_slot_form_contexts(
    default_bindings: Dict[str, str],
    overrides: Dict[str, str],
    selected_image_types: Optional[Iterable[str]] = None,
    generation_mode: str | None = None,
) -> List[SlotFormContext]:
    """Build per-slot template form metadata for bulk parse / AI fill."""
    all_types = image_types_for_mode(generation_mode)
    labels = labels_for_mode(generation_mode)
    allowed = {t for t in (selected_image_types or all_types) if t in all_types}
    contexts: List[SlotFormContext] = []
    for image_type in all_types:
        slot_label = labels.get(image_type, image_type)
        if image_type not in allowed:
            contexts.append(
                SlotFormContext(
                    image_type=image_type,
                    slot_label=slot_label,
                    template_id="",
                    skipped=True,
                    skip_reason="未勾选生成",
                )
            )
            continue
        template_id = overrides.get(image_type) or default_bindings.get(image_type) or ""
        if not template_id:
            contexts.append(
                SlotFormContext(
                    image_type=image_type,
                    slot_label=slot_label,
                    template_id="",
                    skipped=True,
                    skip_reason="未选择模板",
                )
            )
            continue
        try:
            template = get_template(template_id)
        except KeyError:
            contexts.append(
                SlotFormContext(
                    image_type=image_type,
                    slot_label=slot_label,
                    template_id=template_id,
                    skipped=True,
                    skip_reason="模板不存在",
                )
            )
            continue
        contexts.append(
            SlotFormContext(
                image_type=image_type,
                slot_label=slot_label,
                template_id=template_id,
                fields=list(template.fields),
            )
        )
    return contexts


def inputs_map_digest(inputs_map: Dict[str, Dict[str, Any]]) -> str:
    import json

    return json.dumps(inputs_map, ensure_ascii=False, sort_keys=True, default=str)


def build_format_example(slots: List[SlotFormContext]) -> str:
    lines: List[str] = []
    for slot in slots:
        if slot.skipped:
            continue
        lines.append(f"=== {slot.slot_label} ===")
        for field in slot.fields:
            if field.type == "list":
                lines.append(f"{field.label}：值1, 值2, 值3")
            elif field.type == "select" and field.options:
                lines.append(f"{field.label}：{field.options[0]}")
            else:
                lines.append(f"{field.label}：")
        lines.append("")
    return "\n".join(lines).strip()


def parse_global_bulk_form(
    text: str,
    slots: List[SlotFormContext],
    generation_mode: str | None = None,
) -> Tuple[Dict[str, Dict[str, Any]], List[str], List[str]]:
    """Return (inputs_map, errors, warnings)."""
    errors: List[str] = []
    warnings: List[str] = []
    inputs_map: Dict[str, Dict[str, Any]] = {}

    slot_by_type = {s.image_type: s for s in slots if not s.skipped}
    sections = _split_sections(text)

    if not sections:
        for slot in slots:
            if slot.skipped:
                continue
            inputs_map[slot.image_type] = default_inputs(slot.fields)
        warnings.append("未填写粘贴内容，各槽位已设为空文案。")
        return inputs_map, errors, warnings

    parsed_types: set[str] = set()
    for header, lines in sections:
        image_type = _resolve_section_image_type(header, generation_mode)
        if not image_type:
            warnings.append(f"未识别段落标题「{header}」，已跳过")
            continue
        slot = slot_by_type.get(image_type)
        if not slot:
            warnings.append(f"「{header}」对应槽位无可用模板，已跳过")
            continue
        parsed, section_warnings = _parse_section_fields(lines, slot.fields)
        warnings.extend(section_warnings)
        inputs_map[image_type] = parsed
        parsed_types.add(image_type)

        missing = find_missing_required_fields(slot.fields, parsed)
        if missing:
            label = slot.slot_label
            warnings.append(
                f"{label}：{', '.join(missing)} 未填写，将按无 on-image 文案生成"
            )

    for slot in slots:
        if slot.skipped:
            continue
        if slot.image_type not in parsed_types:
            warnings.append(f"未找到「{slot.slot_label}」段落，该槽位未填充")

    return inputs_map, errors, warnings

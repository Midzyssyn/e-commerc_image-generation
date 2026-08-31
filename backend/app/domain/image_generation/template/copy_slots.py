"""Ordered on-image copy slots (文案1…N) mapped to template fields and layout regions.

Creative planning annotates modules with ``（文案N）`` intent markers; TemplateFormFill
fills verbatim strings into template_inputs; generation binds each string to a region.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from backend.app.domain.image_generation.dto import TemplateField
from backend.app.domain.image_generation.layout.layout_regions import (
    count_photo_panels,
    list_photo_panels,
    normalize_regions_rules,
)
from backend.app.domain.image_generation.template.template_copy_rules import (
    is_panel_aligned_list_field,
    list_bound_for,
)

_COPY_MARKER_RE = re.compile(r"[（(]\s*文案\s*(\d+)\s*(?:[：:][^）)]*)?[）)]")


@dataclass(frozen=True)
class CopySlot:
    """One expandable on-image copy unit (text field or one list item)."""

    index: int
    field_key: str
    label: str
    field_type: str
    list_index: Optional[int] = None
    module_hint: str = ""
    region_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "index": self.index,
            "field_key": self.field_key,
            "label": self.label,
            "field_type": self.field_type,
            "module_hint": self.module_hint,
            "region_id": self.region_id,
            "marker": f"文案{self.index}",
        }
        if self.list_index is not None:
            payload["list_index"] = self.list_index
        return payload

    def display_caption(self) -> str:
        parts = [f"文案{self.index}"]
        if self.module_hint:
            parts.append(self.module_hint)
        if self.region_id:
            parts.append(self.region_id)
        return " · ".join(parts)


def expected_list_item_count(
    image_type: str,
    field_key: str,
    photo_panel_count: int = 0,
) -> int:
    """Expand list fields to the hard-constraint count (exact or minimum).

    When ``photo_panel_count >= 2`` and the field is panel-aligned, return exactly
    that panel count (overrides YAML defaults such as purpose=4 / steps=3).
    """
    n = max(0, int(photo_panel_count or 0))
    if n >= 2 and is_panel_aligned_list_field(image_type, field_key):
        return n
    lo, hi = list_bound_for(image_type, field_key)
    if lo == hi:
        return max(0, int(lo))
    return max(0, int(lo))


def _list_text_headers(rules: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized = normalize_regions_rules(rules)
    regions = list(normalized.get("regions") or [])
    return [r for r in regions if str(r.get("content_type") or "") == "text_header"]


def _list_label_panels(rules: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Photo panels that can host per-panel labels; prefer text_style != none."""
    panels = list_photo_panels(rules)
    styled = [
        p for p in panels if str(p.get("text_style") or "none").strip().lower() != "none"
    ]
    return styled if styled else panels


def build_copy_slots(
    image_type: str,
    fields: Sequence[TemplateField],
    rules: Optional[Dict[str, Any]] = None,
    *,
    panel_prefix: str = "面板",
    photo_panel_count: int = 0,
) -> List[CopySlot]:
    """Expand on-image template fields into ordered 文案1…N with region heuristics.

    ``photo_panel_count`` clamps panel-aligned list fields. When omitted/0, count is
    inferred from ``rules`` via ``count_photo_panels``.
    """
    on_image = [f for f in fields if f.on_image and f.type in ("text", "list", "select")]
    if not on_image:
        return []

    panel_n = max(0, int(photo_panel_count or 0))
    if panel_n <= 0 and rules is not None:
        panel_n = count_photo_panels(rules)

    text_headers = _list_text_headers(rules)
    label_panels = _list_label_panels(rules)

    # Expand fields in YAML order (list → N items).
    pending: List[tuple[TemplateField, Optional[int]]] = []
    for field in on_image:
        if field.type == "list":
            count = expected_list_item_count(
                image_type, field.key, photo_panel_count=panel_n
            )
            if count <= 0:
                count = 2
            for item_i in range(count):
                pending.append((field, item_i))
        else:
            pending.append((field, None))

    # text/select claim text_header regions first (do not steal panels from list labels).
    header_i = 0
    text_region_ids: Dict[int, str] = {}
    text_hints: Dict[int, str] = {}
    for pos, (field, list_index) in enumerate(pending):
        if list_index is not None:
            continue
        module_hint = field.label or field.key
        key_l = (field.key or "").lower()
        label_l = (field.label or "").lower()
        is_headerish = any(
            token in key_l or token in label_l
            for token in (
                "headline",
                "title",
                "subheadline",
                "subtitle",
                "slogan",
                "主标题",
                "副标题",
                "标语",
            )
        )
        region_id = ""
        if header_i < len(text_headers):
            region_id = str(text_headers[header_i].get("id") or "")
            header_i += 1
            module_hint = (
                f"标题区/{module_hint}" if is_headerish else f"文字区/{module_hint}"
            )
        text_region_ids[pos] = region_id
        text_hints[pos] = module_hint

    # list items claim photo panels; leftover panels may attach to text without a header.
    panel_i = 0
    list_meta: Dict[tuple[str, int], tuple[str, str]] = {}
    for field, list_index in pending:
        if list_index is None:
            continue
        region_id = ""
        module_hint = f"{panel_prefix}{list_index + 1}"
        if panel_i < len(label_panels):
            region_id = str(label_panels[panel_i].get("id") or "")
            panel_i += 1
        list_meta[(field.key, list_index)] = (region_id, module_hint)
    leftover_panels = [
        str(p.get("id") or "") for p in label_panels[panel_i:] if str(p.get("id") or "")
    ]

    slots: List[CopySlot] = []
    for pos, (field, list_index) in enumerate(pending):
        if list_index is not None:
            region_id, module_hint = list_meta[(field.key, list_index)]
            slots.append(
                CopySlot(
                    index=len(slots) + 1,
                    field_key=field.key,
                    label=f"{field.label}#{list_index + 1}",
                    field_type="list",
                    list_index=list_index,
                    module_hint=module_hint,
                    region_id=region_id,
                )
            )
            continue
        region_id = text_region_ids.get(pos, "")
        module_hint = text_hints.get(pos, field.label or field.key)
        if not region_id and leftover_panels:
            region_id = leftover_panels.pop(0)
        slots.append(
            CopySlot(
                index=len(slots) + 1,
                field_key=field.key,
                label=field.label or field.key,
                field_type=field.type,
                list_index=None,
                module_hint=module_hint,
                region_id=region_id,
            )
        )
    return slots


def slots_to_dicts(slots: Sequence[CopySlot]) -> List[Dict[str, Any]]:
    return [s.to_dict() for s in slots]


def description_has_copy_markers(description: str, slot_count: int) -> bool:
    """True when description contains （文案1）…（文案N） for all expected indices."""
    n = int(slot_count or 0)
    if n <= 0:
        return True
    found = {int(m.group(1)) for m in _COPY_MARKER_RE.finditer(str(description or ""))}
    return all(i in found for i in range(1, n + 1))


def format_copy_slots_brief(slots: Sequence[Any]) -> str:
    """One-line Chinese brief for planning / form-fill prompts."""
    if not slots:
        return ""
    parts: List[str] = []
    for slot in slots:
        if isinstance(slot, dict):
            index = int(slot.get("index") or 0)
            label = str(slot.get("label") or "")
            module_hint = str(slot.get("module_hint") or "")
            region_id = str(slot.get("region_id") or "")
        else:
            index = int(getattr(slot, "index", 0) or 0)
            label = str(getattr(slot, "label", "") or "")
            module_hint = str(getattr(slot, "module_hint", "") or "")
            region_id = str(getattr(slot, "region_id", "") or "")
        if index <= 0:
            continue
        loc = module_hint or label
        if region_id:
            loc = f"{loc}/{region_id}"
        parts.append(f"文案{index}→{label}（{loc}）")
    return "；".join(parts)


def value_for_slot(template_inputs: Dict[str, Any], slot: CopySlot) -> str:
    """Resolve the verbatim string for a copy slot from template_inputs."""
    raw = template_inputs.get(slot.field_key)
    if slot.list_index is not None:
        if isinstance(raw, list):
            if 0 <= slot.list_index < len(raw):
                return str(raw[slot.list_index] or "").strip()
            return ""
        text = str(raw or "").strip()
        if not text:
            return ""
        parts = [p.strip() for p in text.replace("，", ",").split(",") if p.strip()]
        if 0 <= slot.list_index < len(parts):
            return parts[slot.list_index]
        return ""
    if isinstance(raw, list):
        parts = [str(v).strip() for v in raw if str(v).strip()]
        return parts[0] if parts else ""
    return str(raw or "").strip()


def build_region_copy_assignments(
    slots: Sequence[CopySlot],
    template_inputs: Dict[str, Any],
) -> Dict[str, List[str]]:
    """Map region_id → list of '文案N: \"text\"' assignment strings."""
    out: Dict[str, List[str]] = {}
    for slot in slots:
        text = value_for_slot(template_inputs, slot)
        if not text or not slot.region_id:
            continue
        out.setdefault(slot.region_id, []).append(f'文案{slot.index}: "{text}"')
    return out


def slots_for_field(slots: Sequence[CopySlot], field_key: str) -> List[CopySlot]:
    return [s for s in slots if s.field_key == field_key]

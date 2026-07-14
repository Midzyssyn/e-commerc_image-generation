"""Deterministic DIMENSION ANNOTATION LOCK block for product_dimensions slots."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Tuple

DimensionAxis = Literal["vertical", "horizontal", "diameter", "callout", "unknown"]

DIMENSION_LOCK_HEADER = "DIMENSION ANNOTATION LOCK (CRITICAL):"

_VERTICAL_PATTERNS = (
    re.compile(r"^\s*(height|vertical|altitude)\b", re.I),
    re.compile(r"高度|竖直|垂直"),
    re.compile(r"^\s*高\s*[:：]"),
)
_HORIZONTAL_PATTERNS = (
    re.compile(r"^\s*(width|depth|length|horizontal)\b", re.I),
    re.compile(r"宽度|深度|长度|厚度|横向|水平"),
    re.compile(r"^\s*(宽|深|长|厚)\s*[:：]"),
)
_DIAMETER_PATTERNS = (
    re.compile(r"^\s*diameter\b", re.I),
    re.compile(r"直径"),
)
_CALLOUT_PATTERNS = (
    re.compile(r"^\s*(capacity|volume|weight|net\s*weight)\b", re.I),
    re.compile(r"容量|重量|净重|容积"),
)


@dataclass(frozen=True)
class ParsedDimensionLabel:
    text: str
    axis: DimensionAxis


def _normalize_label_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip())


def _coerce_dimension_labels(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [_normalize_label_text(item) for item in raw if _normalize_label_text(str(item))]
    text = _normalize_label_text(str(raw))
    if not text:
        return []
    parts = re.split(r"[\n;；]+", text)
    if len(parts) == 1:
        parts = [p.strip() for p in re.split(r"[,，]", text) if p.strip()]
    return [_normalize_label_text(part) for part in parts if _normalize_label_text(part)]


def _matches_patterns(text: str, patterns: Tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def classify_dimension_axis(label: str) -> DimensionAxis:
    normalized = _normalize_label_text(label)
    if not normalized:
        return "unknown"
    if _matches_patterns(normalized, _DIAMETER_PATTERNS):
        return "diameter"
    if _matches_patterns(normalized, _VERTICAL_PATTERNS):
        return "vertical"
    if _matches_patterns(normalized, _HORIZONTAL_PATTERNS):
        return "horizontal"
    if _matches_patterns(normalized, _CALLOUT_PATTERNS):
        return "callout"
    return "unknown"


def _dedupe_key(label: ParsedDimensionLabel) -> str:
    axis = label.axis if label.axis != "unknown" else "callout"
    normalized = _normalize_label_text(label.text).lower()
    return f"{axis}|{normalized}"


def parse_dimension_labels(raw: Any) -> List[ParsedDimensionLabel]:
    """Parse user dimension_labels into axis-classified, deduplicated entries."""
    seen: set[str] = set()
    result: List[ParsedDimensionLabel] = []
    for text in _coerce_dimension_labels(raw):
        axis = classify_dimension_axis(text)
        if axis == "unknown":
            axis = "callout"
        parsed = ParsedDimensionLabel(text=text, axis=axis)
        key = _dedupe_key(parsed)
        if key in seen:
            continue
        seen.add(key)
        result.append(parsed)
    return result


def _label_has_embedded_unit(label: str) -> bool:
    return bool(
        re.search(
            r"\b(in|inch|inches|cm|mm|m|ft|oz|ml|l|g|kg|lb|lbs)\b|"
            r"(英寸|厘米|毫米|米|盎司|毫升|升|克|千克|公斤|磅)",
            label,
            re.I,
        )
    )


def _axis_binding_line(parsed: ParsedDimensionLabel) -> str:
    quoted = f'"{parsed.text}"'
    if parsed.axis == "vertical":
        return (
            f"- {quoted} MUST appear exactly once on a VERTICAL dimension line "
            "(left or right of the product), measuring top-to-bottom span. "
            "Do NOT place on horizontal lines."
        )
    if parsed.axis == "horizontal":
        return (
            f"- {quoted} MUST appear exactly once on a HORIZONTAL dimension line "
            "(above or below the product), measuring left-to-right span. "
            "Do NOT place on vertical lines."
        )
    if parsed.axis == "diameter":
        return (
            f"- {quoted} MUST appear exactly once on a horizontal or circular "
            "diameter annotation line across the product. Do NOT swap with height/width labels."
        )
    return (
        f"- {quoted} MUST appear exactly once in a separate callout box or legend area. "
        "Do NOT attach to height/width/diameter dimension lines."
    )


def dimension_annotation_lock_prompt(template_inputs: Optional[Dict[str, Any]]) -> str:
    """Build English DIMENSION ANNOTATION LOCK paragraph from template form inputs."""
    inputs = dict(template_inputs or {})
    labels = parse_dimension_labels(inputs.get("dimension_labels"))
    if not labels:
        return ""

    unit = _normalize_label_text(str(inputs.get("unit") or ""))
    reference_object = _normalize_label_text(str(inputs.get("reference_object") or ""))
    labels_embed_units = all(_label_has_embedded_unit(item.text) for item in labels)

    lines: List[str] = [
        DIMENSION_LOCK_HEADER,
        "- Render ONLY the user-supplied dimension labels listed below; each label exactly once.",
        "- Do NOT duplicate, paraphrase, invent, or add extra measurement numbers, headlines, "
        "selling points, or gibberish.",
        "- Do NOT swap axis placement: Height/vertical labels on vertical lines only; "
        "Width/Depth/Length/horizontal labels on horizontal lines only.",
    ]

    lines.append("- User dimension label placement (CRITICAL):")
    for parsed in labels:
        lines.append(f"  {_axis_binding_line(parsed)}")

    if unit and not labels_embed_units:
        lines.append(
            f'- Unit "{unit}" may appear once in a small legend area only; '
            "do NOT repeat the unit on every dimension line."
        )
    elif unit and labels_embed_units:
        lines.append(
            f'- Unit field "{unit}" is for reference only; labels already include units. '
            "Do NOT render the unit field as additional duplicate text."
        )

    if reference_object:
        lines.append(
            f'- Reference object "{reference_object}" renders as a visual scale prop in a corner '
            "zone only; do NOT repeat it as a measurement label or duplicate dimension text."
        )

    lines.extend(
        [
            "- No other on-image text beyond the labels above, optional single unit legend, "
            "and the reference object depiction.",
        ]
    )
    return "\n".join(lines)


def append_dimension_annotation_lock_to_prompt(
    prompt: str,
    image_type: str,
    template_inputs: Optional[Dict[str, Any]],
) -> str:
    """Append DIMENSION ANNOTATION LOCK when product_dimensions has dimension labels."""
    if (image_type or "").strip().lower() != "product_dimensions":
        return (prompt or "").strip()
    block = dimension_annotation_lock_prompt(template_inputs)
    if not block:
        return (prompt or "").strip()
    base = (prompt or "").strip()
    if DIMENSION_LOCK_HEADER in base:
        return base
    if not base:
        return block
    return f"{base}\n\n{block}"

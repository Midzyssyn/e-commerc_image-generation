"""Parse and compose structured image plan descriptions with section subtitles."""

from __future__ import annotations

import re

DESCRIPTION_SECTIONS: tuple[tuple[str, str], ...] = (
    ("subject_position", "主体位置"),
    ("product_display_angle", "产品展示角度"),
    ("background_elements", "背景元素"),
    ("atmosphere", "氛围"),
    ("subject_person", "人物"),
)

_LEGACY_LABEL_TO_KEY: dict[str, str] = {
    "构图与机位": "subject_position",
    "产品摆放": "product_display_angle",
    "背景与色彩": "background_elements",
    "光线与氛围": "atmosphere",
    "人物与动作": "subject_person",
}

_LABEL_TO_KEY: dict[str, str] = {
    label: key for key, label in DESCRIPTION_SECTIONS
}
_LABEL_TO_KEY.update(_LEGACY_LABEL_TO_KEY)

_LEGACY_LABEL_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("构图与机位", "主体位置"),
    ("产品摆放", "产品展示角度"),
    ("背景与色彩", "背景元素"),
    ("光线与氛围", "氛围"),
    ("人物与动作", "人物"),
)

_SECTION_HEADER_RE = re.compile(r"^【([^】]+)】\s*$")
_PIXEL_DIM_RE = re.compile(r"\d+\s*[×xX]\s*\d+")
_ON_IMAGE_POLICY_RE = re.compile(r"ON-IMAGE[\s\S]*$", re.IGNORECASE)
_LAYOUT_REQUIREMENTS_PREFIX_RE = re.compile(r"^布局要求：?\s*", re.MULTILINE)


def strip_pixel_dimensions(text: str) -> str:
    """Remove WxH pixel phrases from plan description text."""
    if not (text or "").strip():
        return ""
    cleaned = _PIXEL_DIM_RE.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"^[ \t]+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[ \t]+$", "", cleaned, flags=re.MULTILINE)
    return cleaned.strip()


def _strip_sections(sections: dict[str, str]) -> dict[str, str]:
    return {key: strip_pixel_dimensions(value) for key, value in sections.items()}


def _empty_sections() -> dict[str, str]:
    return {key: "" for key, _ in DESCRIPTION_SECTIONS}


def migrate_plan_description_labels(text: str) -> str:
    """Replace legacy section headers with current策划用语 labels."""
    result = text or ""
    for old_label, new_label in _LEGACY_LABEL_MIGRATIONS:
        result = re.sub(
            rf"【{re.escape(old_label)}】",
            f"【{new_label}】",
            result,
        )
    return result


def parse_plan_description(text: str) -> dict[str, str]:
    sections = _empty_sections()
    raw = migrate_plan_description_labels((text or "").strip())
    if not raw:
        return sections

    if "【" not in raw:
        sections["subject_position"] = raw
        return sections

    current_key: str | None = None
    current_lines: list[str] = []

    def _flush() -> None:
        nonlocal current_key, current_lines
        if current_key is not None:
            sections[current_key] = "\n".join(current_lines).strip()
        current_key = None
        current_lines = []

    for line in raw.splitlines():
        header_match = _SECTION_HEADER_RE.match(line.strip())
        if header_match:
            _flush()
            label = header_match.group(1).strip()
            current_key = _LABEL_TO_KEY.get(label)
            if current_key is None:
                current_key = None
            continue
        if current_key is not None:
            current_lines.append(line.rstrip())

    _flush()

    if not any(sections.values()):
        sections["subject_position"] = raw
    return sections


def compose_plan_description(sections: dict[str, str]) -> str:
    parts: list[str] = []
    for key, label in DESCRIPTION_SECTIONS:
        body = str(sections.get(key) or "").strip()
        if body:
            parts.append(f"【{label}】\n{body}")
    return "\n\n".join(parts)


def normalize_plan_description(text: str) -> str:
    """Unescape literal \\n, migrate legacy labels, and ensure headers break onto their own lines."""
    raw = migrate_plan_description_labels((text or "").strip())
    if not raw:
        return ""

    normalized = raw.replace("\\n", "\n").replace("\\t", "\t")
    for _, label in DESCRIPTION_SECTIONS:
        normalized = re.sub(
            rf"【{re.escape(label)}】(?!\n)",
            f"【{label}】\n",
            normalized,
        )
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = normalized.strip()
    if not normalized:
        return ""
    if "【" in normalized:
        sections = parse_plan_description(normalized)
        if any(sections.values()):
            return compose_plan_description(_strip_sections(sections))
    return strip_pixel_dimensions(normalized)


def sanitize_plan_description(text: str) -> str:
    """Normalize structure and remove pixel dimensions from all sections."""
    return normalize_plan_description(text)


def layout_brief_for_subject_position(layout_brief_zh: str) -> str:
    """Extract operator-facing composition text from a layout DSL brief."""
    text = strip_pixel_dimensions((layout_brief_zh or "").strip())
    if not text:
        return ""
    text = _ON_IMAGE_POLICY_RE.sub("", text).strip()
    text = _LAYOUT_REQUIREMENTS_PREFIX_RE.sub("", text).strip()
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def apply_layout_brief_to_description(description: str, layout_brief_zh: str) -> str:
    """Merge layout reference brief into the 【主体位置】 section of a plan description."""
    layout_text = layout_brief_for_subject_position(layout_brief_zh)
    if not layout_text:
        return sanitize_plan_description(description)

    sections = parse_plan_description(description)
    existing = str(sections.get("subject_position") or "").strip()
    if existing and existing not in layout_text and layout_text not in existing:
        sections["subject_position"] = f"{layout_text}\n\n{existing}"
    else:
        sections["subject_position"] = layout_text
    return compose_plan_description(_strip_sections(sections))

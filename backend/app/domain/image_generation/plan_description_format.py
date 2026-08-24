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


_TEMPLATE_DESC_HEADER_RE = re.compile(r"^模板描述\s*[:：]?\s*$")
_TEMPLATE_REGION_HEADER_RE = re.compile(r"^模板分区\s*[:：]?\s*$")
_TEMPLATE_INLINE_HEADER_RE = re.compile(r"^(模板描述|模板分区)\s*[:：]\s*(.*)$")


def strip_embedded_layout_brief(text: str) -> str:
    """Remove pasted 模板描述/模板分区 blocks; keep trailing creative composition notes."""
    raw = (text or "").strip()
    if not raw:
        return ""
    if "模板描述" not in raw and "模板分区" not in raw:
        return raw

    lines = raw.splitlines()
    out: list[str] = []
    mode: str | None = None  # "desc" | "regions"
    for line in lines:
        stripped = line.strip()
        inline = _TEMPLATE_INLINE_HEADER_RE.match(stripped)
        if inline:
            mode = "desc" if inline.group(1) == "模板描述" else "regions"
            rest = (inline.group(2) or "").strip()
            if rest and mode == "regions" and not rest.startswith("-"):
                # Rare: header with creative text on same line
                mode = None
                out.append(rest)
            continue
        if _TEMPLATE_DESC_HEADER_RE.match(stripped):
            mode = "desc"
            continue
        if _TEMPLATE_REGION_HEADER_RE.match(stripped):
            mode = "regions"
            continue
        if mode == "desc":
            # Skip structure prose until next header or creative section
            if stripped.startswith("【"):
                mode = None
                out.append(line)
            continue
        if mode == "regions":
            if not stripped or stripped.startswith("-"):
                continue
            if stripped.startswith("【"):
                mode = None
                out.append(line)
                continue
            # End of region list → keep this line as creative residue
            mode = None
            out.append(line)
            continue
        out.append(line)

    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    if cleaned in {":", "：", "-", "—"}:
        return ""
    return cleaned


def apply_layout_brief_to_description(description: str, layout_brief_zh: str) -> str:
    """Merge layout reference brief into the 【主体位置】 section (exactly once).

    LLM often pastes 模板描述/分区 into 【主体位置】; strip those copies first, then
    write the authoritative layout brief once. Keep any remaining creative notes.
    """
    layout_text = layout_brief_for_subject_position(layout_brief_zh)
    if not layout_text:
        return sanitize_plan_description(description)

    sections = parse_plan_description(description)
    existing = strip_embedded_layout_brief(str(sections.get("subject_position") or ""))
    # Also drop residue that is a near-duplicate of the layout brief
    if existing and (
        existing in layout_text
        or layout_text in existing
        or _layout_near_duplicate(existing, layout_text)
    ):
        existing = ""
    if existing:
        sections["subject_position"] = f"{layout_text}\n\n{existing}"
    else:
        sections["subject_position"] = layout_text
    return compose_plan_description(_strip_sections(sections))


def _layout_near_duplicate(a: str, b: str, *, min_overlap: float = 0.72) -> bool:
    """True when two layout-ish texts share most non-trivial lines (bbox diffs OK)."""
    def _lines(text: str) -> set[str]:
        out: set[str] = set()
        for line in text.splitlines():
            # Normalize bbox numbers so h=30 vs h=10 still compare as same region line
            norm = re.sub(r"\d+(?:\.\d+)?", "#", line.strip())
            norm = re.sub(r"\s+", "", norm)
            if len(norm) >= 8:
                out.add(norm)
        return out

    la, lb = _lines(a), _lines(b)
    if not la or not lb:
        return False
    overlap = len(la & lb) / max(1, min(len(la), len(lb)))
    return overlap >= min_overlap

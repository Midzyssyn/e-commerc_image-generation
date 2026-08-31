"""Deterministic Chinese layout brief → English prompt block (no LLM)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from backend.app.domain.image_generation.layout.layout_composer import resolve_layout_asset_by_variant
from backend.app.domain.image_generation.layout.layout_dsl_loader import (
    LAYOUT_ZH_SECTIONS,
    normalize_prompt_fragment_zh,
    parse_prompt_fragment_zh_sections,
)

LAYOUT_SECTION_HEADER = "LAYOUT REQUIREMENTS (MUST FOLLOW EXACTLY):"
_LAYOUT_HEADER_MARKER = LAYOUT_SECTION_HEADER.lower()
TEXT_READABILITY_MARKER = "TEXT READABILITY (CRITICAL)"
TEXT_READABILITY_LINE = (
    f"- {TEXT_READABILITY_MARKER}: Each on-image text zone must sit on a clean, "
    "uncluttered background; do NOT place text over products, props, hands, "
    "or busy scene elements; ensure high contrast and full readability."
)

_SECTION_EN_LABELS: Dict[str, str] = {
    "layout": "Layout",
    "product_zone": "Product zone",
    "scene_zone": "Scene zone",
    "text_hierarchy": "Text hierarchy",
    "visual_flow": "Visual flow",
    "other": "Other",
}

_RE_LEFT_PCT = re.compile(r"左.*?(\d+)\s*%")
_RE_RIGHT_PCT = re.compile(r"右.*?(\d+)\s*%")
_RE_CENTER_RANGE_PCT = re.compile(
    r"(?:居中|中).*?(\d+)\s*[–\-—]\s*(\d+)\s*%|约占.*?(\d+)\s*[–\-—]\s*(\d+)\s*%"
)
_RE_SINGLE_PCT = re.compile(r"(\d+)\s*%")
_RE_HORIZONTAL = re.compile(r"横版")
_RE_NO_INFOGRAPHIC = re.compile(r"禁止.*信息图|不含.*UI|全部\s*copy\s*为空|不添加信息图")
_RE_ON_IMAGE_POLICY = re.compile(r"仅当.*提供了确切字符串|ON-IMAGE.*文案策略")
_RE_NO_LIFESTYLE = re.compile(r"不含\s*lifestyle|禁止.*人物|无人物")
_RE_RESERVE_TEXT_ZONE = re.compile(r"保留.*?文案区|文字区|标题区")
_RE_TEXT_READABILITY = re.compile(
    r"文案.*(?:后方|背后|后面)|背后.*(?:物品|产品|道具)|"
    r"不得.*(?:遮挡|覆盖).*文案|可读性|不能.*看不清"
)


def _normalize_brief(text: str) -> str:
    return normalize_prompt_fragment_zh((text or "").strip())


def _matches_asset_zh(brief_zh: str, asset_zh: str) -> bool:
    return _normalize_brief(brief_zh) == _normalize_brief(asset_zh)


def _render_line(line: str) -> Tuple[Optional[str], bool]:
    """Return (english_line, matched). Unmatched lines use fallback format."""
    stripped = (line or "").strip()
    if not stripped:
        return None, True

    if _RE_ON_IMAGE_POLICY.search(stripped):
        return (
            "- Render on-image text ONLY when the exact string is provided via user "
            "template form inputs; leave blank zones empty; do NOT invent placeholder text.",
            True,
        )

    if _RE_NO_INFOGRAPHIC.search(stripped):
        return (
            "- When ALL copy fields are empty: render clean product/scene photography ONLY; "
            "do NOT add infographic UI chrome (callouts, icon rows, empty label zones, banners).",
            True,
        )

    if _RE_NO_LIFESTYLE.search(stripped):
        return (
            "- Do NOT include lifestyle scenes, human figures, or dual-scene comparisons.",
            True,
        )

    if _RE_HORIZONTAL.search(stripped):
        return ("- Use a horizontal layout composition.", True)

    match = _RE_LEFT_PCT.search(stripped)
    if match:
        pct = match.group(1)
        return (
            f"- Product occupies approximately {pct}% of the left side of the frame.",
            True,
        )

    match = _RE_RIGHT_PCT.search(stripped)
    if match:
        pct = match.group(1)
        return (
            f"- Product occupies approximately {pct}% of the right side of the frame.",
            True,
        )

    match = _RE_CENTER_RANGE_PCT.search(stripped)
    if match:
        low = match.group(1) or match.group(3)
        high = match.group(2) or match.group(4)
        if low and high:
            return (
                f"- Product centered, approximately {low}-{high}% of frame height.",
                True,
            )

    if _RE_TEXT_READABILITY.search(stripped):
        return (TEXT_READABILITY_LINE, True)

    if _RE_RESERVE_TEXT_ZONE.search(stripped):
        return (
            "- Reserve optional text zones only when corresponding copy fields are provided; "
            "leave zones blank otherwise.",
            True,
        )

    if _RE_SINGLE_PCT.search(stripped) and ("产品" in stripped or "product" in stripped.lower()):
        pct = _RE_SINGLE_PCT.search(stripped)
        if pct:
            return (
                f"- Product occupies approximately {pct.group(1)}% of the frame.",
                True,
            )

    return f"- [layout] {stripped}", False


def _render_section(section_key: str, content: str) -> List[str]:
    lines: List[str] = []
    label = _SECTION_EN_LABELS.get(section_key, section_key)
    section_lines = [ln.strip() for ln in (content or "").splitlines() if ln.strip()]
    if not section_lines:
        return lines

    rendered: List[str] = []
    for line in section_lines:
        english, _ = _render_line(line)
        if english:
            rendered.append(english)

    if rendered:
        lines.append(f"{label}:")
        lines.extend(rendered)
    return lines


def _render_sections_to_en(sections: Dict[str, str]) -> str:
    body_lines: List[str] = []
    for key, _ in LAYOUT_ZH_SECTIONS:
        body_lines.extend(_render_section(key, sections.get(key, "")))

    if not body_lines:
        return ""

    return LAYOUT_SECTION_HEADER + "\n" + "\n".join(body_lines)


def _render_freeform_brief(brief_zh: str) -> str:
    """Render legacy unlabeled Chinese brief line-by-line."""
    lines = [ln.strip() for ln in brief_zh.splitlines() if ln.strip()]
    if not lines:
        return ""

    rendered: List[str] = []
    for line in lines:
        english, _ = _render_line(line)
        if english:
            rendered.append(english)

    if not rendered:
        return ""

    return LAYOUT_SECTION_HEADER + "\n" + "\n".join(rendered)


def _mentions_text_zones(text: str) -> bool:
    lowered = (text or "").lower()
    keywords = (
        "文案",
        "文字",
        "标题",
        "text zone",
        "headline",
        "callout",
        "label",
        "banner",
        "卖点",
    )
    return any(keyword in lowered for keyword in keywords)


def _ensure_layout_text_readability(block: str, source_zh: str) -> str:
    """Append text-zone readability rule when layout brief involves on-image text areas."""
    text = (block or "").strip()
    if not text:
        return ""
    if TEXT_READABILITY_MARKER.lower() in text.lower():
        return text
    if not _mentions_text_zones(source_zh) and not _mentions_text_zones(text):
        return text
    return f"{text}\n{TEXT_READABILITY_LINE}"


def render_layout_brief_to_en(
    layout_brief_zh: str,
    *,
    layout_variant: str = "",
) -> str:
    """Convert Chinese layout brief to English prompt block deterministically."""
    source = (layout_brief_zh or "").strip()
    if not source:
        return ""

    variant = (layout_variant or "").strip()
    if variant:
        asset = resolve_layout_asset_by_variant(variant)
        if asset is not None:
            asset_zh = (asset.prompt_fragment_zh or "").strip()
            asset_en = (asset.prompt_fragment or "").strip()
            if asset_en and asset_zh and _matches_asset_zh(source, asset_zh):
                if asset_en.startswith("Layout Requirements"):
                    return _ensure_layout_text_readability(asset_en, source)
                block = f"{LAYOUT_SECTION_HEADER}\n{asset_en}"
                return _ensure_layout_text_readability(block, source)

    normalized = _normalize_brief(source)
    sections = parse_prompt_fragment_zh_sections(normalized)
    has_sections = any((sections.get(key) or "").strip() for key, _ in LAYOUT_ZH_SECTIONS)

    if has_sections:
        rendered = _render_sections_to_en(sections)
        if rendered:
            return _ensure_layout_text_readability(rendered, source)

    return _ensure_layout_text_readability(_render_freeform_brief(normalized), source)


def _layout_already_present(prompt: str) -> bool:
    upper = (prompt or "").upper()
    return _LAYOUT_HEADER_MARKER.upper() in upper or "LAYOUT REQUIREMENTS:" in upper


def append_layout_rule_to_prompt(prompt: str, layout_en: str) -> str:
    """Append deterministic layout block to final image prompt."""
    block = (layout_en or "").strip()
    base = (prompt or "").strip()
    if not block:
        return base
    if _layout_already_present(base):
        return base
    if not base:
        return block
    return f"{base}\n\n{block}"

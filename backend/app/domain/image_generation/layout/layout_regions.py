"""Structured layout regions with bbox% hard constraints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from backend.app.domain.image_generation.layout.layout_prompt_renderer import LAYOUT_SECTION_HEADER

ALLOWED_ROLES = frozenset({"product", "text", "scene", "callout", "panel", "other"})
ALLOWED_ORIENTATIONS = frozenset({"landscape", "portrait", "square"})
ALLOWED_SHAPE_TYPES = frozenset({"rect", "rounded_rect", "slant_rect", "curved_panel"})
ALLOWED_CONTENT_TYPES = frozenset({"text_header", "photo_panel", "other"})
ALLOWED_TEXT_STYLES = frozenset({"none", "dark_translucent_bar", "overlay_plain"})
COORDINATE_GRID_MARKER = "COORDINATE GRID"
STRUCTURE_PROMPT_MARKER = "STRUCTURE PROMPT"


def _clamp_pct(value: Any, *, default: float = 0.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        num = default
    return max(0.0, min(100.0, num))


def _slug_id(raw: str, fallback: str) -> str:
    text = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in (raw or "").strip().lower())
    text = text.strip("_") or fallback
    return text[:64]


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _infer_content_type(role: str, raw: Any) -> str:
    explicit = str(raw or "").strip().lower()
    if explicit in ALLOWED_CONTENT_TYPES:
        return explicit
    if role == "text":
        return "text_header"
    if role in {"product", "panel", "scene"}:
        return "photo_panel"
    return "other"


def _normalize_shape_type(raw: Any) -> str:
    shape = str(raw or "rect").strip().lower()
    if shape not in ALLOWED_SHAPE_TYPES:
        return "rect"
    return shape


def _normalize_corner_radius(shape_type: str, raw: Any) -> int:
    if shape_type == "rect":
        return 0
    radius = _safe_int(raw, -1)
    if radius < 0:
        return 6 if shape_type == "rounded_rect" else 0
    return max(0, radius)


def _normalize_text_style(raw: Any) -> str:
    style = str(raw or "none").strip().lower()
    if style not in ALLOWED_TEXT_STYLES:
        return "none"
    return style


def _derive_layer_sequence(regions: List[Dict[str, Any]], raw_sequence: Any) -> List[str]:
    known_ids = {str(r.get("id") or "") for r in regions}
    ordered: List[str] = []
    if isinstance(raw_sequence, list):
        for item in raw_sequence:
            rid = _slug_id(str(item or ""), "")
            if rid and rid in known_ids and rid not in ordered:
                ordered.append(rid)
    remaining = sorted(
        regions,
        key=lambda r: (int(r.get("z_index") or 0), str(r.get("id") or "")),
    )
    for region in remaining:
        rid = str(region.get("id") or "")
        if rid and rid not in ordered:
            ordered.append(rid)
    return ordered


def normalize_regions_rules(rules: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Normalize rules dict: clamp bbox, coerce roles, preserve geometry fields."""
    raw = dict(rules or {}) if isinstance(rules, dict) else {}
    canvas_raw = raw.get("canvas") if isinstance(raw.get("canvas"), dict) else {}
    orientation = str(canvas_raw.get("orientation") or "landscape").strip().lower()
    if orientation not in ALLOWED_ORIENTATIONS:
        orientation = "landscape"
    canvas_out: Dict[str, Any] = {"orientation": orientation}
    aspect_ratio = str(canvas_raw.get("aspect_ratio") or "").strip()
    if aspect_ratio:
        canvas_out["aspect_ratio"] = aspect_ratio
    background = str(canvas_raw.get("background") or "").strip()
    if background:
        canvas_out["background"] = background

    regions_out: List[Dict[str, Any]] = []
    regions_raw = raw.get("regions")
    if not isinstance(regions_raw, list):
        regions_raw = []

    for index, item in enumerate(regions_raw):
        if not isinstance(item, dict):
            continue
        bbox_raw = item.get("bbox") if isinstance(item.get("bbox"), dict) else {}
        x = _clamp_pct(bbox_raw.get("x"), default=0.0)
        y = _clamp_pct(bbox_raw.get("y"), default=0.0)
        w = _clamp_pct(bbox_raw.get("w"), default=0.0)
        h = _clamp_pct(bbox_raw.get("h"), default=0.0)
        if w <= 0 or h <= 0:
            continue
        if x + w > 100.0:
            w = max(0.0, 100.0 - x)
        if y + h > 100.0:
            h = max(0.0, 100.0 - y)
        if w <= 0 or h <= 0:
            continue

        role = str(item.get("role") or "other").strip().lower()
        if role not in ALLOWED_ROLES:
            role = "other"
        region_id = _slug_id(str(item.get("id") or ""), f"region_{index + 1}")
        shape_type = _normalize_shape_type(item.get("shape_type"))
        region: Dict[str, Any] = {
            "id": region_id,
            "role": role,
            "bbox": {
                "x": round(x, 2),
                "y": round(y, 2),
                "w": round(w, 2),
                "h": round(h, 2),
            },
            "z_index": _safe_int(item.get("z_index"), index + 1),
            "shape_type": shape_type,
            "corner_radius": _normalize_corner_radius(shape_type, item.get("corner_radius")),
            "content_type": _infer_content_type(role, item.get("content_type")),
            "text_style": _normalize_text_style(item.get("text_style")),
        }
        geometry_notes = str(item.get("geometry_notes") or "").strip()
        if geometry_notes:
            region["geometry_notes"] = geometry_notes[:200]
        note = str(item.get("note") or "").strip()
        if note:
            region["note"] = note
        if role == "text":
            region["text_level"] = _safe_int(item.get("text_level"), 1)
        regions_out.append(region)

    # Preserve other legacy keys but overwrite canvas/regions/geometry meta.
    out = dict(raw)
    out["canvas"] = canvas_out
    out["regions"] = regions_out
    global_layout = str(raw.get("global_layout") or "").strip()
    if global_layout:
        out["global_layout"] = global_layout
    else:
        out.pop("global_layout", None)
    out["layer_sequence"] = _derive_layer_sequence(regions_out, raw.get("layer_sequence"))
    return out


def validate_regions_rules(rules: Optional[Dict[str, Any]]) -> None:
    """Raise ValueError when regions are missing or lack a product zone."""
    normalized = normalize_regions_rules(rules)
    regions = normalized.get("regions") or []
    if not regions:
        raise ValueError("layout rules.regions 为空：必须提供至少一个带 bbox% 的分区")
    if not any(str(r.get("role") or "") == "product" for r in regions):
        raise ValueError("layout rules.regions 缺少 role=product 的产品分区")


def has_regions(rules: Optional[Dict[str, Any]]) -> bool:
    try:
        validate_regions_rules(rules)
        return True
    except ValueError:
        return False


def list_photo_panels(rules: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return photo/product panel regions (normalized), preferring content_type=photo_panel."""
    normalized = normalize_regions_rules(rules)
    regions = list(normalized.get("regions") or [])
    photo_panels = [r for r in regions if str(r.get("content_type") or "") == "photo_panel"]
    if photo_panels:
        return photo_panels
    return [r for r in regions if str(r.get("role")) in {"product", "panel", "scene"}]


def count_photo_panels(rules: Optional[Dict[str, Any]]) -> int:
    """Count photo/product panels for creative planning / structure prompts."""
    return len(list_photo_panels(rules))


def list_photo_panel_ids(rules: Optional[Dict[str, Any]]) -> List[str]:
    """Ordered photo/product panel region ids."""
    return [str(r.get("id") or "") for r in list_photo_panels(rules) if str(r.get("id") or "")]


def render_structure_prompts(rules: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """Deterministic Structure Prompt (EN, ZH) from normalized rules — layout only."""
    normalized = normalize_regions_rules(rules)
    regions = list(normalized.get("regions") or [])
    if not regions:
        return "", ""

    canvas = normalized.get("canvas") or {}
    orientation = str(canvas.get("orientation") or "landscape")
    aspect = str(canvas.get("aspect_ratio") or "").strip()
    background = str(canvas.get("background") or "").strip()
    global_layout = str(normalized.get("global_layout") or "").strip()
    layer_sequence = [str(x) for x in (normalized.get("layer_sequence") or []) if str(x).strip()]

    by_id = {str(r.get("id") or ""): r for r in regions}
    photo_panels = list_photo_panels(normalized)
    text_regions = [r for r in regions if str(r.get("content_type") or "") == "text_header"]
    shape_counts: Dict[str, int] = {}
    for region in photo_panels or regions:
        shape = str(region.get("shape_type") or "rect")
        shape_counts[shape] = shape_counts.get(shape, 0) + 1

    # --- English ---
    en_parts: List[str] = []
    canvas_en = f"Canvas orientation: {orientation}"
    if aspect:
        canvas_en += f", aspect ratio ~{aspect}"
    if background:
        canvas_en += f", background: {background}"
    en_parts.append(canvas_en + ".")
    if global_layout:
        en_parts.append(f"Global layout: {global_layout}.")
    if text_regions:
        en_parts.append(
            f"Text header layers ({len(text_regions)}): "
            + ", ".join(str(r.get("id")) for r in text_regions)
            + "."
        )
    panel_n = len(photo_panels)
    if panel_n:
        shape_bits = ", ".join(f"{k}×{v}" for k, v in sorted(shape_counts.items()))
        en_parts.append(
            f"{panel_n} photo/product panels; shape mix: {shape_bits}. "
            "Panels keep even gaps; do not invent large overlaps unless geometry_notes say so."
        )
    for region in regions:
        shape = str(region.get("shape_type") or "rect")
        radius = int(region.get("corner_radius") or 0)
        notes = str(region.get("geometry_notes") or "").strip()
        style = str(region.get("text_style") or "none")
        line = (
            f"- {region.get('id')} [{region.get('role')}/{region.get('content_type')}]: "
            f"shape={shape}, corner_radius={radius}, z={region.get('z_index')}, "
            f"text_style={style}"
        )
        if notes:
            line += f"; geometry: {notes}"
        en_parts.append(line)
    if layer_sequence:
        en_parts.append(
            "Layer sequence (bottom → top): " + " → ".join(layer_sequence) + "."
        )
    en_parts.append(
        "Draw layers strictly bottom-to-top per layer_sequence; "
        "honor panel outlines (curved_panel must NOT become sharp-corner flat rects)."
    )
    en = "\n".join(en_parts)

    # --- Chinese ---
    orient_zh = {"landscape": "横向", "portrait": "纵向", "square": "方形"}.get(
        orientation, orientation
    )
    zh_parts: List[str] = []
    canvas_zh = f"画布：{orient_zh}"
    if aspect:
        canvas_zh += f"，宽高比约 {aspect}"
    if background:
        canvas_zh += f"，背景 {background}"
    zh_parts.append(canvas_zh + "。")
    if global_layout:
        zh_parts.append(f"整体排布：{global_layout}。")
    if text_regions:
        zh_parts.append(
            "顶部/外置标题图层："
            + "、".join(str(r.get("id")) for r in text_regions)
            + "（靠上层）。"
        )
    if panel_n:
        zh_parts.append(
            f"{panel_n} 块照片/产品面板；外形统计："
            + "、".join(f"{k}×{v}" for k, v in sorted(shape_counts.items()))
            + "；面板之间留均匀间隙，无大面积重叠（除非 geometry_notes 写明）。"
        )
    shape_label = {
        "rect": "直角矩形",
        "rounded_rect": "圆角矩形",
        "slant_rect": "倾斜面板",
        "curved_panel": "弧形浮层面板",
    }
    style_label = {
        "none": "无底栏",
        "dark_translucent_bar": "深色半透明横条底栏",
        "overlay_plain": "画面内直接叠字无底栏",
    }
    for region in regions:
        shape = str(region.get("shape_type") or "rect")
        notes = str(region.get("geometry_notes") or "").strip()
        style = str(region.get("text_style") or "none")
        line = (
            f"- {region.get('id')}：{shape_label.get(shape, shape)}，"
            f"圆角={int(region.get('corner_radius') or 0)}，"
            f"层级z={region.get('z_index')}，文字样式={style_label.get(style, style)}"
        )
        if notes:
            line += f"；轮廓：{notes}"
        zh_parts.append(line)
    if layer_sequence:
        named = [by_id[i]["id"] if i in by_id else i for i in layer_sequence]
        zh_parts.append("图层顺序（底层→顶层）：" + " → ".join(named) + "。")
    zh_parts.append(
        "按 layer_sequence 自底向上绘制；面板外轮廓必须遵循 shape_type，"
        "禁止把 curved_panel 画成直角平板。"
    )
    zh = "\n".join(zh_parts)
    return en, zh


def render_regions_to_layout_en(
    rules: Optional[Dict[str, Any]],
    *,
    copy_assignments: Optional[Dict[str, List[str]]] = None,
) -> str:
    """Render normalized regions into LAYOUT REQUIREMENTS coordinate hard block.

    ``copy_assignments`` maps region_id → list of '文案N: \"text\"' strings.
    """
    normalized = normalize_regions_rules(rules)
    try:
        validate_regions_rules(normalized)
    except ValueError:
        return ""

    canvas = normalized.get("canvas") or {}
    orientation = str(canvas.get("orientation") or "landscape")
    layer_sequence = [str(x) for x in (normalized.get("layer_sequence") or []) if str(x).strip()]
    by_id = {str(r.get("id") or ""): r for r in (normalized.get("regions") or [])}
    if layer_sequence:
        regions = [by_id[rid] for rid in layer_sequence if rid in by_id]
        for region in normalized.get("regions") or []:
            if region not in regions:
                regions.append(region)
    else:
        regions = list(normalized.get("regions") or [])
        regions.sort(key=lambda r: (int(r.get("z_index") or 0), str(r.get("id") or "")))

    assignments = {
        str(k): list(v)
        for k, v in (copy_assignments or {}).items()
        if str(k).strip() and v
    }

    lines = [
        LAYOUT_SECTION_HEADER,
        f"Canvas orientation: {orientation}.",
    ]
    aspect = str(canvas.get("aspect_ratio") or "").strip()
    background = str(canvas.get("background") or "").strip()
    if aspect:
        lines.append(f"Canvas aspect ratio: {aspect}.")
    if background:
        lines.append(f"Canvas background: {background}.")
    global_layout = str(normalized.get("global_layout") or "").strip()
    if global_layout:
        lines.append(f"Global layout: {global_layout}.")
    if layer_sequence:
        lines.append("Layer sequence (bottom → top): " + " → ".join(layer_sequence) + ".")
    lines.append(f"{COORDINATE_GRID_MARKER} (% of full frame, origin top-left):")
    for region in regions:
        bbox = region["bbox"]
        x = float(bbox["x"])
        y = float(bbox["y"])
        w = float(bbox["w"])
        h = float(bbox["h"])
        x2 = round(x + w, 2)
        y2 = round(y + h, 2)
        role = region["role"]
        rid = region["id"]
        shape = str(region.get("shape_type") or "rect")
        radius = int(region.get("corner_radius") or 0)
        extras = [
            f"shape={shape}",
            f"corner_radius={radius}",
            f"z_index={region.get('z_index')}",
        ]
        if role == "text" and region.get("text_level") is not None:
            extras.append(f"text_level={region['text_level']}")
        content_type = str(region.get("content_type") or "").strip()
        if content_type:
            extras.append(f"content_type={content_type}")
        text_style = str(region.get("text_style") or "none")
        if text_style and text_style != "none":
            extras.append(f"text_style={text_style}")
        note = str(region.get("note") or "").strip()
        geometry_notes = str(region.get("geometry_notes") or "").strip()
        note_suffix = ""
        if geometry_notes:
            note_suffix += f" — geometry: {geometry_notes}"
        if note:
            note_suffix += f" — {note}"
        assigned = assignments.get(str(rid) or "")
        if assigned:
            note_suffix += f" — assigned_copy={'; '.join(assigned)}"
        lines.append(
            f"- [{role}] {rid}: x={x:g}–{x2:g}, y={y:g}–{y2:g} "
            f"(w={w:g}, h={h:g}), {', '.join(extras)}{note_suffix}"
        )
    lines.extend(
        [
            "HARD CONSTRAINTS:",
            "- Place product / text / panels ONLY inside assigned regions; do not shift region boundaries.",
            "- COORDINATE GRID is the authoritative geometry; follow region bboxes exactly.",
            "- Draw layers bottom-to-top following layer_sequence; higher z_index is in front.",
            "- Honor shape_type outlines: curved_panel must keep soft bowed edges, not sharp-corner flat rects.",
            "- Do NOT invent extra panels or text zones outside listed regions.",
            "- Product appearance follows product reference images; on-image copy follows template_inputs.",
            "- When assigned_copy is present on a region, render that verbatim copy ONLY inside that region; "
            "do not pile multiple 文案N strings into one corner.",
        ]
    )
    return "\n".join(lines)


def format_regions_summary_zh(rules: Optional[Dict[str, Any]]) -> str:
    """Short Chinese summary for Dashboard preview."""
    normalized = normalize_regions_rules(rules)
    regions = normalized.get("regions") or []
    if not regions:
        return "（无分区坐标）"
    parts: List[str] = []
    for region in regions:
        bbox = region["bbox"]
        shape = str(region.get("shape_type") or "rect")
        parts.append(
            f"{region['id']}[{region['role']}/{shape}] "
            f"x={bbox['x']:g} y={bbox['y']:g} w={bbox['w']:g} h={bbox['h']:g}"
        )
    return "；".join(parts)


def format_regions_block_zh(rules: Optional[Dict[str, Any]]) -> str:
    """Multi-line Chinese region list for planning LLM / soft-merge briefs."""
    normalized = normalize_regions_rules(rules)
    regions = normalized.get("regions") or []
    if not regions:
        return ""
    lines: List[str] = []
    for region in regions:
        bbox = region["bbox"]
        shape = str(region.get("shape_type") or "rect")
        line = (
            f"- {region['id']}[{region['role']}/{shape}]: "
            f"x={bbox['x']:g} y={bbox['y']:g} w={bbox['w']:g} h={bbox['h']:g}"
        )
        notes = str(region.get("geometry_notes") or "").strip()
        if notes:
            line += f"；{notes}"
        lines.append(line)
    return "\n".join(lines)


def format_paired_layout_brief_zh(
    *,
    prompt_fragment_zh: str = "",
    prompt_fragment: str = "",
    rules: Optional[Dict[str, Any]] = None,
    fallback_name: str = "",
    structure_prompt_zh: str = "",
) -> str:
    """Paired 模板描述 + 模板分区 block for creative planning (ZH)."""
    desc = (
        (structure_prompt_zh or "").strip()
        or (prompt_fragment_zh or "").strip()
        or (prompt_fragment or "").strip()
    )
    if not desc:
        _, zh_struct = render_structure_prompts(rules)
        desc = zh_struct.strip()
    if not desc:
        name = (fallback_name or "排版模板").strip()
        desc = (
            f"{name}：横版/网格版版式布局；产品为视觉焦点并保持合理比例；"
            f"文字区域与标注位置按标准电商信息图层级排列。"
        )
    region_block = format_regions_block_zh(rules)
    parts = [f"模板描述:\n{desc}"]
    if region_block:
        parts.append(f"模板分区:\n{region_block}")
    return "\n\n".join(parts)


def format_paired_layout_brief_en(
    *,
    prompt_fragment: str = "",
    prompt_fragment_zh: str = "",
    rules: Optional[Dict[str, Any]] = None,
    fallback_name: str = "",
    structure_prompt_en: str = "",
) -> str:
    """Paired template description + regions block (EN primary, ZH fallback)."""
    desc = (
        (structure_prompt_en or "").strip()
        or (prompt_fragment or "").strip()
        or (prompt_fragment_zh or "").strip()
    )
    if not desc:
        en_struct, _ = render_structure_prompts(rules)
        desc = en_struct.strip()
    if not desc:
        name = (fallback_name or "layout template").strip()
        desc = (
            f"{name}: grid/infographic layout; product as visual focus at realistic scale; "
            "text zones follow standard ecommerce hierarchy."
        )
    region_block = format_regions_block_zh(rules)
    parts = [f"Template description:\n{desc}"]
    if region_block:
        parts.append(f"Template regions:\n{region_block}")
    return "\n\n".join(parts)

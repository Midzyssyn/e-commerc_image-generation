"""Streamlit size picker dialog for product image planning slots."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import streamlit as st

from src.listing.image_generation.image_size import (
    APLUS_PRESET_RATIOS,
    PRESET_RATIOS,
    RATIO_PRESET_CUSTOM,
    SIZE_MODE_AUTO,
    SIZE_MODE_CUSTOM,
    SIZE_MODE_TIER_RATIO,
    TIER_PIXEL_BUDGETS,
    apply_slot_size_to_item,
    build_size_draft_from_item,
    format_aplus_display_label,
    format_size_label,
    normalize_delivery_size,
    resolve_from_draft,
    resolve_slot_size_from_item,
)
from src.listing.image_generation.size_profile_loader import load_default_aplus_size_profiles
from src.listing.image_generation.slot_dimensions import default_dimensions_for_type
from src.observability.dashboard.pages.image_gen.session import (
    current_mode,
    mget,
    mset,
    sk,
)
from src.observability.dashboard.pages.image_gen.stage_impact_hints import (
    render_page_section_hint,
)
from src.observability.dashboard.pages.image_gen.size_picker_styles import (
    APLUS_CUSTOM_HINT,
    AUTO_ICON_SVG,
    INFO_ICON_SVG,
    SIZE_LIMIT_TEXT,
    SIZE_PICKER_CSS,
    WARN_ICON_SVG,
)

def _inject_size_picker_css() -> None:
    st.markdown(SIZE_PICKER_CSS, unsafe_allow_html=True)


def _is_aplus_mode() -> bool:
    return current_mode() == "aplus"


def _open_size_picker(image_type: str, index: int, item: Dict[str, Any]) -> None:
    mset("size_picker_target", {"image_type": image_type, "index": index})
    mset("size_picker_draft", build_size_draft_from_item(item, image_type))


def _clear_size_picker() -> None:
    mset("size_picker_target", None)
    mset("size_picker_draft", None)


def _get_draft() -> Dict[str, Any]:
    draft = mget("size_picker_draft")
    return dict(draft) if isinstance(draft, dict) else {}


def _set_draft(draft: Dict[str, Any]) -> None:
    mset("size_picker_draft", draft)


def _apply_draft_to_plan(image_type: str, index: int, draft: Dict[str, Any]) -> None:
    plan = dict(mget("product_image_plan") or {})
    image_plan = list(plan.get("image_plan") or [])
    if index < 0 or index >= len(image_plan):
        return
    item = dict(image_plan[index])
    if str(item.get("image_type") or "") != image_type:
        for idx, raw in enumerate(image_plan):
            if isinstance(raw, dict) and str(raw.get("image_type") or "") == image_type:
                index = idx
                item = dict(raw)
                break
    result = resolve_from_draft(draft, image_type)
    image_plan[index] = apply_slot_size_to_item(item, result)
    plan["image_plan"] = image_plan
    mset("product_image_plan", plan)



def _render_dialog_header(current_label: str, image_type: str) -> None:
    st.markdown(
        f'<p class="sp-header-title">设置图像尺寸</p>'
        f'<p class="sp-header-sub">当前：{current_label}</p>'
        f'<p class="sp-header-slot">槽位：{image_type}</p>',
        unsafe_allow_html=True,
    )


def _render_auto_hero(*, aplus: bool, image_type: str) -> None:
    if aplus:
        defaults = load_default_aplus_size_profiles()
        title = "模块默认尺寸"
        desc = (
            f"使用 A+ 默认交付：{format_size_label(defaults[0].width, defaults[0].height)}"
            f" → {format_size_label(defaults[1].width, defaults[1].height)}"
        )
    else:
        w, h = default_dimensions_for_type(image_type)
        title = "自动尺寸"
        desc = f"使用本槽位推荐尺寸 {format_size_label(w, h)}"

    st.markdown(
        f'<div class="sp-auto-hero">'
        f'<div class="sp-auto-icon">{AUTO_ICON_SVG}</div>'
        f'<p class="sp-auto-title">{title}</p>'
        f'<p class="sp-auto-desc">{desc}</p>'
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_constraint_info_card(*, aplus_custom: bool = False) -> None:
    text = SIZE_LIMIT_TEXT
    if aplus_custom:
        text = text + "\n" + APLUS_CUSTOM_HINT
    st.markdown(
        f'<div class="sp-info-card">{INFO_ICON_SVG}'
        f'<div style="white-space:pre-line;">{text}</div></div>',
        unsafe_allow_html=True,
    )


def _render_preview_footer(
    display_text: str,
    *,
    clamped: bool = False,
    clamp_message: str = "",
    readonly_line: str = "",
) -> None:
    warn_html = ""
    if clamped and clamp_message:
        warn_html = (
            f'<span class="sp-preview-warn" title="{clamp_message}">{WARN_ICON_SVG}</span>'
        )
    readonly_html = (
        f'<p class="sp-readonly">{readonly_line}</p>' if readonly_line else ""
    )
    st.markdown(
        f'<div class="sp-preview-box">'
        f'<p class="sp-preview-label">将使用</p>'
        f'<div class="sp-preview-value">'
        f'<span class="sp-preview-mono">{display_text}</span>{warn_html}'
        f"</div>{readonly_html}</div>",
        unsafe_allow_html=True,
    )


def _custom_valid(draft: Dict[str, Any], *, aplus: bool) -> Tuple[bool, str]:
    try:
        w = int(draft.get("width") or 0)
        h = int(draft.get("height") or 0)
        if w <= 0 or h <= 0:
            return False, "内容尺寸宽高须为正整数"
        normalize_delivery_size(w, h)
        if aplus:
            bw = int(draft.get("size_b_width") or 0)
            bh = int(draft.get("size_b_height") or 0)
            if bw <= 0 or bh <= 0:
                return False, "第二档交付尺寸须为正整数"
            norm_a = normalize_delivery_size(w, h)
            norm_b = normalize_delivery_size(bw, bh)
            if norm_b.width < norm_a.width or norm_b.height < norm_a.height:
                return False, "第二档宽、高均不能小于内容画布"
        return True, ""
    except ValueError as exc:
        return False, str(exc)


def _effective_ratio(draft: Dict[str, Any], preset_ratios: Tuple[str, ...]) -> str:
    ratio_key = str(draft.get("ratio_preset") or "")
    if ratio_key == RATIO_PRESET_CUSTOM:
        return str(draft.get("size_ratio") or "16:9")
    if ratio_key and ratio_key in preset_ratios:
        return ratio_key
    current = str(draft.get("size_ratio") or preset_ratios[0])
    if current in preset_ratios:
        draft["ratio_preset"] = current
        return current
    draft["ratio_preset"] = RATIO_PRESET_CUSTOM
    return current


def _render_mode_selector(draft: Dict[str, Any], key_suffix: str) -> str:
    mode = str(draft.get("size_mode") or SIZE_MODE_AUTO)
    options = {
        SIZE_MODE_AUTO: "自动",
        SIZE_MODE_TIER_RATIO: "按比例",
        SIZE_MODE_CUSTOM: "自定义宽高",
    }
    st.markdown('<div class="sp-segment">', unsafe_allow_html=True)
    selected = st.radio(
        "尺寸模式",
        options=list(options.keys()),
        format_func=lambda key: options[key],
        index=list(options.keys()).index(mode) if mode in options else 0,
        horizontal=True,
        key=f"size_picker_mode_{key_suffix}",
        label_visibility="collapsed",
    )
    st.markdown("</div>", unsafe_allow_html=True)
    draft["size_mode"] = selected
    return selected


def _render_tier_selector(
    draft: Dict[str, Any],
    key_suffix: str,
    *,
    section_label: str = "基准分辨率",
) -> str:
    st.markdown(f'<p class="sp-section-label">{section_label}</p>', unsafe_allow_html=True)
    tiers = list(TIER_PIXEL_BUDGETS.keys())
    current = str(draft.get("size_tier") or "2k").lower()
    if current not in tiers:
        current = "2k"
    st.markdown('<div class="sp-tier-grid">', unsafe_allow_html=True)
    cols = st.columns(len(tiers))
    for col, tier in zip(cols, tiers):
        with col:
            label = tier.upper()
            if st.button(
                label,
                key=f"size_tier_{tier}_{key_suffix}",
                type="primary" if tier == current else "secondary",
                width="stretch",
            ):
                draft["size_tier"] = tier
                current = tier
    st.markdown("</div>", unsafe_allow_html=True)
    draft["size_tier"] = current
    return current


def _render_ratio_selector(
    draft: Dict[str, Any],
    key_suffix: str,
    preset_ratios: Tuple[str, ...],
    *,
    section_label: str = "图像比例",
) -> str:
    st.markdown(f'<p class="sp-section-label">{section_label}</p>', unsafe_allow_html=True)
    ratio_preset = str(draft.get("ratio_preset") or preset_ratios[0])
    if ratio_preset not in preset_ratios and ratio_preset != RATIO_PRESET_CUSTOM:
        if str(draft.get("size_ratio") or "") in preset_ratios:
            ratio_preset = str(draft["size_ratio"])
        else:
            ratio_preset = RATIO_PRESET_CUSTOM

    st.markdown('<div class="sp-ratio-grid">', unsafe_allow_html=True)
    ratio_cols = st.columns(4)
    for idx, ratio in enumerate(preset_ratios):
        with ratio_cols[idx % 4]:
            if st.button(
                ratio,
                key=f"size_ratio_{ratio.replace(':', '_')}_{key_suffix}",
                type="primary" if ratio_preset == ratio else "secondary",
                width="stretch",
            ):
                draft["ratio_preset"] = ratio
                draft["size_ratio"] = ratio
                ratio_preset = ratio
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="sp-ratio-custom">', unsafe_allow_html=True)
    if st.button(
        "自定义比例",
        key=f"size_ratio_custom_toggle_{key_suffix}",
        type="primary" if ratio_preset == RATIO_PRESET_CUSTOM else "secondary",
        width="stretch",
    ):
        draft["ratio_preset"] = RATIO_PRESET_CUSTOM
        ratio_preset = RATIO_PRESET_CUSTOM
    st.markdown("</div>", unsafe_allow_html=True)

    draft["ratio_preset"] = ratio_preset
    if ratio_preset == RATIO_PRESET_CUSTOM:
        st.markdown(
            '<p class="sp-section-label">输入自定义比例</p>',
            unsafe_allow_html=True,
        )
        custom_val = str(draft.get("size_ratio") or "16:9")
        if custom_val in preset_ratios:
            custom_val = "16:9"
        st.markdown('<div class="sp-custom-input">', unsafe_allow_html=True)
        custom_ratio = st.text_input(
            "自定义比例 (W:H)",
            value=custom_val,
            key=f"size_custom_ratio_{key_suffix}",
            placeholder="例如 5:4 / 21:9",
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)
        if custom_ratio.strip():
            draft["size_ratio"] = custom_ratio.strip()
    elif ratio_preset in preset_ratios:
        draft["size_ratio"] = ratio_preset

    return _effective_ratio(draft, preset_ratios)


def _render_custom_dimensions(
    draft: Dict[str, Any],
    key_suffix: str,
    *,
    default_w: int,
    default_h: int,
    width_label: str = "宽度 (Width)",
    height_label: str = "高度 (Height)",
) -> None:
    st.markdown(
        '<p class="sp-section-label">输入具体像素值</p>',
        unsafe_allow_html=True,
    )
    col_w, col_x, col_h = st.columns([5, 1, 5])
    with col_w:
        st.markdown('<div class="sp-custom-input">', unsafe_allow_html=True)
        draft["width"] = int(
            st.number_input(
                width_label,
                min_value=8,
                max_value=4096,
                step=8,
                value=int(draft.get("width") or default_w),
                key=f"size_custom_w_{key_suffix}",
            )
        )
        st.markdown("</div>", unsafe_allow_html=True)
    with col_x:
        st.markdown('<div class="sp-times-icon">×</div>', unsafe_allow_html=True)
    with col_h:
        st.markdown('<div class="sp-custom-input">', unsafe_allow_html=True)
        draft["height"] = int(
            st.number_input(
                height_label,
                min_value=8,
                max_value=4096,
                step=8,
                value=int(draft.get("height") or default_h),
                key=f"size_custom_h_{key_suffix}",
            )
        )
        st.markdown("</div>", unsafe_allow_html=True)


def _render_main_mode_body(draft: Dict[str, Any], image_type: str, key_suffix: str) -> None:
    mode = draft.get("size_mode", SIZE_MODE_AUTO)
    if mode == SIZE_MODE_AUTO:
        w, h = default_dimensions_for_type(image_type)
        draft["width"] = w
        draft["height"] = h
        _render_auto_hero(aplus=False, image_type=image_type)
    elif mode == SIZE_MODE_TIER_RATIO:
        _render_tier_selector(draft, key_suffix)
        _render_ratio_selector(draft, key_suffix, PRESET_RATIOS)
        try:
            resolved = resolve_from_draft(draft, image_type)
            draft["width"] = resolved.width
            draft["height"] = resolved.height
        except ValueError as exc:
            st.error(str(exc))
    else:
        default_w, default_h = default_dimensions_for_type(image_type)
        _render_custom_dimensions(
            draft, key_suffix, default_w=default_w, default_h=default_h
        )
        _render_constraint_info_card()


def _render_aplus_mode_body(draft: Dict[str, Any], image_type: str, key_suffix: str) -> None:
    mode = draft.get("size_mode", SIZE_MODE_AUTO)
    defaults = load_default_aplus_size_profiles()
    default_b = defaults[1]

    if mode == SIZE_MODE_AUTO:
        draft["width"] = int(defaults[0].width)
        draft["height"] = int(defaults[0].height)
        draft["size_b_width"] = int(default_b.width)
        draft["size_b_height"] = int(default_b.height)
        _render_auto_hero(aplus=True, image_type=image_type)
    elif mode == SIZE_MODE_TIER_RATIO:
        _render_tier_selector(draft, key_suffix, section_label="内容画布 — 基准分辨率")
        _render_ratio_selector(
            draft,
            key_suffix,
            APLUS_PRESET_RATIOS,
            section_label="内容画布 — 图像比例",
        )
        try:
            resolved = resolve_from_draft(draft, image_type)
            draft["width"] = resolved.width
            draft["height"] = resolved.height
            draft["size_b_width"] = int(default_b.width)
            draft["size_b_height"] = int(default_b.height)
        except ValueError as exc:
            st.error(str(exc))
    else:
        st.markdown(
            '<p class="sp-section-label">内容画布 / 第一档</p>',
            unsafe_allow_html=True,
        )
        _render_custom_dimensions(
            draft,
            key_suffix,
            default_w=int(defaults[0].width),
            default_h=int(defaults[0].height),
            width_label="内容宽 (px)",
            height_label="内容高 (px)",
        )
        st.markdown(
            '<p class="sp-section-label">第二档交付（居中白边填充）</p>',
            unsafe_allow_html=True,
        )
        col_bw, col_bx, col_bh = st.columns([5, 1, 5])
        with col_bw:
            st.markdown('<div class="sp-custom-input">', unsafe_allow_html=True)
            draft["size_b_width"] = int(
                st.number_input(
                    "第二档宽 (px)",
                    min_value=8,
                    max_value=4096,
                    step=8,
                    value=int(draft.get("size_b_width") or default_b.width),
                    key=f"size_aplus_b_w_{key_suffix}",
                )
            )
            st.markdown("</div>", unsafe_allow_html=True)
        with col_bx:
            st.markdown('<div class="sp-times-icon">×</div>', unsafe_allow_html=True)
        with col_bh:
            st.markdown('<div class="sp-custom-input">', unsafe_allow_html=True)
            draft["size_b_height"] = int(
                st.number_input(
                    "第二档高 (px)",
                    min_value=8,
                    max_value=4096,
                    step=8,
                    value=int(draft.get("size_b_height") or default_b.height),
                    key=f"size_aplus_b_h_{key_suffix}",
                )
            )
            st.markdown("</div>", unsafe_allow_html=True)
        _render_constraint_info_card(aplus_custom=True)


def _compute_preview_state(
    draft: Dict[str, Any],
    image_type: str,
) -> Tuple[bool, str, str, bool, str, str]:
    """Return preview_ok, display_text, err, clamped, clamp_msg, readonly_line."""
    try:
        resolved = resolve_from_draft(draft, image_type)
    except ValueError as exc:
        return False, "尺寸无效", str(exc), False, "", ""

    clamped = False
    clamp_msg = SIZE_LIMIT_TEXT
    if draft.get("size_mode") == SIZE_MODE_CUSTOM:
        try:
            norm = normalize_delivery_size(
                int(draft.get("width") or 0),
                int(draft.get("height") or 0),
            )
            if norm.adjusted:
                clamped = True
                clamp_msg = (
                    f"已从 {norm.original_width}×{norm.original_height} "
                    f"规整为 {norm.width}×{norm.height}。{SIZE_LIMIT_TEXT}"
                )
        except ValueError:
            pass

    readonly_line = ""
    if _is_aplus_mode() and resolved.size_profiles:
        display_text = format_aplus_display_label(resolved.size_profiles)
        if draft.get("size_mode") != SIZE_MODE_CUSTOM:
            second = resolved.size_profiles[1]
            readonly_line = (
                f"第二档交付填充：{format_size_label(second.width, second.height)}"
                "（只读，切换至自定义宽高可修改）"
            )
    else:
        display_text = format_size_label(resolved.width, resolved.height)

    return True, display_text, "", clamped, clamp_msg, readonly_line


@st.dialog(
    " ",
    width="large",
    on_dismiss=_clear_size_picker,
)
def _size_picker_dialog(image_type: str, index: int) -> None:
    _inject_size_picker_css()
    draft = _get_draft()
    if not draft:
        draft = build_size_draft_from_item({}, image_type)
    key_suffix = f"{image_type}_{index}"
    draft["_key"] = key_suffix

    item_stub = {"image_type": image_type, **draft}
    current_label = resolve_slot_size_from_item(item_stub, image_type).display_label
    _render_dialog_header(current_label, image_type)

    mode = _render_mode_selector(draft, key_suffix)

    st.markdown('<div class="sp-scroll-area">', unsafe_allow_html=True)
    if _is_aplus_mode():
        _render_aplus_mode_body(draft, image_type, key_suffix)
    else:
        _render_main_mode_body(draft, image_type, key_suffix)
    st.markdown("</div>", unsafe_allow_html=True)

    _set_draft(draft)
    draft = _get_draft()

    valid = True
    if mode == SIZE_MODE_CUSTOM:
        valid, err = _custom_valid(draft, aplus=_is_aplus_mode())
        if not valid:
            st.error(err)

    preview_ok, display_text, preview_err, clamped, clamp_msg, readonly_line = (
        _compute_preview_state(draft, image_type)
    )
    if not preview_ok:
        valid = False
        st.error(preview_err)

    _render_preview_footer(
        display_text,
        clamped=clamped,
        clamp_message=clamp_msg,
        readonly_line=readonly_line,
    )

    st.markdown('<div class="sp-footer">', unsafe_allow_html=True)
    col_cancel, col_confirm = st.columns(2)
    with col_cancel:
        st.markdown('<div class="sp-footer-cancel">', unsafe_allow_html=True)
        if st.button("取消", key=f"size_picker_cancel_{key_suffix}", width="stretch"):
            _clear_size_picker()
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
    with col_confirm:
        st.markdown('<div class="sp-footer-confirm">', unsafe_allow_html=True)
        if st.button(
            "确定",
            key=f"size_picker_confirm_{key_suffix}",
            type="primary",
            width="stretch",
            disabled=not valid or not preview_ok,
        ):
            try:
                final_draft = _get_draft()
                _apply_draft_to_plan(image_type, index, final_draft)
                _clear_size_picker()
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


def render_slot_size_control(
    image_type: str,
    index: int,
    item: Dict[str, Any],
) -> Tuple[int, int, List[Dict[str, Any]]]:
    """Render per-slot size summary button and dialog; return plan dimensions."""
    _inject_size_picker_css()
    resolved = resolve_slot_size_from_item(item, image_type)
    st.markdown("**图片尺寸**")
    render_page_section_hint("image_size")

    st.markdown('<div class="sp-trigger-wrap">', unsafe_allow_html=True)
    if st.button(
        resolved.display_label,
        key=f"btn_open_size_picker_{image_type}_{index}",
        help="点击设置图像尺寸",
    ):
        _open_size_picker(image_type, index, item)
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    target = mget("size_picker_target")
    if (
        isinstance(target, dict)
        and target.get("image_type") == image_type
        and target.get("index") == index
    ):
        _size_picker_dialog(image_type, index)

    resolved = resolve_slot_size_from_item(item, image_type)

    if _is_aplus_mode():
        st.caption(
            "较小宽×高构图，一次生图；较大规格居中白边填充。"
            f" 内容画布：{format_size_label(resolved.content_width, resolved.content_height)}"
        )
    else:
        st.caption(f"出图尺寸：{resolved.display_label}")

    profile_dicts = [p.to_dict() for p in resolved.size_profiles]
    return resolved.width, resolved.height, profile_dicts

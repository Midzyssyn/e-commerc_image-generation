"""Streamlit brand style picker with 6-color palette cards and editor dialog."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, List

import streamlit as st

from src.listing.image_generation.dto import StyleReferenceEditState
from src.listing.image_generation.style_loader import (
    default_shop_style_id,
    get_style,
    list_styles,
)
from src.observability.dashboard.pages.image_gen.stage_impact_hints import (
    page_section_hint,
    render_stage_impact_hint,
)
from src.listing.image_generation.style_reference_renderer import (
    build_edit_state_from_style_config,
    ensure_style_reference_path,
    get_custom_style_reference_description,
    render_style_reference_png,
    sanitize_style_reference_edit_state,
)

STYLE_REFERENCE_TEXT_OPTIONS = {
    "typography": [
        ("Clean sans editorial", "干净现代无衬线"),
        ("Elegant high-contrast serif mix", "高级对比衬线混排"),
        ("Rounded friendly retail type", "圆润亲和零售字体"),
    ],
    "lighting": [
        ("Bright balanced studio light", "明亮均衡棚拍光"),
        ("Warm daylight and soft shadows", "暖色自然光和柔和阴影"),
        ("Focused contrast and premium highlights", "聚焦对比和高级高光"),
    ],
    "material": [
        ("Smooth product-grade surfaces", "平滑商品级表面"),
        ("Glass, satin metal, crisp panels", "玻璃、哑光金属、清晰面板"),
        ("Glossy retail panels and color blocks", "亮面零售面板和色块"),
    ],
}


def _brand_style_label(label: str) -> str:
    return (label or "").replace("店铺", "品牌")


def _palette_bars_html(palette: List[str]) -> str:
    colors = palette or ["#FFFFFF"] * 6
    bars = "".join(
        f'<span style="flex:1;height:12px;background:{color};border:1px solid rgba(0,0,0,0.08);border-radius:2px;"></span>'
        for color in colors[:6]
    )
    return f'<div style="display:flex;gap:4px;margin-top:8px;">{bars}</div>'


def get_style_edit_state() -> StyleReferenceEditState:
    raw = st.session_state.get("style_edit_state")
    if isinstance(raw, dict):
        return sanitize_style_reference_edit_state(raw)
    style_ids = list(st.session_state.get("selected_style_ids") or [])
    style_id = style_ids[0] if style_ids else default_shop_style_id()
    if style_id:
        try:
            return build_edit_state_from_style_config(get_style(style_id))
        except KeyError:
            pass
    return sanitize_style_reference_edit_state(None)


def set_style_edit_state(edit_state: StyleReferenceEditState) -> None:
    st.session_state["style_edit_state"] = sanitize_style_reference_edit_state(edit_state).to_dict()


def get_custom_style_references() -> List[Dict[str, Any]]:
    raw = st.session_state.get("custom_style_references")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def set_custom_style_references(items: List[Dict[str, Any]]) -> None:
    st.session_state["custom_style_references"] = list(items)


def resolve_style_reference_path_for_session() -> str:
    edit_state = get_style_edit_state()
    cached = str(st.session_state.get("style_reference_image_path") or "").strip()
    if cached and Path(cached).exists():
        return cached
    path = ensure_style_reference_path(edit_state)
    st.session_state["style_reference_image_path"] = path
    return path


def _open_style_editor(*, mode: str, style_id: str = "", custom_id: str = "") -> None:
    st.session_state["style_editor_target"] = {
        "mode": mode,
        "style_id": style_id,
        "custom_id": custom_id,
    }


def _clear_style_editor() -> None:
    st.session_state.pop("style_editor_target", None)
    st.session_state.pop("style_editor_draft", None)


def _select_builtin_style(style_id: str) -> None:
    st.session_state["selected_style_ids"] = [style_id]
    st.session_state.pop("selected_custom_style_id", None)
    set_style_edit_state(build_edit_state_from_style_config(get_style(style_id)))
    st.session_state.pop("style_reference_image_path", None)


def _select_custom_style(custom_style: Dict[str, Any]) -> None:
    custom_id = str(custom_style.get("id") or "")
    edit_state = sanitize_style_reference_edit_state(custom_style.get("edit_state"))
    base_style_id = str(custom_style.get("base_style_id") or default_shop_style_id())
    st.session_state["selected_custom_style_id"] = custom_id
    st.session_state["selected_style_ids"] = [base_style_id] if base_style_id else []
    set_style_edit_state(edit_state)
    image_path = str(custom_style.get("image_path") or "").strip()
    if image_path and Path(image_path).exists():
        st.session_state["style_reference_image_path"] = image_path
    else:
        st.session_state.pop("style_reference_image_path", None)


@st.dialog("编辑品牌风格", width="large", on_dismiss=_clear_style_editor)
def _style_editor_dialog() -> None:
    target = st.session_state.get("style_editor_target") or {}
    draft_raw = st.session_state.get("style_editor_draft")
    if isinstance(draft_raw, dict):
        draft = sanitize_style_reference_edit_state(draft_raw)
    elif target.get("mode") == "custom" and target.get("custom_id"):
        match = next(
            (item for item in get_custom_style_references() if item.get("id") == target.get("custom_id")),
            None,
        )
        draft = sanitize_style_reference_edit_state(match.get("edit_state") if match else None)
    elif target.get("style_id"):
        draft = build_edit_state_from_style_config(get_style(str(target["style_id"])))
    else:
        draft = get_style_edit_state()

    col_form, col_preview = st.columns([1.2, 1])
    with col_form:
        title = st.text_input("名称", value=draft.title, max_chars=72, key="style_editor_title")
        st.markdown("**色板**")
        palette_cols = st.columns(3)
        palette_values = list(draft.palette)
        for index in range(6):
            with palette_cols[index % 3]:
                color = st.color_picker(
                    f"C{index + 1}",
                    value=palette_values[index] if palette_values[index].startswith("#") else "#FFFFFF",
                    key=f"style_editor_color_{index}",
                )
                hex_value = st.text_input(
                    f"C{index + 1} HEX",
                    value=color.upper(),
                    max_chars=7,
                    key=f"style_editor_hex_{index}",
                )
                palette_values[index] = hex_value

        typography = draft.typography
        lighting = draft.lighting
        material = draft.material
        for field, label in (
            ("typography", "字体方向"),
            ("lighting", "光影方向"),
            ("material", "材质方向"),
        ):
            st.markdown(f"**{label}**")
            options = STYLE_REFERENCE_TEXT_OPTIONS[field]
            option_cols = st.columns(len(options))
            current_value = {"typography": typography, "lighting": lighting, "material": material}[field]
            for col, (value, zh_label) in zip(option_cols, options):
                with col:
                    if st.button(
                        zh_label,
                        key=f"style_editor_{field}_{value}",
                        width="stretch",
                        type="primary" if current_value == value else "secondary",
                    ):
                        updated = sanitize_style_reference_edit_state(
                            {**draft.to_dict(), field: value}
                        )
                        st.session_state["style_editor_draft"] = updated.to_dict()
                        st.rerun()
            text_value = st.text_input(
                f"{label}（英文）",
                value=current_value,
                max_chars=80,
            )
            if field == "typography":
                typography = text_value
            elif field == "lighting":
                lighting = text_value
            else:
                material = text_value

        density = st.radio(
            "信息密度",
            options=["rich", "minimal"],
            format_func=lambda value: "信息丰富" if value == "rich" else "简约",
            horizontal=True,
            index=0 if draft.density != "minimal" else 1,
            key="style_editor_density",
        )

        draft = sanitize_style_reference_edit_state(
            StyleReferenceEditState(
                title=title,
                palette=palette_values,
                typography=typography,
                lighting=lighting,
                material=material,
                density=str(density),
            )
        )
        st.session_state["style_editor_draft"] = draft.to_dict()

    preview_path = render_style_reference_png(draft)
    with col_preview:
        st.image(preview_path, caption="风格参考预览", width="stretch")

    btn_cancel, btn_apply, btn_save = st.columns(3)
    with btn_cancel:
        if st.button("取消", width="stretch"):
            _clear_style_editor()
            st.rerun()
    with btn_apply:
        if st.button("应用", type="primary", width="stretch"):
            set_style_edit_state(draft)
            st.session_state["style_reference_image_path"] = preview_path
            if target.get("style_id"):
                st.session_state["selected_style_ids"] = [str(target["style_id"])]
                st.session_state.pop("selected_custom_style_id", None)
            _clear_style_editor()
            st.rerun()
    with btn_save:
        if st.button("保存到我的风格", width="stretch"):
            custom_id = str(target.get("custom_id") or uuid.uuid4().hex[:12])
            base_style_id = str(target.get("style_id") or default_shop_style_id())
            saved = {
                "id": custom_id,
                "title": draft.title,
                "description": get_custom_style_reference_description(draft),
                "base_style_id": base_style_id,
                "edit_state": draft.to_dict(),
                "image_path": preview_path,
            }
            items = [item for item in get_custom_style_references() if item.get("id") != custom_id]
            items.insert(0, saved)
            set_custom_style_references(items)
            _select_custom_style(saved)
            _clear_style_editor()
            st.rerun()


def render_brand_style_picker() -> str:
    """Render preset/custom style cards; return active builtin style_id."""
    all_styles = list_styles()
    if not all_styles:
        st.warning("未找到品牌风格配置。")
        return ""

    current_ids = list(st.session_state.get("selected_style_ids") or [])
    current_id = current_ids[0] if current_ids else default_shop_style_id()
    if current_id not in {s.style_id for s in all_styles}:
        current_id = all_styles[0].style_id
        st.session_state["selected_style_ids"] = [current_id]

    if "style_edit_state" not in st.session_state:
        set_style_edit_state(build_edit_state_from_style_config(get_style(current_id)))

    selected_custom_id = str(st.session_state.get("selected_custom_style_id") or "").strip()

    st.caption("选择内置预设，或编辑后保存到「我的风格」。附图与 A+ 生图时会隐藏附加风格参考图（白底主图除外）。")

    st.markdown("**内置预设**")
    preset_cols = st.columns(3)
    for index, style in enumerate(all_styles):
        with preset_cols[index % 3]:
            is_selected = not selected_custom_id and style.style_id == current_id
            border = "2px solid #7c3aed" if is_selected else "1px solid #e5e7eb"
            st.markdown(
                f'<div style="border:{border};border-radius:12px;padding:10px;margin-bottom:8px;">'
                f'<div style="font-weight:600;">{_brand_style_label(style.shop_label or style.display_name)}</div>'
                f'<div style="font-size:12px;color:#6b7280;margin-top:4px;">{style.display_name}</div>'
                f"{_palette_bars_html(style.palette)}"
                f"</div>",
                unsafe_allow_html=True,
            )
            btn_select, btn_edit = st.columns(2)
            with btn_select:
                if st.button(
                    "选择" if not is_selected else "已选",
                    key=f"style_select_{style.style_id}",
                    type="primary" if is_selected else "secondary",
                    width="stretch",
                    disabled=is_selected,
                ):
                    _select_builtin_style(style.style_id)
                    st.rerun()
            with btn_edit:
                if st.button("编辑", key=f"style_edit_{style.style_id}", width="stretch"):
                    _open_style_editor(mode="preset", style_id=style.style_id)
                    st.rerun()

    custom_styles = get_custom_style_references()
    st.markdown(f"**我的风格** ({len(custom_styles)})")
    if custom_styles:
        custom_cols = st.columns(3)
        for index, custom in enumerate(custom_styles):
            with custom_cols[index % 3]:
                custom_id = str(custom.get("id") or "")
                is_selected = selected_custom_id == custom_id
                palette = sanitize_style_reference_edit_state(custom.get("edit_state")).palette
                border = "2px solid #7c3aed" if is_selected else "1px solid #e5e7eb"
                st.markdown(
                    f'<div style="border:{border};border-radius:12px;padding:10px;margin-bottom:8px;">'
                    f'<div style="font-weight:600;">{custom.get("title") or "自定义风格"}</div>'
                    f'<div style="font-size:12px;color:#6b7280;margin-top:4px;">{custom.get("description") or ""}</div>'
                    f"{_palette_bars_html(palette)}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                btn_select, btn_edit, btn_delete = st.columns(3)
                with btn_select:
                    if st.button(
                        "选择" if not is_selected else "已选",
                        key=f"custom_style_select_{custom_id}",
                        type="primary" if is_selected else "secondary",
                        width="stretch",
                        disabled=is_selected,
                    ):
                        _select_custom_style(custom)
                        st.rerun()
                with btn_edit:
                    if st.button("编辑", key=f"custom_style_edit_{custom_id}", width="stretch"):
                        _open_style_editor(mode="custom", custom_id=custom_id)
                        st.rerun()
                with btn_delete:
                    if st.button("删", key=f"custom_style_delete_{custom_id}", width="stretch"):
                        set_custom_style_references(
                            [item for item in custom_styles if item.get("id") != custom_id]
                        )
                        if selected_custom_id == custom_id:
                            st.session_state.pop("selected_custom_style_id", None)
                            _select_builtin_style(current_id)
                        st.rerun()
    else:
        st.caption("还没有自定义风格。点击内置预设的「编辑」→「保存到我的风格」。")

    if st.session_state.get("style_editor_target"):
        _style_editor_dialog()

    active_ids = list(st.session_state.get("selected_style_ids") or [])
    active_id = active_ids[0] if active_ids else current_id
    if selected_custom_id:
        match = next((item for item in custom_styles if item.get("id") == selected_custom_id), None)
        label = str(match.get("title") if match else "自定义风格")
    else:
        label = _brand_style_label(
            next((s.shop_label or s.display_name for s in all_styles if s.style_id == active_id), active_id)
        )
    render_stage_impact_hint(
        f"已选择「{label}」。{page_section_hint('style_reference_attachment')}"
    )
    return active_id

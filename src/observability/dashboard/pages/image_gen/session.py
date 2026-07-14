"""Session state helpers for main image vs A+ generation modes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import streamlit as st

from src.listing.image_generation.mode_registry import (
    image_types_for_mode,
    images_per_type_for_mode,
    labels_for_mode,
    normalize_generation_mode,
)
from src.listing.image_generation.style_loader import default_shop_style_id
from src.listing.image_generation.marketplace_registry import default_marketplace_site_id
from src.observability.dashboard.pages.image_gen.stage_impact_hints import (
    render_page_section_hint,
)

MODE_MAIN = "main_image"
MODE_APLUS = "aplus"

MODE_SCOPED_BASES = (
    "product_image_plan",
    "product_image_request",
    "product_image_generated",
    "product_image_status",
    "product_image_selected",
    "product_image_output_dir",
    "product_image_copy",
    "product_image_prompts",
    "plan_generated_style_id",
    "plan_generated_marketplace_site_id",
    "plan_generated_layout_digest",
    "selected_layout_assets_by_type",
    "template_overrides",
    "template_inputs_map",
    "template_copy_baseline_map",
    "template_copy_zh_hints_map",
    "template_bulk_form_text",
    "template_form_epoch",
    "plan_form_epoch",
    "template_inputs_sync_digest",
    "human_revision",
    "product_image_prompt_zh_cache",
)


def mode_prefix(mode: str | None = None) -> str:
    normalized = normalize_generation_mode(mode or current_mode())
    return "main" if normalized == MODE_MAIN else "aplus"


def sk(base: str, mode: str | None = None) -> str:
    """Build mode-scoped session_state key."""
    return f"{mode_prefix(mode)}_{base}"


def current_mode() -> str:
    return normalize_generation_mode(st.session_state.get("pimg_generation_mode", MODE_MAIN))


def current_image_types() -> tuple[str, ...]:
    return image_types_for_mode(current_mode())


def current_image_labels() -> Dict[str, str]:
    return labels_for_mode(current_mode())


def _initial_variant_status(mode: str | None = None) -> Dict[str, str]:
    normalized = normalize_generation_mode(mode)
    per_type = images_per_type_for_mode(normalized)
    return {
        f"{image_type}_{variant_index}": "pending"
        for image_type in image_types_for_mode(normalized)
        for variant_index in range(per_type)
    }


def mode_defaults(mode: str | None = None) -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        sk("product_image_plan", mode): None,
        sk("product_image_request", mode): None,
        sk("product_image_generated", mode): {},
        sk("product_image_status", mode): _initial_variant_status(mode),
        sk("product_image_selected", mode): None,
        sk("product_image_output_dir", mode): "",
        sk("product_image_copy", mode): {},
        sk("product_image_prompts", mode): {},
        sk("plan_generated_style_id", mode): "",
        sk("plan_generated_marketplace_site_id", mode): "",
        sk("plan_generated_layout_digest", mode): "",
        sk("selected_layout_assets_by_type", mode): {},
        sk("template_overrides", mode): {},
        sk("template_inputs_map", mode): {},
        sk("template_copy_baseline_map", mode): {},
        sk("template_copy_zh_hints_map", mode): {},
        sk("template_bulk_form_text", mode): "",
        sk("template_form_epoch", mode): 0,
        sk("plan_form_epoch", mode): 0,
        sk("template_inputs_sync_digest", mode): "",
        sk("human_revision", mode): {},
        sk("product_image_prompt_zh_cache", mode): {},
    }
    return defaults


def init_all_modes() -> None:
    """Initialize session keys for both modes."""
    if "pimg_generation_mode" not in st.session_state:
        st.session_state["pimg_generation_mode"] = MODE_MAIN
    for mode in (MODE_MAIN, MODE_APLUS):
        for key, value in mode_defaults(mode).items():
            if key not in st.session_state:
                st.session_state[key] = value


def mget(base: str, mode: str | None = None, default: Any = None) -> Any:
    key = sk(base, mode)
    if key in st.session_state:
        value = st.session_state[key]
        if value is None and default is not None:
            return default
        return value
    if base in st.session_state:
        return st.session_state[base]
    return default


def mset(base: str, value: Any, mode: str | None = None) -> None:
    key = sk(base, mode)
    st.session_state[key] = value
    if base in st.session_state and base != key:
        st.session_state.pop(base, None)


def render_mode_picker() -> str:
    """Render top mode switch; returns active mode."""
    st.markdown("**生成类型**")
    mode = current_mode()
    col_main, col_aplus = st.columns(2)
    with col_main:
        if st.button(
            "🖼️ 主图生成",
            key="btn_mode_main_image",
            type="primary" if mode == MODE_MAIN else "secondary",
            width="stretch",
        ):
            if mode != MODE_MAIN:
                st.session_state["pimg_generation_mode"] = MODE_MAIN
                st.rerun()
    with col_aplus:
        if st.button(
            "📄 A+ 图生成",
            key="btn_mode_aplus",
            type="primary" if mode == MODE_APLUS else "secondary",
            width="stretch",
        ):
            if mode != MODE_APLUS:
                st.session_state["pimg_generation_mode"] = MODE_APLUS
                st.rerun()
    if mode == MODE_APLUS:
        render_page_section_hint("mode_aplus")
    else:
        render_page_section_hint("mode_main")
    return current_mode()


def init_shared_session() -> None:
    """Initialize keys shared across modes."""
    init_all_modes()
    shared_defaults: Dict[str, Any] = {
        "selected_style_ids": [default_shop_style_id()] if default_shop_style_id() else [],
        "selected_marketplace_site_id": default_marketplace_site_id(),
        "selected_layout_asset_ids": [],
        "layout_asset_gallery_nonce": st.session_state.get("layout_asset_gallery_nonce"),
        "layout_dsl_preview": "",
        "product_upload_nonce": st.session_state.get("product_upload_nonce"),
        "planner_session_ids_by_mode": {MODE_MAIN: None, MODE_APLUS: None},
        "planner_history_open": False,
        "custom_style_references": [],
        "style_edit_state": {},
        "style_reference_image_path": "",
    }
    import uuid

    if not shared_defaults["layout_asset_gallery_nonce"]:
        shared_defaults["layout_asset_gallery_nonce"] = uuid.uuid4().hex
    if not shared_defaults["product_upload_nonce"]:
        shared_defaults["product_upload_nonce"] = uuid.uuid4().hex
    for key, value in shared_defaults.items():
        if key not in st.session_state or st.session_state[key] is None:
            st.session_state[key] = value

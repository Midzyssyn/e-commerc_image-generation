"""商品图生成管理页 — 配置驱动的创意规划与 AI 商品图生成。

布局：
1. 品牌风格
2. 商品信息 + 生成创意方案（自动填充模板文案）
3. AI 创意方案（商品分析 + 各槽位 expander 含规划与模板文案）
4. 生成状态 + 图片画廊 + 详情面板（下载 / 重新生成）
"""

from __future__ import annotations

import copy
import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

import streamlit as st

from src.observability.dashboard.pages.image_gen.session import (
    current_image_labels,
    current_image_types,
    current_mode,
    init_shared_session,
    mode_defaults,
    mget,
    mset,
    render_mode_picker,
    sk,
)
from src.observability.dashboard.pages.image_gen.planner_session_snapshot import (
    clear_planner_session_digest,
    create_planner_session_from_state,
    current_planner_session_id,
    maybe_update_current_planner_session,
    normalize_product_image_generated,
    restore_planner_session,
    set_current_planner_session_id,
)
from src.listing.image_generation.planner_session_store import (
    PLANNER_HISTORY_UI_LIMIT,
    PlannerSessionRecord,
    delete_planner_session,
    list_planner_sessions,
    resolve_generated_image_paths,
)
from src.observability.dashboard.auth import current_operator_id
from src.listing.image_generation.dto import (
    CreativePlanningResult,
    HumanRevision,
    IMAGES_PER_TYPE,
    LayoutAsset,
    MAX_REFERENCE_IMAGES,
    MAX_STYLE_REFERENCE_IMAGES,
    ProductImageRequest,
    SizeProfile,
    layout_variant_label,
)
from src.listing.image_generation.mode_registry import (
    images_per_type_for_mode,
    normalize_generation_mode,
    task_label_for_mode,
)
from src.listing.image_generation.image_size import normalize_plan_dimensions
from src.listing.image_generation.size_profile_loader import (
    normalize_item_size_profiles,
    seed_aplus_size_profiles_in_plan,
    size_profile_at_index,
)
from src.listing.image_generation.bulk_form_parser import (
    SlotFormContext,
    build_bulk_form_text,
    build_slot_form_contexts,
    inputs_map_digest,
)
from src.listing.image_generation.dynamic_form import resolve_slot_inputs
from src.listing.image_generation.layout_dsl_extractor import LayoutDslExtractor
from src.listing.image_generation.layout_dsl_loader import (
    get_layout_asset,
    layout_asset_to_yaml_text,
    list_builtin_layout_assets,
    list_layout_assets,
    list_user_layout_assets,
    merge_layout_asset_form_fields,
    merge_user_layout_edits,
    normalize_prompt_fragment_zh,
)
from src.listing.image_generation.layout_composer import (
    allowed_image_types_for_mode,
    compose_layout_rules,
    default_layout_variant_for_image_type,
    filter_layout_picker_assets,
    merge_layout_by_type_with_variant_defaults,
    migrate_legacy_layout_assets_to_by_type,
    normalize_selected_layout_assets_by_type,
    resolve_layout_asset_by_variant,
    resolve_layout_by_image_type,
)
from src.listing.image_generation.visual_asset_storage import VisualAssetStorage
from src.listing.image_generation.marketplace_registry import (
    default_marketplace_site_id,
    get_marketplace,
    list_marketplaces,
)
from src.listing.image_generation.plan_description_format import (
    apply_layout_brief_to_description,
    migrate_plan_description_labels,
    normalize_plan_description,
)
from src.listing.image_generation.slot_dimensions import default_dimensions_for_type
from src.listing.image_generation.style_loader import default_shop_style_id
from src.observability.dashboard.pages.image_gen.style_picker import (
    get_style_edit_state,
    render_brand_style_picker,
    resolve_style_reference_path_for_session,
)
from src.observability.dashboard.pages.image_gen.stage_impact_hints import (
    render_page_section_hint,
    render_stage_impact_hint,
    slot_creative_hint,
    slot_overview_hint,
    slot_template_hint,
)
from src.listing.image_generation.template_loader import (
    default_bindings_for_image_types,
    get_template,
    list_templates_for_image_type,
    render_prompt_template,
    resolve_base_layout_rules,
    resolve_for_image_type,
)
from src.listing.image_generation.template_copy_hints import (
    ensure_zh_hints_for_slot,
    resolve_template_copy_zh_caption,
)

# 槽位级「修改意见」UI；False = 隐藏（后端 slot_revision_notes 仍可通过 MCP/会话保留）
SHOW_SLOT_REVISION_NOTES = False

_STAGE_LABELS = {
    "planning": "🧠 正在生成创意方案…",
    "prompt": "✍️ 正在组装 Prompt",
    "generate": "🎨 正在生成图片",
}

_STATUS_SHORT_LABELS = {
    "white_bg": "白底",
    "product_dimensions": "尺寸",
    "usage_scenario": "运用",
    "features_attributes": "功能",
    "product_material": "材质",
    "operation_steps": "步骤",
    "product_purpose": "用途",
    "product_scene": "场景",
    "aplus_brand_story": "品牌故事",
    "aplus_selling_points": "卖点",
    "aplus_product_details": "细节",
    "aplus_advantage_comparison": "对比",
    "aplus_usage_scene": "场景",
    "aplus_operation_steps": "步骤",
}


def _active_image_types() -> tuple[str, ...]:
    return current_image_types()


def _active_image_labels() -> Dict[str, str]:
    return current_image_labels()


def _current_images_per_type() -> int:
    return images_per_type_for_mode(current_mode())


def _plan_item_dict(image_type: str) -> Optional[Dict[str, Any]]:
    plan = mget("product_image_plan") or {}
    for item in plan.get("image_plan") or []:
        if isinstance(item, dict) and str(item.get("image_type") or "") == image_type:
            return item
    return None


def _variant_display_label(variant_index: int, image_type: Optional[str] = None) -> str:
    if current_mode() == "aplus" and image_type:
        item = _plan_item_dict(image_type)
        if item:
            profiles = normalize_item_size_profiles(item, image_type)
            profile = size_profile_at_index(profiles, variant_index)
            if profile is not None:
                return profile.label
    return f"#{variant_index + 1}"


def _preview_variant_indices() -> List[int]:
    return list(range(_current_images_per_type())) if current_mode() == "aplus" else [0]


def _default_batch_set_count() -> int:
    return _current_images_per_type()


def _batch_set_options(selected_count: int) -> List[Tuple[str, List[int]]]:
    """Return (label, variant_indices) for batch generation set counts 1..max."""
    normalized = max(0, int(selected_count))
    max_sets = _default_batch_set_count()
    return [
        (f"{sets} 套（{normalized * sets} 张）", list(range(sets)))
        for sets in range(1, max_sets + 1)
    ]


def _variant_indices_for_batch_set_label(
    selected_count: int,
    label: str,
) -> List[int]:
    for option_label, variant_indices in _batch_set_options(selected_count):
        if option_label == label:
            return variant_indices
    options = _batch_set_options(selected_count)
    if not options:
        return [0]
    return options[-1][1]

def _plan_slot_is_open(image_type: str) -> bool:
    return image_type in (mget("open_plan_slots") or [])


def _keep_plan_slot_open(image_type: str) -> None:
    slots = list(mget("open_plan_slots") or [])
    if image_type not in slots:
        slots.append(image_type)
        mset("open_plan_slots", slots)


def _make_keep_plan_slot_open_callback(image_type: str):
    def _callback() -> None:
        _keep_plan_slot_open(image_type)

    return _callback


def _render_slot_size_inputs(
    image_type: str,
    index: int,
    item: Dict[str, Any],
    plan_epoch: int,
) -> Tuple[int, int, List[Dict[str, Any]]]:
    """Render per-slot size controls; returns width, height, optional size_profiles dicts."""
    keep_open = _make_keep_plan_slot_open_callback(image_type)
    if current_mode() == "aplus":
        defaults = normalize_item_size_profiles(item, image_type)
        st.markdown("**图片尺寸**")
        st.caption(
            "本槽位生成 **同一构图内容图**：以较小尺寸构图并生图，再居中白边填充至较大交付尺寸；"
            "**两档宽度可不同、高度相同**。较大尺寸为居中白边填充，**不重新生成内容**。"
        )
        shared_height = st.number_input(
            "高 (px)",
            min_value=256,
            max_value=4096,
            step=1,
            value=int(defaults[0].height),
            key=f"plan_size_height_{image_type}_{index}_{plan_epoch}",
            on_change=keep_open,
        )
        updated_profiles: List[SizeProfile] = []
        for profile_index, profile in enumerate(defaults):
            st.markdown(f"**尺寸 {profile_index + 1}**")
            width = st.number_input(
                "宽 (px)",
                min_value=256,
                max_value=4096,
                step=1,
                value=int(profile.width),
                key=f"plan_size_width_{image_type}_{index}_{profile_index}_{plan_epoch}",
                on_change=keep_open,
            )
            if profile_index > 0:
                st.caption(f"高度与上方一致：{int(shared_height)} px")
            profile_id = profile.profile_id or f"size_{chr(97 + profile_index)}"
            updated_profiles.append(
                SizeProfile(
                    profile_id=profile_id,
                    label=f"{int(width)}×{int(shared_height)}",
                    width=int(width),
                    height=int(shared_height),
                )
            )
        profile_dicts = [profile.to_dict() for profile in updated_profiles]
        first = updated_profiles[0]
        return first.width, first.height, profile_dicts

    default_width, default_height = default_dimensions_for_type(image_type)
    stored_width = int(item.get("width") or 0)
    stored_height = int(item.get("height") or 0)
    display_width = stored_width if stored_width > 0 else default_width
    display_height = stored_height if stored_height > 0 else default_height
    st.markdown("**图片尺寸**")
    col_w, col_h = st.columns(2)
    width = col_w.number_input(
        "宽度 (px)",
        min_value=256,
        max_value=4096,
        step=16,
        value=display_width,
        key=f"plan_item_width_{image_type}_{index}_{plan_epoch}",
        on_change=keep_open,
    )
    height = col_h.number_input(
        "高度 (px)",
        min_value=256,
        max_value=4096,
        step=16,
        value=display_height,
        key=f"plan_item_height_{image_type}_{index}_{plan_epoch}",
        on_change=keep_open,
    )
    st.caption(f"出图尺寸：{int(width)}×{int(height)}")
    return int(width), int(height), []


def _refresh_plan_item_from_session(
    plan_dict: Dict[str, Any],
    image_type: str,
    fallback: Dict[str, Any],
) -> Dict[str, Any]:
    """Return latest plan item for image_type (e.g. after size picker confirm)."""
    session_plan = mget("product_image_plan") or plan_dict
    for raw in session_plan.get("image_plan") or []:
        if isinstance(raw, dict) and str(raw.get("image_type") or "") == image_type:
            return dict(raw)
    return dict(fallback)


def _variant_status_key(image_type: str, variant_index: int) -> str:
    return f"{image_type}_{variant_index}"


def _selection_key(image_type: str, variant_index: int) -> str:
    return f"{image_type}:{variant_index}"


def _parse_selection_key(key: Optional[str]) -> Optional[tuple[str, int]]:
    if not key or ":" not in key:
        return None
    image_type, raw_index = key.rsplit(":", 1)
    try:
        return image_type, int(raw_index)
    except ValueError:
        return None


def _initial_variant_status() -> Dict[str, str]:
    per_type = _current_images_per_type()
    return {
        _variant_status_key(image_type, variant_index): "pending"
        for image_type in current_image_types()
        for variant_index in range(per_type)
    }


def _load_fresh_settings():
    """每次调用时重新加载配置，避免 Streamlit 热重载后 Settings 实例过期。"""
    import importlib

    import src.core.settings as settings_module

    importlib.reload(settings_module)
    return settings_module.load_settings()


def _clear_current_planner_workspace(mode: str | None = None) -> None:
    """Clear current editing state without deleting persisted history."""
    active_mode = mode or current_mode()
    for key, value in mode_defaults(active_mode).items():
        st.session_state[key] = copy.deepcopy(value)
    st.session_state["pimg_product_info"] = ""
    st.session_state["pimg_forbidden_elements"] = ""
    st.session_state["product_upload_nonce"] = uuid.uuid4().hex
    st.session_state["product_composition_upload_nonce"] = uuid.uuid4().hex
    set_current_planner_session_id(None, active_mode)
    clear_planner_session_digest(active_mode)


def _apply_pending_workspace_clear(mode: str | None = None) -> bool:
    """Run deferred workspace clear before widget-bound keys are instantiated."""
    if not st.session_state.pop("_pending_clear_workspace", False):
        return False
    _clear_current_planner_workspace(mode)
    return True


def _planner_mode_label(mode: str) -> str:
    return "A+" if mode == "aplus" else "主图"


def _format_planner_timestamp(ts: str) -> str:
    value = str(ts or "").strip()
    if not value:
        return ""
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value[:16] if len(value) >= 16 else value


def _truncate_planner_title(title: str, max_len: int = 28) -> str:
    text = str(title or "").strip() or "未命名策划"
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def _render_planner_history_card(
    record: PlannerSessionRecord,
    active_mode: str,
    current_id: Optional[str],
) -> None:
    mode_label = _planner_mode_label(record.mode)
    meta = f"{mode_label} · {_format_planner_timestamp(record.updated_at)}"
    if record.id == current_id and record.mode == active_mode:
        meta += " · 当前"

    with st.container(border=True):
        st.markdown(f"**{_truncate_planner_title(record.title)}**")
        st.caption(meta)
        ref_sources, extra_count = _planner_session_generated_sources(record)
        if ref_sources:
            _render_reference_image_grid(
                ref_sources,
                key_prefix=f"planner_hist_{record.id}",
                **_REF_GRID_HISTORY,
            )
            if extra_count:
                st.caption(f"+{extra_count} 张生成图")
        restore_col, delete_col = st.columns(2)
        with restore_col:
            if st.button(
                "恢复",
                key=f"btn_restore_planner_{record.id}",
                width="stretch",
            ):
                if restore_planner_session(record.id):
                    st.session_state["planner_history_open"] = False
                    st.success("策划历史已恢复")
                    st.rerun()
                else:
                    st.error("恢复失败，记录可能已损坏。")
        with delete_col:
            if st.button(
                "删除",
                key=f"btn_delete_planner_{record.id}",
                width="stretch",
            ):
                delete_planner_session(record.id, operator_id=current_operator_id())
                if current_planner_session_id(record.mode) == record.id:
                    set_current_planner_session_id(None, record.mode)
                    clear_planner_session_digest(record.mode)
                st.rerun()


def _render_planner_history_panel(active_mode: str) -> None:
    if not st.session_state.get("planner_history_open"):
        return

    with st.container(border=True):
        st.markdown("**策划历史**")
        sessions = list_planner_sessions(
            operator_id=current_operator_id(),
            limit=PLANNER_HISTORY_UI_LIMIT,
        )
        if not sessions:
            st.caption("暂无策划历史。生成创意方案后会自动保存。")
            return

        current_id = current_planner_session_id(active_mode)
        for i in range(0, len(sessions), 2):
            col_left, col_right = st.columns(2, gap="small")
            with col_left:
                _render_planner_history_card(sessions[i], active_mode, current_id)
            if i + 1 < len(sessions):
                with col_right:
                    _render_planner_history_card(
                        sessions[i + 1], active_mode, current_id
                    )


def _init_session_state() -> None:
    legacy_nonce = st.session_state.pop("upload_widget_nonce", None)
    init_shared_session()
    if legacy_nonce:
        st.session_state["product_upload_nonce"] = legacy_nonce
    if not mget("selected_layout_assets_by_type") and st.session_state.get("selected_layout_asset_ids"):
        mset(
            "selected_layout_assets_by_type",
            migrate_legacy_layout_assets_to_by_type(
                st.session_state.get("selected_layout_asset_ids"),
                allowed_image_types=current_image_types(),
            ),
        )
    # Migrate legacy unprefixed keys into main_* namespace once
    for base in (
        "product_image_plan",
        "product_image_request",
        "product_image_generated",
        "template_inputs_map",
    ):
        legacy_key = base
        if legacy_key in st.session_state and mget(base) is None:
            mset(base, st.session_state.pop(legacy_key))


def _saved_product_detail_paths() -> List[str]:
    request = mget("product_image_request") or {}
    if not isinstance(request, dict):
        return []
    detail = [str(p) for p in (request.get("product_detail_images") or []) if str(p).strip()]
    if detail:
        return detail
    return [str(p) for p in (request.get("product_images") or []) if str(p).strip()]


def _saved_product_composition_paths() -> List[str]:
    request = mget("product_image_request") or {}
    if isinstance(request, dict):
        return [str(p) for p in (request.get("product_composition_images") or []) if str(p).strip()]
    return []


def _saved_product_reference_paths() -> List[str]:
    return _dedupe_paths(_saved_product_detail_paths() + _saved_product_composition_paths())


def _dedupe_paths(paths: List[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for raw in paths:
        path = str(raw or "").strip()
        if not path or path in seen:
            continue
        seen.add(path)
        result.append(path)
    return result


ReferenceDisplaySource = Tuple[str, Any]
ProductReferenceKind = Literal["detail", "composition"]

_REF_GRID_COMPACT: Dict[str, int] = {"image_width": 120, "max_cols": 5}
_REF_GRID_HISTORY: Dict[str, int] = {"image_width": 160, "max_cols": 2}


def _resolve_reference_display_sources(
    uploaded_files: Optional[List[Any]],
    saved_paths: Optional[List[str]],
    *,
    label_prefix: str = "参考图",
) -> List[ReferenceDisplaySource]:
    """Prefer freshly uploaded files; otherwise show persisted paths."""
    if uploaded_files:
        return [
            (f"{label_prefix} #{index}", uploaded)
            for index, uploaded in enumerate(uploaded_files, start=1)
        ]
    return [
        (f"{label_prefix} #{index}", path)
        for index, path in enumerate(_dedupe_paths(list(saved_paths or [])), start=1)
        if str(path).strip()
    ]


def _paths_to_display_sources(
    paths: List[str],
    *,
    label_prefix: str = "参考图",
) -> List[ReferenceDisplaySource]:
    return [
        (f"{label_prefix} #{index}", path)
        for index, path in enumerate(_dedupe_paths(paths), start=1)
    ]


def _render_reference_image_grid(
    sources: List[ReferenceDisplaySource],
    *,
    key_prefix: str,
    max_cols: int = _REF_GRID_COMPACT["max_cols"],
    image_width: int = _REF_GRID_COMPACT["image_width"],
    empty_message: str = "",
) -> None:
    if not sources:
        if empty_message:
            st.caption(empty_message)
        return
    if len(sources) > max_cols:
        st.caption(f"共 {len(sources)} 张")
    for row_start in range(0, len(sources), max_cols):
        row = sources[row_start : row_start + max_cols]
        cols = st.columns(len(row))
        for col_index, (label, source) in enumerate(row):
            with cols[col_index]:
                st.caption(label)
                if isinstance(source, str):
                    path = Path(source)
                    if path.is_file():
                        st.image(str(path), width=image_width)
                    else:
                        st.caption("文件不存在")
                else:
                    st.image(source, width=image_width)


def _render_deletable_reference_grid(
    paths: List[str],
    *,
    kind: ProductReferenceKind,
    key_prefix: str,
    label_prefix: str = "参考图",
    max_cols: int = _REF_GRID_COMPACT["max_cols"],
    image_width: int = _REF_GRID_COMPACT["image_width"],
) -> None:
    normalized = _dedupe_paths(paths)
    if not normalized:
        return
    sources = _paths_to_display_sources(normalized, label_prefix=label_prefix)
    if len(sources) > max_cols:
        st.caption(f"共 {len(sources)} 张")
    for row_start in range(0, len(sources), max_cols):
        row = sources[row_start : row_start + max_cols]
        cols = st.columns(len(row))
        for col_index, (label, source) in enumerate(row):
            global_index = row_start + col_index
            with cols[col_index]:
                st.caption(label)
                if isinstance(source, str):
                    path = Path(source)
                    if path.is_file():
                        st.image(str(path), width=image_width)
                    else:
                        st.caption("文件不存在")
                if st.button("删除", key=f"{key_prefix}_del_{kind}_{global_index}"):
                    _remove_product_reference_at(kind, global_index)
                    st.rerun()


def _layout_asset_reference_sources(asset) -> List[ReferenceDisplaySource]:
    refs = [str(path).strip() for path in (asset.reference_images or []) if str(path).strip()]
    if not refs:
        thumb = VisualAssetStorage().get_thumbnail_path(asset.asset_id)
        if thumb:
            refs = [thumb]
    return _paths_to_display_sources(refs)


def _variant_label_for_history(
    plan_dict: Dict[str, Any],
    mode: str,
    image_type: str,
    variant_index: int,
) -> str:
    if mode == "aplus":
        for item in plan_dict.get("image_plan") or []:
            if isinstance(item, dict) and item.get("image_type") == image_type:
                profiles = normalize_item_size_profiles(item, image_type)
                profile = size_profile_at_index(profiles, variant_index)
                if profile is not None:
                    return profile.label
    return f"#{variant_index + 1}"


def _planner_session_generated_sources(
    record: PlannerSessionRecord,
    *,
    max_count: int = 4,
) -> Tuple[List[ReferenceDisplaySource], int]:
    mode_state = record.snapshot.get("mode_state") or {}
    generated = normalize_product_image_generated(mode_state.get("product_image_generated"))
    if not generated:
        return [], 0

    resolved = resolve_generated_image_paths(record.id, generated)
    plan_dict = mode_state.get("product_image_plan") or {}
    if not isinstance(plan_dict, dict):
        plan_dict = {}

    all_sources: List[ReferenceDisplaySource] = []
    for image_type in sorted(resolved.keys()):
        slots = resolved[image_type]
        if not isinstance(slots, dict):
            continue
        slot_label = _STATUS_SHORT_LABELS.get(image_type, image_type)
        for variant_index in sorted(slots.keys()):
            item = slots[variant_index]
            if not isinstance(item, dict):
                continue
            file_path = str(item.get("file_path") or "").strip()
            if not file_path or not Path(file_path).is_file():
                continue
            variant_label = _variant_label_for_history(
                plan_dict,
                record.mode,
                image_type,
                variant_index,
            )
            all_sources.append((f"{slot_label} · {variant_label}", file_path))

    shown = all_sources[:max_count]
    extra = max(0, len(all_sources) - len(shown))
    return shown, extra


def _save_layout_asset_with_upload_paths(asset: LayoutAsset, upload_paths: List[str]) -> LayoutAsset:
    storage = VisualAssetStorage()
    saved = asset
    if upload_paths:
        for index, path in enumerate(upload_paths):
            try:
                image_bytes = Path(path).read_bytes()
            except OSError:
                continue
            saved = storage.save_layout_asset(
                saved,
                image_bytes=image_bytes,
                image_index=index,
            )
    else:
        saved = storage.save_layout_asset(asset)
    return saved


def _sync_product_image_primary(request: Dict[str, Any]) -> None:
    detail = [str(p) for p in (request.get("product_detail_images") or []) if str(p).strip()]
    if not detail:
        detail = [str(p) for p in (request.get("product_images") or []) if str(p).strip()]
    composition = [
        str(p) for p in (request.get("product_composition_images") or []) if str(p).strip()
    ]
    primary = detail[0] if detail else (composition[0] if composition else None)
    request["product_images"] = detail
    request["product_image"] = primary


def _update_product_reference_paths(
    kind: ProductReferenceKind,
    paths: List[str],
) -> None:
    normalized = _dedupe_paths(paths)[:MAX_REFERENCE_IMAGES]
    request = dict(mget("product_image_request") or {})
    if kind == "detail":
        request["product_detail_images"] = normalized
    else:
        request["product_composition_images"] = normalized
    _sync_product_image_primary(request)
    mset("product_image_request", request)
    maybe_update_current_planner_session()


def _append_product_reference_paths(
    kind: ProductReferenceKind,
    new_paths: List[str],
) -> None:
    current = (
        _saved_product_detail_paths()
        if kind == "detail"
        else _saved_product_composition_paths()
    )
    merged = _dedupe_paths(current + [str(p) for p in new_paths if str(p).strip()])
    _update_product_reference_paths(kind, merged)


def _remove_product_reference_at(kind: ProductReferenceKind, index: int) -> None:
    paths = (
        _saved_product_detail_paths()
        if kind == "detail"
        else _saved_product_composition_paths()
    )
    if index < 0 or index >= len(paths):
        return
    updated = [path for idx, path in enumerate(paths) if idx != index]
    _update_product_reference_paths(kind, updated)


def _ingest_product_reference_upload(
    kind: ProductReferenceKind,
    uploaded_files: List[Any],
    *,
    nonce_session_key: str,
) -> bool:
    """Persist uploaded files to request paths. Returns True when caller should rerun."""
    if not uploaded_files:
        return False
    current = (
        _saved_product_detail_paths()
        if kind == "detail"
        else _saved_product_composition_paths()
    )
    remaining = MAX_REFERENCE_IMAGES - len(current)
    st.session_state[nonce_session_key] = uuid.uuid4().hex
    if remaining <= 0:
        return True
    to_save = list(uploaded_files)[:remaining]
    if to_save:
        new_paths = _save_uploaded_product_images(to_save)
        _append_product_reference_paths(kind, new_paths)
    return True


def _clear_product_reference_images() -> None:
    st.session_state["product_upload_nonce"] = uuid.uuid4().hex
    st.session_state["product_composition_upload_nonce"] = uuid.uuid4().hex
    request = mget("product_image_request")
    if isinstance(request, dict):
        request = dict(request)
        request["product_images"] = []
        request["product_image"] = None
        request["product_detail_images"] = []
        request["product_composition_images"] = []
        st.session_state[sk("product_image_request")] = request
    maybe_update_current_planner_session()


def _clear_layout_asset_selection() -> None:
    st.session_state["layout_asset_gallery_nonce"] = uuid.uuid4().hex
    st.session_state["selected_layout_asset_ids"] = []
    st.session_state[sk("selected_layout_assets_by_type")] = {}
    request = mget("product_image_request")
    if isinstance(request, dict):
        request = dict(request)
        request["selected_layout_asset_ids"] = []
        request["selected_layout_assets_by_type"] = {}
        request["style_reference_images"] = []
        st.session_state[sk("product_image_request")] = request
    maybe_update_current_planner_session()


def _selected_layout_assets_by_type() -> Dict[str, str]:
    raw = mget("selected_layout_assets_by_type") or {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(image_type): str(asset_id).strip()
        for image_type, asset_id in raw.items()
        if str(image_type) in _active_image_types() and str(asset_id).strip()
    }


def _save_uploaded_files(uploaded_files: List[Any], max_count: int) -> List[str]:
    paths: List[str] = []
    for uploaded in uploaded_files[:max_count]:
        suffix = Path(uploaded.name).suffix or ".jpg"
        with NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(uploaded.getbuffer())
            paths.append(tmp.name)
    return paths


def _save_uploaded_product_images(uploaded_files: List[Any]) -> List[str]:
    return _save_uploaded_files(uploaded_files, MAX_REFERENCE_IMAGES)


def _save_uploaded_style_images(uploaded_files: List[Any]) -> List[str]:
    return _save_uploaded_files(uploaded_files, MAX_STYLE_REFERENCE_IMAGES)


def _layout_reference_digest_by_type(
    assets_by_type: Optional[Dict[str, str]] = None,
) -> str:
    mapping = assets_by_type if assets_by_type is not None else _selected_layout_assets_by_type()
    parts = [f"{image_type}:{asset_id}" for image_type, asset_id in sorted(mapping.items()) if asset_id]
    if not parts:
        return ""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _layout_reference_digest(asset_ids: Optional[List[str]] = None) -> str:
    """Backward-compatible digest for legacy global asset list."""
    return _layout_reference_digest_by_type(
        migrate_legacy_layout_assets_to_by_type(asset_ids),
    )


def _layout_asset_label(asset_id: str) -> str:
    from src.listing.image_generation.layout_dsl_loader import get_layout_asset

    try:
        asset = get_layout_asset(asset_id)
        return asset.display_name or asset_id
    except KeyError:
        return asset_id


def _render_layout_asset_info(asset) -> None:
    type_hint = "、".join(
        _active_image_labels().get(t, t) for t in (asset.image_types or [])
    ) or "通用"
    tag_hint = " · ".join(asset.tags[:3]) if asset.tags else ""
    caption = type_hint
    if tag_hint:
        caption = f"{caption} · {tag_hint}"
    st.markdown(f"**{asset.display_name}**")
    st.caption(f"{caption} · `{asset.asset_id}`")
    ref_sources = _layout_asset_reference_sources(asset)
    if ref_sources:
        _render_reference_image_grid(
            ref_sources,
            key_prefix=f"layout_asset_{asset.asset_id}",
        )
    elif asset.source == "builtin":
        st.caption("无参考图（纯文字规则）")


def _layout_asset_slot_caption(image_types: list) -> str:
    return "、".join(_active_image_labels().get(t, t) for t in image_types) or "通用"


def _render_layout_asset_zh_editor(
    asset: LayoutAsset,
    *,
    key_prefix: str,
    slot_types: Optional[List[str]] = None,
) -> tuple[str, str]:
    """Render Chinese-only layout edit form; return (display_name, prompt_fragment_zh)."""
    types_for_caption = slot_types if slot_types is not None else list(asset.image_types or [])
    st.caption(
        f"适用槽位：{_layout_asset_slot_caption(types_for_caption)} · "
        f"资产 ID：`{asset.asset_id}`（不可修改）"
    )
    display_name = st.text_input(
        "展示名称",
        value=asset.display_name or asset.asset_id,
        key=f"{key_prefix}_display_name",
    )
    with st.container(border=True):
        prompt_fragment_zh = st.text_area(
            "排版描述（中文）",
            value=normalize_prompt_fragment_zh(asset.prompt_fragment_zh or ""),
            height=280,
            key=f"{key_prefix}_prompt_zh",
            help="描述版式与构图即可；各小节（版式、文字层级等）会自动换行分隔。图上具体文字请在生成前通过模板表单填写。",
        )
    with st.expander("高级 · 完整 DSL（只读）"):
        st.code(layout_asset_to_yaml_text(asset), language="yaml")
    return display_name, prompt_fragment_zh


def _render_user_layout_asset_edit(asset) -> None:
    with st.expander(f"编辑排版 · {asset.asset_id}"):
        display_name, prompt_fragment_zh = _render_layout_asset_zh_editor(
            asset,
            key_prefix=f"user_layout_{asset.asset_id}",
        )
        if st.button("保存修改", key=f"btn_save_user_layout_{asset.asset_id}"):
            try:
                prompt_fragment_zh = normalize_prompt_fragment_zh(prompt_fragment_zh)
                existing = get_layout_asset(asset.asset_id)
                updated = merge_user_layout_edits(
                    existing,
                    display_name=display_name,
                    prompt_fragment_zh=prompt_fragment_zh,
                )
                updated.reference_images = list(existing.reference_images)
                VisualAssetStorage().save_layout_asset(updated)
                by_type = _selected_layout_assets_by_type()
                if asset.asset_id in by_type.values():
                    st.session_state["layout_asset_gallery_nonce"] = str(uuid.uuid4())
                st.success(f"已保存排版资产：{updated.display_name} ({updated.asset_id})")
                st.rerun()
            except ValueError as exc:
                st.error(f"保存失败：{exc}")


def _render_layout_asset_library() -> None:
    tab_system, tab_user, tab_upload = st.tabs(["系统模板", "我的资产", "上传新模板"])

    with tab_system:
        assets = list_builtin_layout_assets()
        if not assets:
            st.caption("暂无内置排版模板。")
        else:
            for asset in assets:
                _render_layout_asset_info(asset)

    with tab_user:
        assets = list_user_layout_assets()
        if not assets:
            st.caption("暂无自定义排版资产。可在「上传新模板」Tab 入库。")
        else:
            for asset in assets:
                _render_layout_asset_info(asset)
                _render_user_layout_asset_edit(asset)
            delete_id = st.selectbox(
                "删除我的资产",
                options=[""] + [a.asset_id for a in assets],
                format_func=lambda x: _layout_asset_label(x) if x else "（选择要删除的资产）",
                key="layout_asset_delete_select",
            )
            if st.button("删除选中资产", key="btn_delete_layout_asset") and delete_id:
                try:
                    VisualAssetStorage().delete_layout_asset(delete_id)
                    by_type = _selected_layout_assets_by_type()
                    st.session_state[sk("selected_layout_assets_by_type")] = {
                        image_type: asset_id
                        for image_type, asset_id in by_type.items()
                        if asset_id != delete_id
                    }
                    st.success(f"已删除排版资产：{delete_id}")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with tab_upload:
        st.caption("上传参考图并分析入库，成为可复用排版模板。")
        upload_for_library = st.file_uploader(
            "排版参考图（入库用，1–10 张）",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="pimg_layout_library_upload",
        )
        new_display_name = st.text_input("展示名称", key="layout_asset_display_name", placeholder="例如：左产品右文案网格")
        new_image_types = st.multiselect(
            "适用槽位（可选）",
            options=list(_active_image_types()),
            format_func=lambda t: _active_image_labels().get(t, t),
            key="layout_asset_image_types",
        )
        new_tags = st.text_input("标签（逗号分隔）", key="layout_asset_tags")
        if st.button("分析并预览 DSL", key="btn_preview_layout_dsl"):
            if not upload_for_library:
                st.error("请先上传至少 1 张排版参考图。")
            else:
                paths = _save_uploaded_style_images(list(upload_for_library))
                try:
                    settings = _load_fresh_settings()
                    tags = [t.strip() for t in new_tags.split(",") if t.strip()]
                    asset = LayoutDslExtractor(settings=settings).extract_from_images(
                        paths,
                        display_name=new_display_name.strip(),
                        image_types=list(new_image_types),
                        tags=tags,
                    )
                    st.session_state["layout_dsl_preview"] = asset.to_dict()
                    st.session_state["layout_dsl_editor_nonce"] = (
                        int(st.session_state.get("layout_dsl_editor_nonce") or 0) + 1
                    )
                    st.session_state["layout_upload_paths"] = paths
                except Exception as exc:
                    st.error(f"分析失败：{exc}")

        preview = st.session_state.get("layout_dsl_preview")
        if isinstance(preview, dict) and preview:
            st.markdown("**排版预览（可编辑）**")
            st.caption(
                "只需修改排版描述；具体图上文字请在生成前填写模板表单。"
            )
            editor_nonce = int(st.session_state.get("layout_dsl_editor_nonce") or 0)
            preview_asset = LayoutAsset.from_dict(preview)
            upload_paths = list(st.session_state.get("layout_upload_paths") or [])
            if upload_paths:
                _render_reference_image_grid(
                    _paths_to_display_sources(upload_paths),
                    key_prefix=f"layout_upload_preview_{editor_nonce}",
                )
            display_name, prompt_fragment_zh = _render_layout_asset_zh_editor(
                preview_asset,
                key_prefix=f"layout_dsl_preview_{editor_nonce}",
                slot_types=list(new_image_types) or None,
            )
            if st.button("确认入库", key="btn_save_layout_asset"):
                try:
                    prompt_fragment_zh = normalize_prompt_fragment_zh(prompt_fragment_zh)
                    tags = [t.strip() for t in new_tags.split(",") if t.strip()]
                    base_asset = LayoutAsset.from_dict(preview)
                    asset = merge_user_layout_edits(
                        base_asset,
                        display_name=display_name,
                        prompt_fragment_zh=prompt_fragment_zh,
                    )
                    asset = merge_layout_asset_form_fields(
                        asset,
                        display_name=new_display_name.strip(),
                        image_types=list(new_image_types),
                        tags=tags,
                    )
                    upload_paths = list(st.session_state.get("layout_upload_paths") or [])
                    saved = _save_layout_asset_with_upload_paths(asset, upload_paths)
                    st.session_state["layout_dsl_preview"] = ""
                    st.session_state["layout_upload_paths"] = []
                    st.success(f"已入库排版资产：{saved.display_name} ({saved.asset_id})")
                    st.rerun()
                except ValueError as exc:
                    st.error(f"入库失败：{exc}")


def _render_per_type_layout_pickers() -> Dict[str, str]:
    gallery_nonce = str(st.session_state.get("layout_asset_gallery_nonce") or "")
    current = _selected_layout_assets_by_type()
    updated: Dict[str, str] = {}
    template_overrides = dict(mget("template_overrides") or {})

    st.caption("已与当前模板默认排版一致；此处仅选择替代排版（如我的资产）。")
    render_page_section_hint("layout_reference")

    for image_type in _active_image_types():
        slot_label = _active_image_labels().get(image_type, image_type)
        default_variant = default_layout_variant_for_image_type(
            image_type,
            template_overrides.get(image_type),
            generation_mode=current_mode(),
        )
        assets = filter_layout_picker_assets(
            list_layout_assets(image_type=image_type),
            default_variant,
        )
        option_ids = [""] + [asset.asset_id for asset in assets]
        current_id = current.get(image_type, "")
        if current_id == default_variant:
            current_id = ""
        if current_id and current_id not in option_ids:
            option_ids.append(current_id)
        selected_id = st.selectbox(
            slot_label,
            options=option_ids,
            index=option_ids.index(current_id) if current_id in option_ids else 0,
            format_func=lambda asset_id, _slot=slot_label: (
                f"{_slot} — （不选，用模板默认排版）"
                if not asset_id
                else f"{_slot} — {_layout_asset_label(asset_id)}"
            ),
            key=f"layout_pick_{image_type}_{gallery_nonce}",
        )
        if selected_id and selected_id != default_variant:
            updated[image_type] = selected_id
            preview = compose_layout_rules([selected_id]).layout_reference_brief_zh
            if preview:
                preview_text = preview if len(preview) <= 160 else f"{preview[:160]}…"
                st.caption(preview_text)
            try:
                selected_asset = get_layout_asset(selected_id)
                ref_sources = _layout_asset_reference_sources(selected_asset)
                if ref_sources:
                    _render_reference_image_grid(
                        ref_sources,
                        key_prefix=f"layout_pick_{image_type}_{selected_id}_{gallery_nonce}",
                    )
            except KeyError:
                pass

    st.session_state[sk("selected_layout_assets_by_type")] = updated
    with st.expander("管理排版素材库", expanded=False):
        _render_layout_asset_library()
    clear_col, _ = st.columns([1, 5])
    with clear_col:
        if st.button("清空全部排版选择", key="btn_clear_layout_assets"):
            _clear_layout_asset_selection()
            st.rerun()
    if mget("product_image_plan"):
        maybe_update_current_planner_session()
    return updated


def yaml_dump_safe(data: Dict[str, Any]) -> str:
    import yaml

    return yaml.dump(data, allow_unicode=True, sort_keys=False)


def _human_revision_from_session() -> HumanRevision:
    raw = mget("human_revision")
    if isinstance(raw, HumanRevision):
        return raw
    if isinstance(raw, dict):
        return HumanRevision.from_dict(raw)
    return HumanRevision()


def _save_human_revision_to_session(revision: HumanRevision) -> None:
    st.session_state[sk("human_revision")] = revision.to_dict()


def _is_wan_image_provider() -> bool:
    from src.core.settings import get_image_generation_settings

    settings = _load_fresh_settings()
    img_cfg = get_image_generation_settings(settings)
    return bool(img_cfg and str(getattr(img_cfg, "provider", "") or "").strip() == "wan_image")


def _clear_variant_iteration_base(revision: HumanRevision) -> None:
    revision.variant_iteration_base = {}


def _count_generated_images(generated: Any) -> int:
    if not isinstance(generated, dict):
        return 0
    total = 0
    for slots in generated.values():
        if isinstance(slots, dict):
            total += len(slots)
    return total


def _invalidate_generated_images_after_copy_change() -> bool:
    """Clear stale PNGs when template copy or marketplace changes."""
    generated = mget("product_image_generated") or {}
    if not _count_generated_images(generated):
        return False
    st.session_state[sk("product_image_generated")] = {}
    st.session_state[sk("product_image_status")] = _initial_variant_status()
    st.session_state[sk("product_image_copy")] = {}
    st.session_state[sk("product_image_prompts")] = {}
    st.session_state[sk("product_image_prompt_zh_cache")] = {}
    revision = _human_revision_from_session()
    revision.variant_iteration_base = {}
    revision.prompt_overrides = {}
    revision.prompt_zh_overrides = {}
    _save_human_revision_to_session(revision)
    st.session_state["_copy_change_invalidated_images"] = True
    return True


def _show_copy_change_invalidation_hint() -> None:
    if st.session_state.pop("_copy_change_invalidated_images", False):
        st.warning(
            "站点或模板文案已更新，历史生成图已清空。"
            "请点「重新预览」或各槽位「重新生成」重新生图。"
        )


def _show_planner_restore_hint() -> None:
    count = st.session_state.pop("_planner_restore_generated_count", None)
    if count:
        st.info(
            f"已恢复 {int(count)} 张历史生成图。"
            "若修改站点或模板文案，请点「重新预览」重新生图，避免画廊仍展示旧语言成图。"
        )


def _set_variant_iteration_base(
    revision: HumanRevision,
    image_type: str,
    variant_index: int,
    file_path: str,
) -> None:
    revision.variant_iteration_base.setdefault(image_type, {})[variant_index] = file_path


def _apply_iteration_base_for_wan(
    revision: HumanRevision,
    image_type: str,
    variant_index: int,
    file_path: str,
) -> bool:
    if not _is_wan_image_provider():
        revision.variant_iteration_base.pop(image_type, None)
        return False
    path = Path(file_path)
    if not path.exists():
        return False
    _set_variant_iteration_base(
        revision,
        image_type,
        variant_index,
        str(path.resolve()),
    )
    return True


def _slot_generated_file_path(image_type: str, variant_index: int = 0) -> Optional[str]:
    generated = mget("product_image_generated") or {}
    slot = generated.get(image_type) or {}
    item = slot.get(variant_index)
    if not item:
        return None
    path = str(item.get("file_path") or "").strip()
    if not path or not Path(path).exists():
        return None
    return path


def _can_show_modify_image_button(image_type: str, variant_index: int = 0) -> bool:
    return _is_wan_image_provider() and _slot_generated_file_path(image_type, variant_index) is not None


def _gallery_zh_changed(
    edited_zh_clean: str,
    baseline_zh: str,
) -> bool:
    return (
        bool(edited_zh_clean)
        and edited_zh_clean not in {"暂无 Prompt", "翻译失败，请稍后重试或点击刷新翻译。"}
        and edited_zh_clean != (baseline_zh or "").strip()
    )


def _gallery_regen_has_substantive_changes(
    revision: HumanRevision,
    image_type: str,
    variant_index: int,
    *,
    edited_zh_clean: str,
    baseline_zh: str,
    variant_notes: str,
    previous_variant_notes: str,
) -> bool:
    if _gallery_zh_changed(edited_zh_clean, baseline_zh):
        return True
    if (variant_notes or "").strip() != (previous_variant_notes or "").strip():
        return True
    override = revision.prompt_overrides.get(image_type, {}).get(variant_index)
    return bool(str(override or "").strip())


def _prompt_digest(english_prompt: str) -> str:
    return hashlib.sha256((english_prompt or "").strip().encode("utf-8")).hexdigest()


def _prompt_zh_cache_key(image_type: str, variant_index: int) -> str:
    return f"{image_type}:{variant_index}"


def _read_prompt_zh_cache(cache: Dict[str, Any], key: str, digest: str) -> Optional[str]:
    entry = cache.get(key) or {}
    if entry.get("digest") == digest:
        zh = str(entry.get("zh") or "").strip()
        if zh:
            return zh
    return None


def _write_prompt_zh_cache(cache: Dict[str, Any], key: str, digest: str, zh: str) -> None:
    cache[key] = {"digest": digest, "zh": zh}


def _get_or_translate_prompt_zh(
    image_type: str,
    variant_index: int,
    english_prompt: str,
    *,
    force_refresh: bool = False,
) -> str:
    """Return Chinese translation for review; uses session cache keyed by prompt digest."""
    source = (english_prompt or "").strip()
    if not source:
        return "暂无 Prompt"

    digest = _prompt_digest(source)
    key = _prompt_zh_cache_key(image_type, variant_index)
    cache = st.session_state.setdefault(sk("product_image_prompt_zh_cache"), {})

    if not force_refresh:
        cached = _read_prompt_zh_cache(cache, key, digest)
        if cached:
            return cached

    from src.listing.image_generation.prompt_translator import PromptTranslator

    settings = _load_fresh_settings()
    zh = PromptTranslator(settings=settings).translate(source)
    if not zh:
        return "翻译失败，请稍后重试或点击刷新翻译。"
    _write_prompt_zh_cache(cache, key, digest, zh)
    return zh


def _request_from_dict(request_dict: Dict[str, Any]) -> ProductImageRequest:
    data = dict(request_dict)
    data.pop("selling_points_form", None)
    data.pop("price", None)
    data.pop("image_usage", None)
    raw_revision = data.pop("human_revision", None)
    if isinstance(raw_revision, HumanRevision):
        revision = raw_revision
    elif isinstance(raw_revision, dict):
        revision = HumanRevision.from_dict(raw_revision)
    else:
        revision = _human_revision_from_session()
    data.pop("size_profiles", None)
    if not data.get("selected_layout_assets_by_type"):
        data["selected_layout_assets_by_type"] = migrate_legacy_layout_assets_to_by_type(
            data.get("selected_layout_asset_ids"),
            allowed_image_types=_active_image_types(),
        )
    if not data.get("generation_mode"):
        data["generation_mode"] = current_mode()
    return ProductImageRequest(**data, human_revision=revision)


def _unique_plan_field_values(image_plan: List[Dict[str, Any]], field: str) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for item in image_plan:
        if not isinstance(item, dict):
            continue
        value = str(item.get(field) or "").strip()
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _sync_personas_scenes_from_image_plan(plan: Dict[str, Any]) -> None:
    image_plan = plan.get("image_plan") or []
    plan["personas"] = _unique_plan_field_values(image_plan, "persona")
    plan["scenes"] = _unique_plan_field_values(image_plan, "scene")


def _layout_asset_id_for_slot(plan_dict: Optional[Dict[str, Any]], image_type: str) -> str:
    if not plan_dict:
        return ""
    ref = (plan_dict.get("layout_reference_by_type") or {}).get(image_type) or {}
    if not isinstance(ref, dict):
        return ""
    asset_ids = ref.get("source_asset_ids") or []
    if not asset_ids:
        return ""
    return str(asset_ids[0] or "").strip()


def _slot_layout_changed(
    old_plan: Optional[Dict[str, Any]],
    new_plan: Dict[str, Any],
    image_type: str,
) -> bool:
    return _layout_asset_id_for_slot(old_plan, image_type) != _layout_asset_id_for_slot(
        new_plan, image_type
    )


def _apply_layout_reference_to_plan_descriptions(
    plan_dict: Dict[str, Any],
    *,
    refresh: bool,
) -> Dict[str, Any]:
    if not refresh:
        return plan_dict
    result = copy.deepcopy(plan_dict)
    layout_by_type = result.get("layout_reference_by_type") or {}
    updated_items: List[Dict[str, Any]] = []
    for item in result.get("image_plan") or []:
        if not isinstance(item, dict):
            continue
        updated = copy.deepcopy(item)
        image_type = str(item.get("image_type") or "")
        ref = layout_by_type.get(image_type) or {}
        brief = ""
        if isinstance(ref, dict):
            brief = str(
                ref.get("layout_reference_brief_zh") or ref.get("layout_reference_brief") or ""
            ).strip()
        if brief:
            updated["description"] = apply_layout_brief_to_description(
                str(item.get("description") or ""),
                brief,
            )
        updated_items.append(updated)
    result["image_plan"] = updated_items
    return result


def _plan_has_layout_reference(plan_dict: Dict[str, Any]) -> bool:
    layout_by_type = plan_dict.get("layout_reference_by_type") or {}
    if not isinstance(layout_by_type, dict) or not layout_by_type:
        return False
    for ref in layout_by_type.values():
        if not isinstance(ref, dict):
            continue
        if str(ref.get("layout_reference_brief_zh") or ref.get("layout_reference_brief") or "").strip():
            return True
    return False


def _backfill_plan_layout_reference(
    plan_dict: Dict[str, Any],
    request_dict: Optional[Dict[str, Any]] = None,
    *,
    generation_mode: str | None = None,
    layout_assets_by_type: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Rebuild layout_reference_by_type for legacy snapshots missing layout metadata."""
    if _plan_has_layout_reference(plan_dict):
        return plan_dict

    mode = normalize_generation_mode(generation_mode or current_mode())
    allowed_types = allowed_image_types_for_mode(mode)
    request = request_dict or {}
    layout_selection = normalize_selected_layout_assets_by_type(
        layout_assets_by_type
        if layout_assets_by_type is not None
        else (mget("selected_layout_assets_by_type") or request.get("selected_layout_assets_by_type")),
        selected_layout_asset_ids=list(request.get("selected_layout_asset_ids") or []),
        allowed_image_types=list(allowed_types),
    )
    layout_by_type = resolve_layout_by_image_type(
        assets_by_type=layout_selection,
        allowed_image_types=allowed_types,
    )
    bindings = plan_dict.get("default_template_bindings") or default_bindings_for_image_types(
        list(allowed_types),
        generation_mode=mode,
    )
    layout_by_type = merge_layout_by_type_with_variant_defaults(
        layout_by_type,
        bindings,
        allowed_image_types=allowed_types,
    )

    result = copy.deepcopy(plan_dict)
    result["layout_reference_by_type"] = {
        image_type: ref.to_dict() for image_type, ref in layout_by_type.items()
    }
    if not result.get("default_template_bindings"):
        result["default_template_bindings"] = dict(bindings)
    return result


def finalize_restored_planner_state(mode: str | None = None) -> None:
    """After planner snapshot restore: sync layout, descriptions, request, and widget epoch."""
    active_mode = normalize_generation_mode(mode or current_mode())
    layout_by_type = dict(mget("selected_layout_assets_by_type", active_mode) or {})
    request = dict(mget("product_image_request", active_mode) or {})
    request["selected_layout_assets_by_type"] = layout_by_type
    request["selected_layout_asset_ids"] = []
    mset("product_image_request", request, active_mode)

    plan = mget("product_image_plan", active_mode)
    if isinstance(plan, dict) and plan:
        plan = _backfill_plan_layout_reference(
            plan,
            request,
            generation_mode=active_mode,
            layout_assets_by_type=layout_by_type,
        )
        plan = _apply_layout_reference_to_plan_descriptions(plan, refresh=True)
        mset("product_image_plan", plan, active_mode)

    restored_epoch = int(mget("plan_form_epoch", active_mode) or 0)
    mset("plan_form_epoch", restored_epoch + 1, active_mode)
    _sync_request_from_session()

    generated = mget("product_image_generated", active_mode) or {}
    restore_count = _count_generated_images(generated)
    if restore_count:
        st.session_state["_planner_restore_generated_count"] = restore_count


def _merge_plan_preserving_edits(
    old_plan: Optional[Dict[str, Any]],
    new_plan: Dict[str, Any],
    *,
    layout_changed: bool = False,
) -> Dict[str, Any]:
    """Keep non-empty employee-edited fields when re-running creative planning."""
    if not old_plan:
        result = copy.deepcopy(new_plan)
        if not result.get("selected_image_types"):
            result["selected_image_types"] = list(_active_image_types())
        _sync_personas_scenes_from_image_plan(result)
        return result

    merged = copy.deepcopy(new_plan)
    old_analysis = old_plan.get("product_analysis") or {}
    new_analysis = merged.get("product_analysis") or {}
    for key, value in old_analysis.items():
        if str(value or "").strip():
            new_analysis[key] = value
    merged["product_analysis"] = new_analysis

    if str(old_plan.get("visual_identity_brief") or "").strip():
        merged["visual_identity_brief"] = old_plan["visual_identity_brief"]

    old_items = {
        str(item.get("image_type")): item
        for item in (old_plan.get("image_plan") or [])
        if isinstance(item, dict) and item.get("image_type")
    }
    updated_plan: List[Dict[str, Any]] = []
    for item in merged.get("image_plan") or []:
        if not isinstance(item, dict):
            continue
        updated = copy.deepcopy(item)
        image_type = str(item.get("image_type") or "")
        old_item = old_items.get(image_type)
        refresh_description = layout_changed or _slot_layout_changed(old_plan, merged, image_type)
        if old_item:
            for field_key in (
                "persona",
                "scene",
                "description",
                "width",
                "height",
                "size_mode",
                "size_tier",
                "size_ratio",
                "size_b_width",
                "size_b_height",
            ):
                if field_key in ("width", "height", "size_b_width", "size_b_height"):
                    old_value = int(old_item.get(field_key) or 0)
                    if old_value > 0:
                        updated[field_key] = old_value
                    continue
                if field_key == "description" and refresh_description:
                    continue
                if str(old_item.get(field_key) or "").strip():
                    updated[field_key] = old_item[field_key]
            if old_item.get("size_profiles"):
                updated["size_profiles"] = copy.deepcopy(old_item["size_profiles"])
        updated_plan.append(updated)
    merged["image_plan"] = updated_plan

    old_selected = old_plan.get("selected_image_types")
    if isinstance(old_selected, list) and old_selected:
        valid_selected = [t for t in old_selected if t in _active_image_types()]
        if valid_selected:
            merged["selected_image_types"] = valid_selected
    if not merged.get("selected_image_types"):
        merged["selected_image_types"] = list(_active_image_types())
    _sync_personas_scenes_from_image_plan(merged)
    return merged


def _get_selected_image_types(plan_dict: Optional[Dict[str, Any]]) -> List[str]:
    raw = (plan_dict or {}).get("selected_image_types")
    if isinstance(raw, list) and raw:
        valid = [t for t in raw if t in _active_image_types()]
        if valid:
            return valid
    return list(_active_image_types())


def _image_types_with_generated_results() -> List[str]:
    """Return image types that have at least one generated file on disk."""
    generated = mget("product_image_generated") or {}
    visible: List[str] = []
    for image_type, slots in generated.items():
        if image_type not in _active_image_types():
            continue
        if not isinstance(slots, dict):
            continue
        for item in slots.values():
            if not isinstance(item, dict):
                continue
            path = str(item.get("file_path") or "").strip()
            if path and Path(path).exists():
                visible.append(str(image_type))
                break
    return visible


def _gallery_visible_image_types(plan_dict: Optional[Dict[str, Any]]) -> List[str]:
    """Union of currently selected types and types with existing generated images."""
    selected = set(_get_selected_image_types(plan_dict))
    generated = set(_image_types_with_generated_results())
    combined = selected | generated
    return [image_type for image_type in _active_image_types() if image_type in combined]


def _parse_product_info(text: str) -> Tuple[str, str]:
    """自由文本：首行非空内容作为 product_name，全文作为 selling_points。"""
    stripped = (text or "").strip()
    if not stripped:
        return "", ""
    first_line = next((ln.strip() for ln in stripped.splitlines() if ln.strip()), "")
    return first_line, stripped


def _format_product_info_for_ui(product_name: str, selling_points: Optional[str]) -> str:
    """从 session/request 恢复单一文本框内容。"""
    points = (selling_points or "").strip()
    if points:
        return points
    return (product_name or "").strip()


def _build_request(
    product_info: str,
    product_detail_paths: List[str],
    product_composition_paths: Optional[List[str]] = None,
    forbidden_elements: Optional[str] = None,
) -> ProductImageRequest:
    product_name, selling_points = _parse_product_info(product_info)
    detail_paths = list(product_detail_paths or [])
    composition_paths = list(product_composition_paths or [])
    primary = detail_paths[0] if detail_paths else (composition_paths[0] if composition_paths else None)
    selected = list(st.session_state.get("selected_style_ids") or [])
    if not selected:
        default_id = default_shop_style_id()
        if default_id:
            selected = [default_id]
    mode = current_mode()
    layout_by_type = normalize_selected_layout_assets_by_type(
        _selected_layout_assets_by_type(),
        selected_layout_asset_ids=list(st.session_state.get("selected_layout_asset_ids") or []),
        allowed_image_types=_active_image_types(),
    )
    marketplace_site_id = str(
        st.session_state.get("selected_marketplace_site_id") or default_marketplace_site_id()
    ).strip() or default_marketplace_site_id()
    style_ref_path = resolve_style_reference_path_for_session()
    return ProductImageRequest(
        product_name=product_name,
        product_image=primary,
        product_images=detail_paths,
        product_detail_images=detail_paths,
        product_composition_images=composition_paths,
        selling_points=selling_points or None,
        forbidden_elements=(forbidden_elements or "").strip() or None,
        generation_mode=mode,
        task=task_label_for_mode(mode),
        style_reference_images=[style_ref_path] if style_ref_path else [],
        selected_layout_asset_ids=[],
        selected_layout_assets_by_type=layout_by_type,
        selected_style_ids=selected,
        style_edit_state=get_style_edit_state().to_dict(),
        marketplace_site_id=marketplace_site_id,
        template_overrides=dict(mget("template_overrides") or {}),
        template_inputs_map=dict(mget("template_inputs_map") or {}),
        human_revision=_human_revision_from_session(),
    )


def _request_to_dict(request: ProductImageRequest) -> Dict[str, Any]:
    return {
        "product_name": request.product_name,
        "product_image": request.product_image,
        "product_images": request.product_images,
        "product_detail_images": request.product_detail_images,
        "product_composition_images": request.product_composition_images,
        "selling_points": request.selling_points,
        "forbidden_elements": request.forbidden_elements,
        "generation_mode": request.generation_mode,
        "task": request.task,
        "style_reference_images": request.style_reference_images,
        "selected_layout_asset_ids": request.selected_layout_asset_ids,
        "selected_layout_assets_by_type": dict(request.selected_layout_assets_by_type),
        "selected_style_ids": request.selected_style_ids,
        "style_edit_state": dict(request.style_edit_state or {}),
        "marketplace_site_id": request.marketplace_site_id,
        "template_overrides": request.template_overrides,
        "template_inputs_map": request.template_inputs_map,
        "human_revision": request.human_revision.to_dict(),
    }


def _render_product_info() -> str:
    saved_request = mget("product_image_request") or {}
    saved_value = _format_product_info_for_ui(
        str(saved_request.get("product_name") or ""),
        saved_request.get("selling_points"),
    )
    if "pimg_product_info" not in st.session_state:
        if saved_value:
            st.session_state["pimg_product_info"] = saved_value
        elif "pimg_selling_points" in st.session_state:
            legacy = str(st.session_state.get("pimg_selling_points") or "").strip()
            legacy_name = str(st.session_state.get("pimg_product_name") or "").strip()
            st.session_state["pimg_product_info"] = _format_product_info_for_ui(legacy_name, legacy)
    st.markdown(
        "**商品信息**（可自由填写商品名、材质、工艺、外观、核心功能、目标用户、"
        "使用场景、用户痛点、差异化优势等）"
    )
    render_page_section_hint("product_info")
    return st.text_area(
        "商品信息",
        height=140,
        key="pimg_product_info",
        placeholder="例如：\n保温杯\n材质：316 不锈钢\n工艺：真空双层\n核心功能：12 小时保温",
        label_visibility="collapsed",
    )


def _render_forbidden_elements() -> str:
    saved_request = mget("product_image_request") or {}
    saved_value = str(saved_request.get("forbidden_elements") or "").strip()
    if "pimg_forbidden_elements" not in st.session_state and saved_value:
        st.session_state["pimg_forbidden_elements"] = saved_value
    st.markdown("**禁用元素**（可选，不允许出现在任何生成图里）")
    render_page_section_hint("forbidden_elements")
    return st.text_area(
        "禁用元素",
        height=80,
        key="pimg_forbidden_elements",
        placeholder="例如：竞品 logo、水印、二维码、多余人物、宠物、文字贴纸",
        label_visibility="collapsed",
    )


def _sync_request_from_session() -> Optional[ProductImageRequest]:
    request_dict = mget("product_image_request")
    if not request_dict:
        return None
    request_dict = dict(request_dict)
    request_dict["selected_style_ids"] = list(st.session_state.get("selected_style_ids") or [])
    request_dict["style_edit_state"] = get_style_edit_state().to_dict()
    style_ref_path = resolve_style_reference_path_for_session()
    request_dict["style_reference_images"] = [style_ref_path] if style_ref_path else []
    request_dict["marketplace_site_id"] = str(
        st.session_state.get("selected_marketplace_site_id") or default_marketplace_site_id()
    ).strip() or default_marketplace_site_id()
    request_dict["selected_layout_assets_by_type"] = dict(_selected_layout_assets_by_type())
    request_dict["selected_layout_asset_ids"] = []
    request_dict["template_overrides"] = copy.deepcopy(mget("template_overrides") or {})
    request_dict["template_inputs_map"] = copy.deepcopy(mget("template_inputs_map") or {})
    request_dict["human_revision"] = _human_revision_from_session().to_dict()
    forbidden_raw = str(st.session_state.get("pimg_forbidden_elements") or "").strip()
    if forbidden_raw:
        request_dict["forbidden_elements"] = forbidden_raw
    elif request_dict.get("forbidden_elements"):
        request_dict["forbidden_elements"] = str(request_dict.get("forbidden_elements") or "").strip() or None
    st.session_state[sk("product_image_request")] = request_dict
    return _request_from_dict(request_dict)


def _current_plan_dict() -> Optional[Dict[str, Any]]:
    plan = mget("product_image_plan")
    return copy.deepcopy(plan) if plan else None


def _rendered_template_for_slot(plan_dict: Dict[str, Any], image_type: str) -> str:
    default_bindings = plan_dict.get("default_template_bindings") or {}
    overrides = mget("template_overrides") or {}
    inputs_map = mget("template_inputs_map") or {}
    override_id = overrides.get(image_type) or None
    default_id = default_bindings.get(image_type)
    if not override_id and not default_id:
        return ""
    template = resolve_for_image_type(image_type, override_id, generation_mode=current_mode())
    inputs = resolve_slot_inputs(image_type, inputs_map, template.fields)
    return render_prompt_template(template, inputs)


def _run_creative_plan(
    request: ProductImageRequest,
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
) -> Optional[Dict[str, Any]]:
    from src.listing.image_generation.workflow import ProductImageWorkflow

    settings = _load_fresh_settings()
    workflow = ProductImageWorkflow(settings=settings)

    def on_progress(stage: str, current: int, total: int, detail: str) -> None:
        if stage == "planning":
            progress_bar.progress(0.5, text=_STAGE_LABELS["planning"])
            status_text.caption(_STAGE_LABELS["planning"])

    try:
        on_progress("planning", 0, 6, "")
        planning = workflow.plan_only(request)
        progress_bar.progress(0.5, text="✅ 创意方案已就绪")
        status_text.caption("创意方案生成成功，正在填充模板文案…")
        return planning.to_dict()
    except Exception as exc:
        status_text.error(f"创意方案生成失败：{exc}")
        return None


def _run_auto_template_fill(
    request: ProductImageRequest,
    plan_dict: Dict[str, Any],
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
    *,
    combined_message: bool = False,
) -> None:
    from src.listing.image_generation.template_form_fill_tool import TemplateFormFillTool

    settings = _load_fresh_settings()
    planning = CreativePlanningResult.from_dict(plan_dict)
    slot_contexts = build_slot_form_contexts(
        plan_dict.get("default_template_bindings") or {},
        dict(mget("template_overrides") or {}),
        selected_image_types=_get_selected_image_types(plan_dict),
        generation_mode=current_mode(),
    )
    progress_bar.progress(0.75, text="正在 AI 填充模板表单…")
    status_text.caption("正在 AI 填充模板表单…")

    try:
        fill_result = TemplateFormFillTool(settings=settings).run(
            request=request,
            planning_result=planning,
            slot_contexts=slot_contexts,
        )
    except Exception as exc:
        status_text.warning(f"模板表单自动填充失败：{exc}")
        progress_bar.progress(1.0, text="模板表单填充未完成")
        return

    if fill_result.inputs_map:
        st.session_state[sk("template_inputs_map")] = fill_result.inputs_map
        st.session_state[sk("template_copy_baseline_map")] = copy.deepcopy(fill_result.inputs_map)
        st.session_state[sk("template_copy_zh_hints_map")] = copy.deepcopy(fill_result.zh_hints_map)
        st.session_state[sk("template_bulk_form_text")] = fill_result.bulk_text
        st.session_state[sk("template_inputs_sync_digest")] = inputs_map_digest(fill_result.inputs_map)
        st.session_state[sk("template_form_epoch")] = int(mget("template_form_epoch") or 0) + 1
        st.session_state[sk("plan_generated_marketplace_site_id")] = request.marketplace_site_id
        _invalidate_generated_images_after_copy_change()
        _sync_request_from_session()

    progress_bar.progress(1.0, text="✅ 模板与动态表单已就绪")
    if fill_result.errors or not fill_result.inputs_map:
        detail_lines = list(fill_result.errors) or [
            "模板文案未生成或为空，请点击「重新填充模板文案」。"
        ]
        prefix = (
            "创意方案已生成，但模板文案未填充完整"
            if combined_message
            else "模板文案未填充完整"
        )
        status_text.warning(
            f"{prefix}，请点「重新填充模板文案」：\n"
            + "\n".join(f"- {e}" for e in detail_lines)
        )
        progress_bar.progress(1.0, text="模板文案填充未完成")
    elif fill_result.warnings:
        status_text.warning(
            "模板与动态表单已就绪，但有提示：\n"
            + "\n".join(f"- {w}" for w in fill_result.warnings)
        )
    elif fill_result.inputs_map:
        if combined_message:
            status_text.success("创意方案与模板文案已就绪。")
        else:
            status_text.success("模板文案已填充。")


def _run_plan_and_template_fill(
    request: ProductImageRequest,
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
) -> Optional[Dict[str, Any]]:
    plan_dict = _run_creative_plan(request, progress_bar, status_text)
    if not plan_dict:
        return None
    if current_mode() == "aplus":
        plan_dict = seed_aplus_size_profiles_in_plan(plan_dict)
    _run_auto_template_fill(
        request,
        plan_dict,
        progress_bar,
        status_text,
        combined_message=True,
    )
    return plan_dict


def _build_skip_variants(
    image_types: List[str],
    variants: List[int],
    skip_success: bool,
) -> Set[Tuple[str, int]]:
    if not skip_success:
        return set()
    skipped: Set[Tuple[str, int]] = set()
    for image_type in image_types:
        for variant_index in variants:
            key = _variant_status_key(image_type, variant_index)
            status_map = mget("product_image_status") or {}
            if status_map.get(key) == "success":
                skipped.add((image_type, variant_index))
    return skipped


def _pending_generation_slots(
    image_types: List[str],
    variants: List[int],
    skip_variants: Set[Tuple[str, int]],
) -> List[Tuple[str, int]]:
    return [
        (image_type, variant_index)
        for image_type in image_types
        for variant_index in variants
        if (image_type, variant_index) not in skip_variants
    ]


def _run_image_generation(
    request: ProductImageRequest,
    planning_dict: Dict[str, Any],
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
    image_types: Optional[List[str]] = None,
    variant_indices: Optional[List[int]] = None,
    output_dir: Optional[str] = None,
    skip_success: bool = False,
) -> bool:
    from src.core.settings import get_image_generation_settings
    from src.listing.image_generation.workflow import ProductImageWorkflow

    settings = _load_fresh_settings()
    if not get_image_generation_settings(settings):
        status_text.error(
            "未找到 image_generation 配置，请检查 config/settings.yaml 后重启 Streamlit。"
        )
        return False

    workflow = ProductImageWorkflow(
        settings=settings,
        output_dir=Path(output_dir) if output_dir else None,
    )
    planning_dict = normalize_plan_dimensions(dict(planning_dict))
    planning = CreativePlanningResult.from_dict(planning_dict)

    targets = image_types or list(_active_image_types())
    per_type = _current_images_per_type()
    variants = variant_indices if variant_indices is not None else list(range(per_type))
    skip_variants = _build_skip_variants(targets, variants, skip_success)
    pending_slots = _pending_generation_slots(targets, variants, skip_variants)

    if not pending_slots:
        status_text.info("所选 slot 均已生成，无需重复。")
        progress_bar.progress(1.0, text="✅ 无需生成")
        return True

    for image_type, variant_index in pending_slots:
        st.session_state[sk("product_image_status")][
            _variant_status_key(image_type, variant_index)
        ] = "running"

    def on_progress(stage: str, current: int, total: int, detail: str) -> None:
        if total <= 0:
            return
        frac = current / total
        if stage == "prompt":
            progress_bar.progress(min(frac * 0.5, 0.49), text=f"{_STAGE_LABELS['prompt']} — {detail}")
            status_text.caption(f"{_STAGE_LABELS['prompt']} [{current}/{total}] {detail}")
        elif stage == "generate":
            progress_bar.progress(0.5 + frac * 0.5, text=f"{_STAGE_LABELS['generate']} — {detail}")
            status_text.caption(f"{_STAGE_LABELS['generate']} [{current}/{total}] {detail}")

    try:
        generated_files, copy_items, prompts, failed_count = workflow.generate_images(
            request=request,
            planning_result=planning,
            on_progress=on_progress,
            image_types=image_types,
            variant_indices=variant_indices,
            skip_variants=skip_variants or None,
        )

        st.session_state[sk("product_image_output_dir")] = str(workflow.output_dir or "")

        for item in generated_files:
            slot_map = st.session_state[sk("product_image_generated")].setdefault(item.image_type, {})
            slot_map[item.variant_index] = {
                "image_type": item.image_type,
                "variant_index": item.variant_index,
                "size_profile_id": item.size_profile_id,
                "width": item.width,
                "height": item.height,
                "title": item.title,
                "subtitle": item.subtitle,
                "prompt": item.prompt,
                "file_path": item.file_path,
            }
            st.session_state[sk("product_image_status")][
                _variant_status_key(item.image_type, item.variant_index)
            ] = "success"

        for copy_item in copy_items:
            key = _variant_status_key(
                copy_item["image_type"],
                copy_item.get("variant_index", 0),
            )
            st.session_state[sk("product_image_copy")][key] = copy_item
        for prompt_item in prompts:
            key = _variant_status_key(
                prompt_item["image_type"],
                prompt_item.get("variant_index", 0),
            )
            st.session_state[sk("product_image_prompts")][key] = prompt_item

        for image_type, variant_index in pending_slots:
            status_key = _variant_status_key(image_type, variant_index)
            generated_slot = st.session_state[sk("product_image_generated")].get(image_type) or {}
            if variant_index not in generated_slot:
                st.session_state[sk("product_image_status")][status_key] = "failed"

        progress_bar.progress(1.0, text="✅ 生成完成")
        if failed_count:
            status_text.warning(f"生成完成，{failed_count} 张图片失败。")
        else:
            status_text.success("全部图片生成成功。")
        maybe_update_current_planner_session()
        return failed_count == 0
    except Exception as exc:
        status_text.error(f"图片生成失败：{exc}")
        for image_type, variant_index in pending_slots:
            status_key = _variant_status_key(image_type, variant_index)
            if st.session_state[sk("product_image_status")].get(status_key) == "running":
                st.session_state[sk("product_image_status")][status_key] = "failed"
        return False
    finally:
        revision = _human_revision_from_session()
        if revision.variant_iteration_base:
            _clear_variant_iteration_base(revision)
            _save_human_revision_to_session(revision)
            _sync_request_from_session()


def _launch_image_generation(
    variant_indices: Optional[List[int]],
    skip_success: bool,
    progress_label: str,
) -> None:
    request = _sync_request_from_session()
    if not request:
        st.error("请求上下文丢失，请重新生成创意方案。")
        return
    plan_dict = _current_plan_dict()
    if not plan_dict:
        st.error("创意方案不存在，请先生成创意方案。")
        return
    missing_templates = _validate_template_selection(plan_dict)
    if missing_templates:
        labels = [_active_image_labels().get(t, t) for t in missing_templates]
        st.error(f"以下槽位尚未选择模板，请先配置：{'、'.join(labels)}")
        return
    selected = _get_selected_image_types(plan_dict)
    if not selected:
        st.error("请至少勾选 1 个图片类型。")
        return
    revision = _human_revision_from_session()
    _clear_variant_iteration_base(revision)
    _save_human_revision_to_session(revision)
    request = _sync_request_from_session() or request
    progress_bar = st.progress(0, text=progress_label)
    status_text = st.empty()
    _run_image_generation(
        request=request,
        planning_dict=plan_dict,
        progress_bar=progress_bar,
        status_text=status_text,
        image_types=selected,
        variant_indices=variant_indices,
        skip_success=skip_success,
        output_dir=mget("product_image_output_dir") or None,
    )


def _slot_preview_status(image_type: str) -> str:
    status_map = mget("product_image_status") or {}
    return status_map.get(
        _variant_status_key(image_type, 0),
        "pending",
    )


def _slot_preview_button_config(status: str) -> Tuple[str, bool]:
    """Return button label and skip_success for slot preview."""
    if current_mode() == "aplus":
        if status in ("success", "failed"):
            return "重新生成两种尺寸", False
        return "生成两种尺寸", True
    if status in ("success", "failed"):
        return "重新生成首图", False
    return "生成首图", True


def _launch_slot_preview(
    image_type: str,
    *,
    skip_success: bool,
    planning_dict: Dict[str, Any],
) -> None:
    request = _sync_request_from_session()
    if not request:
        st.error("请求上下文丢失，请重新生成创意方案。")
        return
    plan_dict = planning_dict
    selected = _get_selected_image_types(plan_dict)
    if image_type not in selected:
        st.error("该槽位未勾选，无法生成。")
        return
    if not _resolved_template_id_for_slot(plan_dict, image_type):
        slot_label = _active_image_labels().get(image_type, image_type)
        st.error(f"「{slot_label}」尚未选择模板，请先配置模板文案。")
        return
    slot_label = _STATUS_SHORT_LABELS.get(image_type, image_type)
    preview_hint = "两种尺寸" if current_mode() == "aplus" else "首图"
    progress_bar = st.progress(0, text=f"正在生成 {slot_label} {preview_hint}…")
    status_text = st.empty()
    if not skip_success:
        revision = _human_revision_from_session()
        _clear_variant_iteration_base(revision)
        _save_human_revision_to_session(revision)
        request = _sync_request_from_session() or request
    _run_image_generation(
        request=request,
        planning_dict=plan_dict,
        progress_bar=progress_bar,
        status_text=status_text,
        image_types=[image_type],
        variant_indices=_preview_variant_indices() if current_mode() == "aplus" else [0],
        skip_success=skip_success,
        output_dir=mget("product_image_output_dir") or None,
    )


def _launch_slot_modify(
    image_type: str,
    *,
    planning_dict: Dict[str, Any],
) -> None:
    request = _sync_request_from_session()
    if not request:
        st.error("请求上下文丢失，请重新生成创意方案。")
        return
    plan_dict = planning_dict
    selected = _get_selected_image_types(plan_dict)
    if image_type not in selected:
        st.error("该槽位未勾选，无法修改。")
        return
    if not _resolved_template_id_for_slot(plan_dict, image_type):
        slot_label = _active_image_labels().get(image_type, image_type)
        st.error(f"「{slot_label}」尚未选择模板，请先配置模板文案。")
        return
    base_path = _slot_generated_file_path(image_type, 0)
    if not base_path:
        st.error("未找到可用的上一张成图，请先生成首图。")
        return
    revision = _human_revision_from_session()
    variant_indices = (
        _preview_variant_indices() if current_mode() == "aplus" else [0]
    )
    if not _apply_iteration_base_for_wan(revision, image_type, 0, base_path):
        st.error("当前 Provider 不支持图生图修改，或未找到成图文件。")
        return
    _clear_gallery_revision_for_slot(revision, image_type, variant_indices)
    _save_human_revision_to_session(revision)
    _sync_request_from_session()
    slot_label = _STATUS_SHORT_LABELS.get(image_type, image_type)
    preview_hint = "两种尺寸" if current_mode() == "aplus" else "首图"
    progress_bar = st.progress(0, text=f"正在修改 {slot_label} {preview_hint}…")
    status_text = st.empty()
    _run_image_generation(
        request=_sync_request_from_session() or request,
        planning_dict=plan_dict,
        progress_bar=progress_bar,
        status_text=status_text,
        image_types=[image_type],
        variant_indices=variant_indices,
        skip_success=False,
        output_dir=mget("product_image_output_dir") or None,
    )
    st.rerun()


def _status_icon(status: str) -> str:
    if status == "success":
        return "✓"
    if status == "failed":
        return "✗"
    if status == "running":
        return "…"
    return "○"


def _clear_template_copy_zh_translate_cache() -> None:
    st.session_state[sk("template_copy_zh_translate_cache")] = {}


def _process_pending_marketplace_refill() -> None:
    if not st.session_state.pop("_pending_marketplace_refill", False):
        return
    plan_dict = mget("product_image_plan")
    if not plan_dict:
        return
    request = _sync_request_from_session()
    if not request:
        st.warning("请求上下文缺失，无法按新站点重填模板文案。请重新生成创意方案。")
        return
    _clear_template_copy_zh_translate_cache()
    progress_bar = st.progress(0, text="正在按新站点重填模板文案…")
    status_text = st.empty()
    _run_auto_template_fill(request, plan_dict, progress_bar, status_text)
    maybe_update_current_planner_session()
    st.rerun()


def _render_marketplace_picker() -> str:
    """Render marketplace as a horizontal button row; update session and return selected site_id."""
    all_sites = list_marketplaces()
    site_ids = [s.site_id for s in all_sites]

    current_id = str(
        st.session_state.get("selected_marketplace_site_id") or default_marketplace_site_id()
    ).strip()
    if current_id not in site_ids and site_ids:
        current_id = site_ids[0]
        st.session_state["selected_marketplace_site_id"] = current_id

    st.markdown("**选择应用站点**")
    st.caption("决定商品图上可见文案的语言（如美国站/德国站/日本站等）")
    cols = st.columns(len(all_sites))
    for col, site in zip(cols, all_sites):
        with col:
            if st.button(
                site.display_name,
                key=f"pimg_marketplace_{site.site_id}",
                type="primary" if site.site_id == current_id else "secondary",
                width="stretch",
            ):
                if site.site_id != current_id:
                    st.session_state["selected_marketplace_site_id"] = site.site_id
                    st.session_state["_pending_marketplace_refill"] = True
                    st.rerun()

    marketplace = get_marketplace(current_id)
    st.caption(f"图上文案语言：{marketplace.language_name}")
    return current_id


def _show_shop_style_change_hint(current_style_id: str) -> None:
    if not mget("product_image_plan"):
        return
    generated_id = str(mget("plan_generated_style_id") or "").strip()
    if generated_id and current_style_id != generated_id:
        st.info("品牌风格已变更，请重新点击「生成创意方案」以更新 AI 创意方案。")


def _show_marketplace_change_hint(current_site_id: str) -> None:
    if st.session_state.get("_pending_marketplace_refill"):
        return
    if not mget("template_inputs_map"):
        return
    generated_id = str(mget("plan_generated_marketplace_site_id") or "").strip()
    if generated_id and current_site_id != generated_id:
        generated_name = get_marketplace(generated_id).display_name
        current_name = get_marketplace(current_site_id).display_name
        st.info(
            f"应用站点已从「{generated_name}」变更为「{current_name}」，"
            "自动重填未完成；请重新点击「生成创意方案」，或使用「重新填充模板文案」按钮。"
        )


def _show_layout_change_hint(current_digest: str) -> None:
    if not mget("product_image_plan"):
        return
    generated_digest = str(mget("plan_generated_layout_digest") or "").strip()
    current = (current_digest or "").strip()
    if current != generated_digest:
        st.info("排版参考已变更，请重新点击「生成创意方案」以更新 AI 创意方案。")


def _sync_image_plan_from_widget_state(
    image_plan: List[Dict[str, Any]],
    *,
    plan_epoch: int,
) -> List[Dict[str, Any]]:
    """Read persona/scene/description/width/height from st.session_state widget keys."""
    synced: List[Dict[str, Any]] = []
    for index, item in enumerate(image_plan):
        if not isinstance(item, dict):
            continue
        image_type = str(item.get("image_type") or "")
        if not image_type:
            synced.append(dict(item))
            continue
        entry = dict(item)
        persona_key = f"plan_item_persona_{image_type}_{index}_{plan_epoch}"
        scene_key = f"plan_item_scene_{image_type}_{index}_{plan_epoch}"
        desc_key = f"plan_item_desc_{image_type}_{index}_{plan_epoch}"
        if persona_key in st.session_state:
            entry["persona"] = st.session_state[persona_key]
        if scene_key in st.session_state:
            entry["scene"] = st.session_state[scene_key]
        if desc_key in st.session_state:
            entry["description"] = normalize_plan_description(
                migrate_plan_description_labels(str(st.session_state[desc_key]))
            )
        width_key = f"plan_item_width_{image_type}_{index}_{plan_epoch}"
        height_key = f"plan_item_height_{image_type}_{index}_{plan_epoch}"
        if width_key in st.session_state:
            entry["width"] = int(st.session_state[width_key])
        if height_key in st.session_state:
            entry["height"] = int(st.session_state[height_key])
        shared_height_key = f"plan_size_height_{image_type}_{index}_{plan_epoch}"
        if shared_height_key in st.session_state:
            shared_height = int(st.session_state[shared_height_key])
            defaults = normalize_item_size_profiles(item, image_type)
            profile_dicts: List[Dict[str, Any]] = []
            for profile_index, profile in enumerate(defaults):
                profile_width_key = (
                    f"plan_size_width_{image_type}_{index}_{profile_index}_{plan_epoch}"
                )
                width = int(st.session_state.get(profile_width_key, profile.width))
                profile_id = profile.profile_id or f"size_{chr(97 + profile_index)}"
                profile_dicts.append(
                    {
                        "profile_id": profile_id,
                        "label": f"{width}×{shared_height}",
                        "width": width,
                        "height": shared_height,
                    }
                )
            if profile_dicts:
                entry["size_profiles"] = profile_dicts
                entry["width"] = profile_dicts[0]["width"]
                entry["height"] = shared_height
        synced.append(entry)
    return synced


def _clear_gallery_revision_for_slot(
    revision: HumanRevision,
    image_type: str,
    variant_indices: List[int],
) -> None:
    """Clear gallery prompt overrides for slot modify; keep slot_layout_rules_text."""
    for variant_index in variant_indices:
        if (
            image_type in revision.prompt_overrides
            and variant_index in revision.prompt_overrides[image_type]
        ):
            del revision.prompt_overrides[image_type][variant_index]
        if (
            image_type in revision.variant_revision_notes
            and variant_index in revision.variant_revision_notes[image_type]
        ):
            del revision.variant_revision_notes[image_type][variant_index]
        if (
            image_type in revision.prompt_zh_overrides
            and variant_index in revision.prompt_zh_overrides[image_type]
        ):
            del revision.prompt_zh_overrides[image_type][variant_index]
    for attr in ("prompt_overrides", "variant_revision_notes", "prompt_zh_overrides"):
        bucket = getattr(revision, attr)
        if image_type in bucket and not bucket[image_type]:
            bucket.pop(image_type, None)


def _commit_creative_plan_state(
    updated_plan: Dict[str, Any],
    *,
    overrides: Dict[str, str],
    inputs_map: Dict[str, Dict[str, Any]],
) -> None:
    st.session_state[sk("product_image_plan")] = updated_plan
    st.session_state[sk("template_overrides")] = overrides
    st.session_state[sk("template_inputs_map")] = inputs_map
    _sync_request_from_session()
    maybe_update_current_planner_session()


def _render_creative_plan(plan_dict: Dict[str, Any]) -> None:
    analysis = plan_dict.get("product_analysis") or {}
    overrides: Dict[str, str] = dict(mget("template_overrides") or {})
    inputs_map: Dict[str, Dict[str, Any]] = dict(mget("template_inputs_map") or {})
    form_epoch = _template_form_epoch()
    plan_epoch = _plan_form_epoch()

    with st.container(border=True):
        st.markdown("**商品分析**")
        render_page_section_hint("product_analysis")
        col1, col2 = st.columns(2)
        with col1:
            category = st.text_input(
                "品类",
                value=str(analysis.get("category") or ""),
                key=f"plan_analysis_category_{plan_epoch}",
            )
            material = st.text_input(
                "材质",
                value=str(analysis.get("material") or ""),
                key=f"plan_analysis_material_{plan_epoch}",
            )
        with col2:
            benefit = st.text_input(
                "核心卖点",
                value=str(analysis.get("benefit") or ""),
                key=f"plan_analysis_benefit_{plan_epoch}",
            )
            differentiators = st.text_input(
                "竞品差异",
                value=str(analysis.get("differentiators") or ""),
                key=f"plan_analysis_differentiators_{plan_epoch}",
            )

        st.markdown("**图片规划**")
        render_page_section_hint("image_plan_selection")
        current_selected = _get_selected_image_types(plan_dict)
        st.caption(
            "在各槽位左侧勾选需要生成的图片类型（至少 1 项；未勾选仍可编辑规划与模板，但不生图）。"
            "展开槽位后左列为创意规划、右列为模板文案；创意方案生成后模板文案会自动 AI 填充。"
        )
        selected_types: List[str] = []
        image_plan_items = list(plan_dict.get("image_plan") or [])
        updated_image_plan: List[Dict[str, Any]] = []
        for index, item in enumerate(image_plan_items):
            if not isinstance(item, dict):
                continue
            image_type = str(item.get("image_type") or "")
            label = _STATUS_SHORT_LABELS.get(image_type, image_type)
            item = _refresh_plan_item_from_session(plan_dict, image_type, item)
            size_profile_dicts: List[Dict[str, Any]] = []
            col_chk, col_slot = st.columns([1, 11], gap="small")
            with col_chk:
                is_selected = st.checkbox(
                    label,
                    value=image_type in current_selected,
                    key=f"plan_gen_{image_type}",
                )
            with col_slot:
                keep_open = _make_keep_plan_slot_open_callback(image_type)
                with st.expander(
                    f"{label} — 规划与模板文案",
                    expanded=_plan_slot_is_open(image_type),
                ):
                    render_stage_impact_hint(slot_overview_hint(image_type))
                    col_plan, col_copy = st.columns([1, 1], gap="large")
                    with col_plan:
                        st.markdown("**创意规划**")
                        render_stage_impact_hint(slot_creative_hint(image_type))
                        persona = st.text_input(
                            "用户画像",
                            value=str(item.get("persona") or ""),
                            key=f"plan_item_persona_{image_type}_{index}_{plan_epoch}",
                            on_change=keep_open,
                        )
                        scene = st.text_input(
                            "使用场景",
                            value=str(item.get("scene") or ""),
                            key=f"plan_item_scene_{image_type}_{index}_{plan_epoch}",
                            on_change=keep_open,
                        )
                        description = st.text_area(
                            "创意描述",
                            value=normalize_plan_description(
                                migrate_plan_description_labels(
                                    str(item.get("description") or "")
                                )
                            ),
                            height=220,
                            key=f"plan_item_desc_{image_type}_{index}_{plan_epoch}",
                            on_change=keep_open,
                            placeholder=(
                                "【主体位置】\n…\n\n【产品展示角度】\n…\n\n"
                                "【背景元素】\n…\n\n【氛围】\n…\n\n【人物】\n…"
                            ),
                        )
                        st.caption(
                            "画面要素：主体位置 / 产品展示角度 / 背景元素；"
                            "场景·人物·氛围：氛围 / 人物（配合上方用户画像与使用场景）。"
                            "图上文案与排版由右侧模板文案与固定布局规则负责。"
                        )
                        width, height, size_profile_dicts = _render_slot_size_inputs(
                            image_type,
                            index,
                            item,
                            plan_epoch,
                        )
                    with col_copy:
                        st.markdown("**模板文案**")
                        render_stage_impact_hint(slot_template_hint(image_type))
                        _render_slot_template_section(
                            image_type, plan_dict, inputs_map, overrides, form_epoch
                        )
                    preview_status = _slot_preview_status(image_type)
                    preview_label, preview_skip = _slot_preview_button_config(preview_status)
                    show_modify = (
                        is_selected
                        and preview_status in ("success", "failed")
                        and _can_show_modify_image_button(image_type, 0)
                    )
                    if show_modify:
                        col_regen, col_modify = st.columns(2)
                        with col_regen:
                            if st.button(
                                preview_label,
                                key=f"btn_slot_preview_{image_type}",
                                disabled=not is_selected,
                                type="secondary",
                            ):
                                st.session_state["_pending_slot_preview"] = image_type
                                st.session_state["_pending_slot_preview_skip"] = preview_skip
                        with col_modify:
                            if st.button(
                                "修改图片",
                                key=f"btn_slot_modify_{image_type}",
                                disabled=not is_selected,
                                type="secondary",
                            ):
                                st.session_state["_pending_slot_modify"] = image_type
                    elif st.button(
                        preview_label,
                        key=f"btn_slot_preview_{image_type}",
                        disabled=not is_selected,
                        type="secondary",
                    ):
                        st.session_state["_pending_slot_preview"] = image_type
                        st.session_state["_pending_slot_preview_skip"] = preview_skip
                    if is_selected:
                        if show_modify:
                            st.caption(
                                "重新生成 = 仅商品图、从零构图；修改图片 = 成图 + 商品图图生图迭代，"
                                "并按当前编辑的创意描述、画像、场景与模板文案重新生成 Prompt。"
                                "修改后可在下方「图片详情」英文 Prompt 中查看 CREATIVE PLAN UPDATE 段。"
                            )
                        else:
                            hint = (
                                "仅生成/重跑本槽位两种尺寸，不影响其他槽位。"
                                if current_mode() == "aplus"
                                else "仅生成/重跑本槽位第 1 张预览图，不影响其他槽位。"
                            )
                            st.caption(hint)
                    else:
                        st.caption("请先勾选左侧该图片类型后再生成。")
            if is_selected:
                selected_types.append(image_type)
            plan_entry: Dict[str, Any] = {
                "image_type": image_type,
                "persona": persona,
                "scene": scene,
                "description": description,
                "width": int(width),
                "height": int(height),
            }
            if size_profile_dicts:
                plan_entry["size_profiles"] = size_profile_dicts
            updated_image_plan.append(plan_entry)
        if not selected_types:
            st.warning("请至少勾选 1 个图片类型；已暂保留原勾选。")
            selected_types = list(current_selected) if current_selected else [_active_image_types()[0]]

        visual_identity_brief = str(
            plan_dict.get("visual_identity_brief")
            or analysis.get("visual_identity_brief")
            or ""
        )

        updated_plan = copy.deepcopy(plan_dict)
        updated_plan["product_analysis"] = {
            "category": category,
            "material": material,
            "benefit": benefit,
            "differentiators": differentiators,
            "visual_identity_brief": visual_identity_brief,
        }
        updated_plan["image_plan"] = updated_image_plan
        _sync_personas_scenes_from_image_plan(updated_plan)
        updated_plan["selected_image_types"] = selected_types
        updated_plan["visual_identity_brief"] = visual_identity_brief

        refill_col, reset_col = st.columns(2)
        with refill_col:
            if st.button("重新填充模板文案", key="btn_refill_template_copy", type="secondary"):
                request = _sync_request_from_session()
                if not request:
                    st.error("请求缺失，请先生成创意方案。")
                else:
                    fill_progress = st.progress(0.5, text="准备中…")
                    fill_status = st.empty()
                    _run_auto_template_fill(request, updated_plan, fill_progress, fill_status)
                    maybe_update_current_planner_session()
        with reset_col:
            if st.button("重置人工修改", key="btn_reset_human_revision"):
                st.session_state[sk("human_revision")] = {}
                st.session_state[sk("product_image_prompt_zh_cache")] = {}
                maybe_update_current_planner_session()
                st.success("已清空画廊修改意见与 Prompt 覆盖。")
                st.rerun()

        for image_type in _active_image_types():
            resolved = _resolved_template_id_for_slot(updated_plan, image_type)
            if resolved:
                overrides[image_type] = resolved

        slot_contexts = _build_slot_form_contexts(updated_plan, overrides)
        updated_plan["image_plan"] = _sync_image_plan_from_widget_state(
            updated_plan["image_plan"],
            plan_epoch=plan_epoch,
        )
        _commit_creative_plan_state(updated_plan, overrides=overrides, inputs_map=inputs_map)

        pending_slot = st.session_state.pop("_pending_slot_preview", None)
        if pending_slot is not None:
            pending_skip = st.session_state.pop("_pending_slot_preview_skip", True)
            _launch_slot_preview(
                pending_slot,
                skip_success=pending_skip,
                planning_dict=updated_plan,
            )

        pending_modify = st.session_state.pop("_pending_slot_modify", None)
        if pending_modify is not None:
            _launch_slot_modify(str(pending_modify), planning_dict=updated_plan)

        if _sync_bulk_text_from_inputs_if_changed(slot_contexts, inputs_map):
            st.rerun()


def _resolved_template_id_for_slot(plan_dict: Dict[str, Any], image_type: str) -> str:
    """Resolve template id: creative-plan default binding, else first compatible template."""
    default_bindings = plan_dict.get("default_template_bindings") or {}
    default_id = str(default_bindings.get(image_type) or "").strip()
    compatible = list_templates_for_image_type(image_type)
    if not compatible:
        return ""
    compatible_ids = [t.template_id for t in compatible]
    if default_id and default_id in compatible_ids:
        return default_id
    return compatible_ids[0]


def _template_expander_label(image_type: str, template_id: str) -> str:
    slot_label = _active_image_labels().get(image_type, image_type)
    if not template_id:
        return f"{slot_label} — 未匹配模板"
    try:
        template = get_template(template_id)
    except KeyError:
        return f"{slot_label} — 模板配置"
    layout = layout_variant_label(template.layout_variant)
    if layout:
        return f"{slot_label} — {template.display_name} · {layout}"
    return f"{slot_label} — {template.display_name}"


def _validate_template_selection(plan_dict: Dict[str, Any]) -> List[str]:
    """Return image_type keys missing a resolvable template."""
    missing: List[str] = []
    for image_type in _get_selected_image_types(plan_dict):
        if not _resolved_template_id_for_slot(plan_dict, image_type):
            missing.append(image_type)
    return missing


def _build_slot_form_contexts(
    plan_dict: Dict[str, Any],
    overrides: Dict[str, str],
) -> List[SlotFormContext]:
    return build_slot_form_contexts(
        plan_dict.get("default_template_bindings") or {},
        overrides,
        selected_image_types=_get_selected_image_types(plan_dict),
        generation_mode=current_mode(),
    )


def _sync_bulk_text_from_inputs_if_changed(
    slot_contexts: List[SlotFormContext],
    inputs_map: Dict[str, Dict[str, Any]],
) -> bool:
    digest = inputs_map_digest(inputs_map)
    if digest == mget("template_inputs_sync_digest"):
        return False
    st.session_state[sk("template_bulk_form_text")] = build_bulk_form_text(slot_contexts, inputs_map)
    st.session_state[sk("template_inputs_sync_digest")] = digest
    return True


def _template_form_epoch() -> int:
    return int(mget("template_form_epoch") or 0)


def _plan_form_epoch() -> int:
    return int(mget("plan_form_epoch") or 0)


def _prompt_zh_widget_key(image_type: str, variant_index: int, english_digest: str) -> str:
    digest_hash = hashlib.sha256(english_digest.encode("utf-8")).hexdigest()[:16]
    return f"prompt_zh_{image_type}_{variant_index}_{digest_hash}"


def _get_cached_prompt_zh(
    image_type: str,
    variant_index: int,
    english_prompt: str,
) -> Optional[str]:
    source = (english_prompt or "").strip()
    if not source:
        return None
    digest = _prompt_digest(source)
    key = _prompt_zh_cache_key(image_type, variant_index)
    cache = mget("product_image_prompt_zh_cache") or {}
    return _read_prompt_zh_cache(cache, key, digest)


def _clear_prompt_zh_slot_state(image_type: str, variant_index: int) -> None:
    key = _prompt_zh_cache_key(image_type, variant_index)
    cache = mget("product_image_prompt_zh_cache")
    if isinstance(cache, dict):
        cache.pop(key, None)


def _template_copy_marketplace_language_code() -> str:
    site_id = str(
        st.session_state.get("selected_marketplace_site_id") or default_marketplace_site_id()
    ).strip() or default_marketplace_site_id()
    return get_marketplace(site_id).language_code


def _template_copy_zh_translate_cache() -> Dict[str, str]:
    key = sk("template_copy_zh_translate_cache")
    cache = st.session_state.get(key)
    if isinstance(cache, dict):
        return cache
    st.session_state[key] = {}
    return st.session_state[key]


def _ensure_slot_zh_hints(
    image_type: str,
    slot_inputs: Dict[str, Any],
    template,
) -> None:
    hints_map = dict(mget("template_copy_zh_hints_map") or {})
    language_code = _template_copy_marketplace_language_code()
    field_translate_fn = None
    if language_code != "zh":
        from src.listing.image_generation.template_copy_translator import TemplateCopyTranslator

        translator = TemplateCopyTranslator(settings=_load_fresh_settings())

        def field_translate_fn(source: str, field_label: str) -> str:
            return translator.translate(source, field_label)

    cache = _template_copy_zh_translate_cache()
    updated = ensure_zh_hints_for_slot(
        image_type,
        slot_inputs,
        hints_map,
        list(template.fields),
        language_code,
        translate_fn=field_translate_fn,
        cache=cache,
    )
    if updated != hints_map:
        st.session_state[sk("template_copy_zh_hints_map")] = updated


def _render_template_field_zh_hint(
    image_type: str,
    field,
    current_value: Any,
    language_code: str,
) -> None:
    hints_map = mget("template_copy_zh_hints_map") or {}
    zh_hint = str((hints_map.get(image_type) or {}).get(field.key) or "").strip()
    caption = resolve_template_copy_zh_caption(
        field_type=field.type,
        language_code=language_code,
        current=current_value,
        zh_hint=zh_hint,
    )
    if caption:
        st.caption(caption)


def _render_slot_field_inputs(
    image_type: str,
    template,
    slot_inputs: Dict[str, Any],
    form_epoch: int,
) -> Dict[str, Any]:
    language_code = _template_copy_marketplace_language_code()
    for field in template.fields:
        field_key = f"tpl_{form_epoch}_{image_type}_{field.key}"
        if field.type == "select":
            options = field.options or [""]
            current = str(slot_inputs.get(field.key) or (options[0] if options else ""))
            idx = options.index(current) if current in options else 0
            slot_inputs[field.key] = st.selectbox(
                field.label,
                options=options,
                index=idx,
                key=field_key,
            )
            _render_template_field_zh_hint(
                image_type, field, slot_inputs[field.key], language_code
            )
        elif field.type == "list":
            raw = slot_inputs.get(field.key) or []
            if isinstance(raw, list):
                text_val = "，".join(str(v) for v in raw)
            else:
                text_val = str(raw)
            text_val = st.text_area(
                f"{field.label}（多个值用逗号分隔）",
                value=text_val,
                key=field_key,
                height=68,
            )
            slot_inputs[field.key] = [
                p.strip() for p in text_val.replace("，", ",").split(",") if p.strip()
            ]
            _render_template_field_zh_hint(
                image_type, field, slot_inputs[field.key], language_code
            )
        else:
            slot_inputs[field.key] = st.text_input(
                field.label,
                value=str(slot_inputs.get(field.key) or ""),
                key=field_key,
            )
            _render_template_field_zh_hint(
                image_type, field, slot_inputs[field.key], language_code
            )
    return slot_inputs


def _render_slot_template_section(
    image_type: str,
    plan_dict: Dict[str, Any],
    inputs_map: Dict[str, Dict[str, Any]],
    overrides: Dict[str, str],
    form_epoch: int,
) -> None:
    compatible = list_templates_for_image_type(image_type)
    if not compatible:
        st.warning(f"{_active_image_labels().get(image_type, image_type)} 无可用模板。")
        return

    selected_id = _resolved_template_id_for_slot(plan_dict, image_type)
    if not selected_id:
        st.warning(f"{_active_image_labels().get(image_type, image_type)} 未匹配模板。")
        return
    overrides[image_type] = selected_id

    try:
        template = get_template(selected_id)
    except KeyError:
        st.error(f"模板不存在: {selected_id}")
        return

    st.caption(f"当前模板：{template.display_name}")

    if template.layout_variant:
        layout_label = layout_variant_label(template.layout_variant)
        st.caption(f"布局变体：`{template.layout_variant}` — {layout_label}")

    revision = _human_revision_from_session()
    layout_brief_zh = ""
    layout_brief_en = ""
    ref_raw = (plan_dict.get("layout_reference_by_type") or {}).get(image_type)
    if isinstance(ref_raw, dict):
        layout_brief_zh = str(ref_raw.get("layout_reference_brief_zh") or "").strip()
        layout_brief_en = str(ref_raw.get("layout_reference_brief") or "").strip()
    base_text = resolve_base_layout_rules(
        layout_reference_brief_zh=layout_brief_zh,
        layout_reference_brief=layout_brief_en,
        template_prompt=template.prompt_template,
        layout_variant=template.layout_variant,
    )
    if base_text:
        if layout_brief_zh or layout_brief_en:
            source_ids = ref_raw.get("source_asset_ids") if isinstance(ref_raw, dict) else []
            if source_ids:
                layout_source = f"来源：{_layout_asset_label(str(source_ids[0]))}"
            else:
                layout_source = "来源：排版参考"
        elif template.layout_variant and resolve_layout_asset_by_variant(template.layout_variant):
            layout_source = (
                f"来源：{_layout_asset_label(template.layout_variant)}（模板默认排版）"
            )
        else:
            layout_source = f"来源：{template.template_id} 模板内置"

        stored_text = revision.slot_layout_rules_text.get(image_type, "").strip()
        display_text = stored_text or base_text

        with st.expander("固定布局规则", expanded=False):
            st.caption(layout_source)
            reset_key = f"btn_reset_layout_{form_epoch}_{image_type}"
            if st.button("恢复默认文字", key=reset_key):
                revision.slot_layout_rules_text.pop(image_type, None)
                _save_human_revision_to_session(revision)
                st.rerun()
            layout_text = st.text_area(
                "固定布局规则",
                value=display_text,
                height=240,
                key=f"layout_rules_{form_epoch}_{image_type}",
                label_visibility="collapsed",
            )
            if layout_text.strip():
                revision.slot_layout_rules_text[image_type] = layout_text.strip()
            elif image_type in revision.slot_layout_rules_text:
                del revision.slot_layout_rules_text[image_type]
            _save_human_revision_to_session(revision)

    slot_inputs = dict(inputs_map.get(image_type) or {})
    _ensure_slot_zh_hints(image_type, slot_inputs, template)
    inputs_map[image_type] = _render_slot_field_inputs(
        image_type, template, slot_inputs, form_epoch
    )

    if SHOW_SLOT_REVISION_NOTES:
        revision = _human_revision_from_session()
        slot_note = revision.slot_revision_notes.get(image_type, "")
        slot_note = st.text_area(
            "修改意见（需要把旧的删除，重新填写）",
            value=slot_note,
            placeholder="例：背景改为纯白、人物换成年女性、标题字体加大…",
            height=80,
            key=f"slot_rev_{form_epoch}_{image_type}",
        )
        if slot_note.strip():
            revision.slot_revision_notes[image_type] = slot_note.strip()
        elif image_type in revision.slot_revision_notes:
            del revision.slot_revision_notes[image_type]
        _save_human_revision_to_session(revision)


def _row_status_summary(image_type: str) -> str:
    per_type = _current_images_per_type()
    statuses = [
        st.session_state[sk("product_image_status")].get(
            _variant_status_key(image_type, variant_index),
            "pending",
        )
        for variant_index in range(per_type)
    ]
    success_count = sum(1 for s in statuses if s == "success")
    failed_count = sum(1 for s in statuses if s == "failed")
    running_count = sum(1 for s in statuses if s == "running")
    if running_count:
        return f"{success_count}/{per_type} 完成 · 生成中"
    if failed_count and success_count:
        return f"{success_count}/{per_type} 成功 · {failed_count} 失败"
    if failed_count == per_type:
        return "全部失败"
    if success_count == per_type:
        return "全部完成"
    if success_count:
        return f"{success_count}/{per_type} 完成"
    return "待生成"


def _render_generation_status() -> None:
    st.subheader("生成状态")
    plan_dict = mget("product_image_plan") or {}
    selected = set(_get_selected_image_types(plan_dict))
    visible_types = _gallery_visible_image_types(plan_dict)
    with st.container(border=True):
        for image_type in visible_types:
            label = _STATUS_SHORT_LABELS.get(image_type, image_type)
            summary = _row_status_summary(image_type)
            suffix = ""
            if image_type not in selected:
                suffix = " · 未勾选 · 已有成图"
            st.markdown(f"**{label}** &nbsp;&nbsp; {summary}{suffix}", unsafe_allow_html=True)


def _render_image_cell(
    image_type: str,
    variant_index: int,
    col: "st.delta_generator.DeltaGenerator",
) -> None:
    generated_slot = st.session_state[sk("product_image_generated")].get(image_type) or {}
    generated = generated_slot.get(variant_index)

    with col:
        st.caption(_variant_display_label(variant_index, image_type))
        if generated and Path(generated["file_path"]).exists():
            st.image(generated["file_path"], width="stretch")
            if st.button("查看详情", key=f"btn_view_{image_type}_{variant_index}"):
                st.session_state[sk("product_image_selected")] = _selection_key(image_type, variant_index)
                st.rerun()
        else:
            st.markdown(
                '<div style="height:140px;background:#f0f2f6;border-radius:8px;'
                'display:flex;align-items:center;justify-content:center;color:#888;font-size:12px;">'
                "暂无</div>",
                unsafe_allow_html=True,
            )


def _render_gallery() -> None:
    gallery_col, detail_col = st.columns([2, 1])

    with gallery_col:
        st.subheader("生成结果")
        plan_dict = mget("product_image_plan") or {}
        selected = set(_get_selected_image_types(plan_dict))
        visible_types = _gallery_visible_image_types(plan_dict)
        for image_type in visible_types:
            label = _STATUS_SHORT_LABELS.get(image_type, image_type)
            if image_type not in selected:
                st.markdown(f"**{label}** · 未勾选 · 已有成图")
            else:
                st.markdown(f"**{label}**")
            per_type = _current_images_per_type()
            cols = st.columns(per_type)
            for variant_index, col in enumerate(cols):
                _render_image_cell(image_type, variant_index, col)

    selected = mget("product_image_selected")
    parsed = _parse_selection_key(selected)
    generated_root = st.session_state[sk("product_image_generated")]

    with detail_col:
        st.subheader("图片详情")
        if not parsed:
            st.info("点击某张图片的 **查看详情** 可查看标题、Prompt 并下载或重新生成。")
            return

        image_type, variant_index = parsed
        generated_slot = generated_root.get(image_type) or {}
        item = generated_slot.get(variant_index)
        if not item:
            st.info("所选图片尚未生成。")
            return

        slot_label = _STATUS_SHORT_LABELS.get(image_type, image_type)
        st.caption(f"{slot_label} · {_variant_display_label(variant_index, image_type)}")

        if Path(item["file_path"]).exists():
            st.image(item["file_path"], width="stretch")

        st.markdown(f"**标题**  \n{item.get('title') or '—'}")
        st.markdown(f"**副标题**  \n{item.get('subtitle') or '—'}")

        plan_dict = mget("product_image_plan") or {}
        rendered_framework = _rendered_template_for_slot(plan_dict, image_type)
        if rendered_framework:
            with st.expander("模板渲染框架（含用户填写字段）", expanded=False):
                st.code(rendered_framework, language=None)

        revision = _human_revision_from_session()
        stored_variant_notes = revision.variant_revision_notes.get(image_type, {}).get(variant_index, "")
        prompt_override = revision.prompt_overrides.get(image_type, {}).get(variant_index)
        sent_prompt = str(item.get("prompt") or "").strip()
        employee_prompt = str(prompt_override or "").strip()
        display_prompt = sent_prompt or employee_prompt
        prompt_digest = _prompt_digest(display_prompt)
        zh_override = revision.prompt_zh_overrides.get(image_type, {}).get(variant_index, "")

        zh_header_col, zh_refresh_col = st.columns([4, 1])
        with zh_header_col:
            st.markdown("**Prompt 中文编辑**")
            render_page_section_hint("gallery_prompt_zh")
            if _is_wan_image_provider():
                st.caption(
                    "编辑中文或填写修改意见后点击「应用修改并重新生成」：Wan 下以成图 + 商品图迭代，"
                    "人工修改写入 HUMAN REVISION 并优先于构图保留。"
                )
            else:
                st.caption("编辑中文后点击「应用修改并重新生成」，系统将自动转为英文 Prompt 再生图。")
        with zh_refresh_col:
            refresh_zh_clicked = st.button(
                "刷新翻译",
                key=f"btn_refresh_zh_{image_type}_{variant_index}",
                width="stretch",
            )

        if refresh_zh_clicked:
            if image_type in revision.prompt_zh_overrides and variant_index in revision.prompt_zh_overrides[image_type]:
                del revision.prompt_zh_overrides[image_type][variant_index]
            _clear_prompt_zh_slot_state(image_type, variant_index)
            _save_human_revision_to_session(revision)
            st.rerun()

        if zh_override.strip():
            prompt_zh_value = zh_override.strip()
        elif display_prompt.strip():
            with st.spinner("正在翻译 Prompt…"):
                prompt_zh_value = _get_or_translate_prompt_zh(
                    image_type,
                    variant_index,
                    display_prompt,
                )
        else:
            prompt_zh_value = "暂无 Prompt"

        edited_prompt_zh = st.text_area(
            "prompt_zh_edit",
            value=prompt_zh_value,
            height=220,
            label_visibility="collapsed",
            key=_prompt_zh_widget_key(image_type, variant_index, prompt_digest),
            placeholder="在此编辑中文 Prompt…",
        )

        with st.expander("实际发送 Prompt（上次生成）", expanded=False):
            st.text_area(
                "prompt_en_readonly",
                value=sent_prompt or "暂无 Prompt",
                height=180,
                disabled=True,
                label_visibility="collapsed",
                key=f"prompt_en_readonly_{image_type}_{variant_index}_{prompt_digest[:16]}",
            )
            if employee_prompt:
                st.caption("员工 Prompt 覆盖已启用；上方为上次生成时实际发送的完整 Prompt。")

        render_page_section_hint("gallery_variant_notes")
        variant_notes = st.text_area(
            "修改意见（本张图片）",
            value=stored_variant_notes,
            placeholder="例：光线再暖一些、产品角度改为 45 度…（小改用；大段修改请直接编辑上方中文 Prompt）",
            height=80,
            key=f"variant_rev_{image_type}_{variant_index}",
        )

        col_apply, col_smart = st.columns(2)
        with col_apply:
            apply_clicked = st.button(
                "应用修改并重新生成",
                key=f"btn_apply_regen_{image_type}_{variant_index}",
                width="stretch",
            )
        with col_smart:
            smart_clicked = st.button(
                "智能合并 Prompt",
                key=f"btn_smart_merge_{image_type}_{variant_index}",
                width="stretch",
            )

        if smart_clicked:
            from src.listing.image_generation.human_revision import merge_slot_and_variant_notes
            from src.listing.image_generation.prompt_agent import PromptAgent

            notes = merge_slot_and_variant_notes(
                revision.slot_revision_notes.get(image_type, ""),
                variant_notes,
            )
            if not notes.strip():
                st.warning("请先填写修改意见。")
            else:
                settings = _load_fresh_settings()
                merged_prompt = PromptAgent(settings=settings).revise(display_prompt, notes)
                revision.prompt_overrides.setdefault(image_type, {})[variant_index] = merged_prompt
                if image_type in revision.prompt_zh_overrides and variant_index in revision.prompt_zh_overrides[image_type]:
                    del revision.prompt_zh_overrides[image_type][variant_index]
                _clear_prompt_zh_slot_state(image_type, variant_index)
                if variant_notes.strip():
                    revision.variant_revision_notes.setdefault(image_type, {})[variant_index] = variant_notes.strip()
                _save_human_revision_to_session(revision)
                _sync_request_from_session()
                st.success("已智能合并 Prompt，可预览后点击「应用修改并重新生成」。")
                st.rerun()

        file_path = Path(item["file_path"])
        if file_path.exists():
            st.download_button(
                label="⬇️ 下载图片",
                data=file_path.read_bytes(),
                file_name=file_path.name,
                mime="image/png",
                key=f"btn_download_{image_type}_{variant_index}",
                width="stretch",
            )

        if apply_clicked:
            edited_zh_clean = (edited_prompt_zh or "").strip()
            baseline_zh = (
                zh_override.strip()
                or _get_cached_prompt_zh(image_type, variant_index, display_prompt)
                or ""
            ).strip()
            zh_changed = _gallery_zh_changed(edited_zh_clean, baseline_zh)

            if not _gallery_regen_has_substantive_changes(
                revision,
                image_type,
                variant_index,
                edited_zh_clean=edited_zh_clean,
                baseline_zh=baseline_zh,
                variant_notes=variant_notes,
                previous_variant_notes=stored_variant_notes,
            ):
                st.warning("未检测到 Prompt 或修改意见变更，请先编辑后再应用。")
                return

            if variant_notes.strip():
                revision.variant_revision_notes.setdefault(image_type, {})[variant_index] = variant_notes.strip()
            elif image_type in revision.variant_revision_notes and variant_index in revision.variant_revision_notes[image_type]:
                del revision.variant_revision_notes[image_type][variant_index]

            if zh_changed:
                from src.listing.image_generation.prompt_agent import PromptAgent

                settings = _load_fresh_settings()
                with st.spinner("正在将中文 Prompt 转换为英文…"):
                    english_revised = PromptAgent(settings=settings).revise_from_zh(
                        display_prompt,
                        edited_zh_clean,
                    )
                revision.prompt_overrides.setdefault(image_type, {})[variant_index] = english_revised
                revision.prompt_zh_overrides.setdefault(image_type, {})[variant_index] = edited_zh_clean
                _clear_prompt_zh_slot_state(image_type, variant_index)
            elif not zh_changed and image_type in revision.prompt_zh_overrides and variant_index in revision.prompt_zh_overrides[image_type]:
                del revision.prompt_zh_overrides[image_type][variant_index]

            file_path_obj = Path(item["file_path"])
            if _is_wan_image_provider() and file_path_obj.exists():
                _apply_iteration_base_for_wan(
                    revision,
                    image_type,
                    variant_index,
                    str(file_path_obj),
                )
            else:
                revision.variant_iteration_base.pop(image_type, None)

            _save_human_revision_to_session(revision)
            request_dict = mget("product_image_request")
            plan_dict = _current_plan_dict()
            if not request_dict or not plan_dict:
                st.error("缺少规划或请求上下文，请重新生成创意方案。")
                return
            request = _sync_request_from_session() or _request_from_dict(request_dict)
            regen_hint = "已使用修改后 Prompt 重新生成"
            if revision.prompt_overrides.get(image_type, {}).get(variant_index):
                regen_hint += "（含员工 Prompt 覆盖）"
            elif revision.variant_revision_notes.get(image_type, {}).get(variant_index):
                regen_hint += "（含 HUMAN REVISION）"
            progress_bar = st.progress(0, text="正在重新生成…")
            status_text = st.empty()
            _run_image_generation(
                request=request,
                planning_dict=plan_dict,
                progress_bar=progress_bar,
                status_text=status_text,
                image_types=[image_type],
                variant_indices=[variant_index],
                output_dir=mget("product_image_output_dir") or None,
                skip_success=False,
            )
            status_text.success(regen_hint + "。请展开「实际发送 Prompt」核对。")
            st.rerun()


def render() -> None:
    """渲染商品图生成管理页。"""
    _init_session_state()

    active_mode = render_mode_picker()
    _apply_pending_workspace_clear(active_mode)
    page_title = "📄 A+ 图生成" if active_mode == "aplus" else "🖼️ 商品图生成"
    header_col, history_col = st.columns([5, 1])
    with header_col:
        st.header(page_title)
    with history_col:
        st.markdown("<div style='height: 1.75rem'></div>", unsafe_allow_html=True)
        if st.button("策划历史", key="btn_planner_history", width="stretch"):
            st.session_state["planner_history_open"] = not st.session_state.get(
                "planner_history_open", False
            )
            st.rerun()
    _render_planner_history_panel(active_mode)
    _show_planner_restore_hint()
    _show_copy_change_invalidation_hint()
    plan_for_hint = mget("product_image_plan")
    selected_count = len(_get_selected_image_types(plan_for_hint))
    per_type = _current_images_per_type()
    preview_count = selected_count * per_type if active_mode == "aplus" else selected_count
    full_count = selected_count * per_type
    if active_mode == "aplus":
        intro = (
            "选择品牌风格与应用站点、填写商品信息，生成 AI 创意方案（自动填充模板文案，可在各槽位 expander 内微调），"
            f"可先 **预览生成**（勾选类型 × 2 尺寸 = {preview_count} 张），满意后再 **生成全部**"
            f"（勾选类型 × {per_type} 张 = {full_count} 张）。"
        )
    else:
        intro = (
            "选择品牌风格与应用站点、填写商品信息，生成 AI 创意方案（自动填充模板文案，可在各槽位 expander 内微调），"
            f"可先 **预览生成**（勾选类型各 1 张 = {preview_count} 张），满意后再 **生成全部**"
            f"（勾选类型 × {IMAGES_PER_TYPE} 张 = {full_count} 张）。"
        )
    st.markdown(intro)

    st.divider()
    st.subheader("品牌风格")
    with st.container(border=True):
        render_page_section_hint("brand_style")
        st.markdown("**品牌氛围**")
        selected_shop_style_id = render_brand_style_picker()
        _show_shop_style_change_hint(selected_shop_style_id)
        if mget("product_image_plan"):
            maybe_update_current_planner_session(active_mode)

    st.divider()

    # ── 应用站点 ───────────────────────────────────────────────────
    st.subheader("应用站点")
    with st.container(border=True):
        render_page_section_hint("marketplace")
        selected_marketplace_site_id = _render_marketplace_picker()
        _process_pending_marketplace_refill()
        _show_marketplace_change_hint(selected_marketplace_site_id)
        if mget("product_image_plan"):
            maybe_update_current_planner_session(active_mode)

    st.divider()

    # ── 商品信息 ───────────────────────────────────────────────────
    st.subheader("商品信息")
    product_upload_nonce = st.session_state.setdefault("product_upload_nonce", uuid.uuid4().hex)
    composition_upload_nonce = st.session_state.setdefault(
        "product_composition_upload_nonce",
        uuid.uuid4().hex,
    )
    with st.container(border=True):
        product_info = _render_product_info()
        forbidden_elements = _render_forbidden_elements()
        render_page_section_hint("detail_reference")
        product_upload_col, product_clear_col = st.columns([6, 1])
        with product_upload_col:
            uploaded_detail_images = st.file_uploader(
                f"外观细节参考图（必填，1–{MAX_REFERENCE_IMAGES} 张，近景/白底/多角度）",
                type=["jpg", "jpeg", "png", "webp"],
                accept_multiple_files=True,
                key=f"pimg_product_detail_images_{product_upload_nonce}",
            )
        if uploaded_detail_images:
            if _ingest_product_reference_upload(
                "detail",
                list(uploaded_detail_images),
                nonce_session_key="product_upload_nonce",
            ):
                st.rerun()
        with product_clear_col:
            st.markdown("<div style='height: 1.75rem'></div>", unsafe_allow_html=True)
            if st.button("清空全部", key="btn_clear_product_refs"):
                _clear_product_reference_images()
                st.rerun()
        workspace_col, _ = st.columns([1, 5])
        with workspace_col:
            if st.button("清空工作区", key="btn_clear_planner_workspace"):
                st.session_state["_pending_clear_workspace"] = True
                st.rerun()
        saved_detail_paths = _saved_product_detail_paths()
        if saved_detail_paths:
            st.caption(
                f"已保存 {len(saved_detail_paths)} 张外观细节图；"
                f"可单张删除，或通过上方继续添加（最多 {MAX_REFERENCE_IMAGES} 张）"
            )
        else:
            st.caption("请至少上传 1 张外观细节参考图。")
        _render_deletable_reference_grid(
            saved_detail_paths,
            kind="detail",
            key_prefix=f"product_detail_{product_upload_nonce}",
            label_prefix="细节",
        )

        render_page_section_hint("composition_reference")
        uploaded_composition_images = st.file_uploader(
            f"构图比例参考图（选填，0–{MAX_REFERENCE_IMAGES} 张，中远景/含环境或人物；场景类推荐）",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key=f"pimg_product_composition_images_{composition_upload_nonce}",
        )
        if uploaded_composition_images:
            if _ingest_product_reference_upload(
                "composition",
                list(uploaded_composition_images),
                nonce_session_key="product_composition_upload_nonce",
            ):
                st.rerun()
        saved_composition_paths = _saved_product_composition_paths()
        if saved_composition_paths:
            st.caption(
                f"已保存 {len(saved_composition_paths)} 张构图比例图；"
                f"可单张删除，或通过上方继续添加（最多 {MAX_REFERENCE_IMAGES} 张）"
            )
        else:
            st.caption("未上传构图比例图时，场景类图片可能因近景参考图而偏大。")
        _render_deletable_reference_grid(
            saved_composition_paths,
            kind="composition",
            key_prefix=f"product_composition_{composition_upload_nonce}",
            label_prefix="构图",
        )

    st.divider()

    # ── 按类排版参考（须在生成创意方案前选择）────────────────────────
    st.subheader("按类排版参考")
    with st.container(border=True):
        st.caption(
            "每类可选 0~1 个排版模板；不选则生图时使用该类文案模板内置布局。"
            "请先选择排版，再点击「生成创意方案」。"
        )
        layout_mapping = _render_per_type_layout_pickers()
        _show_layout_change_hint(_layout_reference_digest_by_type(layout_mapping))

    if st.button("🚀 生成创意方案", key="btn_generate_plan"):
        detail_paths = _saved_product_detail_paths()
        composition_paths = _saved_product_composition_paths()
        if not product_info.strip():
            st.error("请填写商品信息。")
        elif not detail_paths:
            st.error(
                f"请至少上传 1 张外观细节参考图（最多 {MAX_REFERENCE_IMAGES} 张），"
                "用于锁定产品外观。"
            )
        elif len(detail_paths) > MAX_REFERENCE_IMAGES:
            st.error(f"外观细节图最多 {MAX_REFERENCE_IMAGES} 张，当前 {len(detail_paths)} 张。")
        elif len(composition_paths) > MAX_REFERENCE_IMAGES:
            st.error(
                f"构图比例图最多 {MAX_REFERENCE_IMAGES} 张，当前 {len(composition_paths)} 张。"
            )
        else:
            st.session_state[sk("template_overrides")] = {}
            st.session_state[sk("template_inputs_map")] = {}
            st.session_state[sk("template_copy_baseline_map")] = {}
            st.session_state[sk("template_copy_zh_hints_map")] = {}
            st.session_state[sk("template_form_epoch")] = 0
            st.session_state[sk("template_bulk_form_text")] = ""
            st.session_state[sk("template_inputs_sync_digest")] = ""

            request = _build_request(
                product_info=product_info,
                product_detail_paths=detail_paths,
                product_composition_paths=composition_paths,
                forbidden_elements=forbidden_elements,
            )
            st.session_state[sk("product_image_request")] = _request_to_dict(request)
            st.session_state[sk("product_image_generated")] = {}
            st.session_state[sk("product_image_status")] = _initial_variant_status()
            st.session_state[sk("product_image_selected")] = None
            st.session_state[sk("product_image_copy")] = {}
            st.session_state[sk("product_image_prompts")] = {}

            progress_bar = st.progress(0, text="准备中…")
            status_text = st.empty()
            plan_dict = _run_plan_and_template_fill(request, progress_bar, status_text)
            if plan_dict:
                old_plan = mget("product_image_plan")
                new_digest = _layout_reference_digest_by_type(
                    _selected_layout_assets_by_type(),
                ).strip()
                old_digest = str(mget("plan_generated_layout_digest") or "").strip()
                if old_digest and old_digest != new_digest:
                    revision = _human_revision_from_session()
                    revision.slot_layout_rules_text = {}
                    _save_human_revision_to_session(revision)
                layout_changed = old_digest != new_digest
                plan_dict = _merge_plan_preserving_edits(
                    old_plan,
                    plan_dict,
                    layout_changed=layout_changed,
                )
                refresh_layout_descriptions = old_plan is None or layout_changed or any(
                    _slot_layout_changed(
                        old_plan,
                        plan_dict,
                        str(item.get("image_type") or ""),
                    )
                    for item in (plan_dict.get("image_plan") or [])
                    if isinstance(item, dict)
                )
                plan_dict = _apply_layout_reference_to_plan_descriptions(
                    plan_dict,
                    refresh=refresh_layout_descriptions,
                )
                if active_mode == "aplus":
                    plan_dict = seed_aplus_size_profiles_in_plan(plan_dict)
                st.session_state[sk("plan_form_epoch")] = _plan_form_epoch() + 1
                st.session_state[sk("product_image_plan")] = plan_dict
                if request.selected_style_ids:
                    st.session_state[sk("plan_generated_style_id")] = request.selected_style_ids[0]
                st.session_state[sk("plan_generated_marketplace_site_id")] = request.marketplace_site_id
                st.session_state[sk("plan_generated_layout_digest")] = new_digest
                create_planner_session_from_state(active_mode)
                st.rerun()

    st.divider()

    # ── AI 创意方案 ────────────────────────────────────────────────
    plan_dict = mget("product_image_plan")
    if plan_dict:
        st.subheader("AI 创意方案")
        _render_creative_plan(plan_dict)
        plan_dict = mget("product_image_plan")

        selected_count = len(_get_selected_image_types(plan_dict))
        per_type = _current_images_per_type()
        preview_count = selected_count * per_type if active_mode == "aplus" else selected_count
        render_page_section_hint("preview_batch")
        col_preview, col_regen, col_full = st.columns(3)
        with col_preview:
            if st.button(f"🔍 预览生成（{preview_count} 张）", key="btn_generate_preview"):
                _launch_image_generation(
                    variant_indices=_preview_variant_indices(),
                    skip_success=True,
                    progress_label="开始预览生成…",
                )
        with col_regen:
            if st.button(f"🔄 重新预览（{preview_count} 张）", key="btn_regenerate_preview"):
                _launch_image_generation(
                    variant_indices=_preview_variant_indices(),
                    skip_success=False,
                    progress_label="正在按新配置重新预览…",
                )
        with col_full:
            batch_options = _batch_set_options(selected_count)
            batch_labels = [label for label, _ in batch_options]
            batch_set_label = st.selectbox(
                "批量生成套数",
                options=batch_labels,
                index=len(batch_labels) - 1,
                key=sk("batch_generation_set_label"),
                help="1 套 = 每个勾选类型各 1 张变体（主图 #1 / A+ 第一种尺寸）",
            )
            if st.button("🎨 开始生成", key="btn_generate_images"):
                _launch_image_generation(
                    variant_indices=_variant_indices_for_batch_set_label(
                        selected_count,
                        batch_set_label,
                    ),
                    skip_success=True,
                    progress_label=f"开始生成 {batch_set_label}…",
                )
            st.caption("1 套 = 每个勾选类型各 1 张变体。")
        if active_mode == "aplus":
            st.caption(
                f"改完创意方案或模板文案后，请点「重新预览」按新配置重跑 {preview_count} 张；"
                "批量生成请先选套数再点「开始生成」；也可在各槽位内单独生成/重新生成两种尺寸。"
            )
        else:
            st.caption(
                f"改完创意方案或模板文案后，请点「重新预览」按新配置重跑 {preview_count} 张；"
                "批量生成请先选套数再点「开始生成」；也可在各槽位内单独生成/重新生成首图。"
            )
    else:
        st.subheader("AI 创意方案")
        st.info("请在上方选择品牌风格、填写商品信息，点击 **生成创意方案** 开始。")

    st.divider()

    # ── 生成结果 ───────────────────────────────────────────────────
    has_any_generated = any(
        bool(slot) for slot in mget("product_image_generated", {}).values()
    )
    if has_any_generated or any(
        s in ("success", "failed", "running")
        for s in mget("product_image_status", {}).values()
    ):
        _render_generation_status()
        st.divider()
        _render_gallery()
    else:
        st.subheader("生成状态")
        selected_count = len(_get_selected_image_types(mget("product_image_plan")))
        per_type = _current_images_per_type()
        preview_count = selected_count * per_type if active_mode == "aplus" else selected_count
        max_batch_count = selected_count * per_type
        st.info(
            f"创意方案就绪后，可先点击 **预览生成（{preview_count} 张）**，"
            f"满意后在批量区域选择套数并 **开始生成**（最多 {max_batch_count} 张）。"
        )

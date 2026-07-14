"""Collect and apply planner session snapshots from Streamlit session state."""

from __future__ import annotations

import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import streamlit as st

from src.listing.image_generation.dto import HumanRevision
from src.listing.image_generation.planner_session_store import (
    create_planner_session_id,
    get_planner_session,
    resolve_generated_image_paths,
    resolve_reference_image_paths,
    save_planner_session,
    update_planner_session,
)
from src.observability.dashboard.auth import current_operator_id
from src.observability.dashboard.pages.image_gen.session import (
    MODE_APLUS,
    MODE_MAIN,
    MODE_SCOPED_BASES,
    current_mode,
    mget,
    mset,
    mode_defaults,
    sk,
)

PLANNER_MODE_STATE_KEYS = (
    "product_image_plan",
    "product_image_request",
    "template_overrides",
    "template_inputs_map",
    "template_copy_baseline_map",
    "template_copy_zh_hints_map",
    "template_bulk_form_text",
    "template_form_epoch",
    "plan_form_epoch",
    "selected_layout_assets_by_type",
    "human_revision",
    "plan_generated_style_id",
    "plan_generated_marketplace_site_id",
    "plan_generated_layout_digest",
    "product_image_generated",
    "product_image_status",
    "product_image_output_dir",
    "product_image_copy",
    "product_image_prompts",
    "product_image_selected",
    "product_image_prompt_zh_cache",
    "template_inputs_sync_digest",
)

DEFAULT_PLANNER_TITLE = "未命名策划"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_product_info(text: str) -> tuple[str, str]:
    stripped = (text or "").strip()
    if not stripped:
        return "", ""
    first_line = next((ln.strip() for ln in stripped.splitlines() if ln.strip()), "")
    return first_line, stripped


def generate_planner_session_title(product_info: str) -> str:
    product_name, _ = parse_product_info(product_info)
    if product_name:
        return product_name[:40]
    stripped = (product_info or "").strip()
    if stripped:
        return stripped[:40]
    return DEFAULT_PLANNER_TITLE


def _planner_session_ids_by_mode() -> Dict[str, Optional[str]]:
    raw = st.session_state.get("planner_session_ids_by_mode")
    if not isinstance(raw, dict):
        raw = {MODE_MAIN: None, MODE_APLUS: None}
        st.session_state["planner_session_ids_by_mode"] = raw
    return raw


def current_planner_session_id(mode: str | None = None) -> Optional[str]:
    normalized = mode or current_mode()
    session_id = _planner_session_ids_by_mode().get(normalized)
    return str(session_id).strip() if session_id else None


def set_current_planner_session_id(session_id: Optional[str], mode: str | None = None) -> None:
    normalized = mode or current_mode()
    mapping = _planner_session_ids_by_mode()
    mapping[normalized] = session_id


def normalize_product_image_generated(raw: Any) -> Dict[str, Dict[int, Dict[str, Any]]]:
    if not isinstance(raw, dict):
        return {}

    normalized: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for image_type, slots in raw.items():
        if not isinstance(slots, dict):
            continue
        slot_map: Dict[int, Dict[str, Any]] = {}
        for variant_key, item in slots.items():
            if not isinstance(item, dict):
                continue
            try:
                variant_index = int(variant_key)
            except (TypeError, ValueError):
                continue
            entry = dict(item)
            try:
                entry["variant_index"] = int(entry.get("variant_index", variant_index))
            except (TypeError, ValueError):
                entry["variant_index"] = variant_index
            slot_map[variant_index] = entry
        if slot_map:
            normalized[str(image_type)] = slot_map
    return normalized


def collect_snapshot_from_session(mode: str | None = None) -> Dict[str, Any]:
    normalized = mode or current_mode()
    mode_state: Dict[str, Any] = {}
    for base in PLANNER_MODE_STATE_KEYS:
        value = mget(base, normalized)
        if base == "human_revision" and isinstance(value, HumanRevision):
            value = value.to_dict()
        mode_state[base] = copy.deepcopy(value)

    mode_state["product_image_generated"] = normalize_product_image_generated(
        mode_state.get("product_image_generated")
    )

    product_info = str(st.session_state.get("pimg_product_info") or "")
    return {
        "id": create_planner_session_id(),
        "title": generate_planner_session_title(product_info),
        "mode": normalized,
        "created_at": _utc_now_iso(),
        "updated_at": _utc_now_iso(),
        "pimg_product_info": product_info,
        "pimg_forbidden_elements": str(st.session_state.get("pimg_forbidden_elements") or ""),
        "selected_style_ids": list(st.session_state.get("selected_style_ids") or []),
        "selected_marketplace_site_id": str(
            st.session_state.get("selected_marketplace_site_id") or ""
        ),
        "style_edit_state": copy.deepcopy(st.session_state.get("style_edit_state") or {}),
        "custom_style_references": copy.deepcopy(st.session_state.get("custom_style_references") or []),
        "selected_custom_style_id": str(st.session_state.get("selected_custom_style_id") or ""),
        "style_reference_image_path": str(st.session_state.get("style_reference_image_path") or ""),
        "reference_images": {"detail": [], "composition": []},
        "mode_state": mode_state,
    }


def apply_snapshot_to_session(snapshot: Dict[str, Any]) -> None:
    from pathlib import Path

    from src.listing.image_generation.style_reference_renderer import (
        ensure_style_reference_path,
        sanitize_style_reference_edit_state,
    )

    mode = str(snapshot.get("mode") or MODE_MAIN)
    st.session_state["pimg_generation_mode"] = mode

    st.session_state["pimg_product_info"] = str(snapshot.get("pimg_product_info") or "")
    st.session_state["pimg_forbidden_elements"] = str(snapshot.get("pimg_forbidden_elements") or "")
    st.session_state["selected_style_ids"] = list(snapshot.get("selected_style_ids") or [])
    st.session_state["selected_marketplace_site_id"] = str(
        snapshot.get("selected_marketplace_site_id") or ""
    )
    st.session_state["style_edit_state"] = copy.deepcopy(snapshot.get("style_edit_state") or {})
    selected_custom_id = str(snapshot.get("selected_custom_style_id") or "").strip()
    if selected_custom_id:
        st.session_state["selected_custom_style_id"] = selected_custom_id
    else:
        st.session_state.pop("selected_custom_style_id", None)

    restored_customs: List[Dict[str, Any]] = []
    for item in snapshot.get("custom_style_references") or []:
        if not isinstance(item, dict):
            continue
        edit_state = sanitize_style_reference_edit_state(item.get("edit_state"))
        image_path = str(item.get("image_path") or "").strip()
        if not image_path or not Path(image_path).exists():
            image_path = ensure_style_reference_path(edit_state)
        restored = dict(item)
        restored["edit_state"] = edit_state.to_dict()
        restored["image_path"] = image_path
        restored_customs.append(restored)
    st.session_state["custom_style_references"] = restored_customs

    style_reference_image_path = str(snapshot.get("style_reference_image_path") or "").strip()
    if style_reference_image_path and Path(style_reference_image_path).exists():
        st.session_state["style_reference_image_path"] = style_reference_image_path
    else:
        st.session_state.pop("style_reference_image_path", None)

    for key, value in mode_defaults(mode).items():
        st.session_state[key] = copy.deepcopy(value)

    mode_state = snapshot.get("mode_state") or {}
    for base in PLANNER_MODE_STATE_KEYS:
        if base not in mode_state:
            continue
        value = copy.deepcopy(mode_state[base])
        mset(base, value, mode)

    session_id = str(snapshot.get("id") or "")
    reference_images = snapshot.get("reference_images") or {}
    if session_id and reference_images:
        resolved = resolve_reference_image_paths(session_id, reference_images)
        request = dict(mget("product_image_request", mode) or {})
        detail_paths = resolved.get("detail") or []
        composition_paths = resolved.get("composition") or []
        primary = detail_paths[0] if detail_paths else (composition_paths[0] if composition_paths else None)
        request["product_detail_images"] = detail_paths
        request["product_composition_images"] = composition_paths
        request["product_images"] = detail_paths
        request["product_image"] = primary
        mset("product_image_request", request, mode)

    if "product_image_generated" in mode_state:
        normalized_generated = normalize_product_image_generated(
            mode_state.get("product_image_generated")
        )
        if session_id:
            resolved_generated = resolve_generated_image_paths(
                session_id, normalized_generated
            )
        else:
            resolved_generated = normalized_generated
        mset("product_image_generated", resolved_generated, mode)

    st.session_state["product_upload_nonce"] = uuid.uuid4().hex
    st.session_state["product_composition_upload_nonce"] = uuid.uuid4().hex
    set_current_planner_session_id(session_id or None, mode)

    from src.observability.dashboard.pages.product_image_manager import (
        finalize_restored_planner_state,
    )

    finalize_restored_planner_state(mode)


def create_planner_session_from_state(mode: str | None = None) -> str:
    normalized = mode or current_mode()
    snapshot = collect_snapshot_from_session(normalized)
    record = save_planner_session(snapshot, operator_id=current_operator_id())
    set_current_planner_session_id(record.id, normalized)
    st.session_state[_planner_session_digest_key(normalized)] = _snapshot_digest(record.snapshot)
    return record.id


def _planner_session_digest_key(mode: str) -> str:
    return f"planner_session_digest_{mode}"


def _snapshot_digest(snapshot: Dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clear_planner_session_digest(mode: str | None = None) -> None:
    normalized = mode or current_mode()
    st.session_state.pop(_planner_session_digest_key(normalized), None)


def maybe_update_current_planner_session(mode: str | None = None) -> None:
    normalized = mode or current_mode()
    session_id = current_planner_session_id(normalized)
    if not session_id:
        return
    owner = current_operator_id()
    existing = get_planner_session(session_id, operator_id=owner)
    snapshot = collect_snapshot_from_session(normalized)
    snapshot["id"] = session_id
    if existing is not None:
        snapshot["created_at"] = existing.created_at
    digest = _snapshot_digest(snapshot)
    digest_key = _planner_session_digest_key(normalized)
    if st.session_state.get(digest_key) == digest:
        return
    update_planner_session(session_id, snapshot, operator_id=owner)
    st.session_state[digest_key] = digest


def update_current_planner_session(mode: str | None = None) -> None:
    maybe_update_current_planner_session(mode)


def restore_planner_session(session_id: str) -> bool:
    owner = current_operator_id()
    record = get_planner_session(session_id, operator_id=owner)
    if record is None:
        return False
    snapshot = dict(record.snapshot)
    snapshot["id"] = record.id
    snapshot["updated_at"] = _utc_now_iso()
    apply_snapshot_to_session(snapshot)
    update_planner_session(session_id, snapshot, operator_id=owner)
    mode = str(snapshot.get("mode") or MODE_MAIN)
    st.session_state[_planner_session_digest_key(mode)] = _snapshot_digest(snapshot)
    return True

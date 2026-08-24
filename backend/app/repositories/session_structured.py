"""Dual-write helpers: snapshot <-> structured session_* tables."""

from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.repositories.models import (
    PlannerSession,
    SessionPlan,
    SessionPlanFingerprint,
    SessionRequest,
    SessionRevision,
    SessionSelection,
    SessionStyleEdit,
    SessionTemplateSlot,
)


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    return []


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {}


def style_edit_from_dict(raw: Any) -> dict[str, Any]:
    data = _as_dict(raw)
    return {
        "title": str(data.get("title") or ""),
        "palette": list(data.get("palette") or []) if isinstance(data.get("palette"), list) else [],
        "typography": str(data.get("typography") or ""),
        "lighting": str(data.get("lighting") or ""),
        "material": str(data.get("material") or ""),
        "density": str(data.get("density") or ""),
        "background": str(data.get("background") or ""),
        "text_colors": (
            list(data.get("text_colors") or []) if isinstance(data.get("text_colors"), list) else []
        ),
        "component_colors": (
            list(data.get("component_colors") or [])
            if isinstance(data.get("component_colors"), list)
            else []
        ),
        "extraction_source": str(data.get("extraction_source") or ""),
        "source_image_path": str(data.get("source_image_path") or ""),
    }


def style_edit_to_dict(row: SessionStyleEdit | Any) -> dict[str, Any]:
    return {
        "title": getattr(row, "title", "") or "",
        "palette": getattr(row, "palette", None) or [],
        "typography": getattr(row, "typography", "") or "",
        "lighting": getattr(row, "lighting", "") or "",
        "material": getattr(row, "material", "") or "",
        "density": getattr(row, "density", "") or "",
        "background": getattr(row, "background", "") or "",
        "text_colors": getattr(row, "text_colors", None) or [],
        "component_colors": getattr(row, "component_colors", None) or [],
        "extraction_source": getattr(row, "extraction_source", "") or "",
        "source_image_path": getattr(row, "source_image_path", "") or "",
    }


def upsert_session_structured(
    db: Session,
    *,
    session_id: str,
    snapshot: dict[str, Any],
) -> None:
    """Write structured session tables from a snapshot dict (dual-write)."""
    req = _as_dict(snapshot.get("request"))
    style = style_edit_from_dict(snapshot.get("style_edit_state") or req.get("style_edit_state"))
    human = _as_dict(snapshot.get("human_revision") or req.get("human_revision"))
    status = str(snapshot.get("status") or "draft")

    header = db.get(PlannerSession, session_id)
    if header is not None:
        header.status = status
        header.last_job_id = str(snapshot.get("last_job_id") or "") or None
        header.last_run_id = str(snapshot.get("last_run_id") or "") or None
        if snapshot.get("title"):
            header.title = str(snapshot.get("title"))
        if snapshot.get("mode"):
            header.mode = str(snapshot.get("mode"))

    # --- request ---
    request_row = db.get(SessionRequest, session_id)
    request_fields = {
        "product_name": str(req.get("product_name") or snapshot.get("title") or ""),
        "marketplace_site_id": str(req.get("marketplace_site_id") or "amazon_us"),
        "generation_mode": str(
            req.get("generation_mode") or snapshot.get("mode") or "main_image"
        ),
        "selling_points": str(req.get("selling_points") or "") or None,
        "forbidden_elements": str(req.get("forbidden_elements") or "") or None,
        "task": str(req.get("task") or ""),
        "product_images": _as_list(req.get("product_images")),
        "product_detail_images": _as_list(req.get("product_detail_images")),
        "product_composition_images": _as_list(req.get("product_composition_images")),
        "style_reference_images": _as_list(req.get("style_reference_images")),
        "product_image": str(req.get("product_image") or "") or None,
    }
    if request_row is None:
        db.add(SessionRequest(session_id=session_id, **request_fields))
    else:
        for key, value in request_fields.items():
            setattr(request_row, key, value)

    # --- selections ---
    sel_fields = {
        "selected_style_ids": _as_list(
            snapshot.get("selected_style_ids") or req.get("selected_style_ids")
        ),
        "selected_layout_by_type": _as_dict(
            snapshot.get("selected_layout_assets_by_type")
            or req.get("selected_layout_assets_by_type")
        ),
        "selected_shop_id": str(
            snapshot.get("selected_shop_id") or req.get("selected_shop_id") or ""
        ),
        "selected_image_types": _as_list(
            snapshot.get("selected_image_types") or req.get("selected_image_types")
        ),
    }
    selection_row = db.get(SessionSelection, session_id)
    if selection_row is None:
        db.add(SessionSelection(session_id=session_id, **sel_fields))
    else:
        for key, value in sel_fields.items():
            setattr(selection_row, key, value)

    # --- style edits ---
    style_row = db.get(SessionStyleEdit, session_id)
    if style_row is None:
        db.add(SessionStyleEdit(session_id=session_id, **style))
    else:
        for key, value in style.items():
            setattr(style_row, key, value)

    # --- revisions ---
    rev_fields = {
        "slot_revision_notes": _as_dict(human.get("slot_revision_notes")),
        "variant_revision_notes": _as_dict(human.get("variant_revision_notes")),
        "prompt_overrides": _as_dict(human.get("prompt_overrides")),
        "prompt_zh_overrides": _as_dict(human.get("prompt_zh_overrides")),
        "slot_layout_rules_text": _as_dict(human.get("slot_layout_rules_text")),
        "variant_iteration_base": _as_dict(human.get("variant_iteration_base")),
    }
    rev_row = db.get(SessionRevision, session_id)
    if rev_row is None:
        db.add(SessionRevision(session_id=session_id, **rev_fields))
    else:
        for key, value in rev_fields.items():
            setattr(rev_row, key, value)

    # --- template slots ---
    db.execute(delete(SessionTemplateSlot).where(SessionTemplateSlot.session_id == session_id))
    inputs_map = _as_dict(snapshot.get("template_inputs_map"))
    overrides = _as_dict(snapshot.get("template_overrides") or req.get("template_overrides"))
    zh_hints = _as_dict(snapshot.get("template_copy_zh_hints_map"))
    seen: set[tuple[str, str]] = set()

    for image_type, slots in inputs_map.items():
        if not isinstance(slots, dict):
            continue
        for slot_key, value in slots.items():
            key = (str(image_type), str(slot_key))
            seen.add(key)
            hint_map = zh_hints.get(image_type) if isinstance(zh_hints.get(image_type), dict) else {}
            db.add(
                SessionTemplateSlot(
                    id=str(uuid.uuid4()),
                    session_id=session_id,
                    image_type=str(image_type),
                    slot_key=str(slot_key),
                    value="" if value is None else str(value),
                    is_override=False,
                    zh_hint=(
                        str(hint_map.get(slot_key) or "")
                        if isinstance(hint_map, dict)
                        else None
                    )
                    or None,
                )
            )

    for slot_key, value in overrides.items():
        # overrides are often flat slot_key -> text (legacy) or nested
        if isinstance(value, dict):
            for nested_key, nested_val in value.items():
                key = (str(slot_key), str(nested_key))
                if key in seen:
                    continue
                seen.add(key)
                db.add(
                    SessionTemplateSlot(
                        id=str(uuid.uuid4()),
                        session_id=session_id,
                        image_type=str(slot_key),
                        slot_key=str(nested_key),
                        value="" if nested_val is None else str(nested_val),
                        is_override=True,
                        zh_hint=None,
                    )
                )
        else:
            key = ("", str(slot_key))
            if key in seen:
                # mark existing as override if same key under empty type — skip duplicate
                continue
            # Prefer tagging override on matching image_type rows
            matched = False
            for image_type, slots in inputs_map.items():
                if isinstance(slots, dict) and slot_key in slots:
                    matched = True
                    break
            if matched:
                continue
            seen.add(key)
            db.add(
                SessionTemplateSlot(
                    id=str(uuid.uuid4()),
                    session_id=session_id,
                    image_type="",
                    slot_key=str(slot_key),
                    value="" if value is None else str(value),
                    is_override=True,
                    zh_hint=None,
                )
            )

    # Apply flat overrides onto matching slots
    for slot_key, value in overrides.items():
        if isinstance(value, dict):
            continue
        for row in db.execute(
            select(SessionTemplateSlot).where(
                SessionTemplateSlot.session_id == session_id,
                SessionTemplateSlot.slot_key == str(slot_key),
            )
        ).scalars():
            row.is_override = True
            row.value = "" if value is None else str(value)

    # --- plan ---
    plan = snapshot.get("plan")
    plan_row = db.get(SessionPlan, session_id)
    plan_fields = {
        "plan_json": plan if isinstance(plan, dict) else None,
        "fill_warnings": _as_list(snapshot.get("fill_warnings")),
        "fill_errors": _as_list(snapshot.get("fill_errors")),
        "error": str(snapshot.get("error") or "") or None,
    }
    if plan_row is None:
        db.add(SessionPlan(session_id=session_id, **plan_fields))
    else:
        for key, value in plan_fields.items():
            setattr(plan_row, key, value)

    # --- fingerprints ---
    fp_fields = {
        "style_digest": str(snapshot.get("plan_generated_style_digest") or "") or None,
        "marketplace_site_id": str(snapshot.get("plan_generated_marketplace_site_id") or "")
        or None,
        "layout_digest": str(snapshot.get("plan_generated_layout_digest") or "") or None,
        "selected_shop_id": str(snapshot.get("plan_generated_selected_shop_id") or "") or None,
        "layout_by_type": _as_dict(snapshot.get("plan_generated_layout_by_type")),
        "selected_style_ids": _as_list(snapshot.get("plan_generated_selected_style_ids")),
        "style_source_path": str(snapshot.get("plan_generated_style_source_path") or "") or None,
    }
    fp_row = db.get(SessionPlanFingerprint, session_id)
    if fp_row is None:
        db.add(SessionPlanFingerprint(session_id=session_id, **fp_fields))
    else:
        for key, value in fp_fields.items():
            setattr(fp_row, key, value)


def load_snapshot_from_structured(
    db: Session,
    *,
    session_id: str,
    base_snapshot: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Assemble a snapshot dict from structured tables; merge over base_snapshot."""
    snap: dict[str, Any] = dict(base_snapshot or {})
    header = db.get(PlannerSession, session_id)
    if header is not None:
        snap.setdefault("id", header.id)
        snap["title"] = header.title
        snap["mode"] = header.mode
        snap["status"] = header.status or snap.get("status") or "draft"
        if header.last_job_id:
            snap["last_job_id"] = header.last_job_id
        if header.last_run_id:
            snap["last_run_id"] = header.last_run_id

    req_row = db.get(SessionRequest, session_id)
    if req_row is not None:
        request = {
            "product_name": req_row.product_name or "",
            "marketplace_site_id": req_row.marketplace_site_id or "amazon_us",
            "generation_mode": req_row.generation_mode or "main_image",
            "selling_points": req_row.selling_points or "",
            "forbidden_elements": req_row.forbidden_elements or "",
            "task": req_row.task or "",
            "product_images": req_row.product_images or [],
            "product_detail_images": req_row.product_detail_images or [],
            "product_composition_images": req_row.product_composition_images or [],
            "style_reference_images": req_row.style_reference_images or [],
            "product_image": req_row.product_image or "",
        }
        snap["request"] = {**_as_dict(snap.get("request")), **request}

    sel_row = db.get(SessionSelection, session_id)
    if sel_row is not None:
        snap["selected_style_ids"] = sel_row.selected_style_ids or []
        snap["selected_layout_assets_by_type"] = sel_row.selected_layout_by_type or {}
        snap["selected_shop_id"] = sel_row.selected_shop_id or ""
        snap["selected_image_types"] = sel_row.selected_image_types or []
        req = _as_dict(snap.get("request"))
        req["selected_style_ids"] = snap["selected_style_ids"]
        req["selected_layout_assets_by_type"] = snap["selected_layout_assets_by_type"]
        req["selected_shop_id"] = snap["selected_shop_id"]
        req["selected_image_types"] = snap["selected_image_types"]
        req["generation_mode"] = req.get("generation_mode") or (
            req_row.generation_mode if req_row else "main_image"
        )
        snap["request"] = req

    style_row = db.get(SessionStyleEdit, session_id)
    if style_row is not None:
        edit = style_edit_to_dict(style_row)
        snap["style_edit_state"] = edit
        req = _as_dict(snap.get("request"))
        req["style_edit_state"] = edit
        snap["request"] = req

    rev_row = db.get(SessionRevision, session_id)
    if rev_row is not None:
        human = {
            "slot_revision_notes": rev_row.slot_revision_notes or {},
            "variant_revision_notes": rev_row.variant_revision_notes or {},
            "prompt_overrides": rev_row.prompt_overrides or {},
            "prompt_zh_overrides": rev_row.prompt_zh_overrides or {},
            "slot_layout_rules_text": rev_row.slot_layout_rules_text or {},
            "variant_iteration_base": rev_row.variant_iteration_base or {},
        }
        snap["human_revision"] = human
        req = _as_dict(snap.get("request"))
        req["human_revision"] = human
        snap["request"] = req

    slot_rows = db.execute(
        select(SessionTemplateSlot).where(SessionTemplateSlot.session_id == session_id)
    ).scalars().all()
    if slot_rows:
        inputs_map: dict[str, dict[str, Any]] = {}
        overrides: dict[str, str] = {}
        zh_hints: dict[str, dict[str, str]] = {}
        for row in slot_rows:
            image_type = row.image_type or ""
            if row.is_override and not image_type:
                overrides[row.slot_key] = row.value or ""
            else:
                inputs_map.setdefault(image_type, {})[row.slot_key] = row.value or ""
                if row.is_override:
                    overrides[row.slot_key] = row.value or ""
            if row.zh_hint:
                zh_hints.setdefault(image_type or "_", {})[row.slot_key] = row.zh_hint
        snap["template_inputs_map"] = inputs_map
        snap["template_overrides"] = overrides
        snap["template_copy_zh_hints_map"] = {
            k: v for k, v in zh_hints.items() if k != "_"
        }

    plan_row = db.get(SessionPlan, session_id)
    if plan_row is not None:
        if plan_row.plan_json is not None:
            snap["plan"] = plan_row.plan_json
        snap["fill_warnings"] = plan_row.fill_warnings or []
        snap["fill_errors"] = plan_row.fill_errors or []
        if plan_row.error:
            snap["error"] = plan_row.error

    fp_row = db.get(SessionPlanFingerprint, session_id)
    if fp_row is not None:
        if fp_row.style_digest:
            snap["plan_generated_style_digest"] = fp_row.style_digest
        if fp_row.marketplace_site_id:
            snap["plan_generated_marketplace_site_id"] = fp_row.marketplace_site_id
        if fp_row.layout_digest:
            snap["plan_generated_layout_digest"] = fp_row.layout_digest
        if fp_row.selected_shop_id:
            snap["plan_generated_selected_shop_id"] = fp_row.selected_shop_id
        if fp_row.layout_by_type:
            snap["plan_generated_layout_by_type"] = fp_row.layout_by_type
        if fp_row.selected_style_ids:
            snap["plan_generated_selected_style_ids"] = fp_row.selected_style_ids
        if fp_row.style_source_path:
            snap["plan_generated_style_source_path"] = fp_row.style_source_path

    # Keep generated/prompts/reference_images from base_snapshot (still in snapshot_json)
    return snap


def delete_session_structured(db: Session, session_id: str) -> None:
    db.execute(delete(SessionTemplateSlot).where(SessionTemplateSlot.session_id == session_id))
    for model in (
        SessionRequest,
        SessionSelection,
        SessionStyleEdit,
        SessionRevision,
        SessionPlan,
        SessionPlanFingerprint,
    ):
        row = db.get(model, session_id)
        if row is not None:
            db.delete(row)

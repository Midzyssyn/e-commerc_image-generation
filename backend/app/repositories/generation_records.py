"""Build and upsert generation_records wide table rows."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.repositories.models import (
    GeneratedImage,
    GenerationPrompt,
    GenerationRecord,
    GenerationRevision,
    GenerationRun,
    GenerationSelection,
    PlannerSession,
    SessionRequest,
)


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _prompt_entry_from_dict(entry: dict[str, Any]) -> dict[str, Any]:
    try:
        variant = int(entry.get("variant_index", 0) or 0)
    except (TypeError, ValueError):
        variant = 0
    width = entry.get("width")
    height = entry.get("height")
    try:
        width_i = int(width) if width is not None else None
    except (TypeError, ValueError):
        width_i = None
    try:
        height_i = int(height) if height is not None else None
    except (TypeError, ValueError):
        height_i = None
    return {
        "image_type": str(entry.get("image_type") or ""),
        "variant_index": variant,
        "final_prompt": str(
            entry.get("final_prompt")
            or entry.get("prompt")
            or entry.get("english_prompt")
            or ""
        ),
        "title": str(entry.get("title") or ""),
        "subtitle": str(entry.get("subtitle") or ""),
        "width": width_i,
        "height": height_i,
        "size_profile_id": str(entry.get("size_profile_id") or ""),
    }


def _image_entry_from_dict(entry: dict[str, Any]) -> Optional[dict[str, Any]]:
    path = str(
        entry.get("path") or entry.get("file_path") or entry.get("storage_path") or ""
    ).strip()
    if not path:
        return None
    try:
        variant = int(entry.get("variant_index", 0) or 0)
    except (TypeError, ValueError):
        variant = 0
    try:
        batch = int(entry.get("batch_index", 0) or 0)
    except (TypeError, ValueError):
        batch = 0
    width = entry.get("width")
    height = entry.get("height")
    try:
        width_i = int(width) if width is not None else None
    except (TypeError, ValueError):
        width_i = None
    try:
        height_i = int(height) if height is not None else None
    except (TypeError, ValueError):
        height_i = None
    return {
        "image_type": str(entry.get("image_type") or ""),
        "variant_index": variant,
        "batch_index": batch,
        "storage_path": path,
        "media_url": str(entry.get("media_url") or "").strip(),
        "width": width_i,
        "height": height_i,
    }


def prompts_to_json(prompts: Optional[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in prompts or []:
        if isinstance(entry, dict):
            out.append(_prompt_entry_from_dict(entry))
    return out


def images_to_json(generated: Optional[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in generated or []:
        if not isinstance(entry, dict):
            continue
        item = _image_entry_from_dict(entry)
        if item is not None:
            out.append(item)
    return out


def _record_fields_from_run(
    db: Session,
    *,
    run: GenerationRun,
    sel: GenerationSelection,
    rev: Optional[GenerationRevision],
    session: Optional[PlannerSession],
    req: Optional[SessionRequest],
    prompts_json: Optional[list[Any]] = None,
    images_json: Optional[list[Any]] = None,
) -> dict[str, Any]:
    return {
        "run_id": run.id,
        "session_id": run.session_id,
        "job_id": run.job_id,
        "operator_id": run.operator_id or "",
        "session_title": (session.title if session else "") or "",
        "session_mode": (session.mode if session else "") or sel.generation_mode or "",
        "session_status_at_click": (session.status if session else "") or "",
        "product_name": sel.product_name or "",
        "marketplace_site_id": sel.marketplace_site_id or "",
        "generation_mode": sel.generation_mode or "",
        "selling_points": (req.selling_points if req else None),
        "forbidden_elements": (req.forbidden_elements if req else None),
        "task": (req.task if req else "") or "",
        "product_images": (req.product_images if req else []) or [],
        "product_detail_images": (req.product_detail_images if req else []) or [],
        "product_composition_images": (req.product_composition_images if req else []) or [],
        "style_reference_images": (req.style_reference_images if req else []) or [],
        "selected_style_ids": sel.selected_style_ids or [],
        "selected_layout_by_type": sel.selected_layout_by_type or {},
        "selected_shop_id": sel.selected_shop_id or "",
        "selected_image_types": sel.selected_image_types or [],
        "style_edit_state": sel.style_edit_state or {},
        "slot_revision_notes": (rev.slot_revision_notes if rev else {}) or {},
        "variant_revision_notes": (rev.variant_revision_notes if rev else {}) or {},
        "prompt_overrides": (rev.prompt_overrides if rev else {}) or {},
        "prompt_zh_overrides": (rev.prompt_zh_overrides if rev else {}) or {},
        "slot_layout_rules_text": (rev.slot_layout_rules_text if rev else {}) or {},
        "variant_iteration_base": (rev.variant_iteration_base if rev else {}) or {},
        "status": run.status,
        "error": run.error,
        "created_at": run.created_at,
        "finished_at": run.finished_at,
        "prompts_json": prompts_json if prompts_json is not None else [],
        "images_json": images_json if images_json is not None else [],
    }


def upsert_generation_record_on_create(
    db: Session,
    *,
    run: GenerationRun,
    sel: GenerationSelection,
    rev: GenerationRevision,
) -> GenerationRecord:
    session = db.get(PlannerSession, run.session_id)
    req = db.get(SessionRequest, run.session_id)
    fields = _record_fields_from_run(
        db,
        run=run,
        sel=sel,
        rev=rev,
        session=session,
        req=req,
        prompts_json=[],
        images_json=[],
    )
    row = db.get(GenerationRecord, run.id)
    if row is None:
        row = GenerationRecord(**fields)
        db.add(row)
    else:
        for key, value in fields.items():
            if key == "prompts_json" or key == "images_json":
                continue
            setattr(row, key, value)
    return row


def update_generation_record_on_finalize(
    db: Session,
    *,
    run_id: str,
    status: str,
    prompts: Optional[list[dict[str, Any]]] = None,
    generated: Optional[list[dict[str, Any]]] = None,
    error: Optional[str] = None,
) -> None:
    run = db.get(GenerationRun, run_id)
    if run is None:
        return
    row = db.get(GenerationRecord, run_id)
    if row is None:
        sel = db.get(GenerationSelection, run_id)
        rev = db.get(GenerationRevision, run_id)
        if sel is None:
            return
        upsert_generation_record_on_create(db, run=run, sel=sel, rev=rev)  # type: ignore[arg-type]
        row = db.get(GenerationRecord, run_id)
        if row is None:
            return
    row.status = status
    row.error = error
    row.finished_at = run.finished_at
    if prompts is not None:
        row.prompts_json = prompts_to_json(prompts)
    if generated is not None:
        row.images_json = images_to_json(generated)


def aggregate_prompts_from_db(db: Session, run_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(GenerationPrompt).where(GenerationPrompt.run_id == run_id)
    ).scalars().all()
    return [
        {
            "image_type": r.image_type,
            "variant_index": r.variant_index,
            "final_prompt": r.final_prompt,
            "title": r.title,
            "subtitle": r.subtitle,
            "width": r.width,
            "height": r.height,
            "size_profile_id": r.size_profile_id,
        }
        for r in rows
    ]


def aggregate_images_from_db(db: Session, run_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(GeneratedImage).where(GeneratedImage.run_id == run_id)
    ).scalars().all()
    return [
        {
            "image_type": r.image_type,
            "variant_index": r.variant_index,
            "batch_index": r.batch_index,
            "storage_path": r.storage_path,
            "media_url": r.media_url,
            "width": r.width,
            "height": r.height,
        }
        for r in rows
    ]


def upsert_generation_record_from_normalized(db: Session, run_id: str) -> bool:
    """Backfill one wide row from normalized tables."""
    run = db.get(GenerationRun, run_id)
    sel = db.get(GenerationSelection, run_id)
    if run is None or sel is None:
        return False
    rev = db.get(GenerationRevision, run_id)
    session = db.get(PlannerSession, run.session_id)
    req = db.get(SessionRequest, run.session_id)
    prompts_json = aggregate_prompts_from_db(db, run_id)
    images_json = aggregate_images_from_db(db, run_id)
    fields = _record_fields_from_run(
        db,
        run=run,
        sel=sel,
        rev=rev,
        session=session,
        req=req,
        prompts_json=prompts_json,
        images_json=images_json,
    )
    row = db.get(GenerationRecord, run_id)
    if row is None:
        db.add(GenerationRecord(**fields))
    else:
        for key, value in fields.items():
            setattr(row, key, value)
    return True

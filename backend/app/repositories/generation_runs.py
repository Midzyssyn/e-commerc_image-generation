"""One-click generation_run create / finalize helpers."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.repositories.generation_records import (
    update_generation_record_on_finalize,
    upsert_generation_record_on_create,
)
from backend.app.repositories.models import (
    GeneratedImage,
    GenerationPrompt,
    GenerationRevision,
    GenerationRun,
    GenerationSelection,
    Job,
    PlannerSession,
)
from backend.app.repositories.session_structured import style_edit_from_dict


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def create_generation_run(
    db: Session,
    *,
    session_id: str,
    operator_id: str,
    snapshot: dict[str, Any],
    job_id: Optional[str] = None,
    selected_image_types: Optional[list[str]] = None,
    status: str = "running",
) -> GenerationRun:
    """Create a generation_run and freeze selections/revisions from snapshot."""
    run = GenerationRun(
        id=str(uuid.uuid4()),
        session_id=session_id,
        job_id=job_id,
        operator_id=str(operator_id or "").strip(),
        status=status,
        created_at=_utcnow(),
    )
    db.add(run)
    db.flush()

    req = _as_dict(snapshot.get("request"))
    human = _as_dict(snapshot.get("human_revision") or req.get("human_revision"))
    style = style_edit_from_dict(snapshot.get("style_edit_state") or req.get("style_edit_state"))
    image_types = selected_image_types
    if image_types is None:
        image_types = _as_list(
            snapshot.get("selected_image_types") or req.get("selected_image_types")
        )

    db.add(
        GenerationSelection(
            run_id=run.id,
            product_name=str(req.get("product_name") or snapshot.get("title") or ""),
            marketplace_site_id=str(req.get("marketplace_site_id") or ""),
            generation_mode=str(
                req.get("generation_mode") or snapshot.get("mode") or "main_image"
            ),
            selected_style_ids=_as_list(
                snapshot.get("selected_style_ids") or req.get("selected_style_ids")
            ),
            selected_layout_by_type=_as_dict(
                snapshot.get("selected_layout_assets_by_type")
                or req.get("selected_layout_assets_by_type")
            ),
            selected_shop_id=str(
                snapshot.get("selected_shop_id") or req.get("selected_shop_id") or ""
            ),
            selected_image_types=image_types,
            style_edit_state=style,
        )
    )
    db.add(
        GenerationRevision(
            run_id=run.id,
            slot_revision_notes=_as_dict(human.get("slot_revision_notes")),
            variant_revision_notes=_as_dict(human.get("variant_revision_notes")),
            prompt_overrides=_as_dict(human.get("prompt_overrides")),
            prompt_zh_overrides=_as_dict(human.get("prompt_zh_overrides")),
            slot_layout_rules_text=_as_dict(human.get("slot_layout_rules_text")),
            variant_iteration_base=_as_dict(human.get("variant_iteration_base")),
        )
    )
    db.flush()
    rev_row = db.get(GenerationRevision, run.id)
    sel_row = db.get(GenerationSelection, run.id)
    if sel_row is not None and rev_row is not None:
        upsert_generation_record_on_create(db, run=run, sel=sel_row, rev=rev_row)
        db.flush()

    if job_id:
        job = db.get(Job, job_id)
        if job is not None:
            job.generation_run_id = run.id

    header = db.get(PlannerSession, session_id)
    if header is not None:
        header.last_run_id = run.id
        if job_id:
            header.last_job_id = job_id

    return run


def finalize_generation_run(
    db: Session,
    *,
    run_id: str,
    status: str,
    prompts: Optional[list[dict[str, Any]]] = None,
    generated: Optional[list[dict[str, Any]]] = None,
    error: Optional[str] = None,
    replace_images: bool = True,
) -> None:
    """Write final prompts/images and mark run finished."""
    run = db.get(GenerationRun, run_id)
    if run is None:
        return
    run.status = status
    run.error = error
    run.finished_at = _utcnow()

    db.execute(delete(GenerationPrompt).where(GenerationPrompt.run_id == run_id))
    for entry in prompts or []:
        if not isinstance(entry, dict):
            continue
        prompt_text = str(
            entry.get("final_prompt")
            or entry.get("prompt")
            or entry.get("english_prompt")
            or ""
        )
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
        db.add(
            GenerationPrompt(
                id=str(uuid.uuid4()),
                run_id=run_id,
                image_type=str(entry.get("image_type") or ""),
                variant_index=variant,
                final_prompt=prompt_text,
                title=str(entry.get("title") or ""),
                subtitle=str(entry.get("subtitle") or ""),
                width=width_i,
                height=height_i,
                size_profile_id=str(entry.get("size_profile_id") or ""),
            )
        )

    if replace_images and generated is not None:
        db.execute(delete(GeneratedImage).where(GeneratedImage.run_id == run_id))
        for entry in generated:
            if not isinstance(entry, dict):
                continue
            path = str(
                entry.get("path")
                or entry.get("file_path")
                or entry.get("storage_path")
                or ""
            ).strip()
            if not path:
                continue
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
            db.add(
                GeneratedImage(
                    id=str(uuid.uuid4()),
                    run_id=run_id,
                    session_id=run.session_id,
                    job_id=run.job_id,
                    operator_id=run.operator_id,
                    image_type=str(entry.get("image_type") or ""),
                    variant_index=variant,
                    batch_index=batch,
                    width=width_i,
                    height=height_i,
                    storage_path=path,
                    media_url=str(entry.get("media_url") or "").strip(),
                    created_at=_utcnow(),
                )
            )

    update_generation_record_on_finalize(
        db,
        run_id=run_id,
        status=status,
        prompts=prompts,
        generated=generated if replace_images else None,
        error=error,
    )

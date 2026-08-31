"""Product image session routes: configure → plan → generate."""

from __future__ import annotations

import logging
import threading
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.deps import db_session
from backend.app.domain.image_generation.planning.planner_session_store import (
    get_planner_session,
    update_planner_session,
)
from backend.app.repositories.jobs import create_job_with_stages, create_pending_job, finalize_job
from backend.app.repositories.db import SessionLocal
from backend.app.repositories.generation_runs import create_generation_run, finalize_generation_run
from backend.app.schemas.image_session import (
    BrandPaletteRequest,
    BuildPromptsRequest,
    FormSchemaResponse,
    ImageSessionCreateRequest,
    ImageSessionGenerateRequest,
    ImageSessionGenerateResponse,
    ImageSessionPatchRequest,
    ImageSessionResponse,
    ImageSessionSummary,
    RevisionActionRequest,
    RevisionPatchRequest,
    StyleApplyBuiltinRequest,
)
from backend.app.steps.image.session_flow import (
    DEFAULT_OPERATOR,
    apply_brand_palette,
    apply_builtin_style,
    apply_style_edit_state,
    build_session_prompts,
    create_session,
    delete_session,
    get_form_schema,
    get_session,
    list_sessions,
    patch_revision,
    patch_session,
    put_template_inputs,
    refill_session_copy,
    reset_session,
    run_revision_action,
    run_session_generate,
    run_session_plan,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["image-sessions"])


class TemplateInputsBody(BaseModel):
    inputs: dict[str, Any] = Field(default_factory=dict)


class ApplyStyleEditBody(BaseModel):
    edit_state: dict[str, Any] = Field(default_factory=dict)
    selected_style_ids: list[str] = Field(default_factory=list)


@router.post("/image-sessions", response_model=ImageSessionResponse)
@router.post("/image-sessions/", response_model=ImageSessionResponse, include_in_schema=False)
def create_image_session(body: ImageSessionCreateRequest) -> ImageSessionResponse:
    try:
        return create_session(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/image-sessions", response_model=list[ImageSessionSummary])
@router.get("/image-sessions/", response_model=list[ImageSessionSummary], include_in_schema=False)
def list_image_sessions(
    operator_id: str = Query(default=DEFAULT_OPERATOR),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ImageSessionSummary]:
    return list_sessions(operator_id=operator_id, limit=limit)


@router.get("/image-sessions/{session_id}", response_model=ImageSessionResponse)
def get_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return get_session(session_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/image-sessions/{session_id}")
def delete_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    delete_session(session_id, operator_id=operator_id)
    return {"deleted": True, "id": session_id}


@router.post("/image-sessions/{session_id}/reset", response_model=ImageSessionResponse)
def reset_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return reset_session(session_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/image-sessions/{session_id}", response_model=ImageSessionResponse)
def patch_image_session(
    session_id: str,
    body: ImageSessionPatchRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return patch_session(session_id, body, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/image-sessions/{session_id}/brand-palette", response_model=ImageSessionResponse)
def brand_palette_image_session(
    session_id: str,
    body: BrandPaletteRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return apply_brand_palette(session_id, body.image_path, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"brand_palette_failed: {exc}") from exc


@router.post("/image-sessions/{session_id}/apply-builtin-style", response_model=ImageSessionResponse)
def apply_builtin_style_route(
    session_id: str,
    body: StyleApplyBuiltinRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return apply_builtin_style(session_id, body.style_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/image-sessions/{session_id}/apply-style-edit", response_model=ImageSessionResponse)
def apply_style_edit_route(
    session_id: str,
    body: ApplyStyleEditBody,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return apply_style_edit_state(
            session_id,
            body.edit_state,
            selected_style_ids=body.selected_style_ids or None,
            operator_id=operator_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/image-sessions/{session_id}/plan", response_model=ImageSessionResponse)
def plan_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return run_session_plan(session_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"plan_failed: {exc}") from exc


@router.post("/image-sessions/{session_id}/build-prompts", response_model=ImageSessionResponse)
def build_prompts_image_session(
    session_id: str,
    body: BuildPromptsRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return build_session_prompts(
            session_id,
            image_types=list(body.image_types or []),
            operator_id=operator_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"build_prompts_failed: {exc}") from exc


@router.post("/image-sessions/{session_id}/refill-copy", response_model=ImageSessionResponse)
def refill_copy_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
    image_type: str | None = Query(default=None),
) -> ImageSessionResponse:
    try:
        return refill_session_copy(
            session_id,
            operator_id=operator_id,
            image_type=image_type,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"refill_failed: {exc}") from exc


@router.get("/image-sessions/{session_id}/form-schema", response_model=FormSchemaResponse)
def form_schema_image_session(
    session_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> FormSchemaResponse:
    try:
        return get_form_schema(session_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/image-sessions/{session_id}/template-inputs/{image_type}", response_model=ImageSessionResponse)
def put_template_inputs_route(
    session_id: str,
    image_type: str,
    body: TemplateInputsBody,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return put_template_inputs(session_id, image_type, body.inputs, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/image-sessions/{session_id}/revision", response_model=ImageSessionResponse)
def revision_image_session(
    session_id: str,
    body: RevisionPatchRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ImageSessionResponse:
    try:
        return patch_revision(session_id, body, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/image-sessions/{session_id}/revision/action")
def revision_action_image_session(
    session_id: str,
    body: RevisionActionRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    try:
        session_out, extra = run_revision_action(session_id, body, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"revision_action_failed: {exc}") from exc
    return {"session": session_out.model_dump(), **extra}


def _run_generate_background(
    session_id: str,
    body: ImageSessionGenerateRequest,
    operator_id: str,
    job_id: str,
    run_id: str,
) -> None:
    try:
        _session_out, stages = run_session_generate(
            session_id,
            body,
            operator_id=operator_id,
            job_id=job_id,
            run_id=run_id,
        )
        finalize_job(job_id, stages=stages)
        record = get_planner_session(session_id, operator_id=operator_id)
        if record is not None:
            snap = dict(record.snapshot)
            snap["last_job_id"] = job_id
            snap["last_run_id"] = run_id
            update_planner_session(session_id, snap, operator_id=operator_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Background generate failed job=%s run=%s", job_id, run_id)
        from backend.app.schemas.common import StageResult

        finalize_job(
            job_id,
            stages=[
                StageResult(
                    step_id="image.session_generate",
                    status="error",
                    input={"session_id": session_id},
                    error=str(exc),
                )
            ],
        )
        with SessionLocal() as db:
            finalize_generation_run(
                db,
                run_id=run_id,
                status="error",
                error=str(exc),
                prompts=[],
                generated=[],
            )
            db.commit()


@router.post("/image-sessions/{session_id}/generate", response_model=ImageSessionGenerateResponse)
def generate_image_session(
    session_id: str,
    body: ImageSessionGenerateRequest,
    db: Session = Depends(db_session),
    operator_id: str = Query(default=DEFAULT_OPERATOR),
    async_mode: bool = Query(default=True),
) -> ImageSessionGenerateResponse:
    # Validate session exists / planned before enqueue
    try:
        session_out = get_session(session_id, operator_id=operator_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if session_out.status not in {"planned", "done", "generating", "error"} or not session_out.plan:
        raise HTTPException(status_code=400, detail="Session must be planned before generate")

    record = get_planner_session(session_id, operator_id=operator_id)
    snapshot = dict(record.snapshot) if record is not None else {}

    if body.dry_run or not async_mode:
        run = create_generation_run(
            db,
            session_id=session_id,
            operator_id=operator_id,
            snapshot=snapshot,
            selected_image_types=list(body.image_types or []) or None,
            status="running",
        )
        db.commit()
        try:
            session_out, stages = run_session_generate(
                session_id,
                body,
                operator_id=operator_id,
                run_id=run.id,
            )
        except ValueError as exc:
            finalize_generation_run(db, run_id=run.id, status="error", error=str(exc))
            db.commit()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        job = create_job_with_stages(
            db,
            pipeline="image-session-generate",
            stages=stages,
            operator_id=operator_id,
            session_id=session_id,
            generation_run_id=run.id,
        )
        run.job_id = job.id
        db.add(run)
        db.commit()
        record = get_planner_session(session_id, operator_id=operator_id)
        if record is not None:
            snap = dict(record.snapshot)
            snap["last_job_id"] = job.id
            snap["last_run_id"] = run.id
            update_planner_session(session_id, snap, operator_id=operator_id)
            session_out = get_session(session_id, operator_id=operator_id)
        return ImageSessionGenerateResponse(
            session=session_out,
            job_id=job.id,
            dry_run=body.dry_run,
            preview=body.preview,
        )

    job = create_pending_job(
        db,
        pipeline="image-session-generate",
        input_payload={
            "session_id": session_id,
            "preview": body.preview,
            "image_types": body.image_types,
            "batch_sets": body.batch_sets,
        },
        operator_id=operator_id,
        session_id=session_id,
    )
    run = create_generation_run(
        db,
        session_id=session_id,
        operator_id=operator_id,
        snapshot=snapshot,
        job_id=job.id,
        selected_image_types=list(body.image_types or []) or None,
        status="running",
    )
    job.generation_run_id = run.id
    db.add(job)
    db.commit()

    record = get_planner_session(session_id, operator_id=operator_id)
    if record is not None:
        snap = dict(record.snapshot)
        snap["last_job_id"] = job.id
        snap["last_run_id"] = run.id
        snap["status"] = "generating"
        update_planner_session(session_id, snap, operator_id=operator_id)
        session_out = get_session(session_id, operator_id=operator_id)

    # Prefer thread so FastAPI worker returns immediately even if BackgroundTasks waits
    threading.Thread(
        target=_run_generate_background,
        args=(session_id, body, operator_id, job.id, run.id),
        daemon=True,
    ).start()

    return ImageSessionGenerateResponse(
        session=session_out,
        job_id=job.id,
        dry_run=body.dry_run,
        preview=body.preview,
    )

"""Job persistence helpers."""

from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.app.repositories.db import SessionLocal
from backend.app.repositories.models import Job, JobStage
from backend.app.schemas.common import JobResponse, StageResult


def create_job_with_stages(
    session: Session,
    *,
    pipeline: str,
    stages: list[StageResult],
    operator_id: Optional[str] = None,
    session_id: Optional[str] = None,
    generation_run_id: Optional[str] = None,
) -> Job:
    status = "ok"
    if any(s.status == "error" for s in stages):
        status = "error"
    elif not stages:
        status = "empty"

    job = Job(
        pipeline=pipeline,
        status=status,
        operator_id=(operator_id or None),
        session_id=(session_id or None),
        generation_run_id=(generation_run_id or None),
    )
    session.add(job)
    session.flush()

    for i, stage in enumerate(stages):
        session.add(
            JobStage(
                job_id=job.id,
                step_id=stage.step_id,
                sequence=i,
                status=stage.status,
                # Audit log only — business truth lives in generation_* / session_*
                input_json=json.dumps(stage.input, ensure_ascii=False),
                output_json=json.dumps(stage.output, ensure_ascii=False),
                error=stage.error,
            )
        )
    session.commit()
    session.refresh(job)
    return job


def create_pending_job(
    session: Session,
    *,
    pipeline: str,
    step_id: str = "image.session_generate",
    input_payload: Optional[dict[str, Any]] = None,
    operator_id: Optional[str] = None,
    session_id: Optional[str] = None,
    generation_run_id: Optional[str] = None,
) -> Job:
    job = Job(
        pipeline=pipeline,
        status="running",
        operator_id=(operator_id or None),
        session_id=(session_id or None),
        generation_run_id=(generation_run_id or None),
    )
    session.add(job)
    session.flush()
    session.add(
        JobStage(
            job_id=job.id,
            step_id=step_id,
            sequence=0,
            status="running",
            # Audit log only — business truth lives in generation_* / session_*
            input_json=json.dumps(input_payload or {}, ensure_ascii=False),
            output_json=json.dumps({"progress": []}, ensure_ascii=False),
            error=None,
        )
    )
    session.commit()
    session.refresh(job)
    return job


def update_job_progress(
    job_id: str,
    *,
    progress_events: list[dict[str, Any]],
    status: str = "running",
) -> None:
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        job.status = status
        stages = sorted(job.stages, key=lambda s: s.sequence)
        if stages:
            stage = stages[0]
            stage.status = status
            try:
                out = json.loads(stage.output_json or "{}")
            except json.JSONDecodeError:
                out = {}
            out["progress"] = progress_events
            stage.output_json = json.dumps(out, ensure_ascii=False)
        session.commit()


def finalize_job(
    job_id: str,
    *,
    stages: list[StageResult],
) -> None:
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        status = "ok"
        if any(s.status == "error" for s in stages):
            status = "error"
        elif not stages:
            status = "empty"
        job.status = status
        for old in list(job.stages):
            session.delete(old)
        session.flush()
        for i, stage in enumerate(stages):
            session.add(
                JobStage(
                    job_id=job.id,
                    step_id=stage.step_id,
                    sequence=i,
                    status=stage.status,
                    input_json=json.dumps(stage.input, ensure_ascii=False),
                    output_json=json.dumps(stage.output, ensure_ascii=False),
                    error=stage.error,
                )
            )
        session.commit()


def get_job(session: Session, job_id: str) -> Optional[Job]:
    return session.get(Job, job_id)


def job_to_response(job: Job) -> JobResponse:
    stages = [
        StageResult(
            step_id=s.step_id,
            status=s.status,
            input=json.loads(s.input_json or "{}"),
            output=json.loads(s.output_json or "{}"),
            error=s.error,
        )
        for s in sorted(job.stages, key=lambda x: x.sequence)
    ]
    return JobResponse(id=job.id, pipeline=job.pipeline, status=job.status, stages=stages)

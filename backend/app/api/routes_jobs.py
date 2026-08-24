"""Job lookup."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.deps import db_session
from backend.app.repositories.jobs import get_job, job_to_response
from backend.app.schemas.common import JobResponse

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobResponse)
def get_job_by_id(job_id: str, session: Session = Depends(db_session)) -> JobResponse:
    job = get_job(session, job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "message": f"Job {job_id} not found"},
        )
    return job_to_response(job)

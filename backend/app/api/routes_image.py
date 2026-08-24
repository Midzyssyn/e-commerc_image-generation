"""Image prompt / plan / generate stage + pipeline routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import db_session
from backend.app.pipelines.image_generate import run_image_generate_pipeline
from backend.app.pipelines.image_prompt import run_image_prompt_pipeline
from backend.app.repositories.jobs import create_job_with_stages, job_to_response
from backend.app.schemas.common import JobResponse
from backend.app.schemas.image_flow import (
    ImageGenerateRequest,
    ImagePlanRequest,
    ImagePlanResponse,
)
from backend.app.schemas.image_prompt import (
    FinalizePromptRequest,
    FinalizePromptResponse,
    ImagePromptPipelineRequest,
)
from backend.app.steps.image.finalize_prompt import run_finalize_prompt
from backend.app.steps.image.plan import run_plan_request

router = APIRouter(prefix="/steps/image", tags=["image-steps"])
pipeline_router = APIRouter(prefix="/pipelines", tags=["pipelines"])


@router.post("/finalize-prompt", response_model=FinalizePromptResponse)
def finalize_prompt(body: FinalizePromptRequest) -> FinalizePromptResponse:
    return run_finalize_prompt(body)


@router.post("/plan", response_model=ImagePlanResponse)
def plan_images(body: ImagePlanRequest) -> ImagePlanResponse:
    return run_plan_request(body)


@pipeline_router.post("/image-prompt/run", response_model=JobResponse)
def run_image_prompt(
    body: ImagePromptPipelineRequest,
    session: Session = Depends(db_session),
) -> JobResponse:
    stages = run_image_prompt_pipeline(body)
    job = create_job_with_stages(session, pipeline="image-prompt", stages=stages)
    return job_to_response(job)


@pipeline_router.post("/image-generate/run", response_model=JobResponse)
def run_image_generate(
    body: ImageGenerateRequest,
    session: Session = Depends(db_session),
) -> JobResponse:
    stages = run_image_generate_pipeline(body)
    job = create_job_with_stages(session, pipeline="image-generate", stages=stages)
    return job_to_response(job)

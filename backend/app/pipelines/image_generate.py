"""Pipeline: plan → generate (domain ProductImagePipeline)."""

from __future__ import annotations

from backend.app.schemas.common import StageResult
from backend.app.schemas.image_flow import ImageGenerateRequest, ImagePlanRequest
from backend.app.steps.image.generate import run_generate
from backend.app.steps.image.plan import run_plan_request


def run_image_generate_pipeline(req: ImageGenerateRequest) -> list[StageResult]:
    stages: list[StageResult] = []

    plan_req = ImagePlanRequest(
        product_name=req.product_name,
        generation_mode=req.generation_mode,
        marketplace_site_id=req.marketplace_site_id,
        forbidden_elements=req.forbidden_elements,
        product_detail_images=req.product_detail_images,
        product_composition_images=req.product_composition_images,
        style_reference_images=req.style_reference_images,
        selected_shop_id=req.selected_shop_id,
        operator_id=req.operator_id,
        use_llm=not req.dry_run,
    )
    plan_input = plan_req.model_dump()
    try:
        plan_out = run_plan_request(plan_req)
        stages.append(
            StageResult(
                step_id="image.plan",
                status="ok" if not plan_out.error else "error",
                input=plan_input,
                output=plan_out.model_dump(),
                error=plan_out.error,
            )
        )
        if plan_out.error and not req.dry_run:
            return stages
    except Exception as exc:  # noqa: BLE001
        stages.append(
            StageResult(
                step_id="image.plan",
                status="error",
                input=plan_input,
                error=str(exc),
            )
        )
        return stages

    gen_input = req.model_dump()
    try:
        gen_out = run_generate(req)
        stages.append(
            StageResult(
                step_id="image.generate",
                status="ok",
                input=gen_input,
                output=gen_out,
            )
        )
    except Exception as exc:  # noqa: BLE001
        stages.append(
            StageResult(
                step_id="image.generate",
                status="error",
                input=gen_input,
                error=str(exc),
            )
        )
    return stages

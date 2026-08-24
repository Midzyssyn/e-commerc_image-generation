"""Pipeline: plan → build_base_prompt → finalize_prompt."""

from __future__ import annotations

from typing import Any

from backend.app.schemas.common import StageResult
from backend.app.schemas.image_prompt import FinalizePromptRequest, ImagePromptPipelineRequest
from backend.app.steps.image.build_base_prompt import run_build_base_prompt
from backend.app.steps.image.finalize_prompt import run_finalize_prompt
from backend.app.steps.image.plan import run_plan


def run_image_prompt_pipeline(req: ImagePromptPipelineRequest) -> list[StageResult]:
    stages: list[StageResult] = []

    plan_input = {
        "product_name": req.product_name,
        "image_type": req.image_type,
        "plan_description": req.plan_description,
        "use_llm": req.use_llm,
    }
    try:
        plan_out = run_plan(**plan_input)
        stages.append(
            StageResult(step_id="image.plan", status="ok", input=plan_input, output=plan_out)
        )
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

    plan_description = str(plan_out.get("plan_description") or req.plan_description or "")
    base_input: dict[str, Any] = {
        "product_name": req.product_name,
        "image_type": req.image_type,
        "plan_description": plan_description,
        "base_prompt": req.base_prompt,
        "use_llm": req.use_llm,
    }
    try:
        base_out = run_build_base_prompt(**base_input)
        stages.append(
            StageResult(
                step_id="image.build_base_prompt",
                status="ok",
                input=base_input,
                output=base_out,
            )
        )
    except Exception as exc:  # noqa: BLE001
        stages.append(
            StageResult(
                step_id="image.build_base_prompt",
                status="error",
                input=base_input,
                error=str(exc),
            )
        )
        return stages

    finalize_req = FinalizePromptRequest(
        base_prompt=str(base_out.get("base_prompt") or ""),
        image_type=req.image_type,
        layout_en_block=req.layout_en_block,
        reference_mode=req.reference_mode,
        forbidden_elements=req.forbidden_elements,
        style_reference_attached=req.style_reference_attached,
        iteration_base_attached=req.iteration_base_attached,
        plan_description=plan_description,
    )
    try:
        fin = run_finalize_prompt(finalize_req)
        stages.append(
            StageResult(
                step_id="image.finalize_prompt",
                status="ok",
                input=finalize_req.model_dump(),
                output=fin.model_dump(),
            )
        )
    except Exception as exc:  # noqa: BLE001
        stages.append(
            StageResult(
                step_id="image.finalize_prompt",
                status="error",
                input=finalize_req.model_dump(),
                error=str(exc),
            )
        )
    return stages

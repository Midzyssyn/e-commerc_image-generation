"""Business stage: assemble final generation prompt from base + rule appenders."""

from __future__ import annotations

from typing import Any

from backend.app.lib.image_prompt.parts import compute_finalize_parts
from backend.app.schemas.image_prompt import FinalizePromptRequest, FinalizePromptResponse
from backend.app.domain.image_generation.workflow import _finalize_generation_prompt


def run_finalize_prompt(req: FinalizePromptRequest) -> FinalizePromptResponse:
    """Thin wrap of workflow._finalize_generation_prompt + parts breakdown."""
    final_prompt = _finalize_generation_prompt(
        req.base_prompt,
        req.image_type,
        req.layout_en_block,
        reference_mode=req.reference_mode,
        forbidden_elements=req.forbidden_elements,
        style_reference_attached=req.style_reference_attached,
        iteration_base_attached=req.iteration_base_attached,
        layout_template_attached=req.layout_template_attached,
        plan_description=req.plan_description,
        apply_creative_plan_update=req.apply_creative_plan_update,
        human_revision_active=req.human_revision_active,
    )
    parts = compute_finalize_parts(
        req.base_prompt,
        req.image_type,
        req.layout_en_block,
        reference_mode=req.reference_mode,
        forbidden_elements=req.forbidden_elements,
        style_reference_attached=req.style_reference_attached,
        iteration_base_attached=req.iteration_base_attached,
        plan_description=req.plan_description,
        apply_creative_plan_update=req.apply_creative_plan_update,
        human_revision_active=req.human_revision_active,
    )
    # Prefer canonical final from workflow; parts keep appender deltas
    parts["final_prompt"] = final_prompt
    return FinalizePromptResponse(final_prompt=final_prompt, parts=parts)


def run_finalize_prompt_dict(payload: dict[str, Any]) -> dict[str, Any]:
    result = run_finalize_prompt(FinalizePromptRequest.model_validate(payload))
    return result.model_dump()

"""Unit tests for image.finalize_prompt step vs workflow helper."""

from __future__ import annotations

from backend.app.pipelines.image_prompt import run_image_prompt_pipeline
from backend.app.schemas.image_prompt import FinalizePromptRequest, ImagePromptPipelineRequest
from backend.app.steps.image.finalize_prompt import run_finalize_prompt
from backend.app.domain.image_generation.workflow import _finalize_generation_prompt


def test_finalize_matches_workflow_helper():
    req = FinalizePromptRequest(
        base_prompt="A red mug on white background.",
        image_type="white_bg",
        layout_en_block="LAYOUT REQUIREMENTS:\n- Center product",
        reference_mode="detail",
        forbidden_elements="No watermark",
        style_reference_attached=False,
        iteration_base_attached=False,
    )
    expected = _finalize_generation_prompt(
        req.base_prompt,
        req.image_type,
        req.layout_en_block,
        reference_mode=req.reference_mode,
        forbidden_elements=req.forbidden_elements,
        style_reference_attached=req.style_reference_attached,
        iteration_base_attached=req.iteration_base_attached,
        layout_template_attached=False,
        plan_description="",
    )
    result = run_finalize_prompt(req)
    assert result.final_prompt == expected
    assert "parts" in result.model_dump()
    assert result.parts.get("final_prompt") == expected


def test_image_prompt_pipeline_stage_order():
    req = ImagePromptPipelineRequest(
        product_name="Ceramic Mug",
        image_type="white_bg",
        layout_en_block="LAYOUT REQUIREMENTS:\n- Center",
        forbidden_elements="logo",
        use_llm=False,
    )
    stages = run_image_prompt_pipeline(req)
    assert [s.step_id for s in stages] == [
        "image.plan",
        "image.build_base_prompt",
        "image.finalize_prompt",
    ]
    assert all(s.status == "ok" for s in stages)
    final = stages[-1].output
    assert final.get("final_prompt")
    assert "parts" in final

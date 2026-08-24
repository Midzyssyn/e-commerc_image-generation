"""Schemas for image prompt finalize / pipeline."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ReferencePromptMode = Literal[
    "detail",
    "composition",
    "composition_with_detail",
    "detail_fallback",
]


class FinalizePromptRequest(BaseModel):
    """Inputs for the image.finalize_prompt business stage."""

    base_prompt: str = Field(..., min_length=1, description="Prompt before rule appenders")
    image_type: str = Field(default="white_bg")
    layout_en_block: str = Field(default="")
    reference_mode: ReferencePromptMode = "detail"
    forbidden_elements: Optional[str] = None
    style_reference_attached: bool = False
    iteration_base_attached: bool = False
    layout_template_attached: bool = False
    plan_description: str = ""
    apply_creative_plan_update: bool = True
    human_revision_active: bool = False


class FinalizePromptResponse(BaseModel):
    final_prompt: str
    parts: dict[str, Any]


class ImagePromptPipelineRequest(BaseModel):
    """Orchestrated plan → base → finalize (LLM optional)."""

    product_name: str = Field(..., min_length=1)
    image_type: str = Field(default="white_bg")
    layout_en_block: str = Field(default="")
    reference_mode: ReferencePromptMode = "detail"
    forbidden_elements: Optional[str] = None
    style_reference_attached: bool = False
    iteration_base_attached: bool = False
    plan_description: str = ""
    base_prompt: Optional[str] = Field(
        default=None,
        description="If set, skips LLM base-prompt build and uses this text",
    )
    use_llm: bool = Field(
        default=False,
        description="If true, attempt real plan/prompt-agent (needs configured providers)",
    )

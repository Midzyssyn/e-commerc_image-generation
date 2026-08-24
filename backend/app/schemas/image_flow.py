"""Schemas for image plan + generate main flow."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ImagePlanRequest(BaseModel):
    product_name: str = Field(..., min_length=1)
    generation_mode: str = Field(default="main_image")
    marketplace_site_id: str = Field(default="amazon_us")
    forbidden_elements: Optional[str] = None
    product_detail_images: list[str] = Field(
        default_factory=list,
        description="Server-accessible paths or previously uploaded paths",
    )
    product_composition_images: list[str] = Field(default_factory=list)
    style_reference_images: list[str] = Field(default_factory=list)
    selected_shop_id: str = ""
    operator_id: str = "api"
    use_llm: bool = Field(
        default=True,
        description="Call domain plan_only (needs providers). False → offline stub.",
    )


class ImagePlanResponse(BaseModel):
    mode: str
    plan: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class ImageGenerateRequest(BaseModel):
    product_name: str = Field(..., min_length=1)
    generation_mode: str = Field(default="main_image")
    marketplace_site_id: str = Field(default="amazon_us")
    forbidden_elements: Optional[str] = None
    product_detail_images: list[str] = Field(default_factory=list)
    product_composition_images: list[str] = Field(default_factory=list)
    style_reference_images: list[str] = Field(default_factory=list)
    selected_shop_id: str = ""
    operator_id: str = "api"
    dry_run: bool = Field(
        default=False,
        description="If true, run plan stage only and skip image provider calls",
    )

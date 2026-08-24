"""Schemas for product-image session flow (plan → confirm → generate)."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ImageSessionRequestBody(BaseModel):
    product_name: str = Field(..., min_length=1)
    product_brief: str = ""
    generation_mode: str = Field(default="main_image")
    marketplace_site_id: str = Field(default="amazon_us")
    forbidden_elements: Optional[str] = None
    product_detail_images: list[str] = Field(default_factory=list)
    product_composition_images: list[str] = Field(default_factory=list)
    style_reference_images: list[str] = Field(default_factory=list)
    style_edit_state: dict[str, Any] = Field(default_factory=dict)
    selected_style_ids: list[str] = Field(default_factory=list)
    selected_layout_assets_by_type: dict[str, str] = Field(default_factory=dict)
    selected_shop_id: str = ""
    human_revision: dict[str, Any] = Field(default_factory=dict)
    size_profiles: list[dict[str, Any]] = Field(default_factory=list)
    selected_image_types: list[str] = Field(default_factory=list)
    operator_id: str = "api"
    template_overrides: dict[str, str] = Field(default_factory=dict)


class ImageSessionCreateRequest(ImageSessionRequestBody):
    pass


class ImageSessionPatchRequest(BaseModel):
    product_name: Optional[str] = None
    product_brief: Optional[str] = None
    generation_mode: Optional[str] = None
    marketplace_site_id: Optional[str] = None
    forbidden_elements: Optional[str] = None
    product_detail_images: Optional[list[str]] = None
    product_composition_images: Optional[list[str]] = None
    style_reference_images: Optional[list[str]] = None
    style_edit_state: Optional[dict[str, Any]] = None
    selected_style_ids: Optional[list[str]] = None
    selected_layout_assets_by_type: Optional[dict[str, str]] = None
    selected_shop_id: Optional[str] = None
    human_revision: Optional[dict[str, Any]] = None
    size_profiles: Optional[list[dict[str, Any]]] = None
    selected_image_types: Optional[list[str]] = None
    template_overrides: Optional[dict[str, str]] = None
    template_inputs_map: Optional[dict[str, dict[str, Any]]] = None
    plan: Optional[dict[str, Any]] = None
    template_copy_zh_hints_map: Optional[dict[str, dict[str, Any]]] = None


class BrandPaletteRequest(BaseModel):
    image_path: str = Field(..., min_length=1)


class ImageSessionGenerateRequest(BaseModel):
    dry_run: bool = False
    preview: bool = True
    image_types: list[str] = Field(default_factory=list)
    variant_indices: list[int] = Field(default_factory=list)
    batch_sets: int = 1
    human_revision: Optional[dict[str, Any]] = None


class BuildPromptsRequest(BaseModel):
    image_types: list[str] = Field(default_factory=list)


class RevisionPatchRequest(BaseModel):
    human_revision: dict[str, Any] = Field(default_factory=dict)
    prompt_overrides: dict[str, str] = Field(default_factory=dict)
    variant_notes: dict[str, str] = Field(default_factory=dict)


class GeneratedImageItem(BaseModel):
    path: str
    image_type: Optional[str] = None
    variant_index: Optional[int] = None
    media_url: Optional[str] = None


class BrandPaletteSummary(BaseModel):
    ready: bool = False
    source_image_path: str = ""
    source_media_url: Optional[str] = None
    palette: list[str] = Field(default_factory=list)
    palette_count: int = 0
    background: str = ""
    text_colors: list[str] = Field(default_factory=list)
    component_colors: list[str] = Field(default_factory=list)
    typography: str = ""
    extraction_source: str = ""
    vision_used: bool = False
    warning: Optional[str] = None
    rendered_style_ref_path: str = ""
    rendered_style_ref_url: Optional[str] = None


class RevisionActionRequest(BaseModel):
    """Gallery revision actions that call domain PromptAgent / PromptTranslator."""

    action: str = Field(
        ...,
        description=(
            "translate | merge | apply_zh | set_iteration_base | set_layout_rules | "
            "merge_description_from_summary | reset_human_revision"
        ),
    )
    image_type: str = ""
    variant_index: int = 0
    english_prompt: str = ""
    chinese_prompt: str = ""
    revision_notes: str = ""
    image_path: str = ""
    layout_rules_text: str = ""
    description_summary: str = ""


class StylePreviewRequest(BaseModel):
    edit_state: dict[str, Any] = Field(default_factory=dict)


class StyleApplyBuiltinRequest(BaseModel):
    style_id: str = Field(..., min_length=1)


class ImageSessionSummary(BaseModel):
    id: str
    title: str
    mode: str
    status: str
    created_at: str
    updated_at: str
    operator_id: str
    product_name: str = ""
    thumbnail_url: Optional[str] = None


class ImageSessionResponse(BaseModel):
    id: str
    title: str
    mode: str
    status: str
    created_at: str
    updated_at: str
    operator_id: str
    request: dict[str, Any] = Field(default_factory=dict)
    plan: Optional[dict[str, Any]] = None
    template_inputs_map: dict[str, dict[str, Any]] = Field(default_factory=dict)
    template_overrides: dict[str, str] = Field(default_factory=dict)
    template_copy_zh_hints_map: dict[str, dict[str, Any]] = Field(default_factory=dict)
    style_edit_state: dict[str, Any] = Field(default_factory=dict)
    brand_palette: BrandPaletteSummary = Field(default_factory=BrandPaletteSummary)
    selected_shop_id: str = ""
    selected_layout_assets_by_type: dict[str, str] = Field(default_factory=dict)
    human_revision: dict[str, Any] = Field(default_factory=dict)
    fill_warnings: list[str] = Field(default_factory=list)
    fill_errors: list[str] = Field(default_factory=list)
    last_job_id: Optional[str] = None
    generated: list[GeneratedImageItem] = Field(default_factory=list)
    prompts: list[dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None
    plan_generated_style_digest: str = ""
    plan_generated_marketplace_site_id: str = ""
    plan_generated_layout_digest: str = ""
    plan_generated_selected_shop_id: str = ""
    plan_generated_layout_by_type: dict[str, str] = Field(default_factory=dict)
    plan_generated_selected_style_ids: list[str] = Field(default_factory=list)
    plan_generated_style_source_path: str = ""


class ImageSessionGenerateResponse(BaseModel):
    session: ImageSessionResponse
    job_id: Optional[str] = None
    dry_run: bool = False
    preview: bool = True


class FormFieldSchema(BaseModel):
    key: str
    label: str
    type: str = "text"
    required: bool = False
    options: list[str] = Field(default_factory=list)
    on_image: bool = True


class FormSlotSchema(BaseModel):
    image_type: str
    slot_label: str
    template_id: str = ""
    skipped: bool = False
    fields: list[FormFieldSchema] = Field(default_factory=list)


class FormSchemaResponse(BaseModel):
    session_id: str
    slots: list[FormSlotSchema] = Field(default_factory=list)

"""Product image generation pipeline entry point."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import load_settings, Settings
from backend.app.domain.image_generation.dto import HumanRevision, ProductImageRequest, ProductImageWorkflowResult, SizeProfile
from backend.app.domain.image_generation.registry.mode_registry import normalize_generation_mode, task_label_for_mode
from backend.app.domain.image_generation.size.size_profile_loader import parse_size_profiles
from backend.app.domain.image_generation.layout.layout_composer import (
    allowed_image_types_for_mode,
    normalize_selected_layout_assets_by_type,
)
from backend.app.domain.image_generation.workflow import ProductImageWorkflow

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM
    from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, int, str], None]


class ProductImagePipeline:
    """Lazy-loads dependencies and runs the product image workflow."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = load_settings()
        return self._settings

    def run(
        self,
        product_name: str,
        product_image: Optional[str] = None,
        product_images: Optional[List[str]] = None,
        product_detail_images: Optional[List[str]] = None,
        product_composition_images: Optional[List[str]] = None,
        style_reference_images: Optional[List[str]] = None,
        selected_layout_asset_ids: Optional[List[str]] = None,
        selected_layout_assets_by_type: Optional[Dict[str, str]] = None,
        selected_shop_id: str = "",
        operator_id: str = "",
        selected_style_ids: Optional[List[str]] = None,
        style_edit_state: Optional[Dict[str, Any]] = None,
        template_overrides: Optional[Dict[str, str]] = None,
        template_inputs_map: Optional[Dict[str, Dict[str, Any]]] = None,
        human_revision: Optional[Dict[str, Any]] = None,
        forbidden_elements: Optional[str] = None,
        marketplace_site_id: str = "amazon_us",
        generation_mode: str = "main_image",
        size_profiles: Optional[List[Any]] = None,
        task: str = "",
        on_progress: Optional[ProgressCallback] = None,
    ) -> ProductImageWorkflowResult:
        if not (product_name or "").strip():
            raise ValueError("商品名称不能为空")

        mode = normalize_generation_mode(generation_mode)
        allowed_types = allowed_image_types_for_mode(mode)
        resolved_task = (task or "").strip() or task_label_for_mode(mode)

        from backend.app.domain.image_generation.generation.reference_image_router import normalize_product_reference_paths
        from backend.app.domain.image_generation.layout.shop_layout_pack_service import (
            expand_selected_shop_layout,
        )

        detail, composition = normalize_product_reference_paths(
            product_images=product_images,
            product_image=product_image,
            product_detail_images=product_detail_images,
            product_composition_images=product_composition_images,
        )
        legacy_images = list(product_images or [])
        if not legacy_images and product_image:
            legacy_images = [product_image.strip()]

        layout_by_type = normalize_selected_layout_assets_by_type(
            selected_layout_assets_by_type,
            selected_layout_asset_ids=selected_layout_asset_ids,
            allowed_image_types=allowed_types,
            operator_id=(operator_id or "").strip() or None,
        )
        layout_by_type = expand_selected_shop_layout(
            selected_shop_id=selected_shop_id or "",
            generation_mode=mode,
            operator_id=(operator_id or "").strip(),
            selected_layout_assets_by_type=layout_by_type,
            require_complete=True,
        )

        resolved_profiles: List[SizeProfile] = []
        if mode == "aplus":
            resolved_profiles = parse_size_profiles(size_profiles)

        request = ProductImageRequest(
            product_name=product_name.strip(),
            product_image=(product_image or "").strip() or (detail[0] if detail else None),
            product_images=legacy_images or detail,
            product_detail_images=detail,
            product_composition_images=composition,
            generation_mode=mode,
            style_reference_images=list(style_reference_images or []),
            selected_layout_asset_ids=list(selected_layout_asset_ids or []),
            selected_layout_assets_by_type=layout_by_type,
            selected_shop_id=(selected_shop_id or "").strip(),
            operator_id=(operator_id or "").strip(),
            selected_style_ids=list(selected_style_ids or []),
            style_edit_state=dict(style_edit_state or {}),
            template_overrides=dict(template_overrides or {}),
            template_inputs_map=dict(template_inputs_map or {}),
            human_revision=HumanRevision.from_dict(human_revision),
            forbidden_elements=(forbidden_elements or "").strip() or None,
            marketplace_site_id=(marketplace_site_id or "amazon_us").strip() or "amazon_us",
            task=resolved_task,
            size_profiles=resolved_profiles,
        )
        if not request.style_reference_images:
            from backend.app.domain.image_generation.style.style_reference_renderer import (
                resolve_request_style_reference_paths,
            )

            auto_paths = resolve_request_style_reference_paths(request)
            if auto_paths:
                request.style_reference_images = auto_paths

        workflow = ProductImageWorkflow(
            settings=self.settings,
            llm=self._llm,
            vision_llm=self._vision_llm,
        )
        return workflow.run(request=request, on_progress=on_progress)


def run_product_image_generation(
    product_name: str,
    product_image: Optional[str] = None,
    product_images: Optional[List[str]] = None,
    product_detail_images: Optional[List[str]] = None,
    product_composition_images: Optional[List[str]] = None,
    style_reference_images: Optional[List[str]] = None,
    selected_layout_asset_ids: Optional[List[str]] = None,
    selected_layout_assets_by_type: Optional[Dict[str, str]] = None,
    selected_shop_id: str = "",
    operator_id: str = "",
    selected_style_ids: Optional[List[str]] = None,
    style_edit_state: Optional[Dict[str, Any]] = None,
    template_overrides: Optional[Dict[str, str]] = None,
    template_inputs_map: Optional[Dict[str, Dict[str, Any]]] = None,
    human_revision: Optional[Dict[str, Any]] = None,
    forbidden_elements: Optional[str] = None,
    marketplace_site_id: str = "amazon_us",
    generation_mode: str = "main_image",
    size_profiles: Optional[List[Any]] = None,
    task: str = "",
    settings: Optional[Settings] = None,
    llm: Optional[BaseLLM] = None,
    vision_llm: Optional[BaseVisionLLM] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> ProductImageWorkflowResult:
    """Entry point for product image generation workflow."""
    pipeline = ProductImagePipeline(settings=settings, llm=llm, vision_llm=vision_llm)
    return pipeline.run(
        product_name=product_name,
        product_image=product_image,
        product_images=product_images,
        product_detail_images=product_detail_images,
        product_composition_images=product_composition_images,
        style_reference_images=style_reference_images,
        selected_layout_asset_ids=selected_layout_asset_ids,
        selected_layout_assets_by_type=selected_layout_assets_by_type,
        selected_shop_id=selected_shop_id,
        operator_id=operator_id,
        selected_style_ids=selected_style_ids,
        style_edit_state=style_edit_state,
        template_overrides=template_overrides,
        template_inputs_map=template_inputs_map,
        human_revision=human_revision,
        forbidden_elements=forbidden_elements,
        marketplace_site_id=marketplace_site_id,
        generation_mode=generation_mode,
        size_profiles=size_profiles,
        task=task,
        on_progress=on_progress,
    )

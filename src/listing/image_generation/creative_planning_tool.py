"""Creative planning facade: product analysis + layout reference."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Dict, List, Optional, TYPE_CHECKING

from src.core.settings import Settings
from src.libs.llm.base_vision_llm import BaseVisionLLM
from src.listing.image_generation.dto import (
    AnalysisContext,
    CreativePlanningResult,
    ProductInfo,
    StyleProfile,
)
from src.listing.image_generation.layout_reference_tool import LayoutReferenceTool
from src.listing.image_generation.layout_composer import (
    allowed_image_types_for_mode,
    merge_layout_by_type_with_variant_defaults,
    resolve_layout_by_image_type,
    resolve_layout_reference,
)
from src.listing.image_generation.mode_registry import normalize_generation_mode
from src.listing.image_generation.plan_description_format import (
    apply_layout_brief_to_description,
    strip_pixel_dimensions,
)
from src.listing.image_generation.product_analysis_tool import ProductAnalysisTool
from src.listing.image_generation.template_loader import default_bindings_for_image_types

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)


class CreativePlanningTool:
    """Facade for product analysis and layout reference during creative planning."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
        product_analysis: Optional[ProductAnalysisTool] = None,
        layout_reference: Optional[LayoutReferenceTool] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm
        self._product_analysis = product_analysis
        self._layout_reference = layout_reference

    def _get_product_analysis(self, generation_mode: str | None = None) -> ProductAnalysisTool:
        mode = normalize_generation_mode(generation_mode)
        if self._product_analysis is None or getattr(self._product_analysis, "_generation_mode", None) != mode:
            self._product_analysis = ProductAnalysisTool(
                settings=self._settings,
                llm=self._llm,
                vision_llm=self._vision_llm,
                generation_mode=mode,
            )
        return self._product_analysis

    def _get_layout_reference(self) -> LayoutReferenceTool:
        if self._layout_reference is None:
            self._layout_reference = LayoutReferenceTool(
                settings=self._settings,
                vision_llm=self._vision_llm,
            )
        return self._layout_reference

    def run(
        self,
        product_info: ProductInfo,
        style_profile: Optional[StyleProfile] = None,
        style_reference_images: Optional[List[str]] = None,
        selected_layout_asset_ids: Optional[List[str]] = None,
        selected_layout_assets_by_type: Optional[Dict[str, str]] = None,
        generation_mode: str | None = None,
    ) -> CreativePlanningResult:
        mode = normalize_generation_mode(generation_mode)
        allowed_types = allowed_image_types_for_mode(mode)
        layout_by_type = resolve_layout_by_image_type(
            assets_by_type=selected_layout_assets_by_type,
            selected_layout_asset_ids=selected_layout_asset_ids,
            allowed_image_types=allowed_types,
        )
        if not layout_by_type and style_reference_images:
            vlm_result = resolve_layout_reference(
                style_reference_images=style_reference_images,
                layout_reference_tool=self._get_layout_reference(),
            )
            brief = vlm_result.layout_reference_brief_zh or vlm_result.layout_reference_brief
            if brief or vlm_result.source_image_count:
                for image_type in allowed_types:
                    layout_by_type[image_type] = vlm_result

        bindings = default_bindings_for_image_types(list(allowed_types), generation_mode=mode)
        layout_by_type = merge_layout_by_type_with_variant_defaults(
            layout_by_type,
            bindings,
            allowed_image_types=allowed_types,
        )

        layout_briefs_by_type = {
            image_type: strip_pixel_dimensions(
                (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
            )
            for image_type, ref in layout_by_type.items()
            if (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
        }

        product_tool = self._get_product_analysis(generation_mode=mode)
        (
            product_analysis,
            personas,
            scenes,
            image_plan,
            visual_identity_brief,
        ) = product_tool.run(
            product_info,
            style_profile=style_profile,
            layout_reference_by_type=layout_briefs_by_type,
        )

        image_plan = [
            replace(
                item,
                description=apply_layout_brief_to_description(
                    item.description,
                    (
                        layout_by_type.get(item.image_type).layout_reference_brief_zh
                        or layout_by_type.get(item.image_type).layout_reference_brief
                        or ""
                    )
                    if item.image_type in layout_by_type
                    else "",
                ),
            )
            for item in image_plan
        ]

        ctx = AnalysisContext(
            product_analysis=product_analysis,
            personas=personas,
            scenes=scenes,
            image_plan=image_plan,
            visual_identity_brief=visual_identity_brief,
            default_template_bindings=bindings,
            layout_reference_by_type=layout_by_type,
        )
        return CreativePlanningResult.from_analysis_context(ctx)

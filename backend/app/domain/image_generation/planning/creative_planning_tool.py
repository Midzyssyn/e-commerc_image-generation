"""Creative planning facade: product analysis + shop layout pack gate."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Dict, List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import Settings
from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM
from backend.app.domain.image_generation.dto import (
    AnalysisContext,
    CreativePlanningResult,
    ImagePlanItem,
    LayoutAsset,
    LayoutReferenceResult,
    ProductInfo,
    StyleProfile,
)
from backend.app.domain.image_generation.template.copy_slots import build_copy_slots, slots_to_dicts
from backend.app.domain.image_generation.planning.layout_reference_tool import LayoutReferenceTool
from backend.app.domain.image_generation.layout.layout_composer import (
    allowed_image_types_for_mode,
    normalize_selected_layout_assets_by_type,
)
from backend.app.domain.image_generation.layout.layout_dsl_loader import get_layout_asset
from backend.app.domain.image_generation.layout.layout_regions import (
    count_photo_panels,
    format_paired_layout_brief_en,
    format_paired_layout_brief_zh,
    list_photo_panel_ids,
)
from backend.app.domain.image_generation.registry.mode_registry import normalize_generation_mode
from backend.app.domain.image_generation.planning.plan_description_format import apply_layout_brief_to_description
from backend.app.domain.image_generation.planning.product_analysis_tool import (
    ProductAnalysisTool,
    panel_unit_prefix,
)
from backend.app.domain.image_generation.layout.shop_layout_pack_store import is_pack_complete, missing_image_types
from backend.app.domain.image_generation.template.template_loader import (
    default_bindings_for_image_types,
    get_template,
)
if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)


def _brief_from_layout_asset(asset: LayoutAsset) -> tuple[str, str]:
    """Build EN/ZH paired briefs: 模板描述 + 模板分区 (when regions exist)."""
    fallback = (asset.display_name or asset.asset_id).strip()
    zh = format_paired_layout_brief_zh(
        prompt_fragment_zh=asset.prompt_fragment_zh,
        prompt_fragment=asset.prompt_fragment,
        rules=asset.rules,
        fallback_name=fallback,
        structure_prompt_zh=asset.structure_prompt_zh,
    )
    en = format_paired_layout_brief_en(
        prompt_fragment=asset.prompt_fragment,
        prompt_fragment_zh=asset.prompt_fragment_zh,
        rules=asset.rules,
        fallback_name=fallback,
        structure_prompt_en=asset.structure_prompt_en,
    )
    return en, zh


def _merge_layout_into_image_plan(
    image_plan: List[ImagePlanItem],
    layout_by_type: Dict[str, LayoutReferenceResult],
) -> List[ImagePlanItem]:
    """Merge per-slot layout briefs into 【主体位置】 of each plan description."""
    merged: List[ImagePlanItem] = []
    for item in image_plan:
        brief = ""
        ref = layout_by_type.get(item.image_type)
        if ref is not None:
            brief = (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
        if not brief:
            merged.append(item)
            continue
        new_description = apply_layout_brief_to_description(item.description, brief)
        merged.append(replace(item, description=new_description))
    return merged


def _panel_counts_from_layout_by_type(
    layout_by_type: Dict[str, LayoutReferenceResult],
) -> Dict[str, int]:
    """Collect photo_panel_count per slot; infer from brief prose when metadata is 0."""
    counts: Dict[str, int] = {}
    for image_type, ref in layout_by_type.items():
        count = int(ref.photo_panel_count or 0)
        brief = (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
        if count <= 0 and brief:
            inferred = re.search(r"(\d+)\s*块照片/产品面板", brief)
            if inferred:
                count = int(inferred.group(1))
        if count > 0:
            counts[image_type] = count
    return counts


def _copy_slots_by_type_for_planning(
    *,
    bindings: Dict[str, str],
    mapping: Dict[str, str],
    operator_id: Optional[str],
) -> Dict[str, List[dict]]:
    """Build 文案1…N skeletons from YAML fields + layout regions."""
    out: Dict[str, List[dict]] = {}
    for image_type, template_id in bindings.items():
        tid = str(template_id or "").strip()
        if not tid:
            continue
        try:
            template = get_template(tid)
        except KeyError:
            logger.warning("Copy-slot template missing: %s", tid)
            continue
        rules = None
        asset_id = str(mapping.get(image_type) or "").strip()
        if asset_id:
            try:
                asset = get_layout_asset(
                    asset_id,
                    operator_id=(operator_id or "").strip() or None,
                )
                rules = asset.rules
            except KeyError:
                pass
        slots = build_copy_slots(
            image_type,
            template.fields,
            rules,
            panel_prefix=panel_unit_prefix(image_type),
            photo_panel_count=count_photo_panels(rules) if rules else 0,
        )
        if slots:
            out[image_type] = slots_to_dicts(slots)
    return out


class CreativePlanningTool:
    """Facade for product analysis during creative planning.

    Shop layout packs are validated for completeness. Parsed layout briefs
    (prompt_fragment* + regions summary) are injected into planning LLM input
    and merged into each slot's 【主体位置】 description.
    """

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

    def _build_layout_by_type(
        self,
        mapping: Dict[str, str],
        operator_id: Optional[str],
    ) -> Dict[str, LayoutReferenceResult]:
        layout_by_type: Dict[str, LayoutReferenceResult] = {}
        for image_type, asset_id in mapping.items():
            aid = str(asset_id or "").strip()
            brief_en = ""
            brief_zh = ""
            source_count = 1
            panel_count = 0
            panel_ids: List[str] = []
            try:
                asset = get_layout_asset(aid, operator_id=(operator_id or "").strip() or None)
                brief_en, brief_zh = _brief_from_layout_asset(asset)
                source_count = max(1, len(asset.reference_images or []) or 1)
                panel_count = count_photo_panels(asset.rules)
                panel_ids = list_photo_panel_ids(asset.rules)
            except KeyError:
                logger.warning("Layout asset missing for planning brief: %s", aid)
            layout_by_type[image_type] = LayoutReferenceResult(
                layout_reference_brief=brief_en,
                layout_reference_brief_zh=brief_zh,
                source_image_count=source_count,
                source_asset_ids=[aid] if aid else [],
                photo_panel_count=panel_count,
                photo_panel_ids=panel_ids,
            )
        return layout_by_type

    def run(
        self,
        product_info: ProductInfo,
        style_profile: Optional[StyleProfile] = None,
        style_reference_images: Optional[List[str]] = None,
        selected_layout_asset_ids: Optional[List[str]] = None,
        selected_layout_assets_by_type: Optional[Dict[str, str]] = None,
        generation_mode: str | None = None,
        operator_id: Optional[str] = None,
    ) -> CreativePlanningResult:
        del style_reference_images  # unused; layout visual ref still applied at generation
        mode = normalize_generation_mode(generation_mode)
        allowed_types = allowed_image_types_for_mode(mode)
        mapping = normalize_selected_layout_assets_by_type(
            selected_layout_assets_by_type,
            selected_layout_asset_ids=selected_layout_asset_ids,
            allowed_image_types=allowed_types,
            operator_id=operator_id,
        )
        if not is_pack_complete(mapping, mode):
            missing = missing_image_types(mapping, mode)
            mode_label = "主图" if mode == "main_image" else "A+"
            raise ValueError(
                f"请先上传当前模式（{mode_label}）的店铺排版模板套装后再生成创意方案。"
                + (f"缺少槽位：{', '.join(missing)}" if missing else "")
            )

        bindings = default_bindings_for_image_types(list(allowed_types), generation_mode=mode)
        layout_by_type = self._build_layout_by_type(mapping, operator_id)
        copy_slots_by_type = _copy_slots_by_type_for_planning(
            bindings=bindings,
            mapping=mapping,
            operator_id=operator_id,
        )
        briefs_for_llm = {
            image_type: {
                "layout_brief_zh": (
                    ref.layout_reference_brief_zh or ref.layout_reference_brief or ""
                ).strip(),
                "photo_panel_count": int(ref.photo_panel_count or 0),
                "photo_panel_ids": list(ref.photo_panel_ids or []),
                "copy_slots": list(copy_slots_by_type.get(image_type) or []),
            }
            for image_type, ref in layout_by_type.items()
            if (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
            or copy_slots_by_type.get(image_type)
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
            layout_reference_by_type=briefs_for_llm,
        )

        image_plan = _merge_layout_into_image_plan(image_plan, layout_by_type)
        # Soft-merge only touches 【主体位置】; re-assert N-panel content using layout SSOT.
        panel_counts = _panel_counts_from_layout_by_type(layout_by_type)
        if panel_counts and hasattr(product_tool, "_ensure_multi_panel_descriptions"):
            image_plan = product_tool._ensure_multi_panel_descriptions(
                image_plan,
                panel_counts,
                product_info=product_info,
                personas=personas,
                scenes=scenes,
                visual_notes=visual_identity_brief,
            )
        if copy_slots_by_type and hasattr(product_tool, "_ensure_copy_slot_annotations"):
            image_plan = product_tool._ensure_copy_slot_annotations(
                image_plan,
                copy_slots_by_type,
                product_info=product_info,
                visual_notes=visual_identity_brief,
            )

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

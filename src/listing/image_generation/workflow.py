"""Product image workflow: explicit orchestration of three domain classes."""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Set, TYPE_CHECKING

from src.core.settings import get_image_generation_settings, resolve_path, Settings
from src.listing.image_generation.creative_planning_tool import CreativePlanningTool
from src.listing.image_generation.dto import (
    CreativePlanningResult,
    GeneratedImageItem,
    ImagePlanItem,
    MAX_REFERENCE_IMAGES,
    ProductImageRequest,
    ProductImageWorkflowResult,
    SizeProfile,
    StyleProfile,
    StyleReferenceEditState,
)
from src.listing.image_generation.mode_registry import (
    image_types_for_mode,
    images_per_type_for_mode,
    label_for_image_type,
    normalize_generation_mode,
    output_collection_for_mode,
)
from src.listing.image_generation.size_profile_loader import (
    profiles_for_plan_item,
    resolve_size_profiles_for_request,
    size_profile_at_index,
)
from src.listing.image_generation.dynamic_form import resolve_slot_inputs
from src.listing.image_generation.human_revision import (
    human_revision_active_for_variant,
    resolve_final_prompt,
)
from src.listing.image_generation.image_generation_tool import ImageGenerationTool
from src.listing.image_generation.image_loader import resolve_product_images, resolve_style_images
from src.listing.image_generation.marketplace_registry import get_marketplace
from src.listing.image_generation.layout_prompt_renderer import (
    append_layout_rule_to_prompt,
    render_layout_brief_to_en,
)
from src.listing.image_generation.product_scale import (
    append_creative_plan_update_to_prompt,
    append_iteration_edit_role_to_prompt,
    append_reference_role_to_prompt,
    append_scale_rule_to_prompt,
    append_style_reference_role_to_prompt,
)
from src.listing.image_generation.forbidden_elements import append_forbidden_elements_to_prompt
from src.listing.image_generation.dimension_annotation_rules import (
    append_dimension_annotation_lock_to_prompt,
)
from src.listing.image_generation.reference_image_router import (
    ReferencePromptMode,
    resolve_generation_ref_paths,
)
from src.listing.image_generation.slot_dimensions import resolve_slot_dimensions
from src.listing.image_generation.template_copy import append_copy_rule_to_prompt
from src.listing.image_generation.plan_variants import PlanVariantTask, expand_plan_items
from src.listing.image_generation.planner import ProductImagePlanner
from src.listing.image_generation.prompt_agent import PromptAgent
from src.listing.image_generation.style_loader import default_shop_style_id, merge_styles, merge_styles_with_edit_state
from src.listing.image_generation.style_reference_renderer import resolve_request_style_reference_paths
from src.listing.image_generation.template_loader import (
    render_prompt_template,
    resolve_base_layout_rules,
    resolve_effective_layout_rules,
    resolve_for_image_type,
    sanitize_layout_rules_text,
)

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM
    from src.libs.llm.base_vision_llm import BaseVisionLLM

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, int, str], None]


def _on_image_copy_language(request: ProductImageRequest) -> str:
    return get_marketplace(request.marketplace_site_id).on_image_copy_language


def _slot_size_profiles(plan_item: ImagePlanItem, request: ProductImageRequest) -> List[SizeProfile]:
    if normalize_generation_mode(request.generation_mode) != "aplus":
        return []
    profiles = profiles_for_plan_item(plan_item)
    if profiles:
        return profiles
    return _resolved_size_profiles(request)


def _resolved_size_profiles(request: ProductImageRequest) -> List[SizeProfile]:
    return resolve_size_profiles_for_request(request.generation_mode, request.size_profiles)


def _progress_detail(
    image_type: str,
    variant_index: int,
    generation_mode: str | None = None,
    size_profiles: Optional[List[SizeProfile]] = None,
    plan_item: Optional["ImagePlanItem"] = None,
) -> str:
    label = label_for_image_type(image_type, generation_mode)
    if normalize_generation_mode(generation_mode) == "aplus":
        profiles = size_profiles or []
        if plan_item is not None and plan_item.size_profiles:
            profiles = plan_item.size_profiles
        if profiles:
            profile = size_profile_at_index(profiles, variant_index)
            if profile is not None:
                return f"{label} · {profile.label}"
    return f"{label} #{variant_index + 1}"


def _resolve_max_concurrency(settings: Settings, override: Optional[int] = None) -> int:
    if override is not None:
        return max(1, min(int(override), 10))
    img_cfg = get_image_generation_settings(settings)
    if not img_cfg:
        return 3
    value = getattr(img_cfg, "max_concurrency", 3)
    return max(1, min(int(value), 10))


@dataclass
class _SlotGenerationResult:
    image_type: str
    variant_index: int
    generated_item: Optional[GeneratedImageItem] = None
    copy_item: Optional[dict] = None
    prompt_dict: Optional[dict] = None
    error: Optional[Exception] = None


def _style_profile_for_request(request: ProductImageRequest) -> StyleProfile:
    style_ids = list(request.selected_style_ids or [])
    if not style_ids:
        default_id = default_shop_style_id()
        if default_id:
            style_ids = [default_id]
    edit_raw = request.style_edit_state or {}
    edit_state = StyleReferenceEditState.from_dict(edit_raw) if edit_raw else None
    if edit_state and (edit_state.palette or edit_state.lighting.strip()):
        return merge_styles_with_edit_state(style_ids, edit_state)
    return merge_styles(style_ids)


def _should_attach_style_reference(image_type: str, style_reference_paths: List[str]) -> bool:
    normalized = (image_type or "").strip().lower()
    if normalized == "white_bg":
        return False
    return bool(style_reference_paths)


def _resolve_refs_for_slot(
    request: ProductImageRequest,
    image_type: str,
    *,
    variant_index: int = 0,
) -> tuple[List[tuple[bytes, str]], ReferencePromptMode, bool, bool]:
    if not request.to_product_info().all_reference_paths():
        raise ValueError("生图必须上传商品参考图")
    ref_paths, reference_mode = resolve_generation_ref_paths(image_type, request)
    if not ref_paths:
        raise ValueError(f"{image_type} 缺少可用的商品参考图")
    resolved = [
        (item.data, item.mime_type) for item in resolve_product_images(ref_paths)
    ]
    iteration_base_attached = False
    iteration_path = (
        request.human_revision.variant_iteration_base.get(image_type, {}).get(variant_index)
    )
    if iteration_path and str(iteration_path).strip():
        base_items = resolve_product_images([str(iteration_path).strip()])
        if not base_items:
            raise ValueError(f"{image_type} 迭代成图不可用: {iteration_path}")
        resolved = [(base_items[0].data, base_items[0].mime_type)] + resolved
        iteration_base_attached = True
    style_paths = resolve_request_style_reference_paths(request)
    style_attached = _should_attach_style_reference(image_type, style_paths)
    if style_attached:
        style_refs = resolve_style_images(style_paths[:1])
        if len(resolved) + len(style_refs) > MAX_REFERENCE_IMAGES:
            raise ValueError(
                f"商品参考图加隐藏风格参考图不能超过 {MAX_REFERENCE_IMAGES} 张，"
                f"当前 {len(resolved) + len(style_refs)} 张"
            )
        resolved.extend([(item.data, item.mime_type) for item in style_refs])
    return resolved, reference_mode, style_attached, iteration_base_attached


def _finalize_generation_prompt(
    prompt: str,
    image_type: str,
    layout_en_block: str,
    *,
    reference_mode: ReferencePromptMode,
    forbidden_elements: Optional[str] = None,
    style_reference_attached: bool = False,
    iteration_base_attached: bool = False,
    plan_description: str = "",
    apply_creative_plan_update: bool = True,
    human_revision_active: bool = False,
) -> str:
    final_prompt = append_layout_rule_to_prompt(prompt, layout_en_block)
    final_prompt = append_scale_rule_to_prompt(
        final_prompt,
        image_type,
        reference_mode=reference_mode,
    )
    final_prompt = append_reference_role_to_prompt(
        final_prompt,
        image_type,
        reference_mode=reference_mode,
    )
    if iteration_base_attached:
        final_prompt = append_iteration_edit_role_to_prompt(
            final_prompt,
            human_revision_active=human_revision_active,
        )
        if apply_creative_plan_update:
            final_prompt = append_creative_plan_update_to_prompt(
                final_prompt,
                plan_description,
            )
    if style_reference_attached:
        final_prompt = append_style_reference_role_to_prompt(final_prompt)
    final_prompt = append_forbidden_elements_to_prompt(final_prompt, forbidden_elements)
    return final_prompt


def _layout_brief_for_slot(
    planning_result: CreativePlanningResult,
    image_type: str,
    request: ProductImageRequest,
    llm=None,
    settings: Optional[Settings] = None,
) -> str:
    """Default layout brief from creative-plan layout reference for this image type."""
    del request, llm, settings
    ref = planning_result.layout_reference_by_type.get(image_type)
    if not ref:
        return ""
    return sanitize_layout_rules_text(
        (ref.layout_reference_brief_zh or ref.layout_reference_brief or "").strip()
    )


def _aplus_slot_needs_generation(
    image_type: str,
    per_type: int,
    skip_variants: Optional[Set[tuple[str, int]]],
) -> bool:
    if not skip_variants:
        return True
    return not all((image_type, variant_index) in skip_variants for variant_index in range(per_type))


def _process_aplus_slot_multi_size(
    plan_item: ImagePlanItem,
    request: ProductImageRequest,
    planning_result: CreativePlanningResult,
    style_profile: StyleProfile,
    steps: Sequence[str],
    prompt_agent: PromptAgent,
    image_tool: ImageGenerationTool,
    llm=None,
    settings: Optional[Settings] = None,
) -> List[_SlotGenerationResult]:
    image_type = plan_item.image_type
    slot_profiles = _slot_size_profiles(plan_item, request)
    if not slot_profiles:
        return [
            _SlotGenerationResult(
                image_type=image_type,
                variant_index=0,
                error=ValueError(f"{image_type} 缺少 A+ size_profiles"),
            )
        ]

    try:
        if "prompt_agent" not in steps:
            raise RuntimeError("prompt_agent step missing from planner output")

        base_brief = _layout_brief_for_slot(
            planning_result,
            image_type,
            request,
            llm=llm,
            settings=settings,
        )
        override_id = request.template_overrides.get(image_type) or None
        default_id = planning_result.default_template_bindings.get(image_type)
        if not override_id and not default_id:
            raise ValueError(
                f"{label_for_image_type(image_type, request.generation_mode)} 未选择模板，请在 Dashboard 手动指定"
            )
        template = resolve_for_image_type(
            image_type,
            override_id,
            generation_mode=request.generation_mode,
        )
        inputs = resolve_slot_inputs(
            image_type,
            request.template_inputs_map,
            template.fields,
        )
        rendered_template_prompt = render_prompt_template(template, inputs)
        stored_layout_text = sanitize_layout_rules_text(
            request.human_revision.slot_layout_rules_text.get(image_type, "").strip()
        )
        layout_reference_brief = (
            stored_layout_text
            or base_brief
            or resolve_base_layout_rules(
                template_prompt=template.prompt_template,
                layout_variant=template.layout_variant,
            )
        )
        _, template_copy_context = resolve_effective_layout_rules(
            rendered_template_prompt,
            layout_reference_brief,
        )
        layout_en_block = render_layout_brief_to_en(
            layout_reference_brief,
            layout_variant=template.layout_variant,
        )

        _, reference_mode = resolve_generation_ref_paths(image_type, request)
        style_paths = resolve_request_style_reference_paths(request)
        style_reference_attached = _should_attach_style_reference(image_type, style_paths)
        iteration_base_attached = bool(
            request.human_revision.variant_iteration_base.get(image_type, {}).get(0)
        )

        prompt_result = prompt_agent.run(
            product_analysis=planning_result.product_analysis,
            image_type=image_type,
            style_profile=style_profile,
            template_type=template.template_id,
            template_inputs=inputs,
            rendered_template_prompt=template_copy_context,
            template_fields=template.fields,
            persona=plan_item.persona,
            scene=plan_item.scene,
            product_name=request.product_name,
            plan_description=plan_item.description,
            visual_identity_brief=planning_result.visual_identity_brief,
            marketplace_site_id=request.marketplace_site_id,
            forbidden_elements=request.forbidden_elements or "",
            reference_mode=reference_mode,
        )

        revision = request.human_revision
        slot_notes = revision.slot_revision_notes.get(image_type, "")
        variant_notes = revision.variant_revision_notes.get(image_type, {}).get(0, "")
        full_override = revision.prompt_overrides.get(image_type, {}).get(0)
        human_revision_active = human_revision_active_for_variant(revision, image_type, 0)
        final_prompt = resolve_final_prompt(
            prompt_result.prompt,
            slot_notes=slot_notes,
            variant_notes=variant_notes,
            full_override=full_override,
        )
        final_prompt = _finalize_generation_prompt(
            final_prompt,
            image_type,
            layout_en_block,
            reference_mode=reference_mode,
            forbidden_elements=request.forbidden_elements,
            style_reference_attached=style_reference_attached,
            iteration_base_attached=iteration_base_attached,
            plan_description=plan_item.description,
            apply_creative_plan_update=not human_revision_active,
            human_revision_active=human_revision_active,
        )
        final_prompt = append_copy_rule_to_prompt(
            final_prompt,
            inputs,
            template.fields,
            on_image_copy_language=_on_image_copy_language(request),
        )
        final_prompt = append_dimension_annotation_lock_to_prompt(
            final_prompt, image_type, inputs
        )

        generated_by_index: dict[int, GeneratedImageItem] = {}
        if "image_generation" in steps:
            resolved_refs, _, _, _ = _resolve_refs_for_slot(
                request, image_type, variant_index=0
            )
            targets = [
                (
                    f"{image_type}_{profile.profile_id}.png",
                    int(profile.width),
                    int(profile.height),
                )
                for profile in slot_profiles
            ]
            generated_list = image_tool.generate_image_multi_size(
                prompt=final_prompt,
                targets=targets,
                resolved_reference_images=resolved_refs,
            )
            for variant_index, (profile, generated) in enumerate(
                zip(slot_profiles, generated_list)
            ):
                width = int(profile.width)
                height = int(profile.height)
                generated_by_index[variant_index] = GeneratedImageItem(
                    image_type=image_type,
                    variant_index=variant_index,
                    title=prompt_result.title,
                    subtitle=prompt_result.subtitle,
                    prompt=final_prompt,
                    file_path=generated.file_path,
                    size_profile_id=profile.profile_id,
                    width=width,
                    height=height,
                )

        results: List[_SlotGenerationResult] = []
        for variant_index, profile in enumerate(slot_profiles):
            width = int(profile.width)
            height = int(profile.height)
            copy_item = {
                "image_type": image_type,
                "variant_index": variant_index,
                "title": prompt_result.title,
                "subtitle": prompt_result.subtitle,
                "size_profile_id": profile.profile_id,
                "width": width,
                "height": height,
            }
            prompt_dict = prompt_result.to_dict()
            prompt_dict["variant_index"] = variant_index
            prompt_dict["prompt"] = final_prompt
            prompt_dict["size_profile_id"] = profile.profile_id
            prompt_dict["width"] = width
            prompt_dict["height"] = height
            results.append(
                _SlotGenerationResult(
                    image_type=image_type,
                    variant_index=variant_index,
                    generated_item=generated_by_index.get(variant_index),
                    copy_item=copy_item,
                    prompt_dict=prompt_dict,
                )
            )
        return results
    except Exception as exc:
        return [
            _SlotGenerationResult(
                image_type=image_type,
                variant_index=variant_index,
                error=exc,
            )
            for variant_index in range(len(slot_profiles))
        ]


def _process_slot(
    task: PlanVariantTask,
    request: ProductImageRequest,
    planning_result: CreativePlanningResult,
    style_profile: StyleProfile,
    steps: Sequence[str],
    prompt_agent: PromptAgent,
    image_tool: ImageGenerationTool,
    llm=None,
    settings: Optional[Settings] = None,
) -> _SlotGenerationResult:
    plan_item = task.plan_item
    variant_index = task.variant_index
    image_type = plan_item.image_type

    try:
        if "prompt_agent" not in steps:
            raise RuntimeError("prompt_agent step missing from planner output")

        base_brief = _layout_brief_for_slot(
            planning_result,
            image_type,
            request,
            llm=llm,
            settings=settings,
        )
        override_id = request.template_overrides.get(image_type) or None
        default_id = planning_result.default_template_bindings.get(image_type)
        if not override_id and not default_id:
            raise ValueError(
                f"{label_for_image_type(image_type, request.generation_mode)} 未选择模板，请在 Dashboard 手动指定"
            )
        template = resolve_for_image_type(
            image_type,
            override_id,
            generation_mode=request.generation_mode,
        )
        inputs = resolve_slot_inputs(
            image_type,
            request.template_inputs_map,
            template.fields,
        )
        rendered_template_prompt = render_prompt_template(template, inputs)
        stored_layout_text = sanitize_layout_rules_text(
            request.human_revision.slot_layout_rules_text.get(image_type, "").strip()
        )
        layout_reference_brief = (
            stored_layout_text
            or base_brief
            or resolve_base_layout_rules(
                template_prompt=template.prompt_template,
                layout_variant=template.layout_variant,
            )
        )
        _, template_copy_context = resolve_effective_layout_rules(
            rendered_template_prompt,
            layout_reference_brief,
        )
        layout_en_block = render_layout_brief_to_en(
            layout_reference_brief,
            layout_variant=template.layout_variant,
        )

        _, reference_mode = resolve_generation_ref_paths(image_type, request)
        style_paths = resolve_request_style_reference_paths(request)
        style_reference_attached = _should_attach_style_reference(image_type, style_paths)
        iteration_base_attached = bool(
            request.human_revision.variant_iteration_base.get(image_type, {}).get(variant_index)
        )

        prompt_result = prompt_agent.run(
            product_analysis=planning_result.product_analysis,
            image_type=image_type,
            style_profile=style_profile,
            template_type=template.template_id,
            template_inputs=inputs,
            rendered_template_prompt=template_copy_context,
            template_fields=template.fields,
            persona=plan_item.persona,
            scene=plan_item.scene,
            product_name=request.product_name,
            plan_description=plan_item.description,
            visual_identity_brief=planning_result.visual_identity_brief,
            marketplace_site_id=request.marketplace_site_id,
            forbidden_elements=request.forbidden_elements or "",
            reference_mode=reference_mode,
        )

        revision = request.human_revision
        slot_notes = revision.slot_revision_notes.get(image_type, "")
        variant_notes = revision.variant_revision_notes.get(image_type, {}).get(variant_index, "")
        full_override = revision.prompt_overrides.get(image_type, {}).get(variant_index)
        human_revision_active = human_revision_active_for_variant(
            revision, image_type, variant_index
        )
        final_prompt = resolve_final_prompt(
            prompt_result.prompt,
            slot_notes=slot_notes,
            variant_notes=variant_notes,
            full_override=full_override,
        )

        slot_profiles = _slot_size_profiles(plan_item, request)
        size_profile = (
            size_profile_at_index(slot_profiles, variant_index)
            if normalize_generation_mode(request.generation_mode) == "aplus"
            else None
        )
        width, height, size = resolve_slot_dimensions(plan_item, size_profile=size_profile)
        final_prompt = _finalize_generation_prompt(
            final_prompt,
            image_type,
            layout_en_block,
            reference_mode=reference_mode,
            forbidden_elements=request.forbidden_elements,
            style_reference_attached=style_reference_attached,
            iteration_base_attached=iteration_base_attached,
            plan_description=plan_item.description,
            apply_creative_plan_update=not human_revision_active,
            human_revision_active=human_revision_active,
        )
        final_prompt = append_copy_rule_to_prompt(
            final_prompt,
            inputs,
            template.fields,
            on_image_copy_language=_on_image_copy_language(request),
        )
        final_prompt = append_dimension_annotation_lock_to_prompt(
            final_prompt, image_type, inputs
        )

        copy_item = {
            "image_type": image_type,
            "variant_index": variant_index,
            "title": prompt_result.title,
            "subtitle": prompt_result.subtitle,
        }
        if size_profile is not None:
            copy_item["size_profile_id"] = size_profile.profile_id
            copy_item["width"] = width
            copy_item["height"] = height

        prompt_dict = prompt_result.to_dict()
        prompt_dict["variant_index"] = variant_index
        prompt_dict["prompt"] = final_prompt
        if size_profile is not None:
            prompt_dict["size_profile_id"] = size_profile.profile_id
            prompt_dict["width"] = width
            prompt_dict["height"] = height

        generated_item: Optional[GeneratedImageItem] = None
        if "image_generation" in steps:
            resolved_refs, _, _, _ = _resolve_refs_for_slot(
                request, image_type, variant_index=variant_index
            )
            if size_profile is not None:
                output_filename = f"{image_type}_{size_profile.profile_id}.png"
            else:
                output_filename = f"{image_type}_{variant_index + 1}.png"
            generated = image_tool.generate_image(
                prompt=final_prompt,
                resolved_reference_images=resolved_refs,
                output_filename=output_filename,
                size=size,
            )
            generated_item = GeneratedImageItem(
                image_type=image_type,
                variant_index=variant_index,
                title=prompt_result.title,
                subtitle=prompt_result.subtitle,
                prompt=final_prompt,
                file_path=generated.file_path,
                size_profile_id=size_profile.profile_id if size_profile else "",
                width=width,
                height=height,
            )

        return _SlotGenerationResult(
            image_type=image_type,
            variant_index=variant_index,
            generated_item=generated_item,
            copy_item=copy_item,
            prompt_dict=prompt_dict,
        )
    except Exception as exc:
        return _SlotGenerationResult(
            image_type=image_type,
            variant_index=variant_index,
            error=exc,
        )


def _apply_slot_result(
    result: _SlotGenerationResult,
    generated_files: List[GeneratedImageItem],
    copy_items: List[dict],
    prompts: List[dict],
) -> int:
    if result.error is not None:
        logger.warning(
            "Failed image_type=%s variant=%d: %s",
            result.image_type,
            result.variant_index,
            result.error,
        )
        return 1

    if result.copy_item is not None:
        copy_items.append(result.copy_item)
    if result.prompt_dict is not None:
        prompts.append(result.prompt_dict)
    if result.generated_item is not None:
        generated_files.append(result.generated_item)
    return 0


class ProductImageWorkflow:
    """Explicitly orchestrates CreativePlanningTool, PromptAgent, ImageGenerationTool."""

    def __init__(
        self,
        settings: Settings,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
        creative_planning: Optional[CreativePlanningTool] = None,
        prompt_agent: Optional[PromptAgent] = None,
        image_generation: Optional[ImageGenerationTool] = None,
        output_dir: Optional[Path] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm
        self._output_dir = output_dir
        self._creative_planning = creative_planning
        self._prompt_agent = prompt_agent
        self._image_generation = image_generation

    def _ensure_output_dir(self, generation_mode: str | None = None) -> Path:
        if self._output_dir is not None:
            self._output_dir.mkdir(parents=True, exist_ok=True)
            return self._output_dir

        collection = output_collection_for_mode(generation_mode)
        img_cfg = get_image_generation_settings(self._settings)
        if img_cfg and normalize_generation_mode(generation_mode) == "main_image":
            collection = img_cfg.output_collection

        job_id = uuid.uuid4().hex[:12]
        root = resolve_path("data/images") / collection / job_id
        root.mkdir(parents=True, exist_ok=True)
        self._output_dir = root
        return root

    def _get_creative_planning(self) -> CreativePlanningTool:
        if self._creative_planning is None:
            self._creative_planning = CreativePlanningTool(
                settings=self._settings,
                llm=self._llm,
                vision_llm=self._vision_llm,
            )
        return self._creative_planning

    def _get_prompt_agent(self) -> PromptAgent:
        if self._prompt_agent is None:
            self._prompt_agent = PromptAgent(settings=self._settings, llm=self._llm)
        return self._prompt_agent

    @property
    def output_dir(self) -> Optional[Path]:
        return self._output_dir

    def _get_image_generation(self, output_dir: Path) -> ImageGenerationTool:
        if self._image_generation is None:
            self._image_generation = ImageGenerationTool(
                settings=self._settings,
                output_dir=output_dir,
            )
        return self._image_generation

    def plan_only(self, request: ProductImageRequest) -> CreativePlanningResult:
        """Run creative planning step only."""
        ProductImagePlanner().plan(request.task)
        style_ids = list(request.selected_style_ids or [])
        if not style_ids:
            default_id = default_shop_style_id()
            if default_id:
                style_ids = [default_id]
        style_profile = _style_profile_for_request(request)
        return self._get_creative_planning().run(
            request.to_product_info(),
            style_profile=style_profile,
            style_reference_images=request.style_reference_images,
            selected_layout_asset_ids=request.selected_layout_asset_ids,
            selected_layout_assets_by_type=request.selected_layout_assets_by_type,
            generation_mode=request.generation_mode,
        )

    def generate_images(
        self,
        request: ProductImageRequest,
        planning_result: CreativePlanningResult,
        on_progress: Optional[ProgressCallback] = None,
        image_types: Optional[List[str]] = None,
        variant_indices: Optional[List[int]] = None,
        skip_variants: Optional[Set[tuple[str, int]]] = None,
        max_concurrency: Optional[int] = None,
    ) -> tuple[List[GeneratedImageItem], List[dict], List[dict], int]:
        """Run prompt agent + image generation for all or selected image types."""
        planner_output = ProductImagePlanner().plan(request.task)
        steps = planner_output.steps
        output_dir = self._ensure_output_dir(request.generation_mode)
        prompt_agent = self._get_prompt_agent()
        image_tool = self._get_image_generation(output_dir)

        generated_files: List[GeneratedImageItem] = []
        copy_items: List[dict] = []
        prompts: List[dict] = []
        failed_count = 0

        plan_items = planning_result.image_plan
        if image_types:
            allowed = {t.strip().lower() for t in image_types}
            plan_items = [item for item in plan_items if item.image_type in allowed]

        variant_filter: Optional[Set[int]] = (
            set(variant_indices) if variant_indices is not None else None
        )
        per_type_count = images_per_type_for_mode(request.generation_mode)
        is_aplus = normalize_generation_mode(request.generation_mode) == "aplus"

        style_profile = _style_profile_for_request(request)

        if "image_generation" in steps:
            if not request.to_product_info().all_reference_paths():
                raise ValueError("生图必须上传商品参考图")

        concurrency = _resolve_max_concurrency(self._settings, max_concurrency)

        if is_aplus:
            aplus_items = [
                item
                for item in plan_items
                if _aplus_slot_needs_generation(item.image_type, per_type_count, skip_variants)
            ]
            if variant_filter is not None:
                aplus_items = [
                    item
                    for item in aplus_items
                    if any(v in variant_filter for v in range(per_type_count))
                ]

            total_outputs = sum(
                len(_slot_size_profiles(item, request)) for item in aplus_items
            )
            if total_outputs == 0:
                return generated_files, copy_items, prompts, failed_count

            output_index = 0
            for plan_item in aplus_items:
                slot_label = label_for_image_type(plan_item.image_type, request.generation_mode)
                if on_progress:
                    on_progress("prompt", output_index + 1, total_outputs, slot_label)

                slot_results = _process_aplus_slot_multi_size(
                    plan_item=plan_item,
                    request=request,
                    planning_result=planning_result,
                    style_profile=style_profile,
                    steps=steps,
                    prompt_agent=prompt_agent,
                    image_tool=image_tool,
                    llm=self._llm,
                    settings=self._settings,
                )

                for result in slot_results:
                    output_index += 1
                    detail = _progress_detail(
                        plan_item.image_type,
                        result.variant_index,
                        request.generation_mode,
                        plan_item=plan_item,
                    )
                    if on_progress:
                        on_progress("generate", output_index, total_outputs, detail)
                    failed_count += _apply_slot_result(
                        result, generated_files, copy_items, prompts
                    )
            return generated_files, copy_items, prompts, failed_count

        tasks = expand_plan_items(
            plan_items,
            count=per_type_count,
            variant_indices=variant_filter,
        )
        if skip_variants:
            tasks = [
                task
                for task in tasks
                if (task.plan_item.image_type, task.variant_index) not in skip_variants
            ]

        total_images = len(tasks)
        if total_images == 0:
            return generated_files, copy_items, prompts, failed_count

        if concurrency <= 1:
            for index, task in enumerate(tasks, start=1):
                plan_item = task.plan_item
                detail = _progress_detail(
                    plan_item.image_type,
                    task.variant_index,
                    request.generation_mode,
                    plan_item=plan_item,
                )

                if on_progress:
                    on_progress("prompt", index, total_images, detail)

                result = _process_slot(
                    task=task,
                    request=request,
                    planning_result=planning_result,
                    style_profile=style_profile,
                    steps=steps,
                    prompt_agent=prompt_agent,
                    image_tool=image_tool,
                    llm=self._llm,
                    settings=self._settings,
                )

                if on_progress:
                    on_progress("generate", index, total_images, detail)

                failed_count += _apply_slot_result(result, generated_files, copy_items, prompts)
        else:
            if on_progress:
                on_progress("prompt", 0, total_images, "并行生成中…")

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                futures = {
                    pool.submit(
                        _process_slot,
                        task,
                        request,
                        planning_result,
                        style_profile,
                        steps,
                        prompt_agent,
                        image_tool,
                        self._llm,
                        self._settings,
                    ): task
                    for task in tasks
                }
                completed = 0
                for future in as_completed(futures):
                    task = futures[future]
                    result = future.result()
                    completed += 1
                    detail = _progress_detail(
                        task.plan_item.image_type,
                        task.variant_index,
                        request.generation_mode,
                        plan_item=task.plan_item,
                    )
                    if on_progress:
                        on_progress("generate", completed, total_images, detail)
                    failed_count += _apply_slot_result(
                        result, generated_files, copy_items, prompts
                    )

        return generated_files, copy_items, prompts, failed_count

    def run(
        self,
        request: ProductImageRequest,
        on_progress: Optional[ProgressCallback] = None,
    ) -> ProductImageWorkflowResult:
        planner_output = ProductImagePlanner().plan(request.task)
        steps = planner_output.steps
        logger.info("Planner steps: %s", steps)

        output_dir = self._ensure_output_dir(request.generation_mode)
        mode_types = image_types_for_mode(request.generation_mode)
        per_type_count = images_per_type_for_mode(request.generation_mode)
        total_images = len(mode_types) * per_type_count

        if on_progress:
            on_progress("planning", 0, total_images, "creative_planning")

        planning_result = self.plan_only(request)
        image_plan_dicts = [item.to_dict() for item in planning_result.image_plan]

        generated_files, copy_items, prompts, failed_count = self.generate_images(
            request=request,
            planning_result=planning_result,
            on_progress=on_progress,
        )

        display_names = [
            label_for_image_type(item.image_type, request.generation_mode)
            for item in planning_result.image_plan
        ]
        success = failed_count == 0
        mode_label = "A+ 图" if normalize_generation_mode(request.generation_mode) == "aplus" else "商品图"
        message = f"{mode_label}生成完成。"
        if failed_count:
            message = f"{mode_label}生成完成，{failed_count} 张图片失败。"

        return ProductImageWorkflowResult(
            success=success,
            images=display_names,
            image_plan=image_plan_dicts,
            copy_items=copy_items,
            prompts=prompts,
            generated_files=generated_files,
            output_dir=str(output_dir),
            message=message,
            failed_count=failed_count,
            product_analysis=planning_result.product_analysis.to_dict(),
        )


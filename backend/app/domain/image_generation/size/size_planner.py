"""Size planner: orchestrate DeliveryConfig → GenerationConfig → ExportPlan."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, Optional, Sequence, Tuple

from backend.app.domain.shared.settings import Settings
from backend.app.domain.image_generation.generation.export_processor import ExportProcessor
from backend.app.domain.image_generation.size.image_size import resolve_slot_size_from_item
from backend.app.domain.image_generation.size.provider_capability_loader import (
    ProviderCapability,
    resolve_capability,
)
from backend.app.domain.image_generation.generation.image_postprocess import aspects_match
from backend.app.domain.image_generation.size.size_models import (
    DeliveryConfig,
    DeliveryTarget,
    ExportPlan,
    ExportStep,
    ExportStrategy,
    GenerationConfig,
    ImageUsage,
    SizePipelinePlan,
)


def _max_area_target(targets: Sequence[DeliveryTarget]) -> DeliveryTarget:
    return max(targets, key=lambda t: int(t.width) * int(t.height))


class SizePlanner:
    """Unified size decision entry: delivery requirements → generation → export."""

    def __init__(self, capability: ProviderCapability, *, settings: Optional[Settings] = None) -> None:
        self._capability = capability
        self._settings = settings

    @classmethod
    def from_settings(cls, settings: Settings) -> SizePlanner:
        return cls(resolve_capability(settings), settings=settings)

    @classmethod
    def with_default_capability(cls) -> SizePlanner:
        return cls(resolve_capability())

    @property
    def capability(self) -> ProviderCapability:
        return self._capability

    def validate_delivery(self, delivery: DeliveryConfig) -> None:
        """Raise if delivery cannot be satisfied by current provider capability."""
        self.plan(delivery)

    def plan(self, delivery: DeliveryConfig) -> SizePipelinePlan:
        if delivery.is_multi:
            return self.plan_multi(delivery)
        return self.plan_single(delivery)

    def plan_single(self, delivery: DeliveryConfig) -> SizePipelinePlan:
        if not delivery.targets:
            raise ValueError("DeliveryConfig.targets 不能为空")
        if delivery.is_multi:
            raise ValueError("plan_single 仅适用于单尺寸交付")

        target = delivery.targets[0]
        generation = GenerationConfig.from_delivery(
            delivery,
            self._capability,
            settings=self._settings,
        )

        steps: Tuple[ExportStep, ...] = ()
        if generation.needs_export:
            steps = (
                ExportStep(
                    ExportStrategy.FIT_AND_PAD,
                    target.width,
                    target.height,
                    fill=delivery.fill_color,
                ),
            )

        export_plans = (
            ExportPlan(
                steps=steps,
                output_filename="",
                delivery=target,
            ),
        )
        return SizePipelinePlan(
            delivery=delivery,
            generation=generation,
            export_plans=export_plans,
        )

    def plan_multi(self, delivery: DeliveryConfig) -> SizePipelinePlan:
        """One generation at max-area master; same-aspect SCALE or OUTPAINT metadata."""
        if not delivery.is_multi:
            raise ValueError("plan_multi 需要多个交付尺寸")

        master = _max_area_target(delivery.targets)
        content_canvas = delivery.content_canvas or (master.width, master.height)
        canvas_w, canvas_h = int(content_canvas[0]), int(content_canvas[1])
        delivery = replace(delivery, content_canvas=(canvas_w, canvas_h))

        master_single = DeliveryConfig(
            usage=delivery.usage,
            targets=(
                DeliveryTarget(
                    profile_id=master.profile_id,
                    width=canvas_w,
                    height=canvas_h,
                    label=master.label,
                ),
            ),
            content_canvas=(canvas_w, canvas_h),
            size_mode=delivery.size_mode,
            fill_color=delivery.fill_color,
        )
        generation = GenerationConfig.from_delivery(
            master_single,
            self._capability,
            settings=self._settings,
        )

        shared_export_steps: Tuple[ExportStep, ...] = ()
        if generation.needs_export:
            shared_export_steps = (
                ExportStep(
                    ExportStrategy.FIT_AND_PAD,
                    canvas_w,
                    canvas_h,
                    fill=delivery.fill_color,
                ),
            )

        export_plans: list[ExportPlan] = []
        for target in delivery.targets:
            if int(target.width) == canvas_w and int(target.height) == canvas_h:
                steps: Tuple[ExportStep, ...] = ()
            elif aspects_match(canvas_w, canvas_h, target.width, target.height):
                steps = (
                    ExportStep(
                        ExportStrategy.SCALE,
                        target.width,
                        target.height,
                        fill=delivery.fill_color,
                    ),
                )
            else:
                steps = (
                    ExportStep(
                        ExportStrategy.OUTPAINT,
                        target.width,
                        target.height,
                        fill=delivery.fill_color,
                    ),
                )
            export_plans.append(
                ExportPlan(
                    steps=steps,
                    output_filename=str(target.profile_id or ""),
                    delivery=target,
                )
            )

        return SizePipelinePlan(
            delivery=delivery,
            generation=generation,
            export_plans=tuple(export_plans),
            shared_export_steps=shared_export_steps,
        )

    @classmethod
    def from_plan_item(
        cls,
        item: Dict[str, Any],
        settings: Optional[Settings] = None,
        *,
        generation_mode: str | None = None,
        variant_index: int = 0,
    ) -> SizePipelinePlan:
        planner = cls.from_settings(settings) if settings else cls.with_default_capability()
        image_type = str(item.get("image_type") or "")
        usage = ImageUsage.from_context(
            generation_mode=generation_mode or item.get("generation_mode"),
            image_type=image_type,
            variant_index=variant_index,
        )
        slot_result = resolve_slot_size_from_item(item, image_type)
        delivery = DeliveryConfig.from_slot_result(usage, slot_result)
        return planner.plan(delivery)

    @classmethod
    def from_single_size(
        cls,
        width: int,
        height: int,
        settings: Optional[Settings] = None,
        *,
        usage: Optional[ImageUsage] = None,
    ) -> SizePipelinePlan:
        planner = cls.from_settings(settings) if settings else cls.with_default_capability()
        delivery = DeliveryConfig.from_dimensions(
            usage or ImageUsage(mode="main_image", slot=""),
            width,
            height,
        )
        return planner.plan_single(delivery)

    @classmethod
    def from_multi_targets(
        cls,
        targets: Sequence[Tuple[str, int, int]],
        settings: Optional[Settings] = None,
        *,
        usage: Optional[ImageUsage] = None,
    ) -> SizePipelinePlan:
        planner = cls.from_settings(settings) if settings else cls.with_default_capability()
        delivery = DeliveryConfig.from_multi_targets(
            usage or ImageUsage(mode="aplus", slot=""),
            targets,
        )
        return planner.plan_multi(delivery)


def apply_pipeline(
    processor: ExportProcessor,
    image_bytes: bytes,
    pipeline: SizePipelinePlan,
) -> Dict[str, bytes]:
    """Run export plans; multi-size uses shared fit_and_pad prefix once."""
    if pipeline.delivery.is_multi:
        current = image_bytes
        for step in pipeline.shared_export_steps:
            current = processor.apply_step(current, step)

        keyed: Dict[str, bytes] = {}
        for export_plan in pipeline.export_plans:
            filename = export_plan.output_filename or "output.png"
            output = current
            for step in export_plan.steps:
                output = processor.apply_step(output, step)
            keyed[filename] = output
        return keyed

    export_plan = pipeline.export_plans[0]
    filename = export_plan.output_filename or "output.png"
    output = processor.apply(image_bytes, export_plan)
    return {filename: output}

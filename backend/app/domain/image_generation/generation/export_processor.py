"""Export processor: crop/pad strategy chain from API canvas to delivery sizes."""

from __future__ import annotations

from typing import Dict, Tuple

from backend.app.domain.image_generation.generation.image_postprocess import (
    ImagePostprocessError,
    center_crop_to_size,
    center_pad_to_size,
    fit_and_pad_to_size,
    scale_to_size,
)
from backend.app.domain.image_generation.size.size_models import (
    ExportPlan,
    ExportStep,
    ExportStrategy,
)


class ExportProcessor:
    """Apply export steps to transform provider output into delivery-sized images."""

    def apply_step(self, image_bytes: bytes, step: ExportStep) -> bytes:
        if step.strategy == ExportStrategy.NONE:
            return image_bytes
        if step.strategy == ExportStrategy.CENTER_CROP:
            return center_crop_to_size(image_bytes, step.target_w, step.target_h)
        if step.strategy == ExportStrategy.FIT_AND_PAD:
            return fit_and_pad_to_size(
                image_bytes,
                step.target_w,
                step.target_h,
                fill=step.fill,
            )
        if step.strategy == ExportStrategy.CENTER_PAD:
            return center_pad_to_size(
                image_bytes,
                step.target_w,
                step.target_h,
                fill=step.fill,
            )
        if step.strategy == ExportStrategy.SCALE:
            return scale_to_size(image_bytes, step.target_w, step.target_h)
        if step.strategy == ExportStrategy.OUTPAINT:
            raise ImagePostprocessError(
                "OUTPAINT requires a second generate_image call; handled by ImageGenerationTool"
            )
        raise ImagePostprocessError(f"unknown export strategy: {step.strategy!r}")

    def apply(self, image_bytes: bytes, plan: ExportPlan) -> bytes:
        current = image_bytes
        for step in plan.steps:
            current = self.apply_step(current, step)
        return current

    def apply_multi(
        self,
        image_bytes: bytes,
        plans: Tuple[ExportPlan, ...],
        *,
        shared_prefix_steps: Tuple[ExportStep, ...] = (),
    ) -> Dict[str, bytes]:
        """Apply shared prefix steps once, then per-plan suffix steps."""
        current = image_bytes
        for step in shared_prefix_steps:
            current = self.apply_step(current, step)

        results: Dict[str, bytes] = {}
        for plan in plans:
            output = current
            for step in plan.steps:
                output = self.apply_step(output, step)
            results[plan.output_filename] = output
        return results

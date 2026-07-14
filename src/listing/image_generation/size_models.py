"""Frozen dataclasses for the layered image size pipeline."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Literal, Optional, Sequence, Tuple

from src.listing.image_generation.dto import SizeProfile
from src.listing.image_generation.mode_registry import normalize_generation_mode
from src.listing.image_generation.provider_capability_loader import (
    DEFAULT_ALIGN_STEP,
    DEFAULT_MAX_PIXELS,
    DEFAULT_MAX_SIDE,
    DEFAULT_MIN_PIXELS,
    ProviderCapability,
)
from src.listing.image_generation.slot_dimensions import resolve_aplus_content_dimensions

if TYPE_CHECKING:
    from src.listing.image_generation.image_size import SlotSizeResult

ImageGenerationMode = Literal["main_image", "aplus"]


@dataclass(frozen=True)
class ImageUsage:
    mode: ImageGenerationMode
    slot: str
    variant_index: int = 0

    @classmethod
    def from_context(
        cls,
        *,
        generation_mode: str | None,
        image_type: str,
        variant_index: int = 0,
    ) -> ImageUsage:
        return cls(
            mode=normalize_generation_mode(generation_mode),
            slot=(image_type or "").strip(),
            variant_index=int(variant_index),
        )


@dataclass(frozen=True)
class DeliveryTarget:
    profile_id: str
    width: int
    height: int
    label: str = ""

    @classmethod
    def from_size_profile(cls, profile: SizeProfile) -> DeliveryTarget:
        return cls(
            profile_id=str(profile.profile_id or "").strip(),
            width=int(profile.width),
            height=int(profile.height),
            label=str(profile.label or "").strip(),
        )

    @classmethod
    def single(cls, width: int, height: int, *, label: str = "") -> DeliveryTarget:
        return cls(profile_id="", width=int(width), height=int(height), label=label)


@dataclass(frozen=True)
class DeliveryConfig:
    usage: ImageUsage
    targets: Tuple[DeliveryTarget, ...]
    content_canvas: Optional[Tuple[int, int]] = None
    size_mode: str = "auto"
    fill_color: str = "#FFFFFF"

    @property
    def is_multi(self) -> bool:
        return len(self.targets) > 1

    @classmethod
    def from_slot_result(
        cls,
        usage: ImageUsage,
        result: "SlotSizeResult",
        *,
        fill_color: str = "#FFFFFF",
    ) -> DeliveryConfig:
        if result.size_profiles:
            targets = tuple(DeliveryTarget.from_size_profile(p) for p in result.size_profiles)
            content = (int(result.content_width), int(result.content_height))
        else:
            targets = (DeliveryTarget.single(result.width, result.height, label=result.display_label),)
            content = None
        return cls(
            usage=usage,
            targets=targets,
            content_canvas=content,
            size_mode=str(result.size_mode or "auto"),
            fill_color=fill_color,
        )

    @classmethod
    def from_dimensions(
        cls,
        usage: ImageUsage,
        width: int,
        height: int,
        *,
        size_mode: str = "custom",
        fill_color: str = "#FFFFFF",
    ) -> DeliveryConfig:
        return cls(
            usage=usage,
            targets=(DeliveryTarget.single(width, height),),
            content_canvas=None,
            size_mode=size_mode,
            fill_color=fill_color,
        )

    @classmethod
    def from_multi_targets(
        cls,
        usage: ImageUsage,
        targets: Sequence[Tuple[str, int, int]],
        *,
        size_mode: str = "custom",
        fill_color: str = "#FFFFFF",
    ) -> DeliveryConfig:
        delivery_targets = tuple(
            DeliveryTarget(profile_id=pid or "", width=int(w), height=int(h))
            for pid, w, h in targets
        )
        if not delivery_targets:
            raise ValueError("至少需要一个交付尺寸")
        profiles = [
            SizeProfile(
                profile_id=t.profile_id or f"size_{index}",
                label=t.label or f"{t.width}x{t.height}",
                width=t.width,
                height=t.height,
            )
            for index, t in enumerate(delivery_targets)
        ]
        content_w, content_h = resolve_aplus_content_dimensions(profiles)
        return cls(
            usage=usage,
            targets=delivery_targets,
            content_canvas=(content_w, content_h),
            size_mode=size_mode,
            fill_color=fill_color,
        )


@dataclass(frozen=True)
class GenerationConfig:
    width: int
    height: int
    size_param: str
    source_delivery: Optional[DeliveryTarget] = None
    source_content_canvas: Optional[Tuple[int, int]] = None
    needs_export: bool = False

    @classmethod
    def from_dimensions(
        cls,
        target_width: int,
        target_height: int,
        capability: ProviderCapability,
        *,
        settings=None,
        source_delivery: Optional[DeliveryTarget] = None,
        source_content_canvas: Optional[Tuple[int, int]] = None,
    ) -> GenerationConfig:
        if capability.discrete_sizes:
            api_w, api_h, needs_export = _resolve_discrete_canvas(
                target_width,
                target_height,
                capability,
            )
        else:
            api_w, api_h, needs_export = compute_generation_canvas(
                target_width,
                target_height,
                min_pixels=capability.effective_min_pixels(settings),
                max_pixels=capability.max_pixels,
                max_side=capability.max_side,
                align_step=capability.align_step,
            )
        return cls(
            width=api_w,
            height=api_h,
            size_param=f"{api_w}x{api_h}",
            source_delivery=source_delivery,
            source_content_canvas=source_content_canvas,
            needs_export=needs_export,
        )

    @classmethod
    def from_delivery(
        cls,
        delivery: DeliveryConfig,
        capability: ProviderCapability,
        *,
        settings=None,
    ) -> GenerationConfig:
        if delivery.is_multi:
            if not delivery.content_canvas:
                raise ValueError("多尺寸交付需提供 content_canvas")
            content_w, content_h = delivery.content_canvas
            return cls.from_dimensions(
                content_w,
                content_h,
                capability,
                settings=settings,
                source_content_canvas=(content_w, content_h),
            )

        target = delivery.targets[0]
        return cls.from_dimensions(
            target.width,
            target.height,
            capability,
            settings=settings,
            source_delivery=target,
        )


def _align_dimension(value: float, step: int = DEFAULT_ALIGN_STEP) -> int:
    step = max(1, int(step))
    aligned = max(step, int(math.ceil(value / step)) * step)
    return aligned


def _align_down(value: float, step: int = DEFAULT_ALIGN_STEP) -> int:
    step = max(1, int(step))
    aligned = int(math.floor(value / step)) * step
    return max(step, aligned)


def compute_generation_canvas(
    target_width: int,
    target_height: int,
    *,
    min_pixels: int = DEFAULT_MIN_PIXELS,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    max_side: int = DEFAULT_MAX_SIDE,
    align_step: int = DEFAULT_ALIGN_STEP,
) -> Tuple[int, int, bool]:
    """Return (api_w, api_h, needs_export) for provider + post-process."""
    target_w = int(target_width)
    target_h = int(target_height)
    if target_w <= 0 or target_h <= 0:
        raise ValueError("target width/height must be positive integers")

    aspect = target_w / target_h
    api_w = float(target_w)
    api_h = float(target_h)

    if api_w * api_h < min_pixels:
        scale = (min_pixels / (api_w * api_h)) ** 0.5
        api_w *= scale
        api_h *= scale

    api_w = float(_align_dimension(api_w, align_step))
    api_h = float(_align_dimension(api_h, align_step))

    while api_w * api_h < min_pixels:
        api_w = float(_align_dimension(api_w + align_step, align_step))
        api_h = float(_align_dimension(api_w / aspect, align_step))

    while api_w > max_side or api_h > max_side or api_w * api_h > max_pixels:
        shrink = 0.98
        api_w = float(_align_dimension(api_w * shrink, align_step))
        api_h = float(_align_dimension(api_w / aspect, align_step))
        if api_w < target_w or api_h < target_h:
            raise ValueError(
                f"无法在 provider 限制内为 {target_w}x{target_h} 构造合法 API 画布"
            )
        if api_w <= align_step or api_h <= align_step:
            raise ValueError(
                f"无法在 provider 限制内为 {target_w}x{target_h} 构造合法 API 画布"
            )

    while api_w < target_w or api_h < target_h:
        api_w = float(_align_dimension(api_w + align_step, align_step))
        api_h = float(_align_dimension(api_w / aspect, align_step))
        if api_w * api_h < min_pixels:
            while api_w * api_h < min_pixels:
                api_w = float(_align_dimension(api_w + align_step, align_step))
                api_h = float(_align_dimension(api_w / aspect, align_step))

    needs_export = int(api_w) != target_w or int(api_h) != target_h
    return int(api_w), int(api_h), needs_export


def _parse_size_pair(size: str) -> Tuple[int, int]:
    raw = (size or "").strip().lower()
    if "x" not in raw:
        raise ValueError(f"invalid discrete size: {size!r}")
    w_str, h_str = raw.split("x", 1)
    return int(w_str), int(h_str)


def _resolve_discrete_canvas(
    target_width: int,
    target_height: int,
    capability: ProviderCapability,
) -> Tuple[int, int, bool]:
    target_aspect = target_width / target_height
    best: Optional[Tuple[int, int, float]] = None

    for discrete in capability.discrete_sizes:
        w, h = _parse_size_pair(discrete)
        if w <= 0 or h <= 0:
            continue
        if w < target_width or h < target_height:
            continue
        aspect = w / h
        rel_err = abs(aspect - target_aspect) / target_aspect
        if best is None or rel_err < best[2]:
            best = (w, h, rel_err)

    if best is None:
        raise ValueError(
            f"无可用离散尺寸满足交付 {target_width}x{target_height}，"
            f"可选: {', '.join(capability.discrete_sizes)}"
        )

    api_w, api_h = best[0], best[1]
    needs_export = api_w != target_width or api_h != target_height
    return api_w, api_h, needs_export


class ExportStrategy(str, Enum):
    NONE = "none"
    CENTER_CROP = "center_crop"
    FIT_AND_PAD = "fit_and_pad"
    CENTER_PAD = "center_pad"


@dataclass(frozen=True)
class ExportStep:
    strategy: ExportStrategy
    target_w: int
    target_h: int
    fill: str = "#FFFFFF"


@dataclass(frozen=True)
class ExportPlan:
    steps: Tuple[ExportStep, ...]
    output_filename: str
    delivery: DeliveryTarget


@dataclass(frozen=True)
class SizePipelinePlan:
    delivery: DeliveryConfig
    generation: GenerationConfig
    export_plans: Tuple[ExportPlan, ...]
    shared_export_steps: Tuple[ExportStep, ...] = ()

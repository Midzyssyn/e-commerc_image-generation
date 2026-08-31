"""Image generation tool: unified entry with provider switching."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from backend.app.domain.shared.settings import Settings, get_image_generation_settings
from backend.app.domain.image_generation.dto import GeneratedImage
from backend.app.domain.image_generation.generation.export_processor import ExportProcessor
from backend.app.domain.image_generation.generation.image_loader import resolve_product_images
from backend.app.domain.image_generation.generation.image_postprocess import (
    aspects_match,
    contain_on_canvas,
    fit_and_pad_to_size,
    scale_to_size,
)
from backend.app.domain.image_generation.size.size_models import ImageUsage
from backend.app.domain.image_generation.size.size_planner import SizePlanner, apply_pipeline
from backend.app.domain.image_generation.providers.image_provider_factory import ImageProviderFactory

logger = logging.getLogger(__name__)

_OUTPAINT_PROMPT = (
    "OUTPAINT / FRAME EXTEND (CRITICAL): The reference image shows the finished "
    "design centered on a temporary gray pad. Seamlessly extend the background, "
    "panels, lighting, and scene to fill the entire frame edge-to-edge. Keep the "
    "centered product and all existing design content visually identical—do not "
    "restyle, recolor, or redesign the product. Fill every padded margin; no white "
    "letterbox bars, no empty gray borders, no watermarks, no new text or logos."
)


def _parse_target_size(size: Optional[str], default_size: str) -> Tuple[int, int]:
    raw = (size or default_size or "").strip()
    if "x" not in raw.lower():
        raise ValueError(f"invalid image size: {raw!r}")
    width_str, height_str = raw.lower().split("x", 1)
    target_w = int(width_str)
    target_h = int(height_str)
    if target_w <= 0 or target_h <= 0:
        raise ValueError(f"invalid image size: {raw!r}")
    return target_w, target_h


class ImageGenerationTool:
    """Generate and persist product images via configured provider."""

    def __init__(
        self,
        settings: Settings,
        output_dir: Path,
    ) -> None:
        self._settings = settings
        self._output_dir = output_dir
        self._provider = ImageProviderFactory.create(settings)
        self._planner = SizePlanner.from_settings(settings)
        self._export_processor = ExportProcessor()

    def generate_image(
        self,
        prompt: str,
        reference_images: Optional[List[str]] = None,
        reference_image: Optional[str] = None,
        resolved_reference_images: Optional[List[Tuple[bytes, str]]] = None,
        output_filename: str = "generated.png",
        size: Optional[str] = None,
    ) -> GeneratedImage:
        if resolved_reference_images:
            ref_tuples = resolved_reference_images
        else:
            paths = list(reference_images or [])
            if reference_image and reference_image not in paths:
                paths.insert(0, reference_image)
            if not paths:
                raise ValueError("生图必须提供至少一张商品参考图")
            resolved_list = resolve_product_images(paths)
            ref_tuples = [(r.data, r.mime_type) for r in resolved_list]

        img_cfg = get_image_generation_settings(self._settings)
        default_size = img_cfg.size if img_cfg else "1024x1024"
        target_w, target_h = _parse_target_size(size, default_size)

        pipeline = self._planner.from_single_size(
            target_w,
            target_h,
            self._settings,
        )
        export_plan = replace(pipeline.export_plans[0], output_filename=output_filename)
        pipeline = replace(pipeline, export_plans=(export_plan,))

        response = self._provider.generate_image(
            prompt=prompt,
            reference_images=ref_tuples,
            size=pipeline.generation.size_param,
        )

        if pipeline.generation.needs_export:
            logger.info(
                "Image fit: target %dx%d -> API %s -> delivery %dx%d",
                target_w,
                target_h,
                pipeline.generation.size_param,
                target_w,
                target_h,
            )
        elif size:
            logger.debug("Image size: target %dx%d matches API canvas", target_w, target_h)

        exported = apply_pipeline(self._export_processor, response.image_bytes, pipeline)
        image_bytes = exported[output_filename]

        self._output_dir.mkdir(parents=True, exist_ok=True)
        out_path = self._output_dir / output_filename
        out_path.write_bytes(image_bytes)

        return GeneratedImage(
            file_path=str(out_path),
            mime_type=response.mime_type,
            provider=response.provider,
            model=response.model,
        )

    def generate_image_multi_size(
        self,
        prompt: str,
        targets: Sequence[Tuple[str, int, int]],
        reference_images: Optional[List[str]] = None,
        reference_image: Optional[str] = None,
        resolved_reference_images: Optional[List[Tuple[bytes, str]]] = None,
    ) -> List[GeneratedImage]:
        """Generate once at master canvas; scale same-aspect or outpaint other aspects."""
        if not targets:
            raise ValueError("至少需要一个交付尺寸")

        if resolved_reference_images:
            ref_tuples = resolved_reference_images
        else:
            paths = list(reference_images or [])
            if reference_image and reference_image not in paths:
                paths.insert(0, reference_image)
            if not paths:
                raise ValueError("生图必须提供至少一张商品参考图")
            resolved_list = resolve_product_images(paths)
            ref_tuples = [(r.data, r.mime_type) for r in resolved_list]

        pipeline = SizePlanner.from_multi_targets(
            targets,
            self._settings,
            usage=ImageUsage(mode="aplus", slot=""),
        )
        canvas = pipeline.delivery.content_canvas
        if canvas is None:
            raise ValueError("A+ multi-size 缺少 content_canvas")
        canvas_w, canvas_h = int(canvas[0]), int(canvas[1])

        response = self._provider.generate_image(
            prompt=prompt,
            reference_images=ref_tuples,
            size=pipeline.generation.size_param,
        )

        master_bytes = response.image_bytes
        for step in pipeline.shared_export_steps:
            master_bytes = self._export_processor.apply_step(master_bytes, step)

        logger.info(
            "Image multi-size: API %s -> master %dx%d -> %d deliveries",
            pipeline.generation.size_param,
            canvas_w,
            canvas_h,
            len(targets),
        )

        self._output_dir.mkdir(parents=True, exist_ok=True)
        results: List[GeneratedImage] = []
        provider_name = response.provider
        model_name = response.model
        mime_type = response.mime_type

        for output_filename, target_w, target_h in targets:
            tw, th = int(target_w), int(target_h)
            if tw == canvas_w and th == canvas_h:
                delivery_bytes = master_bytes
            elif aspects_match(canvas_w, canvas_h, tw, th):
                delivery_bytes = scale_to_size(master_bytes, tw, th)
            else:
                seed = contain_on_canvas(master_bytes, tw, th, fill="#C8C8C8")
                target_pipeline = self._planner.from_single_size(
                    tw,
                    th,
                    self._settings,
                    usage=ImageUsage(mode="aplus", slot=""),
                )
                outpaint_response = self._provider.generate_image(
                    prompt=_OUTPAINT_PROMPT,
                    reference_images=[(seed, "image/png")],
                    size=target_pipeline.generation.size_param,
                )
                provider_name = outpaint_response.provider
                model_name = outpaint_response.model
                mime_type = outpaint_response.mime_type
                delivery_bytes = fit_and_pad_to_size(
                    outpaint_response.image_bytes,
                    tw,
                    th,
                    fill="#FFFFFF",
                )
                logger.info(
                    "Image outpaint: master %dx%d -> seed/target %dx%d via API %s",
                    canvas_w,
                    canvas_h,
                    tw,
                    th,
                    target_pipeline.generation.size_param,
                )

            out_path = self._output_dir / output_filename
            out_path.write_bytes(delivery_bytes)
            results.append(
                GeneratedImage(
                    file_path=str(out_path),
                    mime_type=mime_type,
                    provider=provider_name,
                    model=model_name,
                )
            )

        return results

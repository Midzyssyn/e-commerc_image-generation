"""Image generation tool: unified entry with provider switching."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from src.core.settings import Settings, get_image_generation_settings
from src.listing.image_generation.api_size_resolver import (
    DEFAULT_SEEDREAM_MIN_PIXELS,
    resolve_api_canvas,
)
from src.listing.image_generation.dto import GeneratedImage
from src.listing.image_generation.image_loader import resolve_product_images
from src.listing.image_generation.image_postprocess import (
    ImagePostprocessError,
    center_crop_to_size,
    center_pad_to_size,
    fit_and_pad_to_size,
)
from src.listing.image_generation.slot_dimensions import resolve_aplus_content_dimensions
from src.listing.image_generation.providers.image_provider_factory import ImageProviderFactory

logger = logging.getLogger(__name__)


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


def _seedream_min_pixels(settings: Settings) -> int:
    img_cfg = get_image_generation_settings(settings)
    if img_cfg is None:
        return DEFAULT_SEEDREAM_MIN_PIXELS
    raw = getattr(img_cfg, "seedream_min_pixels", DEFAULT_SEEDREAM_MIN_PIXELS)
    if isinstance(raw, int):
        return raw
    try:
        return int(raw)
    except (TypeError, ValueError):
        return DEFAULT_SEEDREAM_MIN_PIXELS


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
        min_pixels = _seedream_min_pixels(self._settings)
        api_w, api_h, api_size, needs_crop = resolve_api_canvas(
            target_w,
            target_h,
            min_pixels=min_pixels,
        )

        response = self._provider.generate_image(
            prompt=prompt,
            reference_images=ref_tuples,
            size=api_size,
        )

        image_bytes = response.image_bytes
        if needs_crop:
            image_bytes = center_crop_to_size(image_bytes, target_w, target_h)
            logger.info(
                "Image crop: target %dx%d -> API %s -> delivery %dx%d",
                target_w,
                target_h,
                api_size,
                target_w,
                target_h,
            )
        elif size:
            logger.debug("Image size: target %dx%d matches API canvas", target_w, target_h)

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
        """Generate once at min(target) content size; pad to larger delivery sizes."""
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

        class _ProfileSize:
            def __init__(self, width: int, height: int) -> None:
                self.width = width
                self.height = height

        profile_sizes = [_ProfileSize(w, h) for _, w, h in targets]
        content_w, content_h = resolve_aplus_content_dimensions(profile_sizes)

        for _, target_w, target_h in targets:
            if target_w < content_w or target_h < content_h:
                raise ImagePostprocessError(
                    f"交付尺寸 {target_w}x{target_h} 小于内容画布 {content_w}x{content_h}，"
                    "请确保较小尺寸为 min(宽)×min(高)"
                )

        min_pixels = _seedream_min_pixels(self._settings)
        api_w, api_h, api_size, needs_crop = resolve_api_canvas(
            content_w,
            content_h,
            min_pixels=min_pixels,
        )

        response = self._provider.generate_image(
            prompt=prompt,
            reference_images=ref_tuples,
            size=api_size,
        )

        content_bytes = fit_and_pad_to_size(response.image_bytes, content_w, content_h)
        if api_size != f"{content_w}x{content_h}":
            logger.info(
                "Image fit: API %s -> content %dx%d (no crop)",
                api_size,
                content_w,
                content_h,
            )

        self._output_dir.mkdir(parents=True, exist_ok=True)
        results: List[GeneratedImage] = []
        for output_filename, target_w, target_h in targets:
            if target_w == content_w and target_h == content_h:
                delivery_bytes = content_bytes
            else:
                delivery_bytes = center_pad_to_size(
                    content_bytes,
                    target_w,
                    target_h,
                    fill="#FFFFFF",
                )
                logger.info(
                    "Image pad: content %dx%d -> delivery %dx%d",
                    content_w,
                    content_h,
                    target_w,
                    target_h,
                )

            out_path = self._output_dir / output_filename
            out_path.write_bytes(delivery_bytes)
            results.append(
                GeneratedImage(
                    file_path=str(out_path),
                    mime_type=response.mime_type,
                    provider=response.provider,
                    model=response.model,
                )
            )

        return results

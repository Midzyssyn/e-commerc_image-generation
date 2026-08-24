"""Route product reference images to analysis vs per-slot image generation."""

from __future__ import annotations

from typing import List, Literal, Optional, Sequence, Tuple, Union

from backend.app.domain.image_generation.dto import MAX_REFERENCE_IMAGES, ProductImageRequest, ProductInfo

ReferenceStrategy = Literal["composition", "detail", "detail_with_fallback"]
ReferencePromptMode = Literal[
    "detail",
    "composition",
    "composition_with_detail",
    "detail_fallback",
]

COMPOSITION_IMAGE_TYPES: Tuple[str, ...] = (
    "usage_scenario",
    "product_scene",
    "features_attributes",
    "product_purpose",
    "aplus_usage_scene",
)

DETAIL_IMAGE_TYPES: Tuple[str, ...] = (
    "white_bg",
    "product_material",
    "product_dimensions",
    "operation_steps",
    "aplus_product_details",
    "aplus_operation_steps",
)

DETAIL_WITH_FALLBACK_IMAGE_TYPES: Tuple[str, ...] = (
    "aplus_brand_story",
    "aplus_selling_points",
    "aplus_advantage_comparison",
)


def _dedupe_paths(paths: Sequence[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for raw in paths:
        path = str(raw or "").strip()
        if not path or path in seen:
            continue
        seen.add(path)
        result.append(path)
    return result


def normalize_product_reference_paths(
    product_images: Optional[Sequence[str]] = None,
    product_image: Optional[str] = None,
    product_detail_images: Optional[Sequence[str]] = None,
    product_composition_images: Optional[Sequence[str]] = None,
) -> Tuple[List[str], List[str]]:
    """Return (detail_paths, composition_paths) with legacy product_images → detail."""
    detail = _dedupe_paths(list(product_detail_images or []))
    composition = _dedupe_paths(list(product_composition_images or []))

    legacy = _dedupe_paths(list(product_images or []))
    if product_image and str(product_image).strip():
        legacy = _dedupe_paths([str(product_image).strip(), *legacy])

    if not detail and legacy:
        detail = legacy

    return detail, composition


def detail_reference_paths_from_request(request: ProductImageRequest) -> List[str]:
    detail, _ = normalize_product_reference_paths(
        product_images=request.product_images,
        product_image=request.product_image,
        product_detail_images=request.product_detail_images,
        product_composition_images=request.product_composition_images,
    )
    return detail


def composition_reference_paths_from_request(request: ProductImageRequest) -> List[str]:
    _, composition = normalize_product_reference_paths(
        product_images=request.product_images,
        product_image=request.product_image,
        product_detail_images=request.product_detail_images,
        product_composition_images=request.product_composition_images,
    )
    return composition


def all_analysis_reference_paths(
    request_or_info: Union[ProductImageRequest, ProductInfo],
) -> List[str]:
    """All product refs for VLM visual identity (detail + composition, deduped)."""
    if isinstance(request_or_info, ProductImageRequest):
        detail = detail_reference_paths_from_request(request_or_info)
        composition = composition_reference_paths_from_request(request_or_info)
    else:
        info = request_or_info
        detail, composition = normalize_product_reference_paths(
            product_images=info.product_images,
            product_image=info.product_image,
            product_detail_images=info.product_detail_images,
            product_composition_images=info.product_composition_images,
        )
    return _dedupe_paths([*detail, *composition])


def reference_strategy_for_image_type(image_type: str) -> ReferenceStrategy:
    normalized = (image_type or "").strip().lower()
    if normalized in COMPOSITION_IMAGE_TYPES:
        return "composition"
    if normalized in DETAIL_IMAGE_TYPES:
        return "detail"
    if normalized in DETAIL_WITH_FALLBACK_IMAGE_TYPES:
        return "detail_with_fallback"
    return "detail_with_fallback"


def resolve_generation_ref_paths(
    image_type: str,
    request: ProductImageRequest,
) -> Tuple[List[str], ReferencePromptMode]:
    """Return (paths for Seedream, reference_prompt_mode)."""
    detail = detail_reference_paths_from_request(request)
    composition = composition_reference_paths_from_request(request)
    strategy = reference_strategy_for_image_type(image_type)

    if strategy == "composition":
        if composition and detail:
            merged = _dedupe_paths([*composition, *detail])
            return merged[:MAX_REFERENCE_IMAGES], "composition_with_detail"
        if composition:
            return composition[:MAX_REFERENCE_IMAGES], "composition"
        if detail:
            return detail[:MAX_REFERENCE_IMAGES], "detail_fallback"
        return [], "composition"

    if strategy == "detail":
        if detail:
            return detail[:MAX_REFERENCE_IMAGES], "detail"
        if composition:
            return composition[:MAX_REFERENCE_IMAGES], "detail"
        return [], "detail"

    # detail_with_fallback
    if detail:
        return detail[:MAX_REFERENCE_IMAGES], "detail"
    if composition:
        return composition[:MAX_REFERENCE_IMAGES], "detail"
    return [], "detail"


def uses_detail_fallback_for_composition(image_type: str, request: ProductImageRequest) -> bool:
    _, mode = resolve_generation_ref_paths(image_type, request)
    return mode == "detail_fallback"

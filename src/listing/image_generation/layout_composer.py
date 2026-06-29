"""Compose layout rules from Layout DSL assets."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from src.listing.image_generation.dto import DEFAULT_IMAGE_TYPES, LayoutAsset, LayoutReferenceResult
from src.listing.image_generation.layout_dsl_loader import get_layout_asset
from src.listing.image_generation.mode_registry import image_types_for_mode


def _allowed_types(allowed_image_types: Optional[Sequence[str]] = None) -> Tuple[str, ...]:
    if allowed_image_types:
        return tuple(allowed_image_types)
    return DEFAULT_IMAGE_TYPES


def resolve_layout_asset_by_variant(layout_variant: str) -> Optional[LayoutAsset]:
    """Resolve builtin layout asset by template layout_variant (asset_id matches variant)."""
    variant = (layout_variant or "").strip()
    if not variant:
        return None
    try:
        return get_layout_asset(variant)
    except KeyError:
        return None


def compose_layout_from_variant(layout_variant: str) -> LayoutReferenceResult:
    """Build layout brief from style_dsl asset keyed by layout_variant."""
    asset = resolve_layout_asset_by_variant(layout_variant)
    if asset is None:
        return LayoutReferenceResult()
    zh = (asset.prompt_fragment_zh or "").strip()
    en = (asset.prompt_fragment or "").strip()
    if not zh and not en:
        return LayoutReferenceResult()
    return LayoutReferenceResult(
        layout_reference_brief=en,
        layout_reference_brief_zh=zh,
        source_image_count=len(asset.reference_images),
        source_asset_ids=[asset.asset_id],
    )


def merge_layout_by_type_with_variant_defaults(
    layout_by_type: Dict[str, LayoutReferenceResult],
    template_bindings: Dict[str, str],
    allowed_image_types: Optional[Sequence[str]] = None,
) -> Dict[str, LayoutReferenceResult]:
    """Fill missing image types with prompt_fragment_zh from template layout_variant."""
    from src.listing.image_generation.template_loader import get_template

    merged = dict(layout_by_type)
    for image_type in _allowed_types(allowed_image_types):
        if image_type in merged:
            continue
        template_id = (template_bindings or {}).get(image_type, "").strip()
        if not template_id:
            continue
        try:
            template = get_template(template_id)
        except KeyError:
            continue
        variant = (template.layout_variant or "").strip()
        if not variant:
            continue
        composed = compose_layout_from_variant(variant)
        if (
            composed.layout_reference_brief_zh
            or composed.layout_reference_brief
            or composed.source_asset_ids
        ):
            merged[image_type] = composed
    return merged


def default_layout_variant_for_image_type(
    image_type: str,
    template_id: Optional[str] = None,
    generation_mode: str | None = None,
) -> str:
    """Return layout_variant from the resolved template for an image type."""
    from src.listing.image_generation.template_loader import get_default_template_id, get_template

    resolved_id = (template_id or "").strip() or (
        get_default_template_id(image_type, generation_mode) or ""
    )
    if not resolved_id:
        return ""
    try:
        template = get_template(resolved_id)
    except KeyError:
        return ""
    return (template.layout_variant or "").strip()


def filter_layout_picker_assets(
    assets: List[LayoutAsset],
    default_variant: str,
) -> List[LayoutAsset]:
    """Hide builtin asset that duplicates template default layout_variant in slot pickers."""
    variant = (default_variant or "").strip()
    if not variant:
        return list(assets)
    filtered: List[LayoutAsset] = []
    for asset in assets:
        if (asset.source or "").strip().lower() == "user":
            filtered.append(asset)
            continue
        if asset.asset_id == variant:
            continue
        filtered.append(asset)
    return filtered


def _zh_fragment_for_asset(asset: LayoutAsset) -> str:
    zh = (asset.prompt_fragment_zh or "").strip()
    if zh:
        return zh
    name = (asset.display_name or asset.asset_id).strip()
    return (
        f"{name}：横版/网格版版式布局；产品为视觉焦点并保持合理比例；"
        f"文字区域与标注位置按标准电商信息图层级排列。"
    )


def compose_layout_rules(
    asset_ids: List[str],
    fallback_brief: str = "",
    fallback_brief_zh: str = "",
) -> LayoutReferenceResult:
    """Merge selected layout assets into EN/ZH layout reference briefs."""
    normalized_ids = [a.strip() for a in (asset_ids or []) if a and a.strip()]
    if not normalized_ids:
        return LayoutReferenceResult(
            layout_reference_brief=(fallback_brief or "").strip(),
            layout_reference_brief_zh=(fallback_brief_zh or "").strip(),
            source_image_count=0,
            source_asset_ids=[],
        )

    en_fragments: List[str] = []
    zh_fragments: List[str] = []
    reference_count = 0
    resolved_ids: List[str] = []

    for index, asset_id in enumerate(normalized_ids, start=1):
        try:
            asset = get_layout_asset(asset_id)
        except KeyError:
            continue
        en_fragment = (asset.prompt_fragment or "").strip()
        zh_fragment = _zh_fragment_for_asset(asset)
        if not en_fragment and not zh_fragment:
            continue
        resolved_ids.append(asset.asset_id)
        reference_count += len(asset.reference_images)
        if len(normalized_ids) == 1:
            if en_fragment:
                en_fragments.append(en_fragment)
            if zh_fragment:
                zh_fragments.append(zh_fragment)
        else:
            if en_fragment:
                en_fragments.append(f"【排版参考 {index}】{en_fragment}")
            if zh_fragment:
                zh_fragments.append(f"【排版参考 {index}】{zh_fragment}")

    en_brief = "\n\n".join(en_fragments).strip() or (fallback_brief or "").strip()
    zh_brief = "\n\n".join(zh_fragments).strip() or (fallback_brief_zh or "").strip()

    return LayoutReferenceResult(
        layout_reference_brief=en_brief,
        layout_reference_brief_zh=zh_brief,
        source_image_count=reference_count,
        source_asset_ids=resolved_ids,
    )


def resolve_layout_reference(
    selected_layout_asset_ids: Optional[List[str]] = None,
    style_reference_images: Optional[List[str]] = None,
    layout_reference_tool=None,
) -> LayoutReferenceResult:
    """Resolve layout from the active source: library assets OR uploaded images, not both."""
    asset_ids = [a for a in (selected_layout_asset_ids or []) if a]
    if asset_ids:
        return compose_layout_rules(asset_ids)

    paths = [p for p in (style_reference_images or []) if p]
    if paths and layout_reference_tool is not None:
        vlm_result = layout_reference_tool.run(paths)
        brief = (vlm_result.layout_reference_brief or "").strip()
        return LayoutReferenceResult(
            layout_reference_brief="",
            layout_reference_brief_zh=brief,
            source_image_count=vlm_result.source_image_count,
            source_asset_ids=[],
        )

    return LayoutReferenceResult()


def migrate_legacy_layout_assets_to_by_type(
    selected_layout_asset_ids: Optional[List[str]],
    allowed_image_types: Optional[Sequence[str]] = None,
) -> Dict[str, str]:
    """Map legacy global asset id list to per-image-type selections."""
    allowed = set(_allowed_types(allowed_image_types))
    normalized_ids = [a.strip() for a in (selected_layout_asset_ids or []) if a and a.strip()]
    if not normalized_ids:
        return {}

    result: Dict[str, str] = {}
    for asset_id in normalized_ids:
        try:
            asset = get_layout_asset(asset_id)
        except KeyError:
            continue
        fallback_types = list(_allowed_types(allowed_image_types))
        target_types = list(asset.image_types) if asset.image_types else fallback_types
        for image_type in target_types:
            if image_type in allowed:
                result[image_type] = asset.asset_id
    return result


def normalize_selected_layout_assets_by_type(
    assets_by_type: Optional[Dict[str, str]] = None,
    selected_layout_asset_ids: Optional[List[str]] = None,
    allowed_image_types: Optional[Sequence[str]] = None,
) -> Dict[str, str]:
    """Merge per-type map with legacy global list when by_type is empty."""
    allowed = set(_allowed_types(allowed_image_types))
    normalized: Dict[str, str] = {}
    for image_type, asset_id in (assets_by_type or {}).items():
        key = str(image_type or "").strip()
        value = str(asset_id or "").strip()
        if key in allowed and value:
            normalized[key] = value
    if normalized:
        return normalized
    return migrate_legacy_layout_assets_to_by_type(
        selected_layout_asset_ids,
        allowed_image_types=allowed_image_types,
    )


def resolve_layout_by_image_type(
    assets_by_type: Optional[Dict[str, str]] = None,
    selected_layout_asset_ids: Optional[List[str]] = None,
    allowed_image_types: Optional[Sequence[str]] = None,
) -> Dict[str, LayoutReferenceResult]:
    """Resolve one layout brief per image type (0-1 asset each)."""
    allowed = set(_allowed_types(allowed_image_types))
    mapping = normalize_selected_layout_assets_by_type(
        assets_by_type,
        selected_layout_asset_ids=selected_layout_asset_ids,
        allowed_image_types=allowed_image_types,
    )
    result: Dict[str, LayoutReferenceResult] = {}
    for image_type, asset_id in mapping.items():
        if image_type not in allowed:
            continue
        composed = compose_layout_rules([asset_id])
        if (
            composed.layout_reference_brief
            or composed.layout_reference_brief_zh
            or composed.source_asset_ids
        ):
            result[image_type] = composed
    return result


def allowed_image_types_for_mode(generation_mode: str | None) -> Tuple[str, ...]:
    """Return image types for a generation mode."""
    return image_types_for_mode(generation_mode)

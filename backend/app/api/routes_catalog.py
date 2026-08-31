"""Read-only catalogs: marketplaces, styles, size profiles, impact hints."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.domain.image_generation.style.custom_style_store import (
    delete_custom_style,
    get_custom_style,
    list_custom_styles,
    save_custom_style,
)
from backend.app.domain.image_generation.registry.marketplace_registry import list_marketplaces
from backend.app.domain.image_generation.size.size_profile_loader import load_default_aplus_size_profiles
from backend.app.domain.image_generation.style.style_loader import get_style, list_styles
from backend.app.domain.image_generation.style.style_reference_renderer import (
    build_edit_state_from_style_config,
    ensure_style_reference_path,
    get_custom_style_reference_description,
    sanitize_style_reference_edit_state,
)
from backend.app.lib.media_urls import path_to_media_url
from backend.app.schemas.image_session import StylePreviewRequest
from backend.app.steps.image.session_flow import DEFAULT_OPERATOR

STYLE_REFERENCE_TEXT_OPTIONS = {
    "typography": [
        {"value": "Clean sans editorial", "label_zh": "干净现代无衬线"},
        {"value": "Elegant high-contrast serif mix", "label_zh": "高级对比衬线混排"},
        {"value": "Rounded friendly retail type", "label_zh": "圆润亲和零售字体"},
    ],
    "lighting": [
        {"value": "Bright balanced studio light", "label_zh": "明亮均衡棚拍光"},
        {"value": "Warm daylight and soft shadows", "label_zh": "暖色自然光和柔和阴影"},
        {"value": "Focused contrast and premium highlights", "label_zh": "聚焦对比和高级高光"},
    ],
    "material": [
        {"value": "Smooth product-grade surfaces", "label_zh": "平滑商品级表面"},
        {"value": "Glass, satin metal, crisp panels", "label_zh": "玻璃、哑光金属、清晰面板"},
        {"value": "Glossy retail panels and color blocks", "label_zh": "亮面零售面板和色块"},
    ],
}

router = APIRouter(tags=["catalog"])


class MarketplaceOut(BaseModel):
    site_id: str
    display_name: str = ""
    language_name: str = ""
    language_code: str = ""


class StyleOut(BaseModel):
    style_id: str
    name: str = ""
    description: str = ""
    palette: list[str] = Field(default_factory=list)
    source: str = "builtin"


class CustomStyleBody(BaseModel):
    id: str = ""
    title: str = "自定义风格"
    description: str = ""
    base_style_id: str = ""
    edit_state: dict[str, Any] = Field(default_factory=dict)
    image_path: str = ""


@router.get("/marketplaces", response_model=list[MarketplaceOut])
def get_marketplaces() -> list[MarketplaceOut]:
    out: list[MarketplaceOut] = []
    for m in list_marketplaces():
        out.append(
            MarketplaceOut(
                site_id=str(getattr(m, "site_id", "") or ""),
                display_name=str(getattr(m, "display_name", "") or getattr(m, "site_id", "")),
                language_name=str(getattr(m, "language_name", "") or ""),
                language_code=str(getattr(m, "language_code", "") or ""),
            )
        )
    return out


@router.get("/styles", response_model=list[StyleOut])
def get_builtin_styles() -> list[StyleOut]:
    out: list[StyleOut] = []
    for s in list_styles():
        sid = str(getattr(s, "style_id", "") or "")
        palette = list(getattr(s, "palette", None) or [])
        out.append(
            StyleOut(
                style_id=sid,
                name=str(getattr(s, "shop_label", "") or sid),
                description=str(getattr(s, "mood", "") or getattr(s, "description", "") or ""),
                palette=[str(c) for c in palette],
                source="builtin",
            )
        )
    return out


@router.get("/styles/custom", response_model=list[dict[str, Any]])
def get_custom_styles(operator_id: str = Query(default=DEFAULT_OPERATOR)) -> list[dict[str, Any]]:
    try:
        return list_custom_styles(operator_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/styles/custom", response_model=dict[str, Any])
def upsert_custom_style(
    body: CustomStyleBody,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    try:
        return save_custom_style(operator_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/styles/custom/{style_id}")
def remove_custom_style(
    style_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    ok = delete_custom_style(operator_id, style_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"style not found: {style_id}")
    return {"deleted": True, "style_id": style_id}


@router.get("/styles/custom/{style_id}")
def fetch_custom_style(
    style_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    item = get_custom_style(operator_id, style_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"style not found: {style_id}")
    return item


@router.get("/styles/{style_id}/edit-state")
def builtin_style_edit_state(style_id: str) -> dict[str, Any]:
    try:
        config = get_style(style_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    edit_state = build_edit_state_from_style_config(config)
    return {
        "style_id": style_id,
        "edit_state": edit_state.to_dict(),
        "description": get_custom_style_reference_description(edit_state),
        "source": "builtin_preset",
    }


@router.get("/styles/editor-options")
def style_editor_options() -> dict[str, Any]:
    return {"options": STYLE_REFERENCE_TEXT_OPTIONS}


@router.post("/styles/preview")
def preview_style(body: StylePreviewRequest) -> dict[str, Any]:
    safe = sanitize_style_reference_edit_state(body.edit_state)
    path = ensure_style_reference_path(safe)
    return {
        "path": path,
        "media_url": path_to_media_url(path),
        "edit_state": safe.to_dict(),
        "description": get_custom_style_reference_description(safe),
    }


@router.get("/size-profiles")
def get_size_profiles(generation_mode: str = Query(default="aplus")) -> dict[str, Any]:
    try:
        profiles = load_default_aplus_size_profiles()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    items = [p.to_dict() if hasattr(p, "to_dict") else {
        "profile_id": getattr(p, "profile_id", ""),
        "label": getattr(p, "label", ""),
        "width": getattr(p, "width", 0),
        "height": getattr(p, "height", 0),
    } for p in profiles]
    return {"generation_mode": generation_mode, "profiles": items}


class SizeResolveBody(BaseModel):
    image_type: str = Field(..., min_length=1)
    draft: dict[str, Any] = Field(default_factory=dict)


@router.post("/size-profiles/resolve")
def resolve_size_profile(body: SizeResolveBody) -> dict[str, Any]:
    from backend.app.domain.image_generation.size.image_size import (
        APLUS_PRESET_RATIOS,
        PRESET_RATIOS,
        TIER_PIXEL_BUDGETS,
        apply_slot_size_to_item,
        build_size_draft_from_item,
        format_size_label,
        resolve_from_draft,
    )

    image_type = body.image_type.strip()
    draft = dict(body.draft or {})
    if not draft:
        draft = build_size_draft_from_item({"image_type": image_type}, image_type)
    try:
        result = resolve_from_draft(draft, image_type)
        item = apply_slot_size_to_item({"image_type": image_type}, result)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    aplus = image_type.startswith("aplus_")
    return {
        "image_type": image_type,
        "item": item,
        "label": result.display_label or format_size_label(int(result.width), int(result.height)),
        "presets": {
            "tiers": list(TIER_PIXEL_BUDGETS.keys()),
            "ratios": list(APLUS_PRESET_RATIOS if aplus else PRESET_RATIOS),
            "tier_budgets": dict(TIER_PIXEL_BUDGETS),
        },
        "draft": build_size_draft_from_item(item, image_type),
    }


@router.get("/hints")
def get_impact_hints() -> dict[str, str]:
    from backend.app.domain.image_generation.registry.stage_impact_hints import PAGE_SECTION_HINTS

    return dict(PAGE_SECTION_HINTS)

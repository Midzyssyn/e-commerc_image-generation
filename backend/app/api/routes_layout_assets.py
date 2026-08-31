"""Per-slot layout asset library APIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.domain.image_generation.dto import LayoutAsset
from backend.app.domain.image_generation.layout.layout_dsl_extractor import LayoutDslExtractor
from backend.app.domain.image_generation.layout.layout_dsl_loader import (
    get_layout_asset,
    list_layout_assets,
)
from backend.app.domain.image_generation.layout.visual_asset_storage import VisualAssetStorage
from backend.app.steps.image.session_flow import DEFAULT_OPERATOR

router = APIRouter(prefix="/layout-assets", tags=["layout-assets"])


class ExtractLayoutRequest(BaseModel):
    image_paths: list[str] = Field(default_factory=list)
    brief_zh: str = ""
    image_types: list[str] = Field(default_factory=list)
    display_name: str = ""


class SaveLayoutRequest(BaseModel):
    asset: dict[str, Any]
    image_path: str = ""


@router.get("")
@router.get("/", include_in_schema=False)
def list_assets(
    image_type: Optional[str] = None,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> list[dict[str, Any]]:
    assets = list_layout_assets(image_type=image_type, include_user=True, operator_id=operator_id)
    return [a.to_dict() for a in assets]


@router.get("/{asset_id}")
def get_asset(
    asset_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    try:
        return get_layout_asset(asset_id, operator_id=operator_id).to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/extract")
def extract_layout(
    body: ExtractLayoutRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    paths = [str(p).strip() for p in body.image_paths if str(p).strip()]
    if not paths and not body.brief_zh.strip():
        raise HTTPException(status_code=400, detail="需要 image_paths 或 brief_zh")
    try:
        extractor = LayoutDslExtractor()
        if paths:
            asset = extractor.extract_from_images(
                paths,
                display_name=body.display_name,
                image_types=body.image_types or None,
            )
        else:
            asset = extractor.extract_from_brief(
                body.brief_zh,
                display_name=body.display_name,
                image_types=body.image_types or None,
            )
        asset.source = "user"
        return asset.to_dict()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"extract_failed: {exc}") from exc


@router.post("")
@router.post("/", include_in_schema=False)
def save_asset(
    body: SaveLayoutRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    try:
        asset = LayoutAsset.from_dict(body.asset)
        asset.source = "user"
        storage = VisualAssetStorage(operator_id=operator_id)
        image_bytes = None
        if body.image_path.strip():
            p = Path(body.image_path)
            if p.is_file():
                image_bytes = p.read_bytes()
        saved = storage.save_layout_asset(asset, image_bytes=image_bytes)
        return saved.to_dict()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{asset_id}")
def delete_asset(
    asset_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, Any]:
    try:
        ok = VisualAssetStorage(operator_id=operator_id).delete_layout_asset(asset_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"asset not found: {asset_id}")
    return {"deleted": True, "asset_id": asset_id}

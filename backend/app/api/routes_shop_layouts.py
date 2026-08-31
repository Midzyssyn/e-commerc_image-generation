"""Shop layout pack list / create / ingest routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.app.domain.image_generation.registry.mode_registry import labels_for_mode, normalize_generation_mode
from backend.app.domain.image_generation.layout.shop_layout_pack_service import ShopLayoutPackService
from backend.app.domain.image_generation.layout.shop_layout_pack_store import ordered_image_types
from backend.app.schemas.shop_layout import (
    ShopLayoutCreateRequest,
    ShopLayoutIngestRequest,
    ShopLayoutPackResponse,
    ShopLayoutSlotInfo,
    ShopLayoutSlotsResponse,
)
from backend.app.steps.image.session_flow import DEFAULT_OPERATOR

router = APIRouter(prefix="/shop-layouts", tags=["shop-layouts"])


def _service(operator_id: str) -> ShopLayoutPackService:
    return ShopLayoutPackService(operator_id=operator_id or DEFAULT_OPERATOR)


@router.get("", response_model=list[ShopLayoutPackResponse])
@router.get("/", response_model=list[ShopLayoutPackResponse], include_in_schema=False)
def list_shop_layouts(
    operator_id: str = Query(default=DEFAULT_OPERATOR),
    generation_mode: str = Query(default="main_image"),
) -> list[ShopLayoutPackResponse]:
    mode = normalize_generation_mode(generation_mode)
    svc = _service(operator_id)
    out: list[ShopLayoutPackResponse] = []
    for pack in svc.list_shops():
        complete = svc.has_complete_pack(pack.shop_id, mode)
        out.append(ShopLayoutPackResponse.from_pack(pack, generation_mode=mode, complete=complete))
    return out


@router.post("", response_model=ShopLayoutPackResponse)
@router.post("/", response_model=ShopLayoutPackResponse, include_in_schema=False)
def create_shop_layout(
    body: ShopLayoutCreateRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ShopLayoutPackResponse:
    try:
        pack = _service(operator_id).create_shop(body.display_name, shop_id=body.shop_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ShopLayoutPackResponse.from_pack(pack)


@router.get("/slots", response_model=ShopLayoutSlotsResponse)
def shop_layout_slots(
    generation_mode: str = Query(default="main_image"),
) -> ShopLayoutSlotsResponse:
    mode = normalize_generation_mode(generation_mode)
    types = list(ordered_image_types(mode))
    labels = labels_for_mode(mode)
    slots = [
        ShopLayoutSlotInfo(
            image_type=image_type,
            label=str(labels.get(image_type) or image_type),
            index=i,
        )
        for i, image_type in enumerate(types)
    ]
    return ShopLayoutSlotsResponse(
        generation_mode=mode,
        required_count=len(slots),
        slots=slots,
    )


@router.post("/{shop_id}/ingest", response_model=ShopLayoutPackResponse)
def ingest_shop_layout(
    shop_id: str,
    body: ShopLayoutIngestRequest,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> ShopLayoutPackResponse:
    mode = normalize_generation_mode(body.generation_mode)
    svc = _service(operator_id)
    try:
        pack = svc.ingest_ordered_templates(
            shop_id,
            mode,
            body.image_paths,
            replace_existing=body.replace_existing,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"ingest_failed: {exc}") from exc
    complete = svc.has_complete_pack(pack.shop_id, mode)
    return ShopLayoutPackResponse.from_pack(pack, generation_mode=mode, complete=complete)


@router.delete("/{shop_id}")
def delete_shop_layout(
    shop_id: str,
    operator_id: str = Query(default=DEFAULT_OPERATOR),
) -> dict[str, bool]:
    deleted = _service(operator_id).delete_shop(shop_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"shop not found: {shop_id}")
    return {"deleted": True}

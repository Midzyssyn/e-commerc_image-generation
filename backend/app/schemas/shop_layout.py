"""Schemas for shop layout pack APIs."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ShopLayoutCreateRequest(BaseModel):
    display_name: str = Field(..., min_length=1)
    shop_id: str = ""


class ShopLayoutIngestRequest(BaseModel):
    generation_mode: str = Field(default="main_image")
    image_paths: list[str] = Field(default_factory=list)
    replace_existing: bool = True


class ShopLayoutSlotInfo(BaseModel):
    image_type: str
    label: str
    index: int


class ShopLayoutSlotsResponse(BaseModel):
    generation_mode: str
    required_count: int
    slots: list[ShopLayoutSlotInfo] = Field(default_factory=list)


class ShopLayoutPackResponse(BaseModel):
    shop_id: str
    display_name: str
    operator_id: str = ""
    packs: dict[str, dict[str, str]] = Field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""
    complete_for_mode: Optional[bool] = None
    generation_mode: Optional[str] = None

    @classmethod
    def from_pack(
        cls,
        pack: Any,
        *,
        generation_mode: str | None = None,
        complete: bool | None = None,
    ) -> "ShopLayoutPackResponse":
        data = pack.to_dict() if hasattr(pack, "to_dict") else dict(pack)
        return cls(
            shop_id=str(data.get("shop_id") or ""),
            display_name=str(data.get("display_name") or ""),
            operator_id=str(data.get("operator_id") or ""),
            packs=dict(data.get("packs") or {}),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            complete_for_mode=complete,
            generation_mode=generation_mode,
        )

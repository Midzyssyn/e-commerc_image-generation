"""SQLAlchemy-backed storage for per-shop layout template packs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete, select

from backend.app.domain.image_generation.dto import ShopLayoutPack
from backend.app.domain.image_generation.registry.mode_registry import (
    layout_pack_image_types_for_mode,
    normalize_generation_mode,
)
from backend.app.repositories.db import SessionLocal
from backend.app.repositories.models import (
    ShopLayoutPack as ShopLayoutPackRow,
    ShopLayoutPackItem,
)

_SHOP_ID_RE = re.compile(r"[^a-z0-9_]+")


def normalize_shop_id(raw: str) -> str:
    normalized = _SHOP_ID_RE.sub("_", (raw or "").strip().lower())
    normalized = normalized.strip("_")
    if not normalized:
        normalized = f"shop_{uuid.uuid4().hex[:8]}"
    if not normalized.startswith("shop_"):
        normalized = f"shop_{normalized}"
    return normalized


def shop_tag(shop_id: str) -> str:
    return f"shop:{(shop_id or '').strip()}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(value: str | datetime | None) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _dt_to_iso(value: datetime | str) -> str:
    if isinstance(value, str):
        return value
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_packs(packs: Optional[Dict[str, Dict[str, str]]]) -> Dict[str, Dict[str, str]]:
    result: Dict[str, Dict[str, str]] = {}
    for mode, mapping in (packs or {}).items():
        mode_key = normalize_generation_mode(str(mode))
        if not isinstance(mapping, dict):
            continue
        cleaned: Dict[str, str] = {}
        for image_type, asset_id in mapping.items():
            key = str(image_type or "").strip()
            value = str(asset_id or "").strip()
            if key and value:
                cleaned[key] = value
        if cleaned:
            result[mode_key] = cleaned
    return result


def is_pack_complete(
    mapping: Optional[Dict[str, str]],
    generation_mode: str | None,
) -> bool:
    required = layout_pack_image_types_for_mode(generation_mode)
    if not mapping:
        return False
    for image_type in required:
        if not str((mapping or {}).get(image_type) or "").strip():
            return False
    return True


def missing_image_types(
    mapping: Optional[Dict[str, str]],
    generation_mode: str | None,
) -> List[str]:
    required = layout_pack_image_types_for_mode(generation_mode)
    mapping = mapping or {}
    return [
        image_type
        for image_type in required
        if not str(mapping.get(image_type) or "").strip()
    ]


def _packs_from_items(items: list[ShopLayoutPackItem]) -> Dict[str, Dict[str, str]]:
    packs: Dict[str, Dict[str, str]] = {}
    for item in items:
        mode = normalize_generation_mode(str(item.generation_mode))
        image_type = str(item.image_type or "").strip()
        asset_id = str(item.asset_id or "").strip()
        if not image_type or not asset_id:
            continue
        packs.setdefault(mode, {})[image_type] = asset_id
    return _normalize_packs(packs)


def _replace_pack_items(
    db,
    *,
    shop_id: str,
    operator_id: str,
    packs: Dict[str, Dict[str, str]],
) -> None:
    db.execute(
        delete(ShopLayoutPackItem).where(
            ShopLayoutPackItem.shop_id == shop_id,
            ShopLayoutPackItem.operator_id == operator_id,
        )
    )
    for mode, mapping in packs.items():
        for image_type, asset_id in mapping.items():
            db.add(
                ShopLayoutPackItem(
                    id=str(uuid.uuid4()),
                    shop_id=shop_id,
                    operator_id=operator_id,
                    generation_mode=mode,
                    image_type=image_type,
                    asset_id=asset_id,
                )
            )


class ShopLayoutPackStore:
    """CRUD for shop layout packs (operator-isolated)."""

    def __init__(
        self,
        operator_id: str,
        db_path: str = "",  # kept for call-site compatibility; unused
    ) -> None:
        self.operator_id = str(operator_id or "").strip().lower()
        if not self.operator_id:
            raise ValueError("operator_id is required for ShopLayoutPackStore")

    def _row_to_pack(self, row: ShopLayoutPackRow, items: list[ShopLayoutPackItem] | None = None) -> ShopLayoutPack:
        if items is not None:
            packs = _packs_from_items(items)
        else:
            packs_raw = row.packs_json if isinstance(row.packs_json, dict) else {}
            packs = _normalize_packs(packs_raw)
        return ShopLayoutPack(
            shop_id=str(row.shop_id),
            display_name=str(row.display_name or row.shop_id),
            operator_id=str(row.operator_id or self.operator_id),
            packs=packs,
            created_at=_dt_to_iso(row.created_at),
            updated_at=_dt_to_iso(row.updated_at),
        )

    def _load_items(self, db, shop_id: str) -> list[ShopLayoutPackItem]:
        return list(
            db.execute(
                select(ShopLayoutPackItem).where(
                    ShopLayoutPackItem.shop_id == shop_id,
                    ShopLayoutPackItem.operator_id == self.operator_id,
                )
            ).scalars().all()
        )

    def list_packs(self) -> List[ShopLayoutPack]:
        with SessionLocal() as db:
            rows = db.execute(
                select(ShopLayoutPackRow)
                .where(ShopLayoutPackRow.operator_id == self.operator_id)
                .order_by(ShopLayoutPackRow.updated_at.desc(), ShopLayoutPackRow.display_name.asc())
            ).scalars().all()
            result: List[ShopLayoutPack] = []
            for row in rows:
                items = self._load_items(db, str(row.shop_id))
                if items:
                    result.append(self._row_to_pack(row, items))
                else:
                    result.append(self._row_to_pack(row))
            return result

    def get_pack(self, shop_id: str) -> ShopLayoutPack:
        normalized = (shop_id or "").strip()
        if not normalized:
            raise KeyError("shop_id is empty")
        with SessionLocal() as db:
            row = db.get(ShopLayoutPackRow, (normalized, self.operator_id))
            if row is None:
                raise KeyError(f"Shop layout pack not found: {normalized}")
            items = self._load_items(db, normalized)
            return self._row_to_pack(row, items if items else None)

    def create_pack(self, display_name: str, shop_id: str = "") -> ShopLayoutPack:
        name = (display_name or "").strip()
        if not name:
            raise ValueError("display_name is required")
        resolved_id = normalize_shop_id(shop_id or name)
        now = _utc_now()
        pack = ShopLayoutPack(
            shop_id=resolved_id,
            display_name=name,
            operator_id=self.operator_id,
            packs={},
            created_at=now,
            updated_at=now,
        )
        with SessionLocal() as db:
            existing = db.get(ShopLayoutPackRow, (resolved_id, self.operator_id))
            if existing is not None:
                raise ValueError(f"店铺已存在：{resolved_id}")
            db.add(
                ShopLayoutPackRow(
                    shop_id=pack.shop_id,
                    operator_id=self.operator_id,
                    display_name=pack.display_name,
                    packs_json={},
                    created_at=_parse_dt(now),
                    updated_at=_parse_dt(now),
                )
            )
            db.commit()
        return pack

    def save_pack(self, pack: ShopLayoutPack) -> ShopLayoutPack:
        shop_id = (pack.shop_id or "").strip()
        if not shop_id:
            raise ValueError("shop_id is required")
        display_name = (pack.display_name or shop_id).strip()
        packs = _normalize_packs(pack.packs)
        now = _utc_now()
        created_at = pack.created_at or now
        with SessionLocal() as db:
            row = db.get(ShopLayoutPackRow, (shop_id, self.operator_id))
            if row is None:
                row = ShopLayoutPackRow(
                    shop_id=shop_id,
                    operator_id=self.operator_id,
                    display_name=display_name,
                    packs_json=packs,
                    created_at=_parse_dt(created_at),
                    updated_at=_parse_dt(now),
                )
                db.add(row)
            else:
                created_at = _dt_to_iso(row.created_at)
                row.display_name = display_name
                row.packs_json = packs
                row.updated_at = _parse_dt(now)
            _replace_pack_items(
                db, shop_id=shop_id, operator_id=self.operator_id, packs=packs
            )
            db.commit()
        return ShopLayoutPack(
            shop_id=shop_id,
            display_name=display_name,
            operator_id=self.operator_id,
            packs=packs,
            created_at=created_at,
            updated_at=now,
        )

    def update_mode_mapping(
        self,
        shop_id: str,
        generation_mode: str | None,
        mapping: Dict[str, str],
    ) -> ShopLayoutPack:
        pack = self.get_pack(shop_id)
        mode = normalize_generation_mode(generation_mode)
        packs = dict(pack.packs)
        packs[mode] = {
            str(image_type): str(asset_id)
            for image_type, asset_id in (mapping or {}).items()
            if str(image_type).strip() and str(asset_id).strip()
        }
        pack.packs = packs
        return self.save_pack(pack)

    def delete_pack(self, shop_id: str) -> Tuple[bool, List[str]]:
        normalized = (shop_id or "").strip()
        if not normalized:
            return False, []
        try:
            pack = self.get_pack(normalized)
        except KeyError:
            return False, []
        asset_ids: List[str] = []
        for mapping in pack.packs.values():
            for asset_id in mapping.values():
                value = str(asset_id or "").strip()
                if value and value not in asset_ids:
                    asset_ids.append(value)
        with SessionLocal() as db:
            db.execute(
                delete(ShopLayoutPackItem).where(
                    ShopLayoutPackItem.shop_id == normalized,
                    ShopLayoutPackItem.operator_id == self.operator_id,
                )
            )
            row = db.get(ShopLayoutPackRow, (normalized, self.operator_id))
            if row is not None:
                db.delete(row)
            db.commit()
        return True, asset_ids

    def resolve_mapping(
        self,
        shop_id: str,
        generation_mode: str | None,
    ) -> Dict[str, str]:
        pack = self.get_pack(shop_id)
        mode = normalize_generation_mode(generation_mode)
        mapping = dict(pack.packs.get(mode) or {})
        required = set(layout_pack_image_types_for_mode(mode))
        return {
            image_type: asset_id
            for image_type, asset_id in mapping.items()
            if image_type in required and str(asset_id).strip()
        }

    def resolve_complete_mapping(
        self,
        shop_id: str,
        generation_mode: str | None,
    ) -> Dict[str, str]:
        mapping = self.resolve_mapping(shop_id, generation_mode)
        if not is_pack_complete(mapping, generation_mode):
            missing = missing_image_types(mapping, generation_mode)
            raise ValueError("店铺排版套装不完整，缺少槽位：" + ", ".join(missing))
        return mapping


def required_slot_count(generation_mode: str | None) -> int:
    return len(layout_pack_image_types_for_mode(generation_mode))


def ordered_image_types(generation_mode: str | None) -> Sequence[str]:
    return layout_pack_image_types_for_mode(generation_mode)

"""Visual asset storage for layout reference library (SQLAlchemy + filesystem)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import yaml
from sqlalchemy import select

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.dto import LayoutAsset
from backend.app.domain.image_generation.layout.layout_dsl_loader import (
    get_layout_asset,
    layout_asset_to_yaml_dict,
    list_builtin_layout_assets,
    list_user_layout_assets,
    migrate_legacy_layout_assets,
    user_images_root,
    user_layouts_root,
)
from backend.app.repositories.db import SessionLocal
from backend.app.repositories.models import VisualAssetIndex

DEFAULT_IMAGES_ROOT = "data/visual_assets/images"


class VisualAssetStorage:
    """SQLAlchemy-backed index for user-uploaded layout reference assets."""

    def __init__(
        self,
        operator_id: str,
        db_path: str = "",  # kept for call-site compatibility; unused
        images_root: Optional[str] = None,
        layouts_root: Optional[str] = None,
    ) -> None:
        self.operator_id = str(operator_id or "").strip().lower()
        if not self.operator_id:
            raise ValueError("operator_id is required for VisualAssetStorage")
        if layouts_root:
            self.layouts_root = resolve_path(layouts_root)
        else:
            self.layouts_root = user_layouts_root(self.operator_id)
        if images_root:
            self.images_root = resolve_path(images_root)
        else:
            self.images_root = user_images_root(self.operator_id)

    def ensure_legacy_migrated(self) -> int:
        return migrate_legacy_layout_assets(self.operator_id)

    def _list_user_from_root(self) -> List[LayoutAsset]:
        from backend.app.domain.image_generation.layout.layout_dsl_loader import load_layout_asset_from_path

        if not self.layouts_root.exists():
            return []
        assets: List[LayoutAsset] = []
        for path in sorted(self.layouts_root.glob("*.yaml")):
            try:
                assets.append(load_layout_asset_from_path(path, source="user"))
            except (OSError, ValueError, yaml.YAMLError):
                continue
        return assets

    def list_layout_assets(
        self,
        image_type: Optional[str] = None,
        tags: Optional[List[str]] = None,
    ) -> List[LayoutAsset]:
        combined = list_builtin_layout_assets() + self._list_user_from_root()
        normalized_type = (image_type or "").strip().lower()
        normalized_tags = {t.strip().lower() for t in (tags or []) if t.strip()}
        filtered: List[LayoutAsset] = []
        for asset in combined:
            if normalized_type:
                types = {t.lower() for t in asset.image_types}
                if types and normalized_type not in types:
                    continue
            if normalized_tags:
                asset_tags = {t.lower() for t in asset.tags}
                if not normalized_tags.intersection(asset_tags):
                    continue
            filtered.append(asset)
        return filtered

    def get_layout_asset(self, asset_id: str) -> LayoutAsset:
        normalized = (asset_id or "").strip()
        user_path = self.layouts_root / f"{normalized}.yaml"
        if user_path.exists():
            from backend.app.domain.image_generation.layout.layout_dsl_loader import load_layout_asset_from_path

            return load_layout_asset_from_path(user_path, source="user")
        return get_layout_asset(normalized, operator_id=self.operator_id)

    def save_layout_asset(
        self,
        asset: LayoutAsset,
        image_bytes: Optional[bytes] = None,
        image_index: int = 0,
    ) -> LayoutAsset:
        if asset.source != "user":
            asset.source = "user"
        if not asset.asset_id:
            asset.asset_id = f"user_{uuid.uuid4().hex[:12]}"

        self.layouts_root.mkdir(parents=True, exist_ok=True)
        yaml_path = self.layouts_root / f"{asset.asset_id}.yaml"
        yaml_path.write_text(
            yaml.dump(layout_asset_to_yaml_dict(asset), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

        thumbnail_path = ""
        if image_bytes:
            self.images_root.mkdir(parents=True, exist_ok=True)
            image_path = self.images_root / f"{asset.asset_id}_{image_index}.png"
            image_path.write_bytes(image_bytes)
            rel_image = str(image_path)
            if image_index == 0:
                thumbnail_path = rel_image
            refs = list(asset.reference_images)
            if rel_image not in refs:
                refs.append(rel_image)
            asset.reference_images = refs
            yaml_path.write_text(
                yaml.dump(layout_asset_to_yaml_dict(asset), allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )

        with SessionLocal() as db:
            now = datetime.now(timezone.utc)
            description = str(
                getattr(asset, "prompt_fragment_zh", None)
                or getattr(asset, "prompt_fragment", None)
                or ""
            )
            row = db.get(VisualAssetIndex, (asset.asset_id, self.operator_id))
            if row is None:
                row = VisualAssetIndex(
                    asset_id=asset.asset_id,
                    operator_id=self.operator_id,
                    asset_type=asset.asset_type,
                    display_name=asset.display_name,
                    description=description,
                    file_path=str(yaml_path),
                    source="user",
                    tags=list(asset.tags or []),
                    image_types=list(asset.image_types or []),
                    thumbnail_path=thumbnail_path or None,
                    created_at=now,
                    updated_at=now,
                )
                db.add(row)
            else:
                row.display_name = asset.display_name
                row.description = description
                row.file_path = str(yaml_path)
                row.source = "user"
                row.tags = list(asset.tags or [])
                row.image_types = list(asset.image_types or [])
                row.updated_at = now
                if thumbnail_path:
                    row.thumbnail_path = thumbnail_path
            db.commit()
        return asset

    def delete_layout_asset(self, asset_id: str) -> bool:
        normalized = (asset_id or "").strip()
        if not normalized:
            return False
        try:
            asset = self.get_layout_asset(normalized)
        except KeyError:
            return False
        if asset.source != "user":
            raise ValueError(f"Cannot delete builtin asset: {normalized}")

        yaml_path = self.layouts_root / f"{normalized}.yaml"
        if not yaml_path.exists():
            return False

        yaml_path.unlink(missing_ok=True)

        for ref in asset.reference_images:
            ref_path = Path(ref)
            if ref_path.exists() and str(self.images_root) in str(ref_path):
                ref_path.unlink(missing_ok=True)

        with SessionLocal() as db:
            row = db.get(VisualAssetIndex, (normalized, self.operator_id))
            if row is not None:
                db.delete(row)
                db.commit()
        return True

    def get_thumbnail_path(self, asset_id: str) -> Optional[str]:
        try:
            asset = self.get_layout_asset(asset_id)
        except KeyError:
            asset = None
        if asset and asset.reference_images:
            return asset.reference_images[0]
        with SessionLocal() as db:
            row = db.execute(
                select(VisualAssetIndex).where(
                    VisualAssetIndex.asset_id == asset_id,
                    VisualAssetIndex.operator_id == self.operator_id,
                )
            ).scalar_one_or_none()
        if row and row.thumbnail_path:
            return str(row.thumbnail_path)
        return None

    def list_user_assets_from_index(self) -> List[LayoutAsset]:
        return list_user_layout_assets(self.operator_id)

    @staticmethod
    def list_builtin_assets() -> List[LayoutAsset]:
        return list_builtin_layout_assets()

"""Visual asset storage for layout reference library."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import yaml

from src.core.settings import resolve_path
from src.listing.image_generation.dto import LayoutAsset
from src.listing.image_generation.layout_dsl_loader import (
    get_layout_asset,
    layout_asset_to_yaml_dict,
    list_builtin_layout_assets,
    list_user_layout_assets,
)

DEFAULT_DB_PATH = "data/db/visual_asset_index.db"
DEFAULT_IMAGES_ROOT = "data/visual_assets/images"


class VisualAssetStorage:
    """SQLite-backed storage for user-uploaded layout reference assets."""

    def __init__(
        self,
        db_path: str = DEFAULT_DB_PATH,
        images_root: str = DEFAULT_IMAGES_ROOT,
        layouts_root: Optional[str] = None,
    ) -> None:
        self.db_path = resolve_path(db_path)
        self.images_root = resolve_path(images_root)
        self.layouts_root = resolve_path(layouts_root or "data/visual_assets/layouts")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS visual_asset_index (
                    asset_id TEXT PRIMARY KEY,
                    asset_type TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'user',
                    tags TEXT,
                    image_types TEXT,
                    thumbnail_path TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_visual_asset_type ON visual_asset_index(asset_type)"
            )
            conn.commit()

    def _list_user_from_root(self) -> List[LayoutAsset]:
        from src.listing.image_generation.layout_dsl_loader import load_layout_asset_from_path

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
            from src.listing.image_generation.layout_dsl_loader import load_layout_asset_from_path

            return load_layout_asset_from_path(user_path, source="user")
        return get_layout_asset(normalized)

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

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO visual_asset_index (
                    asset_id, asset_type, display_name, file_path, source, tags, image_types, thumbnail_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    file_path=excluded.file_path,
                    source=excluded.source,
                    tags=excluded.tags,
                    image_types=excluded.image_types,
                    thumbnail_path=excluded.thumbnail_path
                """,
                (
                    asset.asset_id,
                    asset.asset_type,
                    asset.display_name,
                    str(yaml_path),
                    "user",
                    json.dumps(asset.tags, ensure_ascii=False),
                    json.dumps(asset.image_types, ensure_ascii=False),
                    thumbnail_path,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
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

        with self._connect() as conn:
            conn.execute("DELETE FROM visual_asset_index WHERE asset_id = ?", (normalized,))
            conn.commit()
        return True

    def get_thumbnail_path(self, asset_id: str) -> Optional[str]:
        asset = get_layout_asset(asset_id)
        if asset.reference_images:
            return asset.reference_images[0]
        with self._connect() as conn:
            row = conn.execute(
                "SELECT thumbnail_path FROM visual_asset_index WHERE asset_id = ?",
                (asset_id,),
            ).fetchone()
        if row and row["thumbnail_path"]:
            return str(row["thumbnail_path"])
        return None

    @staticmethod
    def list_user_assets_from_index() -> List[LayoutAsset]:
        return list_user_layout_assets()

    @staticmethod
    def list_builtin_assets() -> List[LayoutAsset]:
        return list_builtin_layout_assets()

"""Batch upload for shop layout packs (VLM + regions bbox% DSL)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, List, Optional, Sequence, TYPE_CHECKING

from backend.app.domain.shared.settings import Settings
from backend.app.domain.image_generation.dto import ShopLayoutPack
from backend.app.domain.image_generation.layout.layout_regions import validate_regions_rules
from backend.app.domain.image_generation.registry.mode_registry import (
    labels_for_mode,
    normalize_generation_mode,
)
from backend.app.domain.image_generation.layout.shop_layout_pack_store import (
    ShopLayoutPackStore,
    is_pack_complete,
    ordered_image_types,
    shop_tag,
)
from backend.app.domain.image_generation.layout.visual_asset_storage import VisualAssetStorage

if TYPE_CHECKING:
    from backend.app.domain.image_generation.layout.layout_dsl_extractor import LayoutDslExtractor

logger = logging.getLogger(__name__)


def expand_selected_shop_layout(
    *,
    selected_shop_id: str,
    generation_mode: str | None,
    operator_id: str,
    selected_layout_assets_by_type: Optional[Dict[str, str]] = None,
    require_complete: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, str]:
    """Resolve shop pack into selected_layout_assets_by_type.

    When selected_shop_id is set, shop mapping wins. Otherwise returns the
    provided by_type mapping (optionally validated for completeness).
    """
    shop_id = (selected_shop_id or "").strip()
    mode = normalize_generation_mode(generation_mode)
    existing = {
        str(image_type).strip(): str(asset_id).strip()
        for image_type, asset_id in (selected_layout_assets_by_type or {}).items()
        if str(image_type).strip() and str(asset_id).strip()
    }
    if not shop_id:
        if require_complete and not is_pack_complete(existing, mode):
            mode_label = "主图" if mode == "main_image" else "A+"
            raise ValueError(
                f"请先上传当前模式（{mode_label}）的店铺排版模板套装后再生成创意方案。"
            )
        return existing

    operator = str(operator_id or "").strip().lower()
    if not operator:
        raise ValueError("operator_id is required to resolve shop layout pack")
    store_kwargs = {"operator_id": operator}
    if db_path:
        store_kwargs["db_path"] = db_path
    store = ShopLayoutPackStore(**store_kwargs)
    if require_complete:
        return store.resolve_complete_mapping(shop_id, mode)
    return store.resolve_mapping(shop_id, mode)


class ShopLayoutPackService:
    """Create shops and ingest ordered template images into mode packs."""

    def __init__(
        self,
        operator_id: str,
        settings: Optional[Settings] = None,
        pack_store: Optional[ShopLayoutPackStore] = None,
        asset_storage: Optional[VisualAssetStorage] = None,
        extractor: Optional["LayoutDslExtractor"] = None,
        db_path: Optional[str] = None,
    ) -> None:
        self.operator_id = str(operator_id or "").strip().lower()
        if not self.operator_id:
            raise ValueError("operator_id is required")
        self._settings = settings
        store_kwargs = {"operator_id": self.operator_id}
        if db_path:
            store_kwargs["db_path"] = db_path
        self._pack_store = pack_store or ShopLayoutPackStore(**store_kwargs)
        asset_kwargs = {"operator_id": self.operator_id}
        if db_path:
            asset_kwargs["db_path"] = db_path
        self._asset_storage = asset_storage or VisualAssetStorage(**asset_kwargs)
        self._extractor = extractor

    @property
    def pack_store(self) -> ShopLayoutPackStore:
        return self._pack_store

    @property
    def asset_storage(self) -> VisualAssetStorage:
        return self._asset_storage

    @property
    def extractor(self) -> "LayoutDslExtractor":
        if self._extractor is None:
            from backend.app.domain.image_generation.layout.layout_dsl_extractor import LayoutDslExtractor

            self._extractor = LayoutDslExtractor(settings=self._settings)
        return self._extractor

    def list_shops(self) -> List[ShopLayoutPack]:
        return self._pack_store.list_packs()

    def create_shop(self, display_name: str, shop_id: str = "") -> ShopLayoutPack:
        return self._pack_store.create_pack(display_name, shop_id=shop_id)

    def get_shop(self, shop_id: str) -> ShopLayoutPack:
        return self._pack_store.get_pack(shop_id)

    def resolve_mapping(self, shop_id: str, generation_mode: str | None) -> Dict[str, str]:
        return self._pack_store.resolve_mapping(shop_id, generation_mode)

    def require_complete_mapping(
        self,
        shop_id: str,
        generation_mode: str | None,
    ) -> Dict[str, str]:
        return self._pack_store.resolve_complete_mapping(shop_id, generation_mode)

    def has_complete_pack(self, shop_id: str, generation_mode: str | None) -> bool:
        try:
            mapping = self._pack_store.resolve_mapping(shop_id, generation_mode)
        except KeyError:
            return False
        return is_pack_complete(mapping, generation_mode)

    def delete_shop(self, shop_id: str) -> bool:
        deleted, asset_ids = self._pack_store.delete_pack(shop_id)
        if not deleted:
            return False
        tag = shop_tag(shop_id)
        # Prefer cascading assets referenced by the pack; also sweep by tag.
        to_delete = list(asset_ids)
        for asset in self._asset_storage.list_layout_assets(tags=[tag]):
            if asset.source == "user" and asset.asset_id not in to_delete:
                to_delete.append(asset.asset_id)
        for asset_id in to_delete:
            try:
                self._asset_storage.delete_layout_asset(asset_id)
            except ValueError:
                logger.warning("Skip deleting non-user layout asset %s", asset_id)
            except Exception:
                logger.exception("Failed to delete layout asset %s", asset_id)
        return True

    def ingest_ordered_templates(
        self,
        shop_id: str,
        generation_mode: str | None,
        image_paths: Sequence[str],
        replace_existing: bool = True,
    ) -> ShopLayoutPack:
        """Analyze templates with VLM, persist LayoutAsset + regions, update pack.

        On any failure, previously written assets from this call are deleted and
        the pack mapping is not updated.
        """
        mode = normalize_generation_mode(generation_mode)
        image_types = list(ordered_image_types(mode))
        paths = [str(p).strip() for p in (image_paths or []) if str(p).strip()]
        expected = len(image_types)
        if len(paths) != expected:
            labels = labels_for_mode(mode)
            order_hint = " → ".join(
                f"{i + 1}.{labels.get(t, t)}" for i, t in enumerate(image_types)
            )
            raise ValueError(
                f"{'主图' if mode == 'main_image' else 'A+'}套装需要恰好 {expected} 张模板图"
                f"（当前 {len(paths)} 张）。请按顺序上传：{order_hint}"
            )
        for path in paths:
            if not Path(path).exists():
                raise ValueError(f"模板图不存在：{path}")

        pack = self._pack_store.get_pack(shop_id)
        labels = labels_for_mode(mode)
        tag = shop_tag(shop_id)

        created_asset_ids: List[str] = []
        mapping: Dict[str, str] = {}
        try:
            for image_type, image_path in zip(image_types, paths):
                slot_label = labels.get(image_type, image_type)
                display_name = f"{pack.display_name}-{slot_label}"
                asset = self.extractor.extract_from_images(
                    [image_path],
                    display_name=display_name,
                    image_types=[image_type],
                    tags=[tag, mode],
                )
                asset.image_types = [image_type]
                asset.tags = [tag, mode] + [
                    t for t in (asset.tags or []) if t not in {tag, mode}
                ]
                asset.source = "user"
                validate_regions_rules(asset.rules)
                image_bytes = Path(image_path).read_bytes()
                saved = self._asset_storage.save_layout_asset(
                    asset,
                    image_bytes=image_bytes,
                    image_index=0,
                )
                created_asset_ids.append(saved.asset_id)
                mapping[image_type] = saved.asset_id
        except Exception:
            for asset_id in created_asset_ids:
                try:
                    self._asset_storage.delete_layout_asset(asset_id)
                except Exception:
                    logger.exception("Rollback cleanup failed for %s", asset_id)
            raise

        previous_ids: List[str] = []
        if replace_existing:
            previous = dict(pack.packs.get(mode) or {})
            previous_ids = [
                str(v).strip()
                for v in previous.values()
                if str(v).strip() and str(v).strip() not in created_asset_ids
            ]

        updated = self._pack_store.update_mode_mapping(shop_id, mode, mapping)

        for old_id in previous_ids:
            try:
                self._asset_storage.delete_layout_asset(old_id)
            except Exception:
                logger.exception("Failed to delete replaced layout asset %s", old_id)

        return updated

"""Unit tests for visual_asset_storage and layout_dsl_loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.listing.image_generation.dto import LayoutAsset
from src.listing.image_generation.layout_dsl_loader import (
    get_layout_asset,
    list_builtin_layout_assets,
    list_layout_assets,
)
from src.listing.image_generation.visual_asset_storage import VisualAssetStorage


@pytest.fixture
def temp_storage(tmp_path: Path) -> VisualAssetStorage:
    return VisualAssetStorage(
        db_path=str(tmp_path / "visual_asset_index.db"),
        images_root=str(tmp_path / "images"),
        layouts_root=str(tmp_path / "layouts"),
    )


class TestLayoutDslLoader:
    def test_list_builtin_layout_assets(self) -> None:
        assets = list_builtin_layout_assets()
        assert len(assets) == 8
        ids = {a.asset_id for a in assets}
        assert "pure_white_studio" in ids
        assert "lifestyle_scene_atmosphere" in ids

    def test_get_layout_asset(self) -> None:
        asset = get_layout_asset("pure_white_studio")
        assert asset.asset_id == "pure_white_studio"
        assert asset.prompt_fragment
        assert asset.source == "builtin"

    def test_list_layout_assets_filter_by_image_type(self) -> None:
        white_bg_assets = list_layout_assets(image_type="white_bg")
        assert all(
            not a.image_types or "white_bg" in {t.lower() for t in a.image_types}
            for a in white_bg_assets
        )


class TestVisualAssetStorage:
    def test_save_and_list_user_asset(self, temp_storage: VisualAssetStorage) -> None:
        asset = LayoutAsset(
            asset_id="user_test_grid",
            display_name="测试网格",
            source="user",
            image_types=["white_bg"],
            tags=["test"],
            prompt_fragment="Test layout fragment.",
        )
        saved = temp_storage.save_layout_asset(asset, image_bytes=b"\x89PNG\r\n\x1a\n")
        assert saved.asset_id == "user_test_grid"

        listed = temp_storage.list_layout_assets(image_type="white_bg")
        user_ids = [a.asset_id for a in listed if a.source == "user"]
        assert "user_test_grid" in user_ids

    def test_delete_user_asset(self, temp_storage: VisualAssetStorage) -> None:
        asset = LayoutAsset(
            asset_id="user_to_delete",
            display_name="待删除",
            source="user",
            prompt_fragment="Delete me.",
        )
        temp_storage.save_layout_asset(asset)
        assert temp_storage.delete_layout_asset("user_to_delete") is True

    def test_cannot_delete_builtin(self, temp_storage: VisualAssetStorage) -> None:
        with pytest.raises(ValueError, match="Cannot delete builtin"):
            temp_storage.delete_layout_asset("pure_white_studio")

    def test_save_overwrites_prompt_fragment_zh(self, temp_storage: VisualAssetStorage) -> None:
        asset = LayoutAsset(
            asset_id="user_edit_zh",
            display_name="可编辑",
            source="user",
            prompt_fragment="Original EN.",
            prompt_fragment_zh="原始中文。",
        )
        temp_storage.save_layout_asset(asset)

        updated = LayoutAsset(
            asset_id="user_edit_zh",
            display_name="可编辑",
            source="user",
            prompt_fragment="Original EN.",
            prompt_fragment_zh="修改后中文。",
        )
        temp_storage.save_layout_asset(updated)

        loaded = temp_storage.get_layout_asset("user_edit_zh")
        assert loaded.prompt_fragment_zh == "修改后中文。"

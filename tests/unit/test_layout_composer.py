"""Unit tests for layout_composer (shop packs; no builtin layout fallback)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.domain.image_generation.dto import DEFAULT_IMAGE_TYPES, LayoutAsset
from backend.app.domain.image_generation.layout.layout_composer import (
    compose_layout_from_variant,
    compose_layout_rules,
    default_layout_variant_for_image_type,
    filter_layout_picker_assets,
    merge_layout_by_type_with_variant_defaults,
    migrate_legacy_layout_assets_to_by_type,
    normalize_selected_layout_assets_by_type,
    resolve_layout_asset_by_variant,
    resolve_layout_by_image_type,
    resolve_layout_reference,
)
from backend.app.domain.image_generation.template.template_loader import default_bindings_for_image_types
from backend.app.domain.image_generation.layout.visual_asset_storage import VisualAssetStorage


@pytest.fixture
def user_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> VisualAssetStorage:
    layouts_root = tmp_path / "layouts" / "alice"
    images_root = tmp_path / "images" / "alice"
    monkeypatch.setattr(
        "backend.app.domain.image_generation.layout.layout_dsl_loader.user_layouts_root",
        lambda operator_id: layouts_root,
    )
    monkeypatch.setattr(
        "backend.app.domain.image_generation.layout.layout_dsl_loader.user_images_root",
        lambda operator_id: images_root,
    )
    storage = VisualAssetStorage(
        operator_id="alice",
        db_path=str(tmp_path / "idx.db"),
        images_root=str(images_root),
        layouts_root=str(layouts_root),
    )
    for asset_id, image_type in (
        ("user_white", "white_bg"),
        ("user_dimension", "product_dimensions"),
    ):
        storage.save_layout_asset(
            LayoutAsset(
                asset_id=asset_id,
                display_name=asset_id,
                source="user",
                image_types=[image_type],
                prompt_fragment=f"EN {asset_id}",
                prompt_fragment_zh=f"中文 {asset_id} 版式布局",
            )
        )
    return storage


class TestLayoutComposer:
    def test_compose_layout_from_variant_unknown_returns_empty(self) -> None:
        result = compose_layout_from_variant("nonexistent_variant_xyz")
        assert not result.layout_reference_brief_zh
        assert not result.source_asset_ids

    def test_resolve_layout_asset_by_variant_missing(self) -> None:
        assert resolve_layout_asset_by_variant("pure_white_studio") is None
        assert resolve_layout_asset_by_variant("") is None

    def test_default_layout_variant_for_image_type_still_reads_template_field(self) -> None:
        # Template YAML may still declare layout_variant, but builtins are gone.
        assert default_layout_variant_for_image_type("white_bg") == "pure_white_studio"

    def test_merge_layout_by_type_with_variant_defaults_is_noop(self) -> None:
        bindings = default_bindings_for_image_types(list(DEFAULT_IMAGE_TYPES))
        merged = merge_layout_by_type_with_variant_defaults({}, bindings)
        assert merged == {}

    def test_filter_layout_picker_assets_keeps_user_assets(self) -> None:
        user = LayoutAsset(
            asset_id="user_custom_grid",
            source="user",
            display_name="自定义网格",
        )
        filtered = filter_layout_picker_assets([user], "pure_white_studio")
        assert any(a.asset_id == "user_custom_grid" for a in filtered)

    def test_compose_user_asset(self, user_assets: VisualAssetStorage) -> None:
        result = compose_layout_rules(["user_white"], operator_id="alice")
        assert result.layout_reference_brief
        assert result.layout_reference_brief_zh
        assert result.source_asset_ids == ["user_white"]

    def test_compose_multiple_assets(self, user_assets: VisualAssetStorage) -> None:
        result = compose_layout_rules(
            ["user_white", "user_dimension"],
            operator_id="alice",
        )
        assert "【排版参考 1】" in result.layout_reference_brief
        assert "【排版参考 2】" in result.layout_reference_brief
        assert len(result.source_asset_ids) == 2

    def test_compose_empty_returns_fallback(self) -> None:
        result = compose_layout_rules([], fallback_brief="fallback layout")
        assert result.layout_reference_brief == "fallback layout"
        assert result.source_asset_ids == []

    def test_resolve_layout_reference_uses_assets_when_selected(
        self,
        user_assets: VisualAssetStorage,
    ) -> None:
        tool = object()
        result = resolve_layout_reference(
            selected_layout_asset_ids=["user_dimension"],
            style_reference_images=["/tmp/ref.png"],
            layout_reference_tool=tool,
            operator_id="alice",
        )
        assert result.source_asset_ids == ["user_dimension"]
        assert result.layout_reference_brief

    def test_resolve_layout_by_image_type_returns_only_selected_types(
        self,
        user_assets: VisualAssetStorage,
    ) -> None:
        result = resolve_layout_by_image_type(
            {"white_bg": "user_white"},
            operator_id="alice",
        )
        assert set(result.keys()) == {"white_bg"}
        assert result["white_bg"].source_asset_ids == ["user_white"]

    def test_normalize_selected_layout_assets_by_type(
        self,
        user_assets: VisualAssetStorage,
    ) -> None:
        normalized = normalize_selected_layout_assets_by_type(
            {"white_bg": "user_white", "ignored": "x"},
            operator_id="alice",
        )
        assert normalized == {"white_bg": "user_white"}

    def test_migrate_legacy_layout_assets_to_by_type(
        self,
        user_assets: VisualAssetStorage,
    ) -> None:
        migrated = migrate_legacy_layout_assets_to_by_type(
            ["user_white"],
            operator_id="alice",
        )
        assert migrated.get("white_bg") == "user_white"

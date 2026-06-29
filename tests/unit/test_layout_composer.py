"""Unit tests for layout_composer."""

from __future__ import annotations

from src.listing.image_generation.dto import DEFAULT_IMAGE_TYPES, LayoutAsset
from src.listing.image_generation.layout_composer import (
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
from src.listing.image_generation.layout_dsl_loader import list_layout_assets
from src.listing.image_generation.template_loader import default_bindings_for_image_types


class TestLayoutComposer:
    def test_compose_layout_from_variant_returns_zh(self) -> None:
        result = compose_layout_from_variant("purpose_benefit_focus")
        assert result.layout_reference_brief_zh
        assert "布局" in result.layout_reference_brief_zh or "版式" in result.layout_reference_brief_zh
        assert result.source_asset_ids == ["purpose_benefit_focus"]

    def test_compose_layout_from_variant_unknown_returns_empty(self) -> None:
        result = compose_layout_from_variant("nonexistent_variant_xyz")
        assert not result.layout_reference_brief_zh
        assert not result.source_asset_ids

    def test_resolve_layout_asset_by_variant(self) -> None:
        asset = resolve_layout_asset_by_variant("pure_white_studio")
        assert asset is not None
        assert asset.asset_id == "pure_white_studio"
        assert resolve_layout_asset_by_variant("") is None

    def test_default_layout_variant_for_image_type(self) -> None:
        assert default_layout_variant_for_image_type("white_bg") == "pure_white_studio"
        assert default_layout_variant_for_image_type("product_dimensions") == "dimension_annotation"

    def test_filter_layout_picker_assets_hides_default_builtin(self) -> None:
        assets = list_layout_assets(image_type="white_bg")
        filtered = filter_layout_picker_assets(assets, "pure_white_studio")
        assert not any(
            a.asset_id == "pure_white_studio" and (a.source or "").lower() != "user"
            for a in filtered
        )

    def test_filter_layout_picker_assets_keeps_user_assets(self) -> None:
        builtin = resolve_layout_asset_by_variant("pure_white_studio")
        assert builtin is not None
        user = LayoutAsset(
            asset_id="user_custom_grid",
            source="user",
            display_name="自定义网格",
        )
        filtered = filter_layout_picker_assets([builtin, user], "pure_white_studio")
        assert any(a.asset_id == "user_custom_grid" for a in filtered)
        assert not any(a.asset_id == "pure_white_studio" for a in filtered)

    def test_filter_removes_default_builtin_for_all_eight_slots(self) -> None:
        for image_type in DEFAULT_IMAGE_TYPES:
            variant = default_layout_variant_for_image_type(image_type)
            assert variant
            assets = list_layout_assets(image_type=image_type)
            filtered = filter_layout_picker_assets(assets, variant)
            assert not any(
                a.asset_id == variant and (a.source or "").lower() != "user"
                for a in filtered
            )

    def test_merge_layout_by_type_with_variant_defaults_fills_eight_types(self) -> None:
        bindings = default_bindings_for_image_types(list(DEFAULT_IMAGE_TYPES))
        merged = merge_layout_by_type_with_variant_defaults({}, bindings)
        assert len(merged) == len(DEFAULT_IMAGE_TYPES)
        for image_type in DEFAULT_IMAGE_TYPES:
            ref = merged[image_type]
            assert ref.layout_reference_brief_zh or ref.layout_reference_brief
            assert ref.source_asset_ids

    def test_merge_does_not_override_manual_selection(self) -> None:
        manual = resolve_layout_by_image_type({"white_bg": "pure_white_studio"})
        bindings = default_bindings_for_image_types(list(DEFAULT_IMAGE_TYPES))
        merged = merge_layout_by_type_with_variant_defaults(manual, bindings)
        assert merged["white_bg"].source_asset_ids == ["pure_white_studio"]

    def test_compose_single_builtin_asset(self) -> None:
        result = compose_layout_rules(["pure_white_studio"])
        assert result.layout_reference_brief
        assert result.layout_reference_brief_zh
        assert result.source_asset_ids == ["pure_white_studio"]

    def test_compose_multiple_assets(self) -> None:
        result = compose_layout_rules(["pure_white_studio", "dimension_annotation"])
        assert "【排版参考 1】" in result.layout_reference_brief
        assert "【排版参考 2】" in result.layout_reference_brief
        assert "【排版参考 1】" in result.layout_reference_brief_zh
        assert len(result.source_asset_ids) == 2

    def test_compose_empty_returns_fallback(self) -> None:
        result = compose_layout_rules([], fallback_brief="fallback layout")
        assert result.layout_reference_brief == "fallback layout"
        assert result.source_asset_ids == []

    def test_resolve_layout_reference_uses_assets_when_selected(self) -> None:
        tool = object()
        result = resolve_layout_reference(
            selected_layout_asset_ids=["dimension_annotation"],
            style_reference_images=["/tmp/ref.png"],
            layout_reference_tool=tool,
        )
        assert result.source_asset_ids == ["dimension_annotation"]
        assert result.layout_reference_brief

    def test_resolve_layout_by_image_type_returns_only_selected_types(self) -> None:
        result = resolve_layout_by_image_type(
            {
                "white_bg": "pure_white_studio",
                "product_scene": "lifestyle_scene_atmosphere",
            }
        )
        assert set(result.keys()) == {"white_bg", "product_scene"}
        assert result["white_bg"].layout_reference_brief_zh
        assert result["product_scene"].layout_reference_brief_zh
        assert result["white_bg"].layout_reference_brief_zh != result["product_scene"].layout_reference_brief_zh

    def test_migrate_legacy_layout_assets_to_by_type(self) -> None:
        migrated = migrate_legacy_layout_assets_to_by_type(["pure_white_studio"])
        assert "white_bg" in migrated

    def test_normalize_prefers_explicit_by_type(self) -> None:
        normalized = normalize_selected_layout_assets_by_type(
            {"white_bg": "pure_white_studio"},
            selected_layout_asset_ids=["editorial_brand_system"],
        )
        assert normalized == {"white_bg": "pure_white_studio"}

    def test_resolve_layout_reference_empty(self) -> None:
        result = resolve_layout_reference()
        assert result.layout_reference_brief == ""
        assert result.source_asset_ids == []

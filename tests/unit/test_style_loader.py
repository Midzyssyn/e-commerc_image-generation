"""Unit tests for style_loader."""

from __future__ import annotations

import pytest

from src.listing.image_generation.style_loader import (
    default_shop_style_id,
    get_style,
    list_styles,
    merge_styles,
    shop_label_from_stem,
)


class TestStyleLoader:
    def test_shop_label_from_stem(self) -> None:
        assert shop_label_from_stem("shop_a") == "店铺A"
        assert shop_label_from_stem("shop_f") == "店铺F"

    def test_default_shop_style_id(self) -> None:
        assert default_shop_style_id() == "amazon"

    def test_list_styles_loads_yaml_files(self) -> None:
        styles = list_styles()
        ids = {s.style_id for s in styles}
        assert "luxury" in ids
        assert "minimal" in ids
        assert len(styles) >= 6

    def test_list_styles_includes_shop_labels(self) -> None:
        styles = {s.style_id: s for s in list_styles()}
        assert styles["amazon"].shop_label == "店铺A"
        assert styles["japanese"].shop_label == "店铺B"
        assert styles["luxury"].shop_label == "店铺C"

    def test_merge_styles_combines_fields(self) -> None:
        profile = merge_styles(["luxury", "minimal"])
        assert profile.style_ids == ["luxury", "minimal"]
        assert "premium soft light" in profile.lighting
        assert "clean even daylight" in profile.lighting
        assert profile.color_palette
        assert profile.mood

    def test_merge_styles_empty_returns_empty_profile(self) -> None:
        profile = merge_styles([])
        assert profile.style_ids == []
        assert profile.lighting == ""

    def test_get_style_raises_for_unknown(self) -> None:
        with pytest.raises(KeyError, match="not found"):
            get_style("nonexistent_style_xyz")

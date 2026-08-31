"""Unit tests for marketplace registry."""

from __future__ import annotations

from backend.app.domain.image_generation.registry.marketplace_registry import (
    default_marketplace_site_id,
    get_marketplace,
    list_marketplaces,
    resolve_on_image_language,
)


class TestMarketplaceRegistry:
    def test_default_site_is_amazon_us(self) -> None:
        assert default_marketplace_site_id() == "amazon_us"

    def test_list_marketplaces_includes_core_sites(self) -> None:
        site_ids = {m.site_id for m in list_marketplaces()}
        assert site_ids >= {"amazon_us", "amazon_ca", "amazon_de", "amazon_jp", "amazon_fr"}

    def test_get_marketplace_german(self) -> None:
        config = get_marketplace("amazon_de")
        assert config.display_name == "亚马逊德国站"
        assert config.language_name == "德语"
        assert config.on_image_copy_language == "German"

    def test_get_marketplace_unknown_falls_back_to_default(self) -> None:
        config = get_marketplace("unknown_site")
        assert config.site_id == "amazon_us"

    def test_resolve_on_image_language_japanese(self) -> None:
        assert resolve_on_image_language("amazon_jp") == "Japanese"

    def test_marketplace_to_dict(self) -> None:
        payload = get_marketplace("amazon_fr").to_dict()
        assert payload["site_id"] == "amazon_fr"
        assert payload["on_image_copy_language"] == "French"

"""Unit tests for dual product reference image routing."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import ProductImageRequest
from backend.app.domain.image_generation.generation.reference_image_router import (
    all_analysis_reference_paths,
    normalize_product_reference_paths,
    reference_strategy_for_image_type,
    resolve_generation_ref_paths,
    uses_detail_fallback_for_composition,
)


def _request(**kwargs) -> ProductImageRequest:
    return ProductImageRequest(product_name="Test", **kwargs)


class TestReferenceImageRouter:
    def test_legacy_product_images_treated_as_detail(self) -> None:
        detail, composition = normalize_product_reference_paths(
            product_images=["/tmp/close.png"],
        )
        assert detail == ["/tmp/close.png"]
        assert composition == []

    def test_explicit_detail_and_composition(self) -> None:
        detail, composition = normalize_product_reference_paths(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/wide.png"],
        )
        assert detail == ["/tmp/detail.png"]
        assert composition == ["/tmp/wide.png"]

    def test_all_analysis_paths_merges_and_dedupes(self) -> None:
        request = _request(
            product_detail_images=["/tmp/a.png", "/tmp/b.png"],
            product_composition_images=["/tmp/b.png", "/tmp/c.png"],
        )
        assert all_analysis_reference_paths(request) == [
            "/tmp/a.png",
            "/tmp/b.png",
            "/tmp/c.png",
        ]

    def test_composition_slot_merges_both_refs_when_available(self) -> None:
        request = _request(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/scene.png"],
        )
        paths, mode = resolve_generation_ref_paths("aplus_usage_scene", request)
        assert paths == ["/tmp/scene.png", "/tmp/detail.png"]
        assert mode == "composition_with_detail"

    def test_composition_slot_uses_composition_only(self) -> None:
        request = _request(product_composition_images=["/tmp/scene.png"])
        paths, mode = resolve_generation_ref_paths("product_scene", request)
        assert paths == ["/tmp/scene.png"]
        assert mode == "composition"

    def test_composition_slot_falls_back_to_detail(self) -> None:
        request = _request(product_detail_images=["/tmp/detail.png"])
        paths, mode = resolve_generation_ref_paths("usage_scenario", request)
        assert paths == ["/tmp/detail.png"]
        assert mode == "detail_fallback"
        assert uses_detail_fallback_for_composition("usage_scenario", request) is True

    def test_detail_slot_prefers_detail_refs(self) -> None:
        request = _request(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/scene.png"],
        )
        paths, mode = resolve_generation_ref_paths("white_bg", request)
        assert paths == ["/tmp/detail.png"]
        assert mode == "detail"

    def test_operation_steps_uses_detail_strategy(self) -> None:
        request = _request(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/scene.png"],
        )
        paths, mode = resolve_generation_ref_paths("operation_steps", request)
        assert paths == ["/tmp/detail.png"]
        assert mode == "detail"

    def test_features_attributes_uses_composition_strategy(self) -> None:
        request = _request(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/scene.png"],
        )
        paths, mode = resolve_generation_ref_paths("features_attributes", request)
        assert paths == ["/tmp/scene.png", "/tmp/detail.png"]
        assert mode == "composition_with_detail"

    def test_product_purpose_uses_composition_strategy(self) -> None:
        assert reference_strategy_for_image_type("product_purpose") == "composition"

    def test_detail_with_fallback_uses_detail_first(self) -> None:
        request = _request(
            product_detail_images=["/tmp/detail.png"],
            product_composition_images=["/tmp/scene.png"],
        )
        paths, mode = resolve_generation_ref_paths("aplus_selling_points", request)
        assert paths == ["/tmp/detail.png"]
        assert mode == "detail"

    def test_reference_strategy_mapping(self) -> None:
        assert reference_strategy_for_image_type("product_scene") == "composition"
        assert reference_strategy_for_image_type("white_bg") == "detail"
        assert reference_strategy_for_image_type("operation_steps") == "detail"
        assert reference_strategy_for_image_type("aplus_selling_points") == "detail_with_fallback"

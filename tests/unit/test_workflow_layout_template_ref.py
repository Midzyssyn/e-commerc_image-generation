"""Unit tests: shop layout template image is NOT attached at generation time."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.app.domain.image_generation.dto import HumanRevision, LayoutAsset, ProductImageRequest
from backend.app.domain.image_generation.prompt.product_scale import layout_template_role_prompt
from backend.app.domain.image_generation.workflow import (
    _finalize_generation_prompt,
    _resolve_refs_for_slot,
)


class TestLayoutTemplateVisualRef:
    def test_non_purpose_slot_does_not_prepend_layout_template(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        layout_ref = tmp_path / "layout.png"
        product_ref.write_bytes(b"product")
        layout_ref.write_bytes(b"layout")

        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            selected_layout_assets_by_type={"white_bg": "user_white_bg"},
            operator_id="alice",
        )
        asset = LayoutAsset(
            asset_id="user_white_bg",
            display_name="white_bg",
            source="user",
            image_types=["white_bg"],
            reference_images=[str(layout_ref)],
        )

        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ), patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images",
            return_value=[MagicMock(data=b"P", mime_type="image/png")],
        ) as mock_product:
            resolved, _, _, iteration_attached, layout_attached = _resolve_refs_for_slot(
                request, "white_bg"
            )

        assert layout_attached is False
        assert iteration_attached is False
        assert len(resolved) == 1
        assert resolved[0][0] == b"P"
        mock_product.assert_called_once()

    def test_product_purpose_skips_layout_template(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        layout_ref = tmp_path / "layout.png"
        product_ref.write_bytes(b"product")
        layout_ref.write_bytes(b"layout")

        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            selected_layout_assets_by_type={"product_purpose": "user_purpose"},
            operator_id="alice",
        )
        asset = LayoutAsset(
            asset_id="user_purpose",
            display_name="purpose",
            source="user",
            image_types=["product_purpose"],
            reference_images=[str(layout_ref)],
        )

        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ), patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images",
            return_value=[MagicMock(data=b"P", mime_type="image/png")],
        ) as mock_product:
            resolved, _, _, _, layout_attached = _resolve_refs_for_slot(
                request, "product_purpose"
            )

        assert layout_attached is False
        assert len(resolved) == 1
        assert resolved[0][0] == b"P"
        mock_product.assert_called_once()

    def test_iteration_uses_canvas_without_layout_template(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        layout_ref = tmp_path / "layout.png"
        generated_ref = tmp_path / "generated.png"
        product_ref.write_bytes(b"product")
        layout_ref.write_bytes(b"layout")
        generated_ref.write_bytes(b"generated")

        revision = HumanRevision(
            variant_iteration_base={"white_bg": {0: str(generated_ref)}},
        )
        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            selected_layout_assets_by_type={"white_bg": "user_white_bg"},
            human_revision=revision,
            operator_id="alice",
        )
        asset = LayoutAsset(
            asset_id="user_white_bg",
            display_name="white_bg",
            source="user",
            image_types=["white_bg"],
            reference_images=[str(layout_ref)],
        )

        def _resolve(paths):
            if str(paths[0]) == str(generated_ref):
                return [MagicMock(data=b"G", mime_type="image/png")]
            return [MagicMock(data=b"P", mime_type="image/png")]

        with patch(
            "backend.app.domain.image_generation.layout.layout_dsl_loader.get_layout_asset",
            return_value=asset,
        ), patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images",
            side_effect=_resolve,
        ):
            resolved, _, _, iteration_attached, layout_attached = _resolve_refs_for_slot(
                request, "white_bg", variant_index=0
            )

        assert iteration_attached is True
        assert layout_attached is False
        assert resolved[0][0] == b"G"
        assert resolved[1][0] == b"P"

    def test_legacy_layout_template_role_only_when_explicitly_enabled(self) -> None:
        assert layout_template_role_prompt(has_layout_template=False) == ""
        role = layout_template_role_prompt(has_layout_template=True)
        assert "LAYOUT TEMPLATE REFERENCE" in role

    def test_finalize_never_appends_layout_template_role(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "white_bg",
            "",
            reference_mode="detail",
            layout_template_attached=True,
        )
        assert "LAYOUT TEMPLATE REFERENCE" not in result

    def test_finalize_skips_layout_role_when_iterating(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "white_bg",
            "",
            reference_mode="detail",
            layout_template_attached=True,
            iteration_base_attached=True,
            plan_description="update",
        )
        assert "LAYOUT TEMPLATE REFERENCE" not in result
        assert "ITERATION EDIT" in result

    def test_finalize_empty_brief_skips_layout_requirements(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "white_bg",
            "",
            reference_mode="detail",
            layout_template_attached=True,
        )
        assert "LAYOUT REQUIREMENTS (MUST FOLLOW EXACTLY):" not in result
        assert "COORDINATE GRID" not in result
        assert "LAYOUT TEMPLATE REFERENCE" not in result

    def test_finalize_coordinate_grid_activates_geometry(self) -> None:
        layout_block = "\n".join(
            [
                "LAYOUT REQUIREMENTS (MUST FOLLOW EXACTLY):",
                "COORDINATE GRID (% of full frame, origin top-left):",
                "- [product] product_main: x=8–48, y=10–80 (w=40, h=70)",
                "HARD CONSTRAINTS:",
                "- Place product ONLY inside assigned regions.",
            ]
        )
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "usage_scenario",
            layout_block,
            reference_mode="detail_fallback",
            layout_template_attached=False,
        )
        assert "COORDINATE GRID" in result
        assert "x=8" in result
        assert "LAYOUT GRID ACTIVE" in result
        assert "Recompose as medium-wide lifestyle shot" not in result
        assert "LAYOUT TEMPLATE REFERENCE" not in result
        assert "Image 1" not in result
        assert "COORDINATE GRID / LAYOUT REQUIREMENTS" in result

"""Unit tests for hidden style reference attachment in workflow."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.image_generation.dto import ProductImageRequest
from backend.app.domain.image_generation.workflow import (
    _resolve_refs_for_slot,
    _should_attach_style_reference,
)


class TestWorkflowStyleReference:
    def test_should_attach_style_reference_skips_white_bg(self, tmp_path) -> None:
        style_path = tmp_path / "style.png"
        style_path.write_bytes(b"fake")
        assert _should_attach_style_reference("white_bg", [str(style_path)]) is False
        assert _should_attach_style_reference("usage_scenario", [str(style_path)]) is True

    def test_resolve_refs_appends_style_reference_for_non_white_bg(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        style_ref = tmp_path / "style.png"
        product_ref.write_bytes(b"product")
        style_ref.write_bytes(b"style")

        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            style_reference_images=[str(style_ref)],
        )

        with patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images"
        ) as mock_product, patch(
            "backend.app.domain.image_generation.workflow.resolve_style_images"
        ) as mock_style:
            mock_product.return_value = [MagicMock(data=b"p", mime_type="image/png")]
            mock_style.return_value = [MagicMock(data=b"s", mime_type="image/png")]
            resolved, _, attached, iteration_attached, layout_attached = _resolve_refs_for_slot(
                request, "usage_scenario"
            )

        assert attached is True
        assert iteration_attached is False
        assert layout_attached is False
        assert len(resolved) == 2
        mock_style.assert_called_once()

    def test_resolve_refs_skips_style_reference_for_white_bg(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        style_ref = tmp_path / "style.png"
        product_ref.write_bytes(b"product")
        style_ref.write_bytes(b"style")

        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            style_reference_images=[str(style_ref)],
        )

        with patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images"
        ) as mock_product, patch(
            "backend.app.domain.image_generation.workflow.resolve_style_images"
        ) as mock_style:
            mock_product.return_value = [MagicMock(data=b"p", mime_type="image/png")]
            resolved, _, attached, iteration_attached, layout_attached = _resolve_refs_for_slot(
                request, "white_bg"
            )

        assert attached is False
        assert iteration_attached is False
        assert layout_attached is False
        assert len(resolved) == 1
        mock_style.assert_not_called()

    def test_resolve_refs_raises_when_reference_limit_exceeded(self, tmp_path) -> None:
        product_refs = []
        for index in range(20):
            path = tmp_path / f"product_{index}.png"
            path.write_bytes(b"x")
            product_refs.append(str(path))
        style_ref = tmp_path / "style.png"
        style_ref.write_bytes(b"style")

        request = ProductImageRequest(
            product_name="Test",
            product_image=product_refs[0],
            product_detail_images=product_refs,
            style_reference_images=[str(style_ref)],
        )

        with pytest.raises(ValueError, match="参考图总数不能超过"):
            _resolve_refs_for_slot(request, "usage_scenario")

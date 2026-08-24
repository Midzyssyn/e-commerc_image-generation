"""Unit tests for iteration-base reference prepending in workflow."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.image_generation.dto import HumanRevision, ProductImageRequest
from backend.app.domain.image_generation.workflow import (
    _finalize_generation_prompt,
    _resolve_refs_for_slot,
)


class TestWorkflowIterationBase:
    def test_resolve_refs_without_iteration_base_uses_product_refs_only(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        product_ref.write_bytes(b"product")

        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
        )

        with patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images"
        ) as mock_product:
            mock_product.return_value = [MagicMock(data=b"p", mime_type="image/png")]
            resolved, _, style_attached, iteration_attached, layout_attached = (
                _resolve_refs_for_slot(request, "white_bg")
            )

        assert style_attached is False
        assert iteration_attached is False
        assert layout_attached is False
        assert len(resolved) == 1
        assert resolved[0][0] == b"p"
        mock_product.assert_called_once_with([str(product_ref)])

    def test_resolve_refs_prepends_iteration_base_before_product_refs(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        generated_ref = tmp_path / "generated.png"
        product_ref.write_bytes(b"product")
        generated_ref.write_bytes(b"generated")

        revision = HumanRevision(
            variant_iteration_base={"product_scene": {0: str(generated_ref)}},
        )
        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            human_revision=revision,
        )

        def _resolve(paths):
            if str(paths[0]) == str(generated_ref):
                return [MagicMock(data=b"g", mime_type="image/png")]
            return [MagicMock(data=b"p", mime_type="image/png")]

        with patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images",
            side_effect=_resolve,
        ) as mock_product:
            resolved, _, _, iteration_attached, layout_attached = _resolve_refs_for_slot(
                request, "product_scene", variant_index=0
            )

        assert iteration_attached is True
        assert layout_attached is False
        assert len(resolved) == 2
        assert resolved[0][0] == b"g"
        assert resolved[1][0] == b"p"
        assert mock_product.call_count == 2

    def test_resolve_refs_raises_when_iteration_base_missing(self, tmp_path) -> None:
        product_ref = tmp_path / "product.png"
        product_ref.write_bytes(b"product")
        missing_generated = tmp_path / "missing.png"

        revision = HumanRevision(
            variant_iteration_base={"product_scene": {0: str(missing_generated)}},
        )
        request = ProductImageRequest(
            product_name="Test",
            product_image=str(product_ref),
            product_detail_images=[str(product_ref)],
            human_revision=revision,
        )

        with patch(
            "backend.app.domain.image_generation.workflow.resolve_product_images"
        ) as mock_product:
            mock_product.side_effect = [
                [MagicMock(data=b"p", mime_type="image/png")],
                [],
            ]
            with pytest.raises(ValueError, match="迭代成图不可用"):
                _resolve_refs_for_slot(request, "product_scene", variant_index=0)


class TestFinalizeGenerationPromptIteration:
    def test_iteration_mode_appends_creative_plan_update(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "white_bg",
            "",
            reference_mode="detail",
            iteration_base_attached=True,
            plan_description="【主体位置】\n暖色背景",
        )
        assert "ITERATION EDIT (CRITICAL):" in result
        assert "CREATIVE PLAN UPDATE (CRITICAL):" in result
        assert "暖色背景" in result

    def test_iteration_with_human_revision_skips_creative_plan_update(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.\n\nHUMAN REVISION REQUIREMENTS (MUST OVERRIDE ALL CONFLICTING INSTRUCTIONS):\nwarmer light",
            "white_bg",
            "",
            reference_mode="detail",
            iteration_base_attached=True,
            plan_description="【主体位置】\n暖色背景",
            apply_creative_plan_update=False,
            human_revision_active=True,
        )
        assert "ITERATION EDIT (CRITICAL):" in result
        assert "HUMAN REVISION REQUIREMENTS (above) take priority" in result
        assert "CREATIVE PLAN UPDATE (CRITICAL):" not in result

    def test_non_iteration_mode_skips_creative_plan_update(self) -> None:
        result = _finalize_generation_prompt(
            "Scene prompt.",
            "white_bg",
            "",
            reference_mode="detail",
            iteration_base_attached=False,
            plan_description="【主体位置】\n暖色背景",
        )
        assert "CREATIVE PLAN UPDATE (CRITICAL):" not in result

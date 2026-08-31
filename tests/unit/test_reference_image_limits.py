"""Unit tests for reference image limits."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.dto import MAX_REFERENCE_IMAGES, MAX_STYLE_REFERENCE_IMAGES
from backend.app.domain.image_generation.generation.image_loader import resolve_product_images, resolve_style_images


class TestReferenceImageLimits:
    def test_constants(self) -> None:
        assert MAX_REFERENCE_IMAGES == 20
        assert MAX_STYLE_REFERENCE_IMAGES == 10

    def test_resolve_product_images_rejects_over_limit(self, tmp_path) -> None:
        paths = []
        for i in range(MAX_REFERENCE_IMAGES + 1):
            p = tmp_path / f"ref{i}.png"
            p.write_bytes(b"x")
            paths.append(str(p))
        with pytest.raises(ValueError, match="参考图最多"):
            resolve_product_images(paths)

    def test_resolve_style_images_rejects_over_limit(self, tmp_path) -> None:
        paths = []
        for i in range(MAX_STYLE_REFERENCE_IMAGES + 1):
            p = tmp_path / f"style{i}.png"
            p.write_bytes(b"x")
            paths.append(str(p))
        with pytest.raises(ValueError, match="风格参考图最多"):
            resolve_style_images(paths)

"""Unit tests for style_reference_renderer."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from src.listing.image_generation.dto import StyleReferenceEditState
from src.listing.image_generation.style_loader import get_style
from src.listing.image_generation.style_reference_renderer import (
    build_edit_state_from_style_config,
    ensure_style_reference_for_style_id,
    render_style_reference_image,
    render_style_reference_png,
    sanitize_style_reference_edit_state,
    sanitize_style_reference_text,
)


class TestStyleReferenceRenderer:
    def test_sanitize_style_reference_text_strips_forbidden_terms(self) -> None:
        cleaned = sanitize_style_reference_text("Amazon brand sale 50%", "Fallback")
        assert "Amazon" not in cleaned
        assert "sale" not in cleaned.lower() or "sale" not in cleaned.split()

    def test_sanitize_edit_state_normalizes_palette_length(self) -> None:
        state = sanitize_style_reference_edit_state(
            StyleReferenceEditState(title="Test", palette=["#111111", "#222222"])
        )
        assert len(state.palette) == 6
        assert state.palette[0] == "#111111"
        assert state.palette[1] == "#222222"

    def test_render_style_reference_image_size(self) -> None:
        state = sanitize_style_reference_edit_state(None)
        image = render_style_reference_image(state)
        assert image.size == (1024, 1024)

    def test_render_style_reference_png_writes_file(self, tmp_path: Path) -> None:
        state = sanitize_style_reference_edit_state(
            StyleReferenceEditState(title="Test palette", palette=["#FFFFFF"] * 6)
        )
        output = tmp_path / "style.png"
        path = render_style_reference_png(state, output)
        assert Path(path).exists()
        with Image.open(path) as image:
            assert image.size == (1024, 1024)

    def test_build_edit_state_from_style_config(self) -> None:
        config = get_style("amazon")
        state = build_edit_state_from_style_config(config)
        assert len(state.palette) == 6
        assert state.title

    def test_ensure_style_reference_for_style_id(self) -> None:
        path = ensure_style_reference_for_style_id("amazon")
        assert Path(path).exists()

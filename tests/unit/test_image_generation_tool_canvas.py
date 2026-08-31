"""Tests for ImageGenerationTool API canvas + fit/pad pipeline."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
from PIL import Image

from backend.app.domain.image_generation.size.api_size_resolver import resolve_api_canvas
from backend.app.domain.image_generation.generation.image_generation_tool import ImageGenerationTool
from backend.app.domain.image_generation.providers.base_image_provider import ImageGenerationResponse


def _make_png(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    img_cfg = MagicMock()
    img_cfg.provider = "gpt_image"
    img_cfg.model = "doubao-seedream-4-0"
    img_cfg.size = "1920x1920"
    img_cfg.seedream_min_pixels = 3_686_400
    settings.image_generation = img_cfg
    return settings


def test_tool_uses_api_size_and_fits_to_target(tmp_path, mock_settings):
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(1464, 600)
    assert needs_crop is True

    api_png = _make_png(api_w, api_h)
    mock_provider = MagicMock()
    mock_provider.generate_image.return_value = ImageGenerationResponse(
        image_bytes=api_png,
        mime_type="image/png",
        provider="gpt_image",
        model="seedream",
    )

    tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
    tool._provider = mock_provider

    result = tool.generate_image(
        prompt="aplus banner",
        resolved_reference_images=[(b"ref", "image/png")],
        output_filename="aplus_brand_story_size_b.png",
        size="1464x600",
    )

    mock_provider.generate_image.assert_called_once_with(
        prompt="aplus banner",
        reference_images=[(b"ref", "image/png")],
        size=api_size,
    )

    out_path = tmp_path / "aplus_brand_story_size_b.png"
    assert out_path.exists()
    with Image.open(out_path) as img:
        assert img.size == (1464, 600)
    assert result.file_path == str(out_path)


def test_tool_scales_up_and_fits_1536x864(tmp_path, mock_settings):
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(1536, 864)
    assert needs_crop is True
    assert api_size == "2560x1440"

    mock_provider = MagicMock()
    mock_provider.generate_image.return_value = ImageGenerationResponse(
        image_bytes=_make_png(api_w, api_h),
        mime_type="image/png",
        provider="gpt_image",
        model="seedream",
    )

    tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
    tool._provider = mock_provider

    tool.generate_image(
        prompt="main image",
        resolved_reference_images=[(b"ref", "image/png")],
        output_filename="white_bg_1.png",
        size="1536x864",
    )

    mock_provider.generate_image.assert_called_once_with(
        prompt="main image",
        reference_images=[(b"ref", "image/png")],
        size="2560x1440",
    )

    out_path = tmp_path / "white_bg_1.png"
    assert out_path.exists()
    with Image.open(out_path) as img:
        assert img.size == (1536, 864)

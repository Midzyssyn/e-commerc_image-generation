"""Tests for A+ single-generation multi-size delivery."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
from PIL import Image

from src.listing.image_generation.dto import SizeProfile
from src.listing.image_generation.image_postprocess import center_pad_to_size
from src.listing.image_generation.image_generation_tool import ImageGenerationTool
from src.listing.image_generation.providers.base_image_provider import ImageGenerationResponse
from src.listing.image_generation.slot_dimensions import resolve_aplus_content_dimensions


def _make_png(width: int, height: int, color: str = "red") -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_resolve_aplus_content_dimensions_uses_min():
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=970, height=600),
        SizeProfile(profile_id="size_b", label="B", width=1464, height=600),
    ]
    assert resolve_aplus_content_dimensions(profiles) == (970, 600)


def test_resolve_aplus_content_dimensions_mixed_aspect_defaults():
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=970, height=600),
        SizeProfile(profile_id="size_b", label="B", width=1464, height=1464),
    ]
    assert resolve_aplus_content_dimensions(profiles) == (970, 600)


def test_pad_preserves_center_content_pixels():
    content = _make_png(970, 600, color="red")
    padded = center_pad_to_size(content, 1464, 600, fill="#FFFFFF")

    with Image.open(io.BytesIO(content)) as src:
        with Image.open(io.BytesIO(padded)) as out:
            assert out.size == (1464, 600)
            left = (1464 - 970) // 2
            center_region = out.crop((left, 0, left + 970, 600))
            assert list(src.getdata()) == list(center_region.getdata())

            for x in range(left):
                assert out.getpixel((x, 0)) == (255, 255, 255)
            for x in range(left + 970, 1464):
                assert out.getpixel((x, 0)) == (255, 255, 255)


def test_pad_970x600_to_1464x1464_preserves_center_content():
    content = _make_png(970, 600, color="red")
    padded = center_pad_to_size(content, 1464, 1464, fill="#FFFFFF")

    with Image.open(io.BytesIO(content)) as src:
        with Image.open(io.BytesIO(padded)) as out:
            assert out.size == (1464, 1464)
            left = (1464 - 970) // 2
            top = (1464 - 600) // 2
            center_region = out.crop((left, top, left + 970, top + 600))
            assert list(src.getdata()) == list(center_region.getdata())
            assert out.getpixel((0, 0)) == (255, 255, 255)
            assert out.getpixel((1463, 1463)) == (255, 255, 255)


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


def _make_bordered_png(
    width: int,
    height: int,
    *,
    border: int = 12,
    border_color: tuple[int, int, int] = (255, 0, 0),
    fill: tuple[int, int, int] = (0, 0, 255),
) -> bytes:
    img = Image.new("RGB", (width, height), fill)
    for y in range(height):
        for x in range(width):
            if (
                x < border
                or y < border
                or x >= width - border
                or y >= height - border
            ):
                img.putpixel((x, y), border_color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _assert_red_border_on_all_edges(img: Image.Image, *, margin: int = 3) -> None:
    red = (255, 0, 0)
    width, height = img.size
    assert any(img.getpixel((x, y)) == red for x in range(width) for y in range(margin))
    assert any(
        img.getpixel((x, y)) == red
        for x in range(width)
        for y in range(height - margin, height)
    )
    assert any(img.getpixel((x, y)) == red for x in range(margin) for y in range(height))
    assert any(
        img.getpixel((x, y)) == red
        for x in range(width - margin, width)
        for y in range(height)
    )


def test_generate_image_multi_size_single_api_call(tmp_path, mock_settings):
    from src.listing.image_generation.api_size_resolver import resolve_api_canvas

    api_w, api_h, api_size, _ = resolve_api_canvas(970, 600)
    api_png = _make_bordered_png(api_w, api_h)

    mock_provider = MagicMock()
    mock_provider.generate_image.return_value = ImageGenerationResponse(
        image_bytes=api_png,
        mime_type="image/png",
        provider="gpt_image",
        model="seedream",
    )

    tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
    tool._provider = mock_provider

    results = tool.generate_image_multi_size(
        prompt="aplus banner",
        targets=[
            ("aplus_selling_points_size_a.png", 970, 600),
            ("aplus_selling_points_size_b.png", 1464, 600),
        ],
        resolved_reference_images=[(b"ref", "image/png")],
    )

    mock_provider.generate_image.assert_called_once()
    assert mock_provider.generate_image.call_args.kwargs["size"] == api_size
    assert len(results) == 2

    path_a = tmp_path / "aplus_selling_points_size_a.png"
    path_b = tmp_path / "aplus_selling_points_size_b.png"
    assert path_a.exists() and path_b.exists()

    with Image.open(path_a) as img_a:
        assert img_a.size == (970, 600)
        _assert_red_border_on_all_edges(img_a)
    with Image.open(path_b) as img_b:
        assert img_b.size == (1464, 600)

    with Image.open(path_a) as img_a:
        with Image.open(path_b) as img_b:
            left = (1464 - 970) // 2
            center = img_b.crop((left, 0, left + 970, 600))
            assert list(img_a.getdata()) == list(center.getdata())


def test_generate_image_multi_size_970x600_and_1464x1464(tmp_path, mock_settings):
    from src.listing.image_generation.api_size_resolver import resolve_api_canvas

    api_w, api_h, api_size, _ = resolve_api_canvas(970, 600)
    api_png = _make_bordered_png(api_w, api_h)

    mock_provider = MagicMock()
    mock_provider.generate_image.return_value = ImageGenerationResponse(
        image_bytes=api_png,
        mime_type="image/png",
        provider="gpt_image",
        model="seedream",
    )

    tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
    tool._provider = mock_provider

    tool.generate_image_multi_size(
        prompt="aplus banner",
        targets=[
            ("aplus_selling_points_size_a.png", 970, 600),
            ("aplus_selling_points_size_b.png", 1464, 1464),
        ],
        resolved_reference_images=[(b"ref", "image/png")],
    )

    mock_provider.generate_image.assert_called_once()
    assert mock_provider.generate_image.call_args.kwargs["size"] == api_size

    path_a = tmp_path / "aplus_selling_points_size_a.png"
    path_b = tmp_path / "aplus_selling_points_size_b.png"

    with Image.open(path_a) as img_a:
        assert img_a.size == (970, 600)
        _assert_red_border_on_all_edges(img_a)
    with Image.open(path_b) as img_b:
        assert img_b.size == (1464, 1464)

    with Image.open(path_a) as img_a:
        with Image.open(path_b) as img_b:
            left = (1464 - 970) // 2
            top = (1464 - 600) // 2
            center = img_b.crop((left, top, left + 970, top + 600))
            assert list(img_a.getdata()) == list(center.getdata())

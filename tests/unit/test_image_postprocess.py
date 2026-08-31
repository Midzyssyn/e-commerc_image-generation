"""Tests for image post-processing helpers."""

from __future__ import annotations

import io

from PIL import Image

from backend.app.domain.image_generation.generation.image_postprocess import (
    center_pad_to_size,
    fit_and_pad_to_size,
)


def _make_png(width: int, height: int, color: str = "red") -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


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


def test_fit_and_pad_same_size_returns_original():
    raw = _make_png(970, 600, color="green")
    assert fit_and_pad_to_size(raw, 970, 600) == raw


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


def test_fit_and_pad_scales_down_large_api_image_without_cropping_border():
    api = _make_bordered_png(1232, 760)
    fitted = fit_and_pad_to_size(api, 970, 600)

    with Image.open(io.BytesIO(fitted)) as img:
        assert img.size == (970, 600)
        _assert_red_border_on_all_edges(img)


def test_fit_and_pad_seedream_api_to_main_image_delivery_preserves_border():
    """2560x1440 API canvas -> 1536x864 delivery must keep edge content (no crop)."""
    api = _make_bordered_png(2560, 1440, border=16)
    fitted = fit_and_pad_to_size(api, 1536, 864)

    with Image.open(io.BytesIO(fitted)) as img:
        assert img.size == (1536, 864)
        _assert_red_border_on_all_edges(img)


def test_fit_and_pad_pads_smaller_api_image():
    api = _make_png(968, 598, color="orange")
    fitted = fit_and_pad_to_size(api, 970, 600)

    with Image.open(io.BytesIO(fitted)) as img:
        assert img.size == (970, 600)
        left = (970 - 968) // 2
        top = (600 - 598) // 2
        assert img.getpixel((left, top)) == (255, 165, 0)
        assert img.getpixel((0, 0)) == (255, 255, 255)


def test_fit_and_pad_delegates_to_center_pad_when_already_fits():
    inner = _make_png(900, 560, color="purple")
    fitted = fit_and_pad_to_size(inner, 970, 600)
    expected = center_pad_to_size(inner, 970, 600, fill="#FFFFFF")

    with Image.open(io.BytesIO(fitted)) as got:
        with Image.open(io.BytesIO(expected)) as want:
            assert got.size == want.size == (970, 600)
            assert list(got.getdata()) == list(want.getdata())

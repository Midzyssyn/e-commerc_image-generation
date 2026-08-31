"""Tests for API canvas size resolver."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.size.api_size_resolver import (
    DEFAULT_SEEDREAM_MIN_PIXELS,
    resolve_api_canvas,
)


def test_1464x600_meets_min_pixels_same_aspect():
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(1464, 600)
    assert api_w * api_h >= DEFAULT_SEEDREAM_MIN_PIXELS
    assert api_w >= 1464
    assert api_h >= 600
    assert abs((api_w / api_h) - (1464 / 600)) < 0.02
    assert needs_crop is True
    assert api_size == f"{api_w}x{api_h}"


def test_970x600_meets_min_pixels():
    api_w, api_h, _, needs_crop = resolve_api_canvas(970, 600)
    assert api_w * api_h >= DEFAULT_SEEDREAM_MIN_PIXELS
    assert api_w >= 970
    assert api_h >= 600
    assert needs_crop is True


def test_1536x864_scales_up_for_seedream_45():
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(1536, 864)
    assert api_w * api_h >= DEFAULT_SEEDREAM_MIN_PIXELS
    assert api_w >= 1536
    assert api_h >= 864
    assert api_w == 2560
    assert api_h == 1440
    assert api_size == "2560x1440"
    assert needs_crop is True


def test_dimensions_aligned_to_eight():
    api_w, api_h, _, _ = resolve_api_canvas(1464, 600)
    assert api_w % 8 == 0
    assert api_h % 8 == 0


def test_invalid_target_raises():
    with pytest.raises(ValueError):
        resolve_api_canvas(0, 600)


def test_970_square_never_aligns_down_to_968():
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(970, 970)
    assert api_w >= 970
    assert api_h >= 970
    assert "968" not in api_size
    assert needs_crop is True

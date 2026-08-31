"""Tests for provider capability loader."""

from __future__ import annotations

from backend.app.domain.image_generation.size.provider_capability_loader import (
    DEFAULT_MIN_PIXELS,
    resolve_capability,
)


def test_resolve_capability_seedream_model():
    cap = resolve_capability(provider_id="gpt_image", model="doubao-seedream-4-5-251128")
    assert cap.provider_id == "gpt_image"
    assert cap.profile_id == "seedream"
    assert cap.min_pixels == DEFAULT_MIN_PIXELS
    assert cap.max_side == 4096


def test_resolve_capability_dalle_model():
    cap = resolve_capability(provider_id="gpt_image", model="dall-e-3")
    assert cap.profile_id == "dalle"
    assert "1024x1024" in cap.discrete_sizes


def test_effective_min_pixels_settings_override():
    from unittest.mock import MagicMock

    from backend.app.domain.shared.settings import ImageGenerationSettings

    settings = MagicMock()
    settings.image_generation = ImageGenerationSettings(
        provider="gpt_image",
        model="doubao-seedream-4-5",
        size="2560x1440",
        output_collection="product_generation",
        seedream_min_pixels=1_000_000,
    )
    cap = resolve_capability(settings)
    assert cap.effective_min_pixels(settings) == 1_000_000

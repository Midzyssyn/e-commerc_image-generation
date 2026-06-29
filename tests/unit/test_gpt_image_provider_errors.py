"""Tests for GPT image provider HTTP error details."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

from src.listing.image_generation.providers.gpt_image_provider import (
    GPTImageProvider,
    GPTImageProviderError,
)


@pytest.fixture
def seedream_provider():
    settings = MagicMock()
    img_cfg = MagicMock()
    img_cfg.provider = "gpt_image"
    img_cfg.model = "doubao-seedream-4-0-250828"
    img_cfg.size = "1920x1920"
    img_cfg.api_key = "test-key"
    img_cfg.base_url = "https://example.com/v1"
    img_cfg.edit_model = None
    settings.image_generation = img_cfg
    return GPTImageProvider(settings)


def test_seedream_400_includes_size_and_response_text(seedream_provider):
    request = httpx.Request("POST", "https://example.com/v1/images/generations")
    response = httpx.Response(
        400,
        request=request,
        text='{"error":"invalid size"}',
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response

        with pytest.raises(GPTImageProviderError) as exc_info:
            seedream_provider.generate_image(
                prompt="test",
                reference_images=[(b"png", "image/png")],
                size="1464x600",
            )

    message = str(exc_info.value)
    assert "size=1464x600" in message
    assert "invalid size" in message

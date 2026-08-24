"""Tests for GPT image provider HTTP error details, Seedream controls, and gpt-image routing."""

from __future__ import annotations

import base64
from unittest.mock import MagicMock, patch

import httpx
import pytest

from backend.app.domain.image_generation.providers.gpt_image_provider import (
    GPTImageProvider,
    GPTImageProviderError,
)


def _img_cfg(**overrides):
    img_cfg = MagicMock()
    img_cfg.provider = "gpt_image"
    img_cfg.model = "doubao-seedream-4-0-250828"
    img_cfg.size = "1920x1920"
    img_cfg.api_key = "test-key"
    img_cfg.base_url = "https://example.com/v1"
    img_cfg.edit_model = None
    img_cfg.quality = None
    img_cfg.watermark = False
    img_cfg.reference_strength = None
    img_cfg.guidance_scale = None
    img_cfg.seed = None
    for key, value in overrides.items():
        setattr(img_cfg, key, value)
    return img_cfg


@pytest.fixture
def seedream_provider():
    settings = MagicMock()
    settings.image_generation = _img_cfg()
    return GPTImageProvider(settings)


@pytest.fixture
def seedream5_provider():
    settings = MagicMock()
    settings.image_generation = _img_cfg(
        model="doubao-seedream-5-0-pro-260628",
        watermark=False,
        reference_strength=0.80,
        guidance_scale=8.0,
        size="2K",
    )
    return GPTImageProvider(settings)


@pytest.fixture
def gpt_image_provider():
    settings = MagicMock()
    settings.image_generation = _img_cfg(
        model="gpt-image-2",
        edit_model="gpt-image-2",
        quality="medium",
        size="1024x1024",
    )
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


def test_seedream5_payload_omits_unsupported_controls(seedream5_provider):
    request = httpx.Request("POST", "https://example.com/v1/images/generations")
    response = httpx.Response(
        200,
        request=request,
        json={"data": [{"url": "https://example.com/out.png"}]},
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response
        client.get.return_value = httpx.Response(
            200,
            request=httpx.Request("GET", "https://example.com/out.png"),
            content=b"fake-png",
        )

        result = seedream5_provider.generate_image(
            prompt="candle product shot",
            reference_images=[(b"ref-png", "image/png"), (b"ref2", "image/png")],
            size="1536x1152",
        )

    assert result.image_bytes == b"fake-png"
    payload = client.post.call_args.kwargs["json"]
    assert payload["model"] == "doubao-seedream-5-0-pro-260628"
    assert "sequential_image_generation" not in payload
    assert "guidance_scale" not in payload
    assert "reference_strength" not in payload
    assert "seed" not in payload
    assert payload["watermark"] is False
    assert payload["size"] == "1536x1152"
    assert isinstance(payload["image"], list)
    assert len(payload["image"]) == 2


def test_seedream4_payload_still_disables_sequential(seedream_provider):
    request = httpx.Request("POST", "https://example.com/v1/images/generations")
    response = httpx.Response(
        200,
        request=request,
        json={"data": [{"url": "https://example.com/out.png"}]},
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response
        client.get.return_value = httpx.Response(
            200,
            request=httpx.Request("GET", "https://example.com/out.png"),
            content=b"fake-png",
        )

        seedream_provider.generate_image(
            prompt="test",
            reference_images=[(b"png", "image/png")],
            size="1920x1920",
        )

    payload = client.post.call_args.kwargs["json"]
    assert payload["sequential_image_generation"] == "disabled"


def test_gpt_image_edit_payload_includes_quality_and_unclamped_size(gpt_image_provider):
    request = httpx.Request("POST", "https://example.com/v1/images/edits")
    b64 = base64.b64encode(b"fake-png").decode("ascii")
    response = httpx.Response(
        200,
        request=request,
        json={"data": [{"b64_json": b64}]},
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response

        result = gpt_image_provider.generate_image(
            prompt="test prompt",
            reference_images=[(b"png-bytes", "image/png")],
            size="1536x1024",
        )

    assert result.image_bytes == b"fake-png"
    data = client.post.call_args.kwargs["data"]
    assert data["model"] == "gpt-image-2"
    assert data["quality"] == "medium"
    assert data["size"] == "1536x1024"
    assert "response_format" not in data


def test_gpt_image_defaults_edit_model_to_model_when_unset():
    settings = MagicMock()
    settings.image_generation = _img_cfg(
        model="gpt-image-2",
        edit_model=None,
        quality="medium",
    )
    provider = GPTImageProvider(settings)
    assert provider.edit_model == "gpt-image-2"
    assert provider.quality == "medium"


def test_gpt_image_text_only_payload_includes_quality(gpt_image_provider):
    request = httpx.Request("POST", "https://example.com/v1/images/generations")
    b64 = base64.b64encode(b"fake-png").decode("ascii")
    response = httpx.Response(
        200,
        request=request,
        json={"data": [{"b64_json": b64}]},
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response

        gpt_image_provider._generate_text_only("hello")

    payload = client.post.call_args.kwargs["json"]
    assert payload["model"] == "gpt-image-2"
    assert payload["quality"] == "medium"
    assert "response_format" not in payload

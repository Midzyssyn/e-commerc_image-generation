"""Tests for Wan 2.7 image provider."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

from backend.app.domain.image_generation.providers.image_provider_factory import ImageProviderFactory
from backend.app.domain.image_generation.providers.wan_image_provider import (
    WanImageProvider,
    WanImageProviderError,
    resolve_wan_size,
)


@pytest.fixture
def wan_provider():
    settings = MagicMock()
    img_cfg = MagicMock()
    img_cfg.provider = "wan_image"
    img_cfg.model = "wan2.7-image-pro"
    img_cfg.size = "2K"
    img_cfg.api_key = "test-key"
    img_cfg.base_url = "https://example.cn-beijing.maas.aliyuncs.com/api/v1"
    img_cfg.watermark = False
    img_cfg.thinking_mode = True
    img_cfg.n = 1
    settings.image_generation = img_cfg
    return WanImageProvider(settings)


def _success_response(image_url: str = "https://cdn.example.com/out.png") -> dict:
    return {
        "output": {
            "choices": [
                {
                    "message": {
                        "content": [
                            {"type": "image", "image": image_url},
                        ],
                    },
                },
            ],
            "finished": True,
        },
        "request_id": "req-1",
    }


def test_resolve_wan_size_tier_passthrough():
    assert resolve_wan_size("2K", "2K", has_refs=False) == "2K"
    assert resolve_wan_size("4K", "2K", has_refs=True) == "2K"


def test_resolve_wan_size_wxh_to_star():
    assert resolve_wan_size("2560x1440", "2K", has_refs=True) == "2560*1440"


def test_resolve_wan_size_scales_down_when_edit_limit_exceeded():
    result = resolve_wan_size("3000x3000", "2K", has_refs=True)
    width, height = map(int, result.split("*"))
    assert width * height <= 2048 * 2048


def test_text_to_image_payload_includes_thinking_mode(wan_provider):
    captured: dict = {}

    def fake_post(url, json=None, headers=None):
        captured["payload"] = json
        request = httpx.Request("POST", url)
        return httpx.Response(200, request=request, json=_success_response())

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.side_effect = fake_post
        client.get.return_value = httpx.Response(
            200,
            request=httpx.Request("GET", "https://cdn.example.com/out.png"),
            content=b"png-bytes",
        )

        wan_provider.generate_image(prompt="a flower shop", size="2K")

    payload = captured["payload"]
    content = payload["input"]["messages"][0]["content"]
    assert content == [{"text": "a flower shop"}]
    assert payload["parameters"]["thinking_mode"] is True


def test_edit_payload_uses_images_then_text_without_thinking_mode(wan_provider):
    captured: dict = {}

    def fake_post(url, json=None, headers=None):
        captured["payload"] = json
        request = httpx.Request("POST", url)
        return httpx.Response(200, request=request, json=_success_response())

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.side_effect = fake_post
        client.get.return_value = httpx.Response(
            200,
            request=httpx.Request("GET", "https://cdn.example.com/out.png"),
            content=b"png-bytes",
        )

        wan_provider.generate_image(
            prompt="apply paint to the car",
            reference_images=[(b"img1", "image/png"), (b"img2", "image/jpeg")],
            size="2560x1440",
        )

    payload = captured["payload"]
    content = payload["input"]["messages"][0]["content"]
    assert content[-1] == {"text": "apply paint to the car"}
    assert content[0]["image"].startswith("data:image/png;base64,")
    assert content[1]["image"].startswith("data:image/jpeg;base64,")
    assert "thinking_mode" not in payload["parameters"]
    assert payload["parameters"]["size"] == "2560*1440"


def test_parse_response_downloads_image_url(wan_provider):
    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", wan_provider.generation_endpoint),
            json=_success_response(),
        )
        client.get.return_value = httpx.Response(
            200,
            request=httpx.Request("GET", "https://cdn.example.com/out.png"),
            content=b"result-bytes",
        )

        result = wan_provider.generate_image(
            prompt="test",
            reference_images=[(b"ref", "image/png")],
        )

    assert result.image_bytes == b"result-bytes"
    assert result.provider == "wan_image"
    assert result.model == "wan2.7-image-pro"


def test_http_error_includes_size_and_response_text(wan_provider):
    request = httpx.Request("POST", wan_provider.generation_endpoint)
    response = httpx.Response(
        400,
        request=request,
        text='{"code":"InvalidParameter","message":"bad size"}',
    )

    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = response

        with pytest.raises(WanImageProviderError) as exc_info:
            wan_provider.generate_image(
                prompt="test",
                reference_images=[(b"ref", "image/png")],
                size="2560x1440",
            )

    message = str(exc_info.value)
    assert "size=2560*1440" in message
    assert "bad size" in message


def test_api_code_in_body_raises(wan_provider):
    with patch("httpx.Client") as client_cls:
        client = client_cls.return_value.__enter__.return_value
        client.post.return_value = httpx.Response(
            200,
            request=httpx.Request("POST", wan_provider.generation_endpoint),
            json={"code": "InvalidParameter", "message": "num_images_per_prompt must be 1"},
        )

        with pytest.raises(WanImageProviderError) as exc_info:
            wan_provider.generate_image(
                prompt="test",
                reference_images=[(b"ref", "image/png")],
            )

    assert "num_images_per_prompt must be 1" in str(exc_info.value)


def test_factory_creates_wan_provider():
    settings = MagicMock()
    img_cfg = MagicMock()
    img_cfg.provider = "wan_image"
    img_cfg.model = "wan2.7-image-pro"
    img_cfg.size = "2K"
    img_cfg.api_key = "test-key"
    img_cfg.base_url = "https://example.cn-beijing.maas.aliyuncs.com/api/v1"
    img_cfg.watermark = False
    img_cfg.thinking_mode = True
    img_cfg.n = 1
    settings.image_generation = img_cfg

    provider = ImageProviderFactory.create(settings)

    assert isinstance(provider, WanImageProvider)

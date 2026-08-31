"""DashScope Wan 2.7 multimodal image generation provider (HTTP)."""

from __future__ import annotations

import base64
import math
import os
import re
from typing import Any, List, Optional, Tuple

import httpx

from backend.app.domain.image_generation.dto import MAX_REFERENCE_IMAGES
from backend.app.domain.image_generation.providers.base_image_provider import (
    BaseImageProvider,
    ImageGenerationResponse,
)

WAN_TIER_SIZES = frozenset({"1K", "2K", "4K"})
WAN_MIN_PIXELS = 768 * 768
WAN_MAX_PIXELS_EDIT = 2048 * 2048
WAN_MAX_PIXELS_TEXT = 4096 * 4096
WAN_MAX_ASPECT_RATIO = 8.0

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/api/v1"
GENERATION_PATH = "/services/aigc/multimodal-generation/generation"


class WanImageProviderError(RuntimeError):
    """Raised when Wan image API call fails."""


def _to_data_url(image_bytes: bytes, mime_type: str) -> str:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _parse_dimensions(size: str) -> Tuple[int, int]:
    normalized = (size or "").strip().replace("*", "x")
    match = re.match(r"^(\d+)\s*[xX]\s*(\d+)$", normalized)
    if not match:
        raise WanImageProviderError(f"无法解析 Wan 尺寸参数: {size!r}")
    return int(match.group(1)), int(match.group(2))


def _clamp_aspect_ratio(width: int, height: int, max_ratio: float) -> Tuple[int, int]:
    if width <= 0 or height <= 0:
        raise WanImageProviderError("Wan 尺寸宽高必须为正整数")
    ratio = width / height
    if ratio > max_ratio:
        width = max(1, int(round(height * max_ratio)))
    elif ratio < 1 / max_ratio:
        height = max(1, int(round(width * max_ratio)))
    return width, height


def _scale_to_pixel_bounds(
    width: int,
    height: int,
    *,
    min_pixels: int,
    max_pixels: int,
) -> Tuple[int, int]:
    pixels = width * height
    if pixels > max_pixels:
        scale = math.sqrt(max_pixels / pixels)
        width = max(1, int(math.floor(width * scale)))
        height = max(1, int(math.floor(height * scale)))
    pixels = width * height
    if pixels < min_pixels:
        scale = math.sqrt(min_pixels / max(pixels, 1))
        width = max(1, int(math.ceil(width * scale)))
        height = max(1, int(math.ceil(height * scale)))
    return width, height


def resolve_wan_size(
    size: Optional[str],
    default_size: str,
    *,
    has_refs: bool,
) -> str:
    """Map SizePlanner WxH or tier labels to Wan API size parameter."""
    effective = (size or default_size or "2K").strip()
    tier = effective.upper()
    if tier in WAN_TIER_SIZES:
        if has_refs and tier == "4K":
            return "2K"
        return tier

    width, height = _parse_dimensions(effective)
    width, height = _clamp_aspect_ratio(width, height, WAN_MAX_ASPECT_RATIO)
    max_pixels = WAN_MAX_PIXELS_EDIT if has_refs else WAN_MAX_PIXELS_TEXT
    width, height = _scale_to_pixel_bounds(
        width,
        height,
        min_pixels=WAN_MIN_PIXELS,
        max_pixels=max_pixels,
    )
    return f"{width}*{height}"


class WanImageProvider(BaseImageProvider):
    """Generate or edit images via DashScope Wan 2.7 multimodal HTTP API."""

    def __init__(self, settings: Any) -> None:
        from backend.app.domain.shared.settings import get_image_generation_settings

        img_cfg = get_image_generation_settings(settings)
        if not img_cfg:
            raise ValueError(
                "image_generation 配置未找到，请在 config/settings.yaml 中配置 image_generation 段后重启应用"
            )

        self.model = img_cfg.model
        self.size = img_cfg.size
        self.provider_name = img_cfg.provider
        self.watermark = bool(img_cfg.watermark)
        self.thinking_mode = bool(img_cfg.thinking_mode)
        self.n = max(1, min(int(img_cfg.n), 4))

        self.api_key = (
            img_cfg.api_key
            or os.environ.get("DASHSCOPE_API_KEY")
            or os.environ.get("IMAGE_GENERATION_API_KEY")
        )
        if not self.api_key:
            raise ValueError(
                "未配置生图 API Key，请在 settings.yaml 的 image_generation.api_key 或 "
                "环境变量 DASHSCOPE_API_KEY 中设置"
            )

        base = (img_cfg.base_url or DEFAULT_BASE_URL).rstrip("/")
        self.generation_endpoint = f"{base}{GENERATION_PATH}"

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _build_payload(
        self,
        prompt: str,
        refs: List[tuple[bytes, str]],
        *,
        wan_size: str,
    ) -> dict[str, Any]:
        has_refs = bool(refs)
        if has_refs:
            content: list[dict[str, str]] = [
                {"image": _to_data_url(data, mime)}
                for data, mime in refs[:MAX_REFERENCE_IMAGES]
            ]
            content.append({"text": prompt})
        else:
            content = [{"text": prompt}]

        parameters: dict[str, Any] = {
            "size": wan_size,
            "n": self.n,
            "watermark": self.watermark,
        }
        if not has_refs:
            parameters["thinking_mode"] = self.thinking_mode

        return {
            "model": self.model,
            "input": {"messages": [{"role": "user", "content": content}]},
            "parameters": parameters,
        }

    def _raise_api_error(self, response: httpx.Response, wan_size: str) -> None:
        detail = (response.text or "").strip()[:500]
        message = f"Wan 生图 API 失败 size={wan_size}"
        if detail:
            message = f"{message}: {detail}"
        raise WanImageProviderError(message)

    def _ensure_success(self, data: dict[str, Any], wan_size: str) -> None:
        code = data.get("code")
        if code:
            api_message = str(data.get("message") or code)
            raise WanImageProviderError(f"Wan 生图 API 失败 size={wan_size}: {api_message}")

    def _download_url(self, url: str) -> bytes:
        with httpx.Client(timeout=120.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.content

    def _parse_response(self, data: dict[str, Any]) -> ImageGenerationResponse:
        output = data.get("output") or {}
        choices = output.get("choices") or []
        for choice in choices:
            message = choice.get("message") or {}
            for item in message.get("content") or []:
                if item.get("type") == "image" or "image" in item:
                    image_url = item.get("image")
                    if image_url:
                        return ImageGenerationResponse(
                            image_bytes=self._download_url(image_url),
                            mime_type="image/png",
                            provider=self.provider_name,
                            model=self.model,
                        )
        raise WanImageProviderError("Wan 生图 API 响应缺少 image URL")

    def generate_image(
        self,
        prompt: str,
        reference_image: Optional[bytes] = None,
        reference_mime_type: Optional[str] = None,
        reference_images: Optional[List[tuple[bytes, str]]] = None,
        size: Optional[str] = None,
    ) -> ImageGenerationResponse:
        refs = list(reference_images or [])
        if reference_image and not refs:
            refs = [(reference_image, reference_mime_type or "image/png")]

        has_refs = bool(refs)
        wan_size = resolve_wan_size(size, self.size, has_refs=has_refs)
        payload = self._build_payload(prompt, refs, wan_size=wan_size)

        with httpx.Client(timeout=180.0) as client:
            response = client.post(
                self.generation_endpoint,
                json=payload,
                headers=self._auth_headers(),
            )
            if response.status_code != 200:
                self._raise_api_error(response, wan_size)
            data = response.json()
            self._ensure_success(data, wan_size)
            return self._parse_response(data)

    @classmethod
    def capability_for(cls, settings: Any) -> "ProviderCapability":
        from backend.app.domain.image_generation.size.provider_capability_loader import resolve_capability

        return resolve_capability(settings)

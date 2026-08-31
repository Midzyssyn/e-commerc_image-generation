"""OpenAI-compatible / Volcengine Seedream image generation provider."""

from __future__ import annotations

import base64
import io
import logging
import os
from typing import Any, List, Optional

import httpx

from backend.app.domain.image_generation.dto import MAX_REFERENCE_IMAGES
from backend.app.domain.image_generation.providers.base_image_provider import (
    BaseImageProvider,
    ImageGenerationResponse,
)

logger = logging.getLogger(__name__)

_DALLE2_EDIT_SIZES = frozenset({"256x256", "512x512", "1024x1024"})


class GPTImageProviderError(RuntimeError):
    """Raised when image API call fails."""


def _to_data_url(image_bytes: bytes, mime_type: str) -> str:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _is_seedream_model(model: str) -> bool:
    lowered = (model or "").lower()
    return "seedream" in lowered or "doubao" in lowered


def _is_seedream_5_model(model: str) -> bool:
    """Ark Seedream 5.x: omit sequential/guidance/reference_strength/seed (unsupported)."""
    normalized = (model or "").lower().replace("_", "-").replace(".", "-")
    return "seedream-5" in normalized or "doubao-seedream-5" in normalized


def _is_gpt_image_model(model: str) -> bool:
    return (model or "").strip().lower().startswith("gpt-image")


# Back-compat alias used by older call sites / tests if any
_seedream_omits_sequential = _is_seedream_5_model


class GPTImageProvider(BaseImageProvider):
    """Generate images via OpenAI-compatible or Volcengine Seedream Images API."""

    DEFAULT_BASE_URL = "https://api.openai.com/v1"
    DEFAULT_EDIT_MODEL = "dall-e-2"

    def __init__(self, settings: Any) -> None:
        from backend.app.domain.shared.settings import get_image_generation_settings

        img_cfg = get_image_generation_settings(settings)
        if not img_cfg:
            raise ValueError(
                "image_generation 配置未找到，请在 config/settings.yaml 中配置 image_generation 段后重启应用"
            )
        self.model = img_cfg.model
        self.use_gpt_image = _is_gpt_image_model(self.model)
        if img_cfg.edit_model:
            self.edit_model = img_cfg.edit_model
        elif self.use_gpt_image:
            self.edit_model = self.model
        else:
            self.edit_model = self.DEFAULT_EDIT_MODEL
        self.size = img_cfg.size
        self.quality = (getattr(img_cfg, "quality", None) or "").strip() or None
        self.provider_name = img_cfg.provider
        self.watermark = bool(img_cfg.watermark)
        self.reference_strength = getattr(img_cfg, "reference_strength", None)
        self.guidance_scale = getattr(img_cfg, "guidance_scale", None)
        self.seed = getattr(img_cfg, "seed", None)
        self.is_seedream_5 = _is_seedream_5_model(self.model)

        self.api_key = (
            img_cfg.api_key
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("IMAGE_GENERATION_API_KEY")
            or os.environ.get("ARK_API_KEY")
        )
        if not self.api_key:
            raise ValueError(
                "未配置生图 API Key，请在 settings.yaml 的 image_generation.api_key 或环境变量中设置"
            )

        base = (img_cfg.base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.generations_endpoint = f"{base}/images/generations"
        self.edits_endpoint = f"{base}/images/edits"
        self.use_seedream = _is_seedream_model(self.model) or "volces.com" in base

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _raise_for_status_with_size(self, response: httpx.Response, effective_size: str) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = ""
            if exc.response is not None:
                detail = (exc.response.text or "").strip()[:500]
            message = f"生图 API 失败 size={effective_size}"
            if detail:
                message = f"{message}: {detail}"
            raise GPTImageProviderError(message) from exc

    def _download_url(self, url: str) -> bytes:
        with httpx.Client(timeout=120.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.content

    def _parse_response(self, data: dict) -> ImageGenerationResponse:
        items = data.get("data") or []
        if not items:
            raise GPTImageProviderError("生图 API 返回空 data")

        item = items[0]
        b64_data = item.get("b64_json")
        if b64_data:
            return ImageGenerationResponse(
                image_bytes=base64.b64decode(b64_data),
                mime_type="image/png",
                provider=self.provider_name,
                model=self.model,
            )

        url = item.get("url")
        if url:
            return ImageGenerationResponse(
                image_bytes=self._download_url(url),
                mime_type="image/png",
                provider=self.provider_name,
                model=self.model,
            )

        raise GPTImageProviderError("生图 API 响应缺少 b64_json 与 url")

    def _apply_seedream_controls(self, payload: dict[str, Any], *, with_reference: bool) -> None:
        # Ark Seedream 5.x: only watermark (+ core fields set by caller). No CFG/strength/seed/sequential.
        payload["watermark"] = self.watermark
        if self.is_seedream_5:
            return
        if with_reference and self.reference_strength is not None:
            payload["reference_strength"] = float(self.reference_strength)
        if self.guidance_scale is not None:
            payload["guidance_scale"] = float(self.guidance_scale)
        if self.seed is not None:
            payload["seed"] = int(self.seed)
        payload["sequential_image_generation"] = "disabled"

    def _resolve_edit_size(self, size: Optional[str]) -> str:
        effective_size = size or self.size
        if self.use_gpt_image or _is_gpt_image_model(self.edit_model):
            return effective_size
        if effective_size in _DALLE2_EDIT_SIZES:
            return effective_size
        return "1024x1024"

    def _generate_seedream(
        self,
        prompt: str,
        refs: List[tuple[bytes, str]],
        size: Optional[str] = None,
    ) -> ImageGenerationResponse:
        image_inputs = [_to_data_url(data, mime) for data, mime in refs[:MAX_REFERENCE_IMAGES]]
        effective_size = size or self.size
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "size": effective_size,
            "response_format": "url",
        }
        self._apply_seedream_controls(payload, with_reference=True)
        if len(image_inputs) == 1:
            payload["image"] = image_inputs[0]
        else:
            payload["image"] = image_inputs

        with httpx.Client(timeout=180.0) as client:
            response = client.post(
                self.generations_endpoint,
                json=payload,
                headers=self._auth_headers(),
            )
            self._raise_for_status_with_size(response, effective_size)
            return self._parse_response(response.json())

    def _generate_with_edit(
        self,
        prompt: str,
        reference_image: bytes,
        reference_mime_type: Optional[str],
        size: Optional[str] = None,
    ) -> ImageGenerationResponse:
        png_bytes = reference_image
        if reference_mime_type != "image/png":
            try:
                from PIL import Image

                with Image.open(io.BytesIO(reference_image)) as img:
                    if img.mode not in ("RGB", "RGBA"):
                        img = img.convert("RGBA")
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    png_bytes = buf.getvalue()
            except ImportError:
                pass

        files = {"image": ("reference.png", png_bytes, "image/png")}
        effective_size = self._resolve_edit_size(size)
        use_gpt_edit = self.use_gpt_image or _is_gpt_image_model(self.edit_model)
        data: dict[str, str] = {
            "prompt": prompt,
            "n": "1",
            "size": effective_size,
            "model": self.edit_model,
        }
        if not use_gpt_edit:
            data["response_format"] = "b64_json"
        if self.quality and use_gpt_edit:
            data["quality"] = self.quality

        with httpx.Client(timeout=180.0) as client:
            response = client.post(
                self.edits_endpoint,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files,
                data=data,
            )
            self._raise_for_status_with_size(response, effective_size)
            return self._parse_response(response.json())

    def _generate_text_only(self, prompt: str) -> ImageGenerationResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "size": self.size,
            "n": 1,
        }
        if self.use_seedream:
            payload["response_format"] = "url"
            self._apply_seedream_controls(payload, with_reference=False)
        elif self.use_gpt_image:
            if self.quality:
                payload["quality"] = self.quality
        else:
            payload["response_format"] = "b64_json"

        with httpx.Client(timeout=180.0) as client:
            response = client.post(
                self.generations_endpoint,
                json=payload,
                headers=self._auth_headers(),
            )
            self._raise_for_status_with_size(response, self.size)
            return self._parse_response(response.json())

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

        if not refs:
            raise GPTImageProviderError("必须提供商品参考图以保证产品外观一致")

        if self.use_seedream:
            return self._generate_seedream(prompt, refs, size=size)

        try:
            return self._generate_with_edit(prompt, refs[0][0], refs[0][1], size=size)
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            logger.warning("OpenAI edits 失败 (%s)，尝试带参考图的 generations", exc)

        try:
            return self._generate_seedream(prompt, refs, size=size)
        except GPTImageProviderError:
            raise
        except httpx.RequestError as exc:
            raise GPTImageProviderError(f"参考图生图失败: {exc}") from exc

    @classmethod
    def capability_for(cls, settings: Any) -> "ProviderCapability":
        from backend.app.domain.image_generation.size.provider_capability_loader import resolve_capability

        return resolve_capability(settings)

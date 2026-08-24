"""Factory for image generation providers (separate from LLMFactory)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Type

from backend.app.domain.image_generation.providers.base_image_provider import BaseImageProvider
from backend.app.domain.image_generation.providers.gpt_image_provider import GPTImageProvider
from backend.app.domain.image_generation.providers.wan_image_provider import WanImageProvider

if TYPE_CHECKING:
    from backend.app.domain.shared.settings import Settings


class ImageProviderFactory:
    """Create image generation provider instances from settings."""

    _PROVIDERS: Dict[str, Type[BaseImageProvider]] = {
        "gpt_image": GPTImageProvider,
        "wan_image": WanImageProvider,
    }

    @classmethod
    def register_provider(cls, name: str, provider_class: Type[BaseImageProvider]) -> None:
        if not issubclass(provider_class, BaseImageProvider):
            raise ValueError("provider_class must inherit from BaseImageProvider")
        cls._PROVIDERS[name] = provider_class

    @classmethod
    def create(cls, settings: Settings) -> BaseImageProvider:
        from backend.app.domain.shared.settings import get_image_generation_settings

        img_cfg = get_image_generation_settings(settings)
        if not img_cfg:
            raise ValueError(
                "image_generation 配置缺失，请在 config/settings.yaml 中配置 image_generation 段后重启应用"
            )

        provider_name = img_cfg.provider
        provider_class = cls._PROVIDERS.get(provider_name)
        if provider_class is None:
            supported = ", ".join(sorted(cls._PROVIDERS))
            raise ValueError(
                f"Unknown image generation provider: {provider_name}. Supported: {supported}"
            )
        return provider_class(settings)

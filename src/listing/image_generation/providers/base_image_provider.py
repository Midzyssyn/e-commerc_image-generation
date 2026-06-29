"""Abstract base for image generation providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class ImageGenerationResponse:
    image_bytes: bytes
    mime_type: str = "image/png"
    provider: str = ""
    model: str = ""


class BaseImageProvider(ABC):
    """Provider interface for text-to-image generation."""

    @abstractmethod
    def generate_image(
        self,
        prompt: str,
        reference_image: Optional[bytes] = None,
        reference_mime_type: Optional[str] = None,
        reference_images: Optional[List[Tuple[bytes, str]]] = None,
        size: Optional[str] = None,
    ) -> ImageGenerationResponse:
        """Generate an image from a detailed prompt and optional reference images."""

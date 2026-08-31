"""Style analysis: VLM style description + LLM style catalog matching."""

from __future__ import annotations

import json
import logging
from typing import List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, resolve_vlm_max_concurrency, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import StyleAnalysisResult
from backend.app.domain.image_generation.generation.image_loader import resolve_style_images
from backend.app.domain.image_generation.utils.json_utils import extract_json_object
from backend.app.domain.image_generation.planning.parallel_vision import (
    analyze_images_parallel,
    first_vlm_failure_detail,
)
from backend.app.domain.image_generation.style.style_loader import style_catalog_for_prompt

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/style_analysis.txt"
VLM_STYLE_PROMPT = (
    "Describe the visual style of this reference image in English. "
    "Focus on lighting, color palette, mood, background, and composition. "
    "Be specific and concise."
)


def _load_prompt() -> str:
    path = resolve_path(PROMPT_PATH)
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


class StyleAnalysisTool:
    """Analyze style reference images and match against style catalog."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm
        self._prompt_template = _load_prompt()

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            from backend.app.domain.shared.settings import load_settings

            self._settings = load_settings()
        return self._settings

    @property
    def llm(self) -> BaseLLM:
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    def _get_vision_llm(self) -> Optional[BaseVisionLLM]:
        if self._vision_llm is not None:
            return self._vision_llm
        if not self.settings.vision_llm or not self.settings.vision_llm.enabled:
            return None
        self._vision_llm = LLMFactory.create_vision_llm(self.settings)
        return self._vision_llm

    def _extract_style_description(self, image_paths: List[str]) -> str:
        vision_llm = self._get_vision_llm()
        if not vision_llm:
            raise ValueError("风格分析需要启用 vision_llm")

        resolved_list = resolve_style_images(image_paths)
        max_concurrency = resolve_vlm_max_concurrency(self.settings)
        notes, errors = analyze_images_parallel(
            vision_llm,
            resolved_list,
            VLM_STYLE_PROMPT,
            max_concurrency=max_concurrency,
        )
        formatted_notes: List[str] = []
        for index, note in enumerate(notes, start=1):
            if note:
                formatted_notes.append(f"[Ref {index}] {note}")

        if not formatted_notes:
            raise ValueError(f"风格参考图分析失败: {first_vlm_failure_detail(errors)}")
        return " ".join(formatted_notes)

    def _parse_result(self, raw: dict, fallback_description: str) -> StyleAnalysisResult:
        detected = [str(s) for s in (raw.get("detected_style_ids") or []) if s]
        description = str(raw.get("style_description") or fallback_description or "").strip()
        conf_raw = raw.get("confidence_map") or {}
        confidence = {}
        if isinstance(conf_raw, dict):
            for key, value in conf_raw.items():
                try:
                    confidence[str(key)] = float(value)
                except (TypeError, ValueError):
                    continue
        return StyleAnalysisResult(
            detected_style_ids=detected,
            style_description=description,
            confidence_map=confidence,
        )

    def run(self, style_reference_images: List[str]) -> StyleAnalysisResult:
        paths = [p for p in (style_reference_images or []) if p]
        if not paths:
            return StyleAnalysisResult()

        description = self._extract_style_description(paths)
        catalog = style_catalog_for_prompt()
        user_content = (
            f"{self._prompt_template}\n"
            f"{json.dumps(catalog, ensure_ascii=False, indent=2)}\n\n"
            f"风格参考图视觉描述:\n{description}"
        )
        response = self.llm.chat(
            [
                Message(role="system", content="你是电商视觉风格分类专家，输出合法 JSON。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.3,
            max_tokens=2048,
        )
        parsed = extract_json_object(response.content or "")
        return self._parse_result(parsed, description)

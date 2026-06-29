"""Layout reference analysis: VLM extraction of composition/layout from style reference images."""

from __future__ import annotations

import logging
from typing import List, Optional, TYPE_CHECKING

from src.core.settings import resolve_vlm_max_concurrency, Settings
from src.libs.llm.base_vision_llm import BaseVisionLLM
from src.libs.llm.llm_factory import LLMFactory
from src.listing.image_generation.dto import LayoutReferenceResult
from src.listing.image_generation.image_loader import resolve_style_images
from src.listing.image_generation.parallel_vision import analyze_images_parallel

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

VLM_LAYOUT_PROMPT = (
    "请用简体中文描述这张参考图的排版与构图（layout/composition）。"
    "重点包括：网格结构、分栏/分块、文字区域与层级、产品位置与比例（估算产品约占画面宽度/高度的百分比）、留白、"
    "视觉动线、图上文案区域、镜头角度与布局关系。"
    "若参考图为版式/排版示范，请说明产品比例是否仅作版式参考而非物理尺寸参考。"
    "不要描述光线、色调或氛围（这些由店铺风格决定）。表述具体、简洁。"
)


class LayoutReferenceTool:
    """Extract layout/composition brief from optional style reference images."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
    ) -> None:
        self._settings = settings
        self._vision_llm = vision_llm

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            from src.core.settings import load_settings

            self._settings = load_settings()
        return self._settings

    def _get_vision_llm(self) -> Optional[BaseVisionLLM]:
        if self._vision_llm is not None:
            return self._vision_llm
        if not self.settings.vision_llm or not self.settings.vision_llm.enabled:
            return None
        self._vision_llm = LLMFactory.create_vision_llm(self.settings)
        return self._vision_llm

    def _extract_layout_brief(self, image_paths: List[str]) -> str:
        vision_llm = self._get_vision_llm()
        if not vision_llm:
            raise ValueError("排版参考图分析需要启用 vision_llm")

        resolved_list = resolve_style_images(image_paths)
        max_concurrency = resolve_vlm_max_concurrency(self.settings)
        notes = analyze_images_parallel(
            vision_llm,
            resolved_list,
            VLM_LAYOUT_PROMPT,
            max_concurrency=max_concurrency,
        )
        formatted_notes: List[str] = []
        for index, note in enumerate(notes, start=1):
            if note:
                formatted_notes.append(f"【排版参考图 {index}】{note}")

        if not formatted_notes:
            raise ValueError("排版参考图分析失败，请检查图片格式或 vision_llm 配置")
        return "\n\n".join(formatted_notes)

    def run(self, style_reference_images: List[str]) -> LayoutReferenceResult:
        paths = [p for p in (style_reference_images or []) if p]
        if not paths:
            return LayoutReferenceResult()

        brief = self._extract_layout_brief(paths)
        return LayoutReferenceResult(
            layout_reference_brief="",
            layout_reference_brief_zh=brief,
            source_image_count=len(paths),
        )

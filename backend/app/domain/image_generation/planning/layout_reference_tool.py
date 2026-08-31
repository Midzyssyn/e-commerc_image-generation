"""Layout reference analysis: VLM extraction of composition/layout from style reference images."""

from __future__ import annotations

import logging
from typing import List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_vlm_max_concurrency, Settings
from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import LayoutReferenceResult
from backend.app.domain.image_generation.generation.image_loader import resolve_style_images
from backend.app.domain.image_generation.planning.parallel_vision import (
    analyze_images_parallel,
    first_vlm_failure_detail,
)

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

VLM_LAYOUT_PROMPT = """任务：解析电商海报/主图排版参考图的布局与几何（layout/composition），用简体中文分段输出。
不要描述光线、色调、氛围或画面里的人物/商品内容；只写布局、外形、层级与文字区域样式。

请严格按下列字段分段描述（可多区域逐条列出）：

1) canvas
- 画面方向（横向/纵向/方形）、大致宽高比、背景底色

2) regions（每个区域一条）
- id 建议名、归一化位置与占比（相对整帧的左右上下/宽高百分比感）
- shape_type：必须从【rect / rounded_rect / slant_rect / curved_panel】中选
- corner_radius：圆角感（直角写 0；圆角卡片给大致数值感）
- geometry_notes：重点描述面板外轮廓——是否直线边框、上下边缘平缓外凸弧形、倾斜、轻微悬浮立体；禁止只报包围盒
- z_index：图层前后；若模块交错、部分重叠、上下错落必须写明
- content_type：text_header（图外顶部标题等）或 photo_panel（图片/产品面板）
- text_style：区分图片外部标题 vs 图片内部叠字；有无深色半透明底色横条（dark_translucent_bar / overlay_plain / none）

3) global_layout
- 整体排布：规整网格 / 错落交错排布 / 弧形阵列 等（非横平竖直网格时必须明确写出）

4) layer_sequence
- 按从底层到顶层顺序列出各区域（背景之上先面板再标题等）

⚠️ 特别注意：
- 不要只识别包围盒；仔细观察每个图片面板的外轮廓，区分标准矩形、弧形浮板、倾斜面板
- 微微浮起、边缘带柔和弧度的面板应标为 curved_panel，并在 geometry_notes 写明弧边特征
- 若面板不是规整横平竖直网格、模块存在前后交错或轻微上下错落，必须在 global_layout 与 geometry_notes 写清楚
- 区分两种文字：图片外部顶部标题、图片内部叠加文字；区分文字下方有无深色半透明底栏
表述具体、简洁。"""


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
            from backend.app.domain.shared.settings import load_settings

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
        notes, errors = analyze_images_parallel(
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
            raise ValueError(f"排版参考图分析失败: {first_vlm_failure_detail(errors)}")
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

"""Blue impact-hint boxes for product image generation dashboard (operator-facing Chinese)."""

from __future__ import annotations

import html
import re
from typing import Dict

import streamlit as st

from src.listing.image_generation.mode_registry import (
    image_types_for_mode,
    normalize_generation_mode,
)
from src.listing.image_generation.reference_image_router import reference_strategy_for_image_type

HINT_BOX_STYLE = (
    "background:#eff6ff;"
    "border:1px solid #bfdbfe;"
    "border-radius:0.5rem;"
    "padding:0.625rem 0.875rem;"
    "margin:0.35rem 0 0.65rem 0;"
    "font-size:0.875rem;"
    "line-height:1.55;"
    "color:#2563eb;"
    "font-weight:500;"
)
HINT_LABEL_STYLE = "color:#3b82f6;font-weight:700;"

# Kept for reference; hints use inline styles so reruns (e.g. planner history restore)
# never lose styling when module-level inject flags would skip CSS.
STAGE_IMPACT_CSS = """
<style>
.stage-impact-hint {
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 0.5rem;
    padding: 0.625rem 0.875rem;
    margin: 0.35rem 0 0.65rem 0;
    font-size: 0.875rem;
    line-height: 1.55;
    color: #2563eb;
    font-weight: 500;
}
.stage-impact-hint .stage-impact-label {
    color: #3b82f6;
    font-weight: 700;
}
</style>
"""

PAGE_SECTION_HINTS: Dict[str, str] = {
    "mode_main": (
        "影响：决定生成亚马逊主图套图，每类最多 4 张变体，按主图尺寸规格出图。"
    ),
    "mode_aplus": (
        "影响：决定生成详情页长图套图，每类含两种尺寸规格，较大尺寸会居中加白边填充。"
    ),
    "brand_style": (
        "影响：整张图的光线、色调和拍摄氛围；除白底主图外，还会附加一张风格参考图辅助配色。"
        "不会改变产品本身的外形和颜色。"
    ),
    "marketplace": (
        "影响：图上标题、卖点等文字的书写语言，以及自动填文案时使用的语言。"
    ),
    "product_info": (
        "影响：所有图片对品类、材质、卖点的描述，以及产品外观在整套图里保持一致。"
    ),
    "forbidden_elements": (
        "影响：列出的内容将禁止出现在任何成图里，包括背景、道具、人物、贴纸等。"
    ),
    "detail_reference": (
        "影响：锁定产品真实外形、颜色和材质，防止生成时把产品画错或画变形。"
    ),
    "composition_reference": (
        "影响：场景类图片中产品在画面里的大小、取景远近和构图比例。"
        "不改变产品本身外观，需配合上方外观细节参考图使用。"
    ),
    "layout_reference": (
        "影响：文字放在哪、信息图怎么排版、标注和色块怎么布局；"
        "也会影响创意方案生成时的排版思路。"
    ),
    "product_analysis": (
        "影响：补充商品品类、材质、卖点等事实信息，供后续每张图生成时引用。"
    ),
    "image_plan_selection": (
        "影响：只决定生成哪些类型的图，不改动单张图的画面内容。"
    ),
    "preview_batch": (
        "影响：按当前全部设置重新出图；上方任何配置改过后，都需要重新点预览才能看到效果。"
    ),
    "image_size": (
        "影响：只改变导出图片的宽高像素和详情长图的白边填充，不改变画面里画什么内容。"
    ),
    "gallery_prompt_zh": (
        "影响：直接改写整张图的生成指令，可调整场景、光线、产品、文案等所有画面要素。"
    ),
    "gallery_variant_notes": (
        "影响：只针对当前这一张图追加修改要求（如「光线再暖一点」），不影响其他图片。"
    ),
    "style_reference_attachment": (
        "影响：白底主图不附加风格图；其他类型会多附一张风格参考图，用于统一配色和氛围，"
        "不会改变产品外形。"
    ),
}

# Per image_type creative planning hints (left column).
_SLOT_CREATIVE_BY_STRATEGY: Dict[str, str] = {
    "detail": (
        "影响：产品在画面中的大小、摆放角度和展示方式；背景与氛围按创意描述填写。"
        "不影响：图上标题文案和版式排版。"
    ),
    "composition": (
        "影响：使用环境、人物动作、画面氛围和拍摄角度；产品在画面中的远近可参考构图比例图。"
        "不影响：图上标题文案和版式排版。"
    ),
    "detail_with_fallback": (
        "影响：横幅氛围、视觉基调、产品展示角度和背景元素。"
        "不影响：图上标题文案和版式排版。"
    ),
}

_SLOT_CREATIVE_OVERRIDES: Dict[str, str] = {
    "white_bg": (
        "影响：产品在画面中的大小和摆放角度；背景始终为纯白，不加人物和道具。"
        "不影响：图上标题文案和版式排版。"
    ),
    "usage_scenario": (
        "影响：使用环境、人物、氛围和拍摄角度；产品在画面中的远近可参考构图比例图。"
        "不影响：图上标题文案和版式排版。"
    ),
    "product_scene": (
        "影响：场景环境、人物、氛围和拍摄角度；产品在画面中的远近可参考构图比例图。"
        "不影响：图上标题文案和版式排版。"
    ),
    "product_dimensions": (
        "影响：尺寸标注旁的拍摄角度、背景简洁度和产品摆放方式。"
        "不影响：图上标题文案和版式排版（标注文字由右侧模板负责）。"
    ),
    "features_attributes": (
        "影响：功能展示时的场景氛围、产品摆放和背景元素。"
        "不影响：图上标题文案和版式排版。"
    ),
    "product_material": (
        "影响：须按细节1–4 写出四个互不重复的锚定部位与特色外观特征；"
        "优先采用视觉身份文档与商品信息中的人工部位。"
        "不影响：图上材质名称/工艺标签文案（由右侧模板负责）；参考图只锁外形与真实材质。"
    ),
    "operation_steps": (
        "影响：须按步骤1–3 写清每个关键动作的部位、手/朝向、动作方向与完成后状态；"
        "只保留完成一次正常使用的 3 步。"
        "不影响：图上标题文案和版式排版（由右侧模板文本框负责）；参考图只锁定产品外形。"
    ),
    "product_purpose": (
        "影响：须写正好 4 个编号用途小景：每景含具体环境、使用动作与本品在场；柔色氛围底（非纯白、非双分屏）。"
        "不影响：图上标题文案和版式排版；参考图只锁定产品外形，不提供小景剧本。"
    ),
    "aplus_brand_story": (
        "影响：品牌故事横幅的氛围、色调和视觉基调。"
        "不影响：图上标题文案和版式排版。"
    ),
    "aplus_selling_points": (
        "影响：卖点横幅的氛围、产品展示角度和背景元素。"
        "不影响：图上标题文案和版式排版。"
    ),
    "aplus_product_details": (
        "影响：细节展示的拍摄角度、光线和背景氛围。"
        "不影响：图上标题文案和版式排版。"
    ),
    "aplus_advantage_comparison": (
        "影响：对比图的整体氛围、色调和视觉基调。"
        "不影响：图上标题文案和版式排版。"
    ),
    "aplus_usage_scene": (
        "影响：使用场景、人物、氛围和拍摄角度；产品在画面中的远近可参考构图比例图。"
        "不影响：图上标题文案和版式排版。"
    ),
    "aplus_operation_steps": (
        "影响：须按步骤1–3 写清关键动作细节（部位、手、方向、结果状态）；固定 3 个关键步骤。"
        "不影响：图上标题文案和版式排版（由右侧模板文本框负责）。"
    ),
}

_SLOT_TEMPLATE_OVERRIDES: Dict[str, str] = {
    "white_bg": (
        "影响：白底主图通常无图上文字；版式以产品居中为主。"
        "不影响：场景背景和拍摄氛围（由左侧创意规划负责）。"
    ),
    "usage_scenario": (
        "影响：主标题与场景卖点标签会原样印在图上；版式决定文字区怎么排。"
        "不影响：场景背景、人物动作和拍摄氛围（由左侧创意规划负责）。"
    ),
    "product_scene": (
        "影响：主标题与情感卖点会原样印在图上；版式决定文字区怎么排。"
        "不影响：场景背景、人物氛围和拍摄角度（由左侧创意规划负责）。"
    ),
    "product_purpose": (
        "影响：主标题、副标题与用途场景标签（固定 4 条，与左侧小景1–4 同序）会原样印在对应小景上。"
        "不影响：各小景环境与使用动作（由左侧创意描述负责）；区别于运用场景双分屏。"
    ),
    "product_dimensions": (
        "影响：尺寸标注会原样印在图上；每项须写清轴向前缀（高度/宽度/直径/容量等），"
        "系统会按前缀绑定到对应尺寸线，避免标反或重复。"
        "不影响：场景背景、拍摄氛围和参照物（由左侧创意规划负责）。"
    ),
    "operation_steps": (
        "影响：步骤标题、3 条关键操作文案与注意事项会落在文本框内原样上屏。"
        "不影响：每步插画动作细节（由左侧创意描述负责）。"
    ),
    "product_material": (
        "影响：材质名称、纹理焦点、正好 4 条互不重复的工艺细节标签与底部总结会原样上屏。"
        "不影响：各放大标注的锚定部位与特写画面（由左侧创意描述负责）。"
    ),
    "aplus_operation_steps": (
        "影响：主标题、3 条关键操作文案与注意事项会落在文本框内原样上屏。"
        "不影响：每步插画动作细节（由左侧创意描述负责）。"
    ),
    "aplus_usage_scene": (
        "影响：主标题与场景亮点短卖点会原样印在图上；版式决定文字区怎么排。"
        "不影响：使用场景、人物动作和拍摄氛围（由左侧创意规划负责）。"
    ),
    "aplus_selling_points": (
        "影响：卖点文案会原样印在图上；版式决定多个卖点怎么分区展示。"
        "不影响：场景背景和拍摄氛围（由左侧创意规划负责）。"
    ),
}

_SLOT_TEMPLATE_DEFAULT = (
    "影响：标题、卖点等字段会原样出现在图片上；固定布局规则控制文字区位置和标注样式。"
    "不影响：场景背景和拍摄氛围（由左侧创意规划负责）。"
)

_SLOT_OVERVIEW_PARTS: Dict[str, str] = {
    "detail": "产品展示",
    "composition": "拍摄场景",
    "detail_with_fallback": "横幅氛围",
}


def _format_hint_html(text: str) -> str:
    safe = html.escape(text.strip()).replace("\n", "<br>")
    label_open = f'<span style="{HINT_LABEL_STYLE}">'
    placeholders: list[tuple[str, str]] = []
    for index, label in enumerate(("本图影响：", "不影响：", "影响：")):
        token = f"@@HINT_LABEL_{index}@@"
        placeholders.append((token, f"{label_open}{label}</span>"))
        safe = safe.replace(label, token)
    for token, rendered in placeholders:
        safe = safe.replace(token, rendered)
    return safe


def render_stage_impact_hint(text: str) -> None:
    """Render a blue-on-blue operator-facing impact hint box."""
    normalized = str(text or "").strip()
    if not normalized:
        return
    st.markdown(
        f'<div style="{HINT_BOX_STYLE}">{_format_hint_html(normalized)}</div>',
        unsafe_allow_html=True,
    )


def page_section_hint(key: str) -> str:
    return PAGE_SECTION_HINTS.get(key, "")


def render_page_section_hint(key: str) -> None:
    render_stage_impact_hint(page_section_hint(key))


def slot_creative_hint(image_type: str) -> str:
    if image_type in _SLOT_CREATIVE_OVERRIDES:
        return _SLOT_CREATIVE_OVERRIDES[image_type]
    strategy = reference_strategy_for_image_type(image_type)
    return _SLOT_CREATIVE_BY_STRATEGY.get(strategy, _SLOT_CREATIVE_BY_STRATEGY["detail_with_fallback"])


def slot_template_hint(image_type: str) -> str:
    return _SLOT_TEMPLATE_OVERRIDES.get(image_type, _SLOT_TEMPLATE_DEFAULT)


def slot_overview_hint(image_type: str) -> str:
    strategy = reference_strategy_for_image_type(image_type)
    scene_part = _SLOT_OVERVIEW_PARTS.get(strategy, "画面内容")
    return f"本图影响：{scene_part} + 图上文字 + 版式排版"


def all_slot_hint_texts(mode: str | None = None) -> Dict[str, Dict[str, str]]:
    """Return creative/template/overview hints for every image type in mode."""
    normalized = normalize_generation_mode(mode)
    result: Dict[str, Dict[str, str]] = {}
    for image_type in image_types_for_mode(normalized):
        result[image_type] = {
            "creative": slot_creative_hint(image_type),
            "template": slot_template_hint(image_type),
            "overview": slot_overview_hint(image_type),
        }
    return result


def all_page_hint_texts() -> Dict[str, str]:
    return dict(PAGE_SECTION_HINTS)


def contains_english_letters(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text or ""))

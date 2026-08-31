"""One-time migration: extract Layout Requirements from templates into Layout DSL YAML."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.domain.image_generation.dto import layout_variant_label  # noqa: E402
from backend.app.domain.image_generation.template.template_loader import (  # noqa: E402
    extract_fixed_layout_preview,
    list_templates,
)

OUTPUT_DIR = ROOT / "config" / "style_dsl" / "layouts"

PROMPT_FRAGMENT_ZH: dict[str, str] = {
    "lifestyle_with_callout": """布局要求：

采用横版 Amazon 风格主图横幅布局。

产品为清晰视觉焦点，保持合理比例（约占画面高度 25–35%），置于生活方式场景中；勿让产品占满画面，需为标题文案、道具与环境比例锚点留出空间。

围绕产品营造高端生活方式桌面场景，搭配品类相关道具与装饰元素。

右上角添加圆形放大标注，突出产品细节，并用引导线与产品连接。

左下区域放置三个利益点图标及短文案。

信息层级：主标题 > 副标题 > 核心利益点。""",
    "editorial_brand_system": """布局要求：

采用编辑风品牌海报版式，产品为画面焦点（约占画面高度 15–25%），以人物或环境作为比例参照。

突出品牌主张、品牌价值与标语的文案层级，产品清晰可见但不抢过品牌叙事。""",
    "four_panel_story": """布局要求：

横版横幅，右侧场景区分为四个故事分格。

每格中产品清晰可见但保持合理比例（约占分格高度 12–20%），以人物作为比例锚点。

分格下方标注 From Daughter / From Son / From Kids / Birthday & Retirement 等短标签。

底部全宽节日横幅承载送礼主题文案。""",
    "dual_scene_comparison": """布局要求：

横版左右分屏，展示同一产品两种使用模式。

左右两半环境风格一致（光线、色调、摄影风格统一），产品在各半区比例约 18–28%。

左侧标注 Use Case A，右侧标注 Use Case B，顶部居中放置对比标题。

底部全宽信息条含双功能图标与简短 versatility 总结。""",
    "assembly_instruction_layout": """布局要求：

结构化横版信息图，三区域：

1. 左侧：完整组装成品主视觉锚点
2. 中部：三步组装流程（Step 1→2→3），每步含图示与短标签
3. 右侧：纵向排列的圆形细节放大列

底部全宽组件条展示全套零件清单。""",
    "visual_comparison_system": """布局要求：

结构化视觉对比布局，可按 side-by-side / split-screen / grid 呈现多状态对比。

各对比区光线、透视、色调一致，仅在对比维度上产生差异。

每区上方或内部有清晰状态标签，顶部居中为对比主标题，对比要点贴近相关区域。""",
    "unboxing_flatlay_showcase": """布局要求：

横版或轻微俯角 flat lay，呈现完整开箱体验。

左侧：闭合外包装状态；右侧：打开后的内包装与产品陈列（主焦点）。

底部横向四个线性图标+短标签，传达保护、礼盒、高端呈现、套装完整等包装价值。""",
    "material_breakdown_infographic": """布局要求：

干净横版信息图，产品居中 C 位作为视觉焦点。

四周四个圆形放大标注（左上纹理、左下结构边缘、右上功能特征、右下工艺细节），以虚线/引导线连接主体。

底部全宽圆角摘要横幅放置总结文案。""",
}


def _composition_fallback(prompt_template: str) -> str:
    text = prompt_template or ""
    marker = "Composition:"
    idx = text.find(marker)
    if idx < 0:
        return ""
    return text[idx:].strip()


def _extract_prompt_fragment(template) -> str:
    fragment = extract_fixed_layout_preview(template.prompt_template)
    if fragment:
        return fragment
    return _composition_fallback(template.prompt_template)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for template in list_templates():
        fragment = _extract_prompt_fragment(template)
        if not fragment:
            print(f"skip {template.template_id}: no layout fragment")
            continue
        variant = template.layout_variant or template.template_id
        asset_id = variant
        display = layout_variant_label(variant) or template.display_name
        fragment_zh = PROMPT_FRAGMENT_ZH.get(asset_id, f"{display}：标准电商版式布局，产品比例与文字区域按信息图层级排列。")
        payload = {
            "asset_id": asset_id,
            "asset_type": "layout",
            "display_name": display,
            "version": "1.0",
            "source": "builtin",
            "image_types": list(template.image_types),
            "layout_variant": variant,
            "tags": list(template.image_types) + ([variant] if variant else []),
            "reference_images": [],
            "rules": {"layout_variant": variant},
            "prompt_fragment": fragment,
            "prompt_fragment_zh": fragment_zh,
        }
        out_path = OUTPUT_DIR / f"{asset_id}.yaml"
        out_path.write_text(
            yaml.dump(payload, allow_unicode=True, sort_keys=False, width=120),
            encoding="utf-8",
        )
        print(f"wrote {out_path.name}")


if __name__ == "__main__":
    main()

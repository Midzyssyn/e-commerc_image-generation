"""Product analysis: VLM visual identity + LLM creative plan."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import replace
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING, Union

from backend.app.domain.shared.settings import resolve_path, resolve_vlm_max_concurrency, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import (
    ImagePlanItem,
    ProductAnalysis,
    ProductInfo,
    StyleProfile,
    _coerce_str_list,
)
from backend.app.domain.image_generation.generation.image_loader import resolve_product_images
from backend.app.domain.image_generation.utils.json_utils import extract_json_object
from backend.app.domain.image_generation.registry.mode_registry import (
    creative_prompt_path_for_mode,
    image_types_for_mode,
    labels_for_mode,
    normalize_generation_mode,
)
from backend.app.domain.image_generation.template.copy_slots import (
    description_has_copy_markers,
    format_copy_slots_brief,
)
from backend.app.domain.image_generation.planning.plan_description_format import (
    sanitize_plan_description,
    strip_pixel_dimensions,
)
from backend.app.domain.image_generation.planning.parallel_vision import (
    analyze_images_parallel,
    first_vlm_failure_detail,
)
from backend.app.domain.image_generation.planning.product_identity import (
    VLM_MERGE_PROMPT,
    VLM_SINGLE_IMAGE_PROMPT,
)

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/creative_planning.txt"

# Layout slot payload: plain brief str (legacy) or dict with panel metadata.
LayoutSlotInput = Union[str, Dict[str, Any]]

# Content-unit label prefix by image_type (numbered 1…N in description).
_PANEL_UNIT_PREFIX: Dict[str, str] = {
    "usage_scenario": "场景",
    "product_scene": "场景",
    "aplus_usage_scene": "场景",
    "product_purpose": "小景",
    "product_material": "细节",
    "operation_steps": "步骤",
    "aplus_operation_steps": "步骤",
    "features_attributes": "面板",
    "product_dimensions": "面板",
    "aplus_selling_points": "面板",
    "aplus_product_details": "面板",
    "aplus_advantage_comparison": "面板",
    "aplus_brand_story": "面板",
    "white_bg": "面板",
}

_IMAGE_TYPE_SCALE_HINTS: Dict[str, str] = {
    "white_bg": "60–75%，纯白 #FFFFFF，无 lifestyle 道具/人物",
    "product_dimensions": "40–55%，尺寸标注线布局锚点",
    "usage_scenario": (
        "10–18%，多环境运用（无模板默认双环境；有模板且 photo_panel≥2 时正好 N 路，"
        "N=photo_panel_count），强调用户动作"
    ),
    "features_attributes": "中心 C 位约 35–45%，功能属性信息图",
    "product_material": (
        "无模板：中心本品 + 周边编号材质/工艺 macro（默认正好 4 个）；"
        "有模板且 photo_panel≥2：N 个面板即为细节1…N，禁止再加第 N+1 个中心区"
    ),
    "operation_steps": (
        "无模板：左侧就绪态约 25–35%，中部关键步骤流程（默认正好 3 步）；"
        "有模板且 photo_panel≥2：N 个面板即为步骤1…N，禁止额外虚构第 N+1 步"
    ),
    "product_purpose": (
        "无模板：30–40% 居中 + 周边编号用途小景（默认 N=4；柔色底，禁止纯白）；"
        "有模板且 photo_panel≥2：N 个面板即为小景1…N，【主体位置】只写模板阵列构图与各面板内占比，"
        "禁止「居中本品+周边 N」写成 N+1 模块；description 按小景1…N 同序写环境与动作"
    ),
    "product_scene": "10–18%，氛围 lifestyle（多面板时按面板写正好 N 场景），人物作比例锚",
    "aplus_brand_story": "20–35%，横版品牌叙事横幅，产品作视觉锚点",
    "aplus_selling_points": "20–32%，横版信息图，核心卖点 callout 网格",
    "aplus_product_details": "25–38%，横版细节特写/部件拆解",
    "aplus_advantage_comparison": "12–20%，对比表布局，本品与竞品/旧款并列",
    "aplus_usage_scene": "12–20%，生活方式场景（多面板时按面板写正好 N 场景），人物作比例参照",
    "aplus_operation_steps": (
        "无模板：20–30%，关键步骤横版流程（默认正好 3 步）；"
        "有模板且 photo_panel≥2：正好 N 步对齐面板"
    ),
}

_IMAGE_TYPE_CREATIVE_FOCUS: Dict[str, str] = {
    "white_bg": "禁止 lifestyle 道具与人物；背景元素写纯白底；多格亦不得写成 lifestyle",
    "product_dimensions": "主体位置写标注线布局，不写具体测量数值",
    "usage_scenario": (
        "强调用户在做什么、在哪里用，非情感故事；"
        "有模板且 photo_panel≥2 时须按「场景1…N」编号多环境，禁止整幅单场景；"
        "【人物】须欧美外貌 + 禁正脸特写（手部/侧脸/背影或侧身半身优先）"
    ),
    "features_attributes": "突出功能点与参数的信息图构图；多面板时按「面板1…N」写各格信息内容，禁止无关 lifestyle",
    "product_material": (
        "仅本类型：编号互不重复的材质/工艺 macro（无模板默认正好 4 个；有模板以 photo_panel_count=N 为准正好 N 个）。"
        "无模板：【主体位置】中心本品 + 周边细节1–N 方位。"
        "有模板且 N≥2：N 个面板即为细节1…N；【主体位置】只写模板构图与各面板内占比，禁止再加第 N+1 个中心主产品区。"
        "【背景元素】按细节1…细节N 编号：每条写清锚定部位 + 特色外观特征"
        "（优先从视觉身份/参考图材质与结构描述中挑选具辨识度的点；商品信息已写明部位则优先采用）；"
        "禁止同义重复或同一表面连贴；禁止写出细节(N+1)。"
        "参考图只锁外形与真实材质，勿把参考图同一裁切复刻到各标注。"
    ),
    "operation_steps": (
        "仅本类型：编号关键使用步骤（无模板默认正好 3 步，省略准备/清理；有模板以 photo_panel_count=N 为准正好 N 步）。"
        "无模板：【主体位置】左就绪态产品 + 中部步骤1–N 横向流程 + 可选右侧细节。"
        "有模板且 N≥2：N 个面板即为步骤1…N；【主体位置】只写模板流程构图，禁止额外虚构第 N+1 步或旁路面板。"
        "【背景元素】【人物】按步骤1…步骤N 编号：每步写清本品部位、手/朝向、动作方向与完成后状态；禁止笼统「打开」「使用」；禁止步骤(N+1)。"
        "【人物】须欧美外貌 + 禁正脸特写（手部特写优先，侧脸/背影可作比例锚）。"
        "图上文案区由模板文本框承载，description 不写标题排版；参考图只锁外形。"
    ),
    "product_purpose": (
        "仅本类型：Perfect For 多用途信息图。"
        "无模板：【主体位置】写中心本品 30–40% 与周边 N 个小景方位（默认 N=4），禁止纯白底、整幅单场景、双分屏。"
        "有模板且 photo_panel_count=N≥2：N 个面板即为小景1…N；【主体位置】只写模板并列/弧阵等构图与各面板内产品占比/机位，"
        "禁止再虚构「额外居中本品 + 周边 N」变成 N+1 模块。"
        "【产品展示角度】每个小景内本品均须完整可见可识别（手持或放置）。"
        "【背景元素】必须编号列出小景1…小景N（正好 N 条），每条含具体互不重复场景名+环境，并写明本品如何出现在该小景；"
        "禁止空泛场景A/B；禁止小景(N+1)；小景剧情依品类虚构，勿把参考图场景当必须复刻剧本。"
        "【氛围】柔色渐变或浅氛围底。"
        "【人物】与小景1–N 同序一一对应，每条写「谁+正在对产品做什么」；整段禁止写「无」，必要时用手部特写操作本品；"
        "须欧美外貌 + 禁正脸特写（手部/侧脸/背影优先）。"
        "勿做成 usage_scenario 双分屏或 product_scene 整幅 lifestyle"
    ),
    "product_scene": (
        "人物/氛围必填，区别于 usage_scenario 的功能演示；"
        "有模板且 photo_panel≥2 时须按「场景1…N」编号，禁止整幅单场景；"
        "【人物】须欧美外貌 + 禁正脸特写（手部/侧脸/背影或侧身半身优先）"
    ),
    "aplus_brand_story": (
        "品牌理念与产品起源叙事，情感连接，非硬销；"
        "【氛围】须写满光影五要素（主光/色温/阴影/景深/材质微高光）；"
        "【背景元素】色板浅底层次+叙事锚点空间关系，禁空话与清单压缩体；"
        "多面板时按「面板1…N」分行对齐分区叙事，每格可拍摄细节"
    ),
    "aplus_selling_points": (
        "核心卖点信息图，突出差异化价值；禁止无关 lifestyle；"
        "【背景元素】色板双层层次+callout 面板气质（圆角/雾面/描边）+底缘接触阴影暗示区+产品可见面微纹理；"
        "【氛围】光影五要素写满；禁止「干净简约/清晰可读」充数；"
        "多面板时按「面板1…N」分行写各 callout 层次，禁止分号清单串"
    ),
    "aplus_product_details": (
        "工艺/材质/结构特写，突出品质感；"
        "【产品展示角度】【背景元素】写清受光面、高光与微纹理；多面板时按「面板1…N」分行，"
        "每格互不重复锚定部位；【氛围】光影五要素+宏观景深意图"
    ),
    "aplus_advantage_comparison": (
        "对比表构图，突出本品优势列；"
        "【氛围】两侧列光照一致可读，写满光影五要素；"
        "【背景元素】本品列须点明材质/结构优势可视点与接触阴影；"
        "多面板时按「面板1…N」分行对齐对比格，禁空话清单"
    ),
    "aplus_usage_scene": (
        "真实使用环境，人物/场景作比例参照；细度对齐主图 product_scene："
        "每景具名道具（材质+颜色+位置+虚实）且另有光影/空间事件；"
        "有模板且 photo_panel≥2 时须按「场景1…N」分行编号，禁止整幅单场景与分号清单体；"
        "【氛围】光影五要素写满；【人物】须欧美外貌 + 禁正脸特写（手部/侧脸/背影或侧身半身优先）"
    ),
    "aplus_operation_steps": (
        "仅本类型：编号关键步骤横版流程（无模板默认正好 3 步；有模板以 photo_panel_count=N 为准正好 N 步）。"
        "有模板且 N≥2：N 面板即为步骤1…N，禁止步骤(N+1)。"
        "每步按步骤1–N 分行写清部位、手、动作方向与结果状态，并补光影/完成后可视细节；"
        "禁止笼统「打开」「使用」与分号清单串；图上文案进文本框；禁止琐碎预备步骤；参考图只锁外形；"
        "【氛围】光影五要素；【人物】须欧美外貌 + 禁正脸特写（手部特写优先）"
    ),
}


def panel_unit_prefix(image_type: str) -> str:
    """Return the numbered content-unit label prefix for an image_type."""
    return _PANEL_UNIT_PREFIX.get(str(image_type or "").strip(), "面板")


def _numbered_labels(prefix: str, n: int) -> str:
    return "、".join(f"{prefix}{i}" for i in range(1, n + 1))


def _multi_panel_rule_line(image_type: str, panel_count: int) -> str:
    """Force N numbered content units when template has 2+ photo panels."""
    n = int(panel_count or 0)
    if n < 2:
        return ""
    prefix = panel_unit_prefix(image_type)
    labels = _numbered_labels(prefix, n)
    if image_type == "white_bg":
        return (
            f"本槽模板 photo_panel_count={n}：若多格仍须按「{labels}」对齐分区写产品展示，"
            f"但每格仍禁止 lifestyle 道具与人物；禁止写成生活场景。"
        )
    return (
        f"本槽模板 photo_panel_count={n}：【产品展示角度】【背景元素】【人物】必须按「{labels}」"
        f"同序编号，正好 {n} 条、互不重复；禁止出现「{prefix}{n + 1}」；禁止整幅单场景；"
        f"审美不得减少或增加面板叙事数。"
        f"每路内容语义服从本类型职责（{prefix}≠随意换类型）。"
        f"【主体位置】只写模板构图与各面板内占比/机位，禁止写成 N+1 模块。"
    )


def description_has_panel_markers(description: str, image_type: str, panel_count: int) -> bool:
    """True when description has markers for exactly units 1…N (no N+1)."""
    n = int(panel_count or 0)
    if n < 2:
        return True
    text = str(description or "")
    prefix = panel_unit_prefix(image_type)
    for i in range(1, n + 1):
        # Accept「场景1」「场景 1」「场景1：」etc.
        if not re.search(rf"{re.escape(prefix)}\s*{i}(?!\d)", text):
            return False
    # Reject excess unit N+1 (template has N panels → cannot invent another).
    if re.search(rf"{re.escape(prefix)}\s*{n + 1}(?!\d)", text):
        return False
    return True


def _normalize_layout_slot(
    raw: LayoutSlotInput,
) -> Tuple[str, int, List[str], List[Dict[str, Any]]]:
    """Return (brief_zh, photo_panel_count, photo_panel_ids, copy_slots)."""
    if isinstance(raw, dict):
        brief = strip_pixel_dimensions(
            str(
                raw.get("layout_brief_zh")
                or raw.get("brief")
                or raw.get("layout_reference_brief_zh")
                or ""
            ).strip()
        )
        try:
            count = int(raw.get("photo_panel_count") or 0)
        except (TypeError, ValueError):
            count = 0
        ids = [str(x) for x in (raw.get("photo_panel_ids") or []) if str(x).strip()]
        copy_slots_raw = raw.get("copy_slots") or []
        copy_slots: List[Dict[str, Any]] = [
            dict(item) for item in copy_slots_raw if isinstance(item, dict)
        ]
        return brief, max(0, count), ids, copy_slots
    return strip_pixel_dimensions(str(raw or "").strip()), 0, [], []


def compact_layout_intent_zh(brief_zh: str, *, max_chars: int = 600) -> str:
    """Keep layout intent for planning LLM; drop 模板分区 bbox dump (avoids copy-paste)."""
    text = strip_pixel_dimensions((brief_zh or "").strip())
    if not text:
        return ""
    # Prefer the 模板描述 prose; drop coordinate grid that models tend to echo verbatim
    if "模板分区" in text:
        text = text.split("模板分区", 1)[0].strip()
    text = re.sub(r"^模板描述\s*[:：]\s*", "", text).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _build_multi_panel_hard_constraints(panel_counts_by_type: Dict[str, int]) -> str:
    """Salient hard block so models cannot miss N-panel requirements."""
    lines = [
        "多面板硬约束（CRITICAL，优先于审美；违反则整槽不合格）：",
        "【主体位置】禁止粘贴「模板描述」「模板分区」全文（坐标网格由后处理写入）；"
        "有模板且 photo_panel_count=N≥2 时：N 个面板即为 N 个内容单元，只写模板构图与各面板内产品占比/机位，"
        "禁止再虚构「额外居中本品 + 周边 N」变成 N+1 模块。",
    ]
    any_multi = False
    for image_type, count in sorted(panel_counts_by_type.items()):
        n = int(count or 0)
        if n < 2:
            continue
        any_multi = True
        prefix = panel_unit_prefix(image_type)
        labels = _numbered_labels(prefix, n)
        lines.append(
            f"- {image_type}: photo_panel_count={n} →【产品展示角度】【背景元素】【人物】"
            f"必须出现完整编号 {labels}（正好 {n} 条、互不重复）；"
            f"禁止出现「{prefix}{n + 1}」；禁止整幅单场景。"
        )
    if not any_multi:
        return ""
    lines.append(
        "坏例：模板 3 格却写小景1–4，或只写「新房客厅边桌+一盆绿植」一个画面。"
        "好例（N=3）：场景1厨房台面…；场景2餐桌…；场景3玄关…（无场景4）。"
    )
    return "\n".join(lines)


def _build_copy_slot_hard_constraints(
    copy_slots_by_type: Dict[str, List[Dict[str, Any]]],
) -> str:
    """Require （文案N） markers after modules that need on-image copy."""
    lines = [
        "文案槽位硬约束（CRITICAL）：",
        "凡 copy_slots 非空的槽：在每个需字模块叙述末尾用括号标注（文案N）或（文案N：短中文意图）；",
        "意图须适配该模块画面内容；禁止输出可原样上屏的最终销售文案或 template_inputs JSON；",
        "文案编号与 copy_slots.index 同序对齐（如小景1↔对应 list 项文案号）。",
    ]
    any_slots = False
    for image_type, slots in sorted(copy_slots_by_type.items()):
        if not slots:
            continue
        any_slots = True
        brief = format_copy_slots_brief(slots)
        markers = "、".join(
            f"（文案{int(s.get('index') or 0)}）"
            for s in slots
            if int(s.get("index") or 0) > 0
        )
        lines.append(f"- {image_type}: 必须含 {markers}；映射：{brief}")
    if not any_slots:
        return ""
    return "\n".join(lines)


def _soft_append_copy_markers(description: str, copy_slots: List[Dict[str, Any]]) -> str:
    """Deterministic fallback: append 【文案槽位】 block when markers are missing."""
    if not copy_slots or description_has_copy_markers(description, len(copy_slots)):
        return description
    bits: List[str] = []
    for slot in copy_slots:
        idx = int(slot.get("index") or 0)
        if idx <= 0:
            continue
        hint = str(slot.get("module_hint") or slot.get("label") or "").strip()
        bits.append(f"（文案{idx}" + (f"：{hint}" if hint else "") + "）")
    if not bits:
        return description
    return (description or "").rstrip() + "\n\n【文案槽位】" + "".join(bits)


def _build_image_type_rules(
    generation_mode: str | None = None,
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> str:
    image_types = image_types_for_mode(generation_mode)
    labels = labels_for_mode(generation_mode)
    counts = {str(k): int(v or 0) for k, v in (panel_counts_by_type or {}).items()}
    type_list = ", ".join(image_types)
    lines = [
        "运行时图片类型规则（CRITICAL）：",
        f"image_plan 必须按顺序包含且仅包含这 {len(image_types)} 个 image_type：{type_list}。",
        "",
        "各类型主体占比与创意侧重点：",
    ]
    for image_type in image_types:
        label = labels.get(image_type, image_type)
        scale = _IMAGE_TYPE_SCALE_HINTS.get(image_type, "")
        focus = _IMAGE_TYPE_CREATIVE_FOCUS.get(image_type, "")
        panel_n = counts.get(image_type, 0)
        override = _multi_panel_rule_line(image_type, panel_n)
        if panel_n >= 2:
            prefix = panel_unit_prefix(image_type)
            scale = (
                f"模板 photo_panel_count={panel_n}，须按「{_numbered_labels(prefix, panel_n)}」"
                f"写正好 {panel_n} 路内容；" + scale
            )
        line = f"- {image_type}（{label}）：占比 {scale}；{focus}"
        if override:
            line += f"；{override}"
        lines.append(line)
    if normalize_generation_mode(generation_mode) == "aplus":
        lines.append(
            "A+ 模块均为横版横幅构图（具体像素由槽位尺寸配置决定，勿写入 description）；"
            "强调品牌叙事、信息图层级与可读性。"
            "凡槽位 photo_panel_count≥2：内容段必须按面板编号写正好 N 路并分行，"
            "禁止模板多格却只写单场景，禁止写出第 N+1 路；"
            "【主体位置】禁止把 N 面板写成 N+1 模块（勿再加额外居中主产品区）。"
            "全部 A+ 槽位审美密度对齐主图：【氛围】光影五要素写满；禁止色名+虚实分号短清单压缩体。"
        )
    else:
        lines.append(
            "对 usage_scenario、product_scene 须指定人物或环境作为比例参照；"
            "product_purpose 无模板时【背景元素】【人物】默认小景1–4；有模板则以 photo_panel_count=N 为准正好 N 路，"
            "勿写成双分屏或纯白底，小景勿复刻参考图场景；"
            "凡槽位 photo_panel_count≥2：【产品展示角度】【背景元素】【人物】必须同序编号正好 N 条，"
            "禁止出现第 N+1 条；禁止模板写 3 格却描述 4 个小景，或模板写 4 格却只描述一个客厅单场景；"
            "【主体位置】有模板时禁止「居中本品+周边 N」扩成 N+1 模块；"
            "white_bg 人物写「无」。"
        )
    return "\n".join(lines)


def _load_prompt(generation_mode: str | None = None) -> str:
    path = resolve_path(creative_prompt_path_for_mode(generation_mode))
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


_SUMMARY_FORMAT_HINT = (
    "description_summary 格式：中文；一行一个模块「模块N：…」；"
    "多面板正好 N 行；单画面仅模块1一行；"
    "口语概括谁（有人物才写）+场景+拿/放产品；禁光影材质氛围细词/标题文案/坐标像素；每行≤40字。"
)


def _parse_repair_description_payload(raw: str) -> Tuple[str, str]:
    """Parse repair LLM output as JSON {description, description_summary} or plain five-section text."""
    text = (raw or "").strip()
    if not text:
        return "", ""
    try:
        parsed = extract_json_object(text)
    except (ValueError, TypeError, json.JSONDecodeError):
        return sanitize_plan_description(text), ""
    if isinstance(parsed, dict):
        description = sanitize_plan_description(str(parsed.get("description") or ""))
        summary = str(parsed.get("description_summary") or "").strip()
        if description or summary:
            return description, summary
    return sanitize_plan_description(text), ""


def _with_repaired_description(
    item: ImagePlanItem,
    description: str,
    summary: str,
) -> ImagePlanItem:
    updates: Dict[str, Any] = {"description": description}
    if summary.strip():
        updates["description_summary"] = summary.strip()
    return replace(item, **updates)


class ProductAnalysisTool:
    """Analyze product images and produce analysis + slot hints per generation mode."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
        generation_mode: str | None = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm
        self._generation_mode = normalize_generation_mode(generation_mode)
        self._prompt_template = _load_prompt(self._generation_mode)
        self._image_types = image_types_for_mode(self._generation_mode)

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

    def extract_visual_identity(self, product_info: ProductInfo) -> str:
        paths = product_info.all_reference_paths()
        if not paths:
            return ""

        vision_llm = self._get_vision_llm()
        if not vision_llm:
            raise ValueError("生成商品图必须上传参考图，且需在 settings.yaml 中启用 vision_llm")

        resolved_list = resolve_product_images(paths)
        max_concurrency = resolve_vlm_max_concurrency(self.settings)
        notes, errors = analyze_images_parallel(
            vision_llm,
            resolved_list,
            VLM_SINGLE_IMAGE_PROMPT,
            max_concurrency=max_concurrency,
        )
        per_image_notes: List[str] = []
        for index, note in enumerate(notes, start=1):
            if note:
                per_image_notes.append(f"【参考图 {index}】\n{note}")

        if not per_image_notes:
            raise ValueError(f"参考图视觉分析失败: {first_vlm_failure_detail(errors)}")

        if len(per_image_notes) == 1:
            return per_image_notes[0]

        merge_prompt = VLM_MERGE_PROMPT.format(count=len(per_image_notes)) + "\n\n".join(per_image_notes)
        response = self.llm.chat(
            [
                Message(role="system", content="你是电商产品视觉一致性专家。"),
                Message(role="user", content=merge_prompt),
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        return (response.content or "").strip()

    def _build_user_content(
        self,
        product_info: ProductInfo,
        visual_notes: str,
        style_profile: Optional[StyleProfile] = None,
        layout_reference_brief: str = "",
        layout_reference_by_type: Optional[Dict[str, LayoutSlotInput]] = None,
    ) -> str:
        lines = [
            self._prompt_template,
            f"商品名称: {product_info.product_name}",
            f"参考图数量: {len(product_info.all_reference_paths())}",
        ]
        if product_info.selling_points:
            lines.append(f"商品信息: {product_info.selling_points}")
        if product_info.forbidden_elements:
            lines.append(
                "运营补充禁用偏好（须合并进 product_analysis.forbidden_elements，"
                "所有 image_plan 的背景/场景/道具/人物均不得出现）:\n"
                f"{product_info.forbidden_elements.strip()}"
            )
        if visual_notes:
            lines.append(f"参考图视觉身份锁定文档:\n{visual_notes}")
        profile = style_profile or StyleProfile()
        if (
            profile.palette_hex
            or profile.typography.strip()
            or profile.color_palette.strip()
            or profile.lighting.strip()
            or profile.style_ids
        ):
            lines.append(
                "品牌氛围配置:\n"
                + json.dumps(profile.to_dict(), ensure_ascii=False, indent=2)
            )
        panel_counts: Dict[str, int] = {}
        slots: Dict[str, Dict[str, Any]] = {}
        for image_type, raw in (layout_reference_by_type or {}).items():
            brief, count, ids, copy_slots = _normalize_layout_slot(raw)
            if not brief and count <= 0 and not copy_slots:
                continue
            # Infer count from brief text if metadata missing but prose says N panels
            if count <= 0 and brief:
                inferred = re.search(r"(\d+)\s*块照片/产品面板", brief)
                if inferred:
                    count = int(inferred.group(1))
            panel_counts[image_type] = count
            intent = compact_layout_intent_zh(brief) or brief[:400]
            slot_payload: Dict[str, Any] = {
                "image_type": image_type,
                "image_type_label": labels_for_mode(self._generation_mode).get(
                    image_type, image_type
                ),
                "photo_panel_count": count,
                "photo_panel_ids": ids,
                "layout_intent_zh": intent,
            }
            if copy_slots:
                slot_payload["copy_slots"] = copy_slots
                brief_map = format_copy_slots_brief(copy_slots)
                if brief_map:
                    slot_payload["copy_slots_brief"] = brief_map
            slots[image_type] = slot_payload
        hard = _build_multi_panel_hard_constraints(panel_counts)
        if hard:
            lines.append(hard)
        copy_hard = _build_copy_slot_hard_constraints(
            {
                it: list((slots.get(it) or {}).get("copy_slots") or [])
                for it in slots
            }
        )
        if copy_hard:
            lines.append(copy_hard)
        if slots:
            lines.append(
                "店铺排版约束（按图片类型；只给版式意图+面板数+copy_slots，禁止把 layout_intent 全文粘进【主体位置】；"
                "完整模板分区坐标由后处理合并；photo_panel_count≥2 时内容段必须编号写正好 N 路；"
                "有 copy_slots 时须在对应模块叙述末尾标注（文案N）或（文案N：短意图））：\n"
                + json.dumps(slots, ensure_ascii=False, indent=2)
            )
        elif (layout_reference_brief or "").strip():
            lines.append(f"排版参考描述:\n{layout_reference_brief.strip()}")
        lines.append(
            _build_image_type_rules(self._generation_mode, panel_counts_by_type=panel_counts)
        )
        return "\n".join(lines)

    def _warn_missing_panel_markers(
        self,
        image_plan: List[ImagePlanItem],
        panel_counts_by_type: Optional[Dict[str, int]] = None,
    ) -> None:
        counts = panel_counts_by_type or {}
        for item in image_plan:
            n = int(counts.get(item.image_type, 0) or 0)
            if n < 2:
                continue
            if not description_has_panel_markers(item.description, item.image_type, n):
                prefix = panel_unit_prefix(item.image_type)
                logger.warning(
                    "创意方案 image_type=%s 模板 photo_panel_count=%s，"
                    "description 缺少完整「%s1…%s%s」编号标记",
                    item.image_type,
                    n,
                    prefix,
                    prefix,
                    n,
                )

    def _repair_multi_panel_slot(
        self,
        item: ImagePlanItem,
        panel_count: int,
        *,
        product_name: str,
        selling_points: str,
        personas: List[str],
        scenes: List[str],
        visual_notes: str,
    ) -> ImagePlanItem:
        """One-shot rewrite of angle/background/person when N-panel markers are missing."""
        n = int(panel_count or 0)
        if n < 2:
            return item
        prefix = panel_unit_prefix(item.image_type)
        labels = _numbered_labels(prefix, n)
        label = labels_for_mode(self._generation_mode).get(item.image_type, item.image_type)
        prompt = (
            f"商品：{product_name}\n"
            f"卖点：{(selling_points or '')[:800]}\n"
            f"画像：{', '.join(personas[:4])}\n"
            f"场景库：{', '.join(scenes[:4])}\n"
            f"视觉身份摘要：{(visual_notes or '')[:600]}\n"
            f"image_type={item.image_type}（{label}），photo_panel_count={n}\n"
            f"当前五段描述不合格（缺完整编号 {labels}、出现「{prefix}{n + 1}」、或细度不足）：\n{item.description}\n\n"
            "请重写该槽，只输出合法 JSON 对象（不要 markdown）："
            '{"description":"五段纯文本","description_summary":"模块概览"}。\n'
            "description 必须含：【主体位置】【产品展示角度】【背景元素】【氛围】【人物】。\n"
            f"硬性要求：【产品展示角度】【背景元素】【人物】必须按 {labels} 同序编号正好 {n} 条、互不重复，并分行书写；"
            f"禁止出现「{prefix}{n + 1}」；禁止整幅单场景；禁止「色名+虚实」分号清单压缩体；细度对齐主图——"
            "【氛围】须覆盖主光方向与软硬、色温、阴影类型、景深、材质高光/微纹理；"
            "每路至少 1 句可拍摄空间/层次关系；"
            "【主体位置】只写模板构图与各面板内产品占比/机位一句，禁止粘贴模板描述/分区，"
            "禁止再虚构额外居中主产品区把模块写成 N+1；"
            "内容语义必须符合本 image_type（信息图禁硬塞无关 lifestyle）；"
            "人物须欧美外貌且无正脸特写（类型要求无人物则写「无」）。\n"
            f"{_SUMMARY_FORMAT_HINT}"
            f"description_summary 须按重写后的 description 提炼，且正好 {n} 行模块概览。"
        )
        try:
            response = self.llm.chat(
                [
                    Message(
                        role="system",
                        content=(
                            "你是电商视觉策划编辑，只输出含 description 与 "
                            "description_summary 的合法 JSON。"
                        ),
                    ),
                    Message(role="user", content=prompt),
                ],
                temperature=0.4,
                max_tokens=4096,
            )
            repaired, summary = _parse_repair_description_payload(response.content or "")
            if repaired and description_has_panel_markers(repaired, item.image_type, n):
                return _with_repaired_description(item, repaired, summary)
            if repaired:
                logger.warning(
                    "多面板修复后仍缺编号 image_type=%s panel_count=%s",
                    item.image_type,
                    n,
                )
                # Prefer repaired text even if markers incomplete (usually closer)
                return _with_repaired_description(item, repaired, summary)
        except Exception:
            logger.exception("多面板描述修复失败 image_type=%s", item.image_type)
        return item

    def _ensure_multi_panel_descriptions(
        self,
        image_plan: List[ImagePlanItem],
        panel_counts_by_type: Dict[str, int],
        *,
        product_info: ProductInfo,
        personas: List[str],
        scenes: List[str],
        visual_notes: str,
    ) -> List[ImagePlanItem]:
        out: List[ImagePlanItem] = []
        for item in image_plan:
            n = int(panel_counts_by_type.get(item.image_type, 0) or 0)
            if n >= 2 and not description_has_panel_markers(
                item.description, item.image_type, n
            ):
                logger.info(
                    "触发多面板描述修复 image_type=%s photo_panel_count=%s",
                    item.image_type,
                    n,
                )
                item = self._repair_multi_panel_slot(
                    item,
                    n,
                    product_name=product_info.product_name,
                    selling_points=product_info.selling_points or "",
                    personas=personas,
                    scenes=scenes,
                    visual_notes=visual_notes,
                )
            out.append(item)
        self._warn_missing_panel_markers(out, panel_counts_by_type)
        return out

    def _repair_copy_slot_annotations(
        self,
        item: ImagePlanItem,
        copy_slots: List[Dict[str, Any]],
        *,
        product_name: str,
        visual_notes: str,
    ) -> ImagePlanItem:
        """Rewrite description so （文案1）…（文案N） appear after matching modules."""
        n = len(copy_slots)
        if n <= 0:
            return item
        if description_has_copy_markers(item.description, n):
            return item
        brief = format_copy_slots_brief(copy_slots)
        markers = "、".join(
            f"（文案{int(s.get('index') or 0)}）"
            for s in copy_slots
            if int(s.get("index") or 0) > 0
        )
        prompt = (
            f"商品：{product_name}\n"
            f"视觉身份摘要：{(visual_notes or '')[:500]}\n"
            f"image_type={item.image_type}\n"
            f"文案槽位映射：{brief}\n"
            f"当前五段描述缺少完整标注 {markers}：\n{item.description}\n\n"
            "请重写该槽，只输出合法 JSON 对象（不要 markdown）："
            '{"description":"五段纯文本","description_summary":"模块概览"}。\n'
            "description 必须含：【主体位置】【产品展示角度】【背景元素】【氛围】【人物】。\n"
            f"硬性要求：保留原有视觉叙事与多面板编号；在每个需字模块叙述末尾标注 {markers} "
            "（可写成（文案N：短中文意图））；意图须适配该模块画面；"
            "禁止输出可原样上屏的最终销售文案字符串。\n"
            f"{_SUMMARY_FORMAT_HINT}"
            "description_summary 须按重写后的 description 提炼。"
        )
        try:
            response = self.llm.chat(
                [
                    Message(
                        role="system",
                        content=(
                            "你是电商视觉策划编辑，只输出含 description 与 "
                            "description_summary 的合法 JSON。"
                        ),
                    ),
                    Message(role="user", content=prompt),
                ],
                temperature=0.3,
                max_tokens=4096,
            )
            repaired, summary = _parse_repair_description_payload(response.content or "")
            if repaired and description_has_copy_markers(repaired, n):
                return _with_repaired_description(item, repaired, summary)
            if repaired:
                return _with_repaired_description(
                    item,
                    _soft_append_copy_markers(repaired, copy_slots),
                    summary,
                )
        except Exception:
            logger.exception("文案槽位标注修复失败 image_type=%s", item.image_type)
        return replace(
            item,
            description=_soft_append_copy_markers(item.description, copy_slots),
        )

    def _ensure_copy_slot_annotations(
        self,
        image_plan: List[ImagePlanItem],
        copy_slots_by_type: Dict[str, List[Dict[str, Any]]],
        *,
        product_info: ProductInfo,
        visual_notes: str,
    ) -> List[ImagePlanItem]:
        out: List[ImagePlanItem] = []
        for item in image_plan:
            slots = list(copy_slots_by_type.get(item.image_type) or [])
            if slots and not description_has_copy_markers(item.description, len(slots)):
                logger.info(
                    "触发文案槽位标注修复 image_type=%s copy_slot_count=%s",
                    item.image_type,
                    len(slots),
                )
                item = self._repair_copy_slot_annotations(
                    item,
                    slots,
                    product_name=product_info.product_name,
                    visual_notes=visual_notes,
                )
            out.append(item)
        return out

    def _parse_analysis(
        self,
        raw: dict,
        visual_notes: str,
        panel_counts_by_type: Optional[Dict[str, int]] = None,
    ) -> tuple[ProductAnalysis, List[str], List[str], List[ImagePlanItem]]:
        analysis_raw = raw.get("product_analysis") or {}
        identity = str(analysis_raw.get("visual_identity_brief") or visual_notes or "")

        personas = _coerce_str_list(analysis_raw.get("personas")) or _coerce_str_list(
            raw.get("personas")
        )
        scenes = _coerce_str_list(analysis_raw.get("scenes")) or _coerce_str_list(
            raw.get("scenes")
        )
        if not personas:
            personas = ["一般购买者"]
        if not scenes:
            scenes = ["居家"]

        category = str(analysis_raw.get("category") or "").strip() or "通用商品"
        material = str(analysis_raw.get("material") or "").strip() or "未知"
        benefit = str(analysis_raw.get("benefit") or "").strip() or "提升用户体验"
        differentiators = str(analysis_raw.get("differentiators") or "").strip()
        if not differentiators:
            differentiators = benefit
        if not differentiators and visual_notes:
            differentiators = visual_notes.strip().splitlines()[0][:120]
        if not differentiators:
            differentiators = "外观与结构具有可识别差异"

        forbidden_elements = str(analysis_raw.get("forbidden_elements") or "").strip()
        if not forbidden_elements:
            forbidden_elements = (
                "竞品 logo；水印；二维码；无关杂物；虚假认证标识"
            )

        # Prefer readable Chinese defaults when model returned English placeholders
        personas = [
            "一般购买者" if p.strip().lower() in {"general_buyer", "buyer", "user"} else p
            for p in personas
        ]
        scenes = [
            "居家" if s.strip().lower() in {"home", "indoor", "living_room"} else s
            for s in scenes
        ]

        product_analysis = ProductAnalysis(
            category=category,
            material=material,
            benefit=benefit,
            differentiators=differentiators,
            visual_identity_brief=identity,
            forbidden_elements=forbidden_elements,
            personas=list(personas),
            scenes=list(scenes),
        )

        plan_items: List[ImagePlanItem] = []
        raw_plan = raw.get("image_plan") or []
        plan_by_type = {
            str(item.get("image_type", "")).strip().lower(): item
            for item in raw_plan
            if isinstance(item, dict)
        }

        default_persona = personas[0]
        default_scene = scenes[0]
        for image_type in self._image_types:
            item = plan_by_type.get(image_type, {})
            description = sanitize_plan_description(str(item.get("description") or ""))
            description_summary = str(item.get("description_summary") or "").strip()
            if not description.strip():
                logger.warning("创意方案缺少 image_type=%s 的 description", image_type)
            plan_items.append(
                ImagePlanItem(
                    image_type=image_type,
                    persona=default_persona,
                    scene=default_scene,
                    description=description,
                    description_summary=description_summary,
                )
            )

        return product_analysis, personas, scenes, plan_items

    def run(
        self,
        product_info: ProductInfo,
        style_profile: Optional[StyleProfile] = None,
        layout_reference_brief: str = "",
        layout_reference_by_type: Optional[Dict[str, LayoutSlotInput]] = None,
    ) -> tuple[ProductAnalysis, List[str], List[str], List[ImagePlanItem], str]:
        if not product_info.all_reference_paths():
            raise ValueError("请至少上传 1 张商品参考图，生图必须与参考图产品完全一致")

        visual_notes = self.extract_visual_identity(product_info)
        product_info.visual_identity_brief = visual_notes

        panel_counts: Dict[str, int] = {}
        copy_slots_by_type: Dict[str, List[Dict[str, Any]]] = {}
        for image_type, raw in (layout_reference_by_type or {}).items():
            brief, count, _, copy_slots = _normalize_layout_slot(raw)
            if count <= 0 and brief:
                inferred = re.search(r"(\d+)\s*块照片/产品面板", brief)
                if inferred:
                    count = int(inferred.group(1))
            if count:
                panel_counts[image_type] = count
            if copy_slots:
                copy_slots_by_type[image_type] = copy_slots

        user_content = self._build_user_content(
            product_info,
            visual_notes,
            style_profile,
            layout_reference_brief=layout_reference_brief,
            layout_reference_by_type=layout_reference_by_type,
        )
        response = self.llm.chat(
            [
                Message(role="system", content="你是亚马逊电商创意策略专家，输出详细中文 JSON 方案。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.5,
            max_tokens=8192,
        )
        parsed = extract_json_object(response.content or "")
        product_analysis, personas, scenes, image_plan = self._parse_analysis(
            parsed, visual_notes, panel_counts_by_type=panel_counts
        )
        operator_forbidden = (product_info.forbidden_elements or "").strip()
        if operator_forbidden:
            existing = (product_analysis.forbidden_elements or "").strip()
            if not existing:
                product_analysis.forbidden_elements = operator_forbidden
            elif operator_forbidden not in existing:
                product_analysis.forbidden_elements = f"{existing}；{operator_forbidden}"
        image_plan = self._ensure_multi_panel_descriptions(
            image_plan,
            panel_counts,
            product_info=product_info,
            personas=personas,
            scenes=scenes,
            visual_notes=visual_notes,
        )
        image_plan = self._ensure_copy_slot_annotations(
            image_plan,
            copy_slots_by_type,
            product_info=product_info,
            visual_notes=visual_notes,
        )
        return product_analysis, personas, scenes, image_plan, visual_notes

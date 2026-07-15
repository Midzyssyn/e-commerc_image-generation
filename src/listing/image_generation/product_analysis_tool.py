"""Product analysis: VLM visual identity + LLM creative plan."""

from __future__ import annotations

import json
import logging
from typing import Dict, List, Optional, TYPE_CHECKING

from src.core.settings import resolve_path, resolve_vlm_max_concurrency, Settings
from src.libs.llm.base_llm import Message
from src.libs.llm.base_vision_llm import BaseVisionLLM
from src.libs.llm.llm_factory import LLMFactory
from src.listing.image_generation.dto import (
    ImagePlanItem,
    ProductAnalysis,
    ProductInfo,
    StyleProfile,
)
from src.listing.image_generation.image_loader import resolve_product_images
from src.listing.image_generation.json_utils import extract_json_object
from src.listing.image_generation.mode_registry import (
    creative_prompt_path_for_mode,
    image_types_for_mode,
    labels_for_mode,
    normalize_generation_mode,
)
from src.listing.image_generation.plan_description_format import (
    sanitize_plan_description,
    strip_pixel_dimensions,
)
from src.listing.image_generation.parallel_vision import analyze_images_parallel
from src.listing.image_generation.product_identity import (
    VLM_MERGE_PROMPT,
    VLM_SINGLE_IMAGE_PROMPT,
)

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/creative_planning.txt"

_IMAGE_TYPE_SCALE_HINTS: Dict[str, str] = {
    "white_bg": "60–75%，纯白 #FFFFFF，无 lifestyle 道具/人物",
    "product_dimensions": "40–55%，尺寸标注线布局锚点",
    "usage_scenario": "10–18%，双环境运用，强调用户动作",
    "features_attributes": "中心 C 位约 35–45%，功能属性信息图",
    "product_material": "中心本品 + 周边正好 4 个互不重复 macro 细节标注",
    "operation_steps": "左侧就绪态约 25–35%，中部固定 3 个关键步骤流程",
    "product_purpose": (
        "30–40% 居中 + 周边正好 4 个编号用途小景面板（柔色底，禁止纯白）；"
        "description 必须在【背景元素】【人物】按「小景1…小景4」同序写出环境与使用动作，每景本品可见"
    ),
    "product_scene": "10–18%，氛围 lifestyle，人物作比例锚",
    "aplus_brand_story": "20–35%，横版品牌叙事横幅，产品作视觉锚点",
    "aplus_selling_points": "20–32%，横版信息图，核心卖点 callout 网格",
    "aplus_product_details": "25–38%，横版细节特写/部件拆解",
    "aplus_advantage_comparison": "12–20%，对比表布局，本品与竞品/旧款并列",
    "aplus_usage_scene": "12–20%，生活方式场景，人物作比例参照",
    "aplus_operation_steps": "20–30%，固定 3 个关键步骤横版流程",
}

_IMAGE_TYPE_CREATIVE_FOCUS: Dict[str, str] = {
    "white_bg": "禁止 lifestyle 道具与人物；背景元素写纯白底",
    "product_dimensions": "主体位置写标注线布局，不写具体测量数值",
    "usage_scenario": "强调用户在做什么、在哪里用，非情感故事",
    "features_attributes": "突出功能点与参数的信息图构图",
    "product_material": (
        "仅本类型：四周正好 4 个互不重复的材质/工艺 macro。"
        "【主体位置】中心本品 + 周边细节1–4 方位。"
        "【背景元素】按细节1、细节2、细节3、细节4 编号：每条写清锚定部位 + 特色外观特征"
        "（优先从视觉身份/参考图材质与结构描述中挑选具辨识度的点；商品信息已写明部位则优先采用）；"
        "禁止四条同义重复或同一表面四连贴。"
        "参考图只锁外形与真实材质，勿把参考图同一裁切复刻到四个标注。"
    ),
    "operation_steps": (
        "仅本类型：固定 3 个关键使用步骤（省略准备/清理）。"
        "【主体位置】左就绪态产品 + 中部步骤1–3 横向流程 + 可选右侧细节。"
        "【背景元素】【人物】按步骤1、步骤2、步骤3 编号：每步写清本品部位、手/朝向、动作方向与完成后状态；禁止笼统「打开」「使用」。"
        "图上文案区由模板文本框承载，description 不写标题排版；参考图只锁外形。"
    ),
    "product_purpose": (
        "仅本类型：Perfect For 多用途信息图。"
        "【主体位置】写中心本品 30–40% 与周边正好 4 个小景方位（如左上/右上/左下/右下），禁止纯白底、整幅单场景、双分屏。"
        "【产品展示角度】中心产品角度清楚；每个小景内本品均须完整可见可识别（手持或放置）。"
        "【背景元素】必须编号列出小景1、小景2、小景3、小景4（固定 4 个），每条含具体互不重复场景名+环境，并写明本品如何出现在该小景；禁止空泛场景A/B；小景剧情依品类虚构，勿把参考图场景当必须复刻剧本。"
        "【氛围】柔色渐变或浅氛围底。"
        "【人物】与小景1–4 同序一一对应，每条写「谁+正在对产品做什么」；整段禁止写「无」，必要时用手部特写操作本品。"
        "勿做成 usage_scenario 双分屏或 product_scene 整幅 lifestyle"
    ),
    "product_scene": "人物/氛围必填，区别于 usage_scenario 的功能演示",
    "aplus_brand_story": "品牌理念与产品起源叙事，情感连接，非硬销",
    "aplus_selling_points": "3–5 个核心卖点信息图，突出差异化价值",
    "aplus_product_details": "工艺/材质/结构特写，突出品质感",
    "aplus_advantage_comparison": "对比表构图，突出本品优势列",
    "aplus_usage_scene": "真实使用环境，人物/场景作比例参照",
    "aplus_operation_steps": (
        "仅本类型：固定 3 个关键步骤横版流程。"
        "每步按步骤1–3 写清部位、手、动作方向与结果状态；图上文案进文本框；禁止 4+ 步或琐碎预备步骤；参考图只锁外形"
    ),
}


def _build_image_type_rules(generation_mode: str | None = None) -> str:
    image_types = image_types_for_mode(generation_mode)
    labels = labels_for_mode(generation_mode)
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
        lines.append(f"- {image_type}（{label}）：占比 {scale}；{focus}")
    if normalize_generation_mode(generation_mode) == "aplus":
        lines.append(
            "A+ 模块均为横版横幅构图（具体像素由槽位尺寸配置决定，勿写入 description）；"
            "强调品牌叙事、信息图层级与可读性。"
        )
    else:
        lines.append(
            "对 usage_scenario、product_scene 须指定人物或环境作为比例参照；"
            "product_purpose 仅本类型要求【背景元素】【人物】固定写编号小景1–4（每景环境+使用动作+本品可见），"
            "勿写成双分屏或纯白底，小景勿复刻参考图场景；"
            "white_bg 人物写「无」。"
        )
    return "\n".join(lines)


def _load_prompt(generation_mode: str | None = None) -> str:
    path = resolve_path(creative_prompt_path_for_mode(generation_mode))
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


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
            from src.core.settings import load_settings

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
        notes = analyze_images_parallel(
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
            raise ValueError("参考图视觉分析失败，请检查 vision_llm 配置或图片格式")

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
        layout_reference_by_type: Optional[Dict[str, str]] = None,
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
                "禁用元素（所有 image_plan 的背景/场景/道具/人物均不得出现）:\n"
                f"{product_info.forbidden_elements.strip()}"
            )
        if visual_notes:
            lines.append(f"参考图视觉身份锁定文档:\n{visual_notes}")
        profile = style_profile or StyleProfile()
        if profile.style_ids:
            lines.append(
                "店铺风格配置:\n"
                + json.dumps(profile.to_dict(), ensure_ascii=False, indent=2)
            )
        briefs_by_type = {
            image_type: strip_pixel_dimensions(str(brief or "").strip())
            for image_type, brief in (layout_reference_by_type or {}).items()
            if str(brief or "").strip()
        }
        if briefs_by_type:
            lines.append(
                "按图片类别的排版参考描述 layout_reference_by_type:\n"
                + json.dumps(briefs_by_type, ensure_ascii=False, indent=2)
            )
        elif (layout_reference_brief or "").strip():
            lines.append(f"排版参考描述:\n{layout_reference_brief.strip()}")
        lines.append(_build_image_type_rules(self._generation_mode))
        return "\n".join(lines)

    def _parse_analysis(self, raw: dict, visual_notes: str) -> tuple[ProductAnalysis, List[str], List[str], List[ImagePlanItem]]:
        analysis_raw = raw.get("product_analysis") or {}
        identity = str(analysis_raw.get("visual_identity_brief") or visual_notes or "")
        product_analysis = ProductAnalysis(
            category=str(analysis_raw.get("category") or "通用商品"),
            material=str(analysis_raw.get("material") or "未知"),
            benefit=str(analysis_raw.get("benefit") or "提升用户体验"),
            differentiators=str(analysis_raw.get("differentiators") or ""),
            visual_identity_brief=identity,
        )

        personas = [str(p) for p in (raw.get("personas") or []) if p]
        scenes = [str(s) for s in (raw.get("scenes") or []) if s]
        if not personas:
            personas = ["general_buyer"]
        if not scenes:
            scenes = ["home"]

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
            if not description.strip():
                logger.warning("创意方案缺少 image_type=%s 的 description", image_type)
            plan_items.append(
                ImagePlanItem(
                    image_type=image_type,
                    persona=str(item.get("persona") or default_persona),
                    scene=str(item.get("scene") or default_scene),
                    description=description,
                )
            )

        return product_analysis, personas, scenes, plan_items

    def run(
        self,
        product_info: ProductInfo,
        style_profile: Optional[StyleProfile] = None,
        layout_reference_brief: str = "",
        layout_reference_by_type: Optional[Dict[str, str]] = None,
    ) -> tuple[ProductAnalysis, List[str], List[str], List[ImagePlanItem], str]:
        if not product_info.all_reference_paths():
            raise ValueError("请至少上传 1 张商品参考图，生图必须与参考图产品完全一致")

        visual_notes = self.extract_visual_identity(product_info)
        product_info.visual_identity_brief = visual_notes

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
        product_analysis, personas, scenes, image_plan = self._parse_analysis(parsed, visual_notes)
        return product_analysis, personas, scenes, image_plan, visual_notes

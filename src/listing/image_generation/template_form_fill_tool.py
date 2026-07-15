"""Auto-fill template form fields via LLM (Amazon on-image copy by marketplace)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from src.core.settings import resolve_path, Settings
from src.libs.llm.base_llm import Message
from src.libs.llm.llm_factory import LLMFactory
from src.listing.image_generation.bulk_form_parser import (
    SlotFormContext,
    build_bulk_form_text,
)
from src.listing.image_generation.dto import CreativePlanningResult, ProductImageRequest
from src.listing.image_generation.mode_registry import label_for_image_type
from src.listing.image_generation.dynamic_form import validate_inputs
from src.listing.image_generation.json_utils import extract_json_object
from src.listing.image_generation.marketplace_registry import get_marketplace
from src.listing.image_generation.template_copy_hints import (
    extract_zh_hints_map,
    is_zh_hint_eligible_field,
    normalize_template_field_value,
)

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/template_form_fill.txt"

_TEMPLATE_COPY_FILL_HINTS: Dict[str, str] = {
    "white_bg": "无需填充（无图上文案字段）；输出可省略或给空对象",
    "product_dimensions": "必须全部填满：尺寸标注 list（≥2 项，每项须带轴向前缀如 Height/Width/直径/高度 + 数值 + 单位）、单位；勿填参照物",
    "usage_scenario": "必须全部填满：主标题 + 场景卖点短标签 list（≥2 项营销标签）；勿填拍摄角度/长段场景描写/用户动作剧本",
    "features_attributes": "必须全部填满：主标题 + 功能点 list + 属性参数 list（各 ≥2 项）",
    "product_material": (
        "必须全部填满：材质名称、纹理焦点、craft_details（正好 4 项）、底部总结。"
        "有「细节1–4」则同序对齐；无编号则从视觉身份/商品事实自拟 4 条互异短标签；禁止因缺编号留空"
    ),
    "operation_steps": (
        "必须全部填满：步骤标题 + 操作步骤 list（正好 3 项）+ 注意事项。"
        "有步骤编号则对齐；否则自拟 3 条含部位/方向的指令短句；禁止因缺编号留空"
    ),
    "product_purpose": (
        "必须全部填满：主标题 + 副标题 + use_cases（正好 4 项上屏短利益标签）。"
        "有「小景1–4」则同序对齐；无编号则自拟 4 条；禁止因缺编号留空，禁止粘贴整段创意描述"
    ),
    "product_scene": "必须全部填满：主标题 + 情感卖点 list（≥2 项）；勿填长段场景/人物氛围元数据",
    "aplus_brand_story": "必须全部填满：主标题、品牌标语、品牌故事要点 list（≥2 项）",
    "aplus_selling_points": "必须全部填满：主标题 + 核心卖点 list（3–5 项）+ 副标题",
    "aplus_product_details": "必须全部填满：细节标题 + 工艺/材质/部件 list（≥3 项）",
    "aplus_advantage_comparison": "必须全部填满：对比标题 + 本品优势 list + 竞品劣势 list（各 ≥2 项）",
    "aplus_usage_scene": "必须全部填满：主标题 + 场景亮点 list（≥2 项短卖点）；勿填长段场景描写",
    "aplus_operation_steps": (
        "必须全部填满：主标题 + 操作步骤 list（正好 3 项）+ 注意事项。"
        "有编号则对齐，无编号则自拟；禁止因缺编号留空"
    ),
}


def _field_is_empty(value: Any) -> bool:
    if isinstance(value, list):
        return not any(str(v).strip() for v in value)
    return not str(value or "").strip()


def _build_template_copy_rules(
    slot_contexts: List[SlotFormContext],
    generation_mode: str | None = None,
) -> str:
    lines = [
        "",
        "运行时模板文案规则（CRITICAL）：",
        "必须全部写出可印在图上的营销短文案（利益点/规格信任/行动指令），利于转化。",
        "禁止填写拍摄角度/目标用户/光影指导等创意元数据；允许场景短标签、步骤句、材质 callout。",
        "有文案字段的槽位：每个 text/list 字段都必须有实质内容，不得留空；禁止因缺编号留空。",
        "创意描述若已有小景/细节/步骤编号则同序对齐；若无编号，仍须从商品事实与视觉身份自拟对应条数。",
        "fields 为空的槽位（如 white_bg）：无需填充。",
        "list 类型至少 2 项；信息图类建议 3–4 项（材质 craft_details=4、用途 use_cases=4、步骤=3）。",
        "template_inputs_zh：slots 内每个 text/list/select 字段，凡 template_inputs 非空，须有对应 field_key 的中文忠实对照。",
        "",
        "各槽位字段与填充要点：",
    ]
    for slot in slot_contexts:
        if slot.skipped:
            continue
        label = label_for_image_type(slot.image_type, generation_mode)
        fill_hint = _TEMPLATE_COPY_FILL_HINTS.get(slot.image_type, "必须全部填满所有 text/list 字段")
        lines.append(f"- {slot.image_type}（{label}）template_id={slot.template_id}")
        lines.append(f"  填充要点：{fill_hint}")
        for field in slot.fields:
            req = "必填" if field.required else "建议填满"
            options = f", options={list(field.options)}" if field.options else ""
            lines.append(
                f"  · {field.key}（{field.label}, {field.type}, {req}{options}）"
            )
    return "\n".join(lines)


def _warn_empty_copy_fields(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    warnings: List[str],
) -> None:
    for slot in slot_contexts:
        if slot.skipped or slot.image_type == "white_bg" or not slot.fields:
            continue
        slot_inputs = inputs_map.get(slot.image_type)
        if not isinstance(slot_inputs, dict):
            continue
        empty_labels: List[str] = []
        for field in slot.fields:
            if field.type not in ("text", "list"):
                continue
            if _field_is_empty(slot_inputs.get(field.key)):
                empty_labels.append(field.label or field.key)
        if empty_labels:
            warnings.append(
                f"「{slot.slot_label}」以下文案字段为空：{', '.join(empty_labels)}"
            )


def _incomplete_fill_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
) -> List[str]:
    """Return errors when marketing copy slots are missing or have empty text/list fields."""
    errors: List[str] = []
    for slot in slot_contexts:
        if slot.skipped or slot.image_type == "white_bg" or not slot.fields:
            continue
        slot_inputs = inputs_map.get(slot.image_type)
        if not isinstance(slot_inputs, dict):
            errors.append(f"「{slot.slot_label}」缺少模板文案输出，必须全部填写营销短文案")
            continue
        empty_labels: List[str] = []
        for field in slot.fields:
            if field.type not in ("text", "list"):
                continue
            if _field_is_empty(slot_inputs.get(field.key)):
                empty_labels.append(field.label or field.key)
        if empty_labels:
            errors.append(
                f"「{slot.slot_label}」以下营销文案字段为空，必须填满：{', '.join(empty_labels)}"
            )
    return errors


def _fill_is_incomplete(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
) -> bool:
    return bool(_incomplete_fill_errors(inputs_map, slot_contexts))


def _warn_missing_zh_hints(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    zh_hints_map: Dict[str, Dict[str, str]],
    language_code: str,
    warnings: List[str],
) -> None:
    if (language_code or "").strip().lower() == "zh":
        return
    for slot in slot_contexts:
        if slot.skipped:
            continue
        slot_inputs = inputs_map.get(slot.image_type)
        if not isinstance(slot_inputs, dict):
            continue
        slot_zh = zh_hints_map.get(slot.image_type) or {}
        for field in slot.fields:
            if not is_zh_hint_eligible_field(field):
                continue
            if _field_is_empty(slot_inputs.get(field.key)):
                continue
            if not normalize_template_field_value(slot_zh.get(field.key)):
                label = field.label or field.key
                warnings.append(
                    f"「{slot.slot_label}」字段「{label}」缺少中文对照，请重新填充或手动补充"
                )


def _build_system_message(marketplace_display_name: str, language_name: str) -> str:
    return (
        f"你是资深跨境电商 Amazon 商品图策划专家，专注{marketplace_display_name}主图与副图的 on-image 文案与信息架构。"
        f"图上文案必须使用{language_name}。"
        "必须为每个带 text/list 字段的槽输出完整营销短文案 JSON，禁止因缺创意编号而留空。"
        "只输出合法 JSON。"
    )


def _load_prompt() -> str:
    path = resolve_path(PROMPT_PATH)
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


@dataclass
class TemplateFormFillResult:
    inputs_map: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    zh_hints_map: Dict[str, Dict[str, str]] = field(default_factory=dict)
    bulk_text: str = ""
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


class TemplateFormFillTool:
    """Generate per-slot template_inputs from product info and creative plan."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._prompt_template = _load_prompt()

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

    def _build_slots_payload(self, slot_contexts: List[SlotFormContext]) -> List[dict]:
        slots: List[dict] = []
        for slot in slot_contexts:
            if slot.skipped:
                continue
            slots.append(
                {
                    "image_type": slot.image_type,
                    "slot_label": slot.slot_label,
                    "template_id": slot.template_id,
                    "fields": [
                        {
                            "key": f.key,
                            "label": f.label,
                            "type": f.type,
                            "required": f.required,
                            "options": list(f.options),
                            "on_image": bool(f.on_image),
                        }
                        for f in slot.fields
                    ],
                }
            )
        return slots

    def _build_user_content(
        self,
        request: ProductImageRequest,
        planning_result: CreativePlanningResult,
        slot_contexts: List[SlotFormContext],
    ) -> str:
        marketplace = get_marketplace(request.marketplace_site_id)
        context = {
            "marketplace": marketplace.to_dict(),
            "product_name": request.product_name,
            "selling_points": request.selling_points or "",
            "product_analysis": planning_result.product_analysis.to_dict(),
            "visual_identity_brief": planning_result.visual_identity_brief,
            "image_plan": [item.to_dict() for item in planning_result.image_plan],
            "slots": self._build_slots_payload(slot_contexts),
        }
        rules_block = _build_template_copy_rules(slot_contexts, request.generation_mode)
        return (
            f"{self._prompt_template}\n"
            f"{rules_block}\n"
            f"{json.dumps(context, ensure_ascii=False, indent=2)}"
        )

    def _merge_validated(
        self,
        raw_inputs: Dict[str, Any],
        slot_contexts: List[SlotFormContext],
        errors: List[str],
        warnings: List[str],
    ) -> Dict[str, Dict[str, Any]]:
        inputs_map: Dict[str, Dict[str, Any]] = {}
        slot_by_type = {s.image_type: s for s in slot_contexts if not s.skipped}

        for image_type, slot in slot_by_type.items():
            raw_slot = raw_inputs.get(image_type)
            if not isinstance(raw_slot, dict):
                warnings.append(f"「{slot.slot_label}」未在 LLM 输出中找到，已跳过")
                continue
            try:
                validated = validate_inputs(slot.fields, raw_slot, strict=False)
            except ValueError as exc:
                errors.append(f"{slot.slot_label}：{exc}")
                continue
            inputs_map[image_type] = validated

        return inputs_map

    def _call_llm(self, user_content: str, system_message: str, temperature: float = 0.5) -> dict:
        response = self.llm.chat(
            [
                Message(role="system", content=system_message),
                Message(role="user", content=user_content),
            ],
            temperature=temperature,
            max_tokens=8192,
        )
        return extract_json_object(response.content or "")

    def run(
        self,
        request: ProductImageRequest,
        planning_result: CreativePlanningResult,
        slot_contexts: List[SlotFormContext],
    ) -> TemplateFormFillResult:
        active_slots = [s for s in slot_contexts if not s.skipped]
        if not active_slots:
            return TemplateFormFillResult(warnings=["无可用模板槽位，跳过自动填充。"])

        errors: List[str] = []
        warnings: List[str] = []
        marketplace = get_marketplace(request.marketplace_site_id)
        system_message = _build_system_message(marketplace.display_name, marketplace.language_name)
        user_content = self._build_user_content(request, planning_result, slot_contexts)

        try:
            parsed = self._call_llm(user_content, system_message)
        except Exception as exc:
            logger.warning("Template form fill LLM failed: %s", exc)
            return TemplateFormFillResult(errors=[f"模板表单 AI 填充失败：{exc}"])

        raw_inputs = parsed.get("template_inputs") or {}
        if not isinstance(raw_inputs, dict):
            return TemplateFormFillResult(errors=["LLM 输出缺少 template_inputs 对象。"])

        inputs_map = self._merge_validated(raw_inputs, slot_contexts, errors, warnings)
        zh_hints_map = extract_zh_hints_map(
            parsed.get("template_inputs_zh"),
            slot_contexts,
            inputs_map,
        )
        _warn_empty_copy_fields(inputs_map, slot_contexts, warnings)
        _warn_missing_zh_hints(
            inputs_map,
            slot_contexts,
            zh_hints_map,
            marketplace.language_code,
            warnings,
        )

        incomplete_errors = _incomplete_fill_errors(inputs_map, slot_contexts)
        if incomplete_errors:
            for msg in incomplete_errors:
                if msg not in errors:
                    errors.append(msg)

        should_retry = bool(errors)
        if should_retry:
            retry_problems = list(errors)
            retry_content = (
                f"{user_content}\n\n"
                "上次输出不完整。CRITICAL：必须根据商品信息与创意规划，为每个带字段槽"
                "全部写出可印在图上的营销短文案；禁止因缺编号留空。请修正后重新输出完整 "
                "template_inputs 与 template_inputs_zh JSON：\n"
                + "\n".join(f"- {e}" for e in retry_problems)
            )
            try:
                parsed = self._call_llm(retry_content, system_message, temperature=0.3)
                raw_inputs = parsed.get("template_inputs") or {}
                if isinstance(raw_inputs, dict):
                    errors = []
                    warnings = []
                    inputs_map = self._merge_validated(
                        raw_inputs, slot_contexts, errors, warnings
                    )
                    zh_hints_map = extract_zh_hints_map(
                        parsed.get("template_inputs_zh"),
                        slot_contexts,
                        inputs_map,
                    )
                    _warn_empty_copy_fields(inputs_map, slot_contexts, warnings)
                    _warn_missing_zh_hints(
                        inputs_map,
                        slot_contexts,
                        zh_hints_map,
                        marketplace.language_code,
                        warnings,
                    )
                    incomplete_errors = _incomplete_fill_errors(inputs_map, slot_contexts)
                    if incomplete_errors:
                        for msg in incomplete_errors:
                            if msg not in errors:
                                errors.append(msg)
                else:
                    errors.append("重试输出缺少 template_inputs 对象。")
            except Exception as exc:
                logger.warning("Template form fill retry failed: %s", exc)
                warnings.append(f"重试填充失败：{exc}")

        bulk_text = build_bulk_form_text(slot_contexts, inputs_map)
        return TemplateFormFillResult(
            inputs_map=inputs_map,
            zh_hints_map=zh_hints_map,
            bulk_text=bulk_text,
            warnings=warnings,
            errors=errors,
        )

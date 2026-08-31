"""Auto-fill template form fields via LLM (Amazon on-image copy by marketplace)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.template.bulk_form_parser import (
    SlotFormContext,
    build_bulk_form_text,
)
from backend.app.domain.image_generation.template.copy_slots import build_copy_slots, slots_to_dicts
from backend.app.domain.image_generation.dto import CreativePlanningResult, ProductImageRequest
from backend.app.domain.image_generation.layout.layout_dsl_loader import get_layout_asset
from backend.app.domain.image_generation.layout.layout_regions import count_photo_panels
from backend.app.domain.image_generation.registry.mode_registry import label_for_image_type
from backend.app.domain.image_generation.template.dynamic_form import validate_inputs
from backend.app.domain.image_generation.utils.json_utils import extract_json_object
from backend.app.domain.image_generation.registry.marketplace_registry import get_marketplace
from backend.app.domain.image_generation.planning.product_analysis_tool import panel_unit_prefix
from backend.app.domain.image_generation.template.template_copy_hints import (
    extract_zh_hints_map,
    is_zh_hint_eligible_field,
    normalize_template_field_value,
)
from backend.app.domain.image_generation.template.template_copy_rules import (
    SCHEMA_KEY_INPUTS,
    SCHEMA_KEY_INPUTS_ZH,
    fill_hint_for,
    format_list_count_rules_block,
    incomplete_fill_errors,
    list_count_errors,
    missing_zh_errors,
)

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/template_form_fill.txt"


def _field_is_empty(value: Any) -> bool:
    if isinstance(value, list):
        return not any(str(v).strip() for v in value)
    return not str(value or "").strip()


def _build_template_copy_rules(
    slot_contexts: List[SlotFormContext],
    generation_mode: str | None = None,
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> str:
    lines = [
        "",
        "运行时模板文案规则（CRITICAL）：",
        f"唯一输出契约：顶层仅含 {SCHEMA_KEY_INPUTS}（目标站图上语言）与 "
        f"{SCHEMA_KEY_INPUTS_ZH}（运营中文对照）；禁止另起自由文案字段。",
        "必须全部写出可印在图上的营销短文案（利益点/规格信任/行动指令），利于转化。",
        "禁止填写拍摄角度/目标用户/光影指导等创意元数据；允许场景短标签、步骤句、材质 callout。",
        "有文案字段的槽位：每个 text/list 字段都必须有实质内容，不得留空；禁止因缺编号留空。",
        "创意描述若已有（文案N）/小景/细节/步骤编号则同序对齐；若无编号，仍须从商品事实与视觉身份自拟对应条数。",
        "有 copy_slots 时：文案N 对应 field_key（及 list 第 i 项），必须按 index 同序填写可上屏全文。",
        "fields 为空的槽位（如 white_bg）：无需填充。",
        "list 条数见下方「运行时 list 条数硬约束」；未单独列出的 list 默认 ≥2 项；"
        "有模板且 photo_panel≥2 时面板对齐 list 正好 N 项。",
        f"{SCHEMA_KEY_INPUTS_ZH}：slots 内每个 text/list/select 字段，凡 {SCHEMA_KEY_INPUTS} 非空，"
        "须有对应 field_key 的中文忠实对照。",
        "",
        "各槽位字段与填充要点：",
    ]
    for slot in slot_contexts:
        if slot.skipped:
            continue
        label = label_for_image_type(slot.image_type, generation_mode)
        fill_hint = fill_hint_for(slot.image_type)
        lines.append(f"- {slot.image_type}（{label}）template_id={slot.template_id}")
        lines.append(f"  填充要点：{fill_hint}")
        for field_def in slot.fields:
            req = "必填" if field_def.required else "建议填满"
            options = f", options={list(field_def.options)}" if field_def.options else ""
            lines.append(
                f"  · {field_def.key}（{field_def.label}, {field_def.type}, {req}{options}）"
            )
    lines.append(
        format_list_count_rules_block(
            slot_contexts, panel_counts_by_type=panel_counts_by_type
        )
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
        for field_def in slot.fields:
            if field_def.type not in ("text", "list"):
                continue
            if _field_is_empty(slot_inputs.get(field_def.key)):
                empty_labels.append(field_def.label or field_def.key)
        if empty_labels:
            warnings.append(
                f"「{slot.slot_label}」以下文案字段为空：{', '.join(empty_labels)}"
            )


def _incomplete_fill_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
) -> List[str]:
    """Return hard errors for empty marketing fields (compat wrapper)."""
    return incomplete_fill_errors(inputs_map, slot_contexts)


def _fill_is_incomplete(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
) -> bool:
    return bool(incomplete_fill_errors(inputs_map, slot_contexts))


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
        for field_def in slot.fields:
            if not is_zh_hint_eligible_field(field_def):
                continue
            if _field_is_empty(slot_inputs.get(field_def.key)):
                continue
            if not normalize_template_field_value(slot_zh.get(field_def.key)):
                label = field_def.label or field_def.key
                warnings.append(
                    f"「{slot.slot_label}」字段「{label}」缺少中文对照，请重新填充或手动补充"
                )


def _hard_validation_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> List[str]:
    """Empty fields + list-count violations block a successful fill."""
    errors = incomplete_fill_errors(inputs_map, slot_contexts)
    for msg in list_count_errors(
        inputs_map, slot_contexts, panel_counts_by_type=panel_counts_by_type
    ):
        if msg not in errors:
            errors.append(msg)
    return errors


def _retry_trigger_messages(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    zh_hints_map: Dict[str, Dict[str, str]],
    language_code: str,
    merge_errors: List[str],
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> List[str]:
    """Hard errors + missing bilingual captions (zh triggers retry, stays soft after)."""
    messages = list(merge_errors)
    for msg in _hard_validation_errors(
        inputs_map, slot_contexts, panel_counts_by_type=panel_counts_by_type
    ):
        if msg not in messages:
            messages.append(msg)
    for msg in missing_zh_errors(
        inputs_map, slot_contexts, zh_hints_map, language_code
    ):
        if msg not in messages:
            messages.append(msg)
    return messages


def _build_system_message(marketplace_display_name: str, language_name: str) -> str:
    return (
        f"你是资深跨境电商 Amazon 商品图策划专家，专注{marketplace_display_name}主图与副图的 on-image 文案与信息架构。"
        f"图上文案必须使用{language_name}。"
        f"必须输出合法 JSON，顶层仅含 {SCHEMA_KEY_INPUTS} 与 {SCHEMA_KEY_INPUTS_ZH}。"
        "必须为每个带 text/list 字段的槽输出完整营销短文案，禁止因缺创意编号而留空；"
        "list 条数必须满足运行时硬约束。"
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
            from backend.app.domain.shared.settings import load_settings

            self._settings = load_settings()
        return self._settings

    @property
    def llm(self) -> BaseLLM:
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    def _layout_rules_for_slot(
        self,
        request: ProductImageRequest,
        image_type: str,
    ) -> Optional[dict]:
        asset_id = str((request.selected_layout_assets_by_type or {}).get(image_type) or "").strip()
        if not asset_id:
            return None
        try:
            asset = get_layout_asset(
                asset_id,
                operator_id=(request.operator_id or "").strip() or None,
            )
            return asset.rules if isinstance(asset.rules, dict) else None
        except KeyError:
            return None

    def _build_slots_payload(
        self,
        request: ProductImageRequest,
        slot_contexts: List[SlotFormContext],
    ) -> List[dict]:
        slots: List[dict] = []
        for slot in slot_contexts:
            if slot.skipped:
                continue
            rules = self._layout_rules_for_slot(request, slot.image_type)
            copy_slots = build_copy_slots(
                slot.image_type,
                slot.fields,
                rules,
                panel_prefix=panel_unit_prefix(slot.image_type),
                photo_panel_count=count_photo_panels(rules) if rules else 0,
            )
            payload = {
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
            if copy_slots:
                payload["copy_slots"] = slots_to_dicts(copy_slots)
            slots.append(payload)
        return slots

    def _panel_counts_by_type(
        self,
        request: ProductImageRequest,
        slot_contexts: List[SlotFormContext],
    ) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for slot in slot_contexts:
            if slot.skipped:
                continue
            rules = self._layout_rules_for_slot(request, slot.image_type)
            n = count_photo_panels(rules) if rules else 0
            if n > 0:
                out[slot.image_type] = n
        return out

    def _build_user_content(
        self,
        request: ProductImageRequest,
        planning_result: CreativePlanningResult,
        slot_contexts: List[SlotFormContext],
    ) -> str:
        marketplace = get_marketplace(request.marketplace_site_id)
        panel_counts = self._panel_counts_by_type(request, slot_contexts)
        context = {
            "marketplace": marketplace.to_dict(),
            "product_name": request.product_name,
            "selling_points": request.selling_points or "",
            "product_analysis": planning_result.product_analysis.to_dict(),
            "visual_identity_brief": planning_result.visual_identity_brief,
            "image_plan": [item.to_dict() for item in planning_result.image_plan],
            "slots": self._build_slots_payload(request, slot_contexts),
        }
        rules_block = _build_template_copy_rules(
            slot_contexts,
            request.generation_mode,
            panel_counts_by_type=panel_counts,
        )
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

    def _apply_parsed(
        self,
        parsed: dict,
        slot_contexts: List[SlotFormContext],
        language_code: str,
        panel_counts_by_type: Optional[Dict[str, int]] = None,
    ) -> tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, str]], List[str], List[str]]:
        errors: List[str] = []
        warnings: List[str] = []
        raw_inputs = parsed.get(SCHEMA_KEY_INPUTS) or {}
        if not isinstance(raw_inputs, dict):
            return {}, {}, [f"LLM 输出缺少 {SCHEMA_KEY_INPUTS} 对象。"], []

        inputs_map = self._merge_validated(raw_inputs, slot_contexts, errors, warnings)
        zh_hints_map = extract_zh_hints_map(
            parsed.get(SCHEMA_KEY_INPUTS_ZH),
            slot_contexts,
            inputs_map,
        )
        _warn_empty_copy_fields(inputs_map, slot_contexts, warnings)
        _warn_missing_zh_hints(
            inputs_map,
            slot_contexts,
            zh_hints_map,
            language_code,
            warnings,
        )
        for msg in _hard_validation_errors(
            inputs_map, slot_contexts, panel_counts_by_type=panel_counts_by_type
        ):
            if msg not in errors:
                errors.append(msg)
        return inputs_map, zh_hints_map, errors, warnings

    def run(
        self,
        request: ProductImageRequest,
        planning_result: CreativePlanningResult,
        slot_contexts: List[SlotFormContext],
    ) -> TemplateFormFillResult:
        active_slots = [s for s in slot_contexts if not s.skipped]
        if not active_slots:
            return TemplateFormFillResult(warnings=["无可用模板槽位，跳过自动填充。"])

        marketplace = get_marketplace(request.marketplace_site_id)
        panel_counts = self._panel_counts_by_type(request, slot_contexts)
        system_message = _build_system_message(marketplace.display_name, marketplace.language_name)
        user_content = self._build_user_content(request, planning_result, slot_contexts)

        try:
            parsed = self._call_llm(user_content, system_message)
        except Exception as exc:
            logger.warning("Template form fill LLM failed: %s", exc)
            return TemplateFormFillResult(errors=[f"模板表单 AI 填充失败：{exc}"])

        inputs_map, zh_hints_map, errors, warnings = self._apply_parsed(
            parsed,
            slot_contexts,
            marketplace.language_code,
            panel_counts_by_type=panel_counts,
        )
        # Missing / non-object template_inputs is a hard fail with nothing to retry on.
        if errors and not inputs_map and not isinstance(parsed.get(SCHEMA_KEY_INPUTS), dict):
            return TemplateFormFillResult(errors=errors)

        retry_messages = _retry_trigger_messages(
            inputs_map,
            slot_contexts,
            zh_hints_map,
            marketplace.language_code,
            errors,
            panel_counts_by_type=panel_counts,
        )
        if retry_messages:
            retry_content = (
                f"{user_content}\n\n"
                "上次输出未通过校验。CRITICAL：必须根据商品信息与创意规划，为每个带字段槽"
                f"全部写出可印在图上的营销短文案；list 条数必须满足硬约束；须同时输出完整 "
                f"{SCHEMA_KEY_INPUTS} 与 {SCHEMA_KEY_INPUTS_ZH}；禁止因缺编号留空。"
                "请修正后重新输出合法 JSON：\n"
                + "\n".join(f"- {e}" for e in retry_messages)
            )
            try:
                parsed = self._call_llm(retry_content, system_message, temperature=0.3)
                inputs_map, zh_hints_map, errors, warnings = self._apply_parsed(
                    parsed,
                    slot_contexts,
                    marketplace.language_code,
                    panel_counts_by_type=panel_counts,
                )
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

"""On-image sales copy contract: schema keys, per-type list counts, validation.

Canonical LLM output for figure copy is::

    {
      "template_inputs": { "<image_type>": { "<field_key>": ... } },
      "template_inputs_zh": { "<image_type>": { "<field_key>": ... } }
    }

Visual direction stays in creative_planning; Prompt Agent must render
``template_inputs`` verbatim into ON-IMAGE TEXT.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from backend.app.domain.image_generation.template.bulk_form_parser import SlotFormContext
from backend.app.domain.image_generation.template.template_copy_hints import (
    is_zh_hint_eligible_field,
    normalize_template_field_value,
)

# Schema contract keys (LLM must output exactly these top-level objects).
SCHEMA_KEY_INPUTS = "template_inputs"
SCHEMA_KEY_INPUTS_ZH = "template_inputs_zh"

# Per (image_type, field_key) list length: (min_inclusive, max_inclusive).
# Exact counts use min == max. Generic list floor is 2 unless overridden.
ListBound = Tuple[int, int]

_DEFAULT_LIST_BOUND: ListBound = (2, 8)

# List fields that map 1:1 onto photo panels when a layout template is present.
_PANEL_ALIGNED_LIST_FIELDS: Dict[str, frozenset] = {
    "product_purpose": frozenset({"use_cases"}),
    "product_material": frozenset({"craft_details"}),
    "operation_steps": frozenset({"operation_steps"}),
    "aplus_operation_steps": frozenset({"steps"}),
    "usage_scenario": frozenset({"scene_labels"}),
    "product_scene": frozenset({"emotional_selling_points"}),
    "aplus_usage_scene": frozenset({"scene_highlights"}),
    "aplus_selling_points": frozenset({"selling_points"}),
    "aplus_product_details": frozenset({"detail_points"}),
    "aplus_brand_story": frozenset({"story_points"}),
    "features_attributes": frozenset({"feature_points"}),
    "aplus_advantage_comparison": frozenset({"our_advantages", "competitor_weaknesses"}),
}

_LIST_COUNT_RULES: Dict[str, Dict[str, ListBound]] = {
    "product_dimensions": {
        "dimension_labels": (2, 4),
    },
    "usage_scenario": {
        "scene_labels": (2, 6),
    },
    "features_attributes": {
        "feature_points": (2, 6),
        "attribute_specs": (2, 6),
    },
    "product_material": {
        "craft_details": (4, 4),
    },
    "operation_steps": {
        "operation_steps": (3, 3),
    },
    "product_purpose": {
        "use_cases": (4, 4),
    },
    "product_scene": {
        "emotional_selling_points": (2, 6),
    },
    "aplus_brand_story": {
        "story_points": (2, 6),
    },
    "aplus_selling_points": {
        "selling_points": (3, 5),
    },
    "aplus_product_details": {
        "detail_points": (3, 8),
    },
    "aplus_advantage_comparison": {
        "our_advantages": (2, 6),
        "competitor_weaknesses": (2, 6),
    },
    "aplus_usage_scene": {
        "scene_highlights": (2, 6),
    },
    "aplus_operation_steps": {
        "steps": (3, 3),
    },
}

# Human-readable fill duties injected into the LLM prompt (sales role, not photography).
_TEMPLATE_COPY_FILL_HINTS: Dict[str, str] = {
    "white_bg": "无需填充（无图上文案字段）；输出可省略或给空对象",
    "product_dimensions": (
        "必须全部填满：尺寸标注 list（2–4 项，每项须带轴向前缀如 Height/Width/直径/高度 "
        "+ 数值 + 单位）、单位；勿填参照物或营销 headline"
    ),
    "usage_scenario": (
        "必须全部填满：主标题 + 场景卖点短标签 list（无模板≥2 项；有模板且 photo_panel≥2 时正好 N 项）；"
        "勿填拍摄角度/长段场景描写/用户动作剧本"
    ),
    "features_attributes": (
        "必须全部填满：主标题 + 功能点 list + 属性参数 list"
        "（无模板各≥2 项；有模板且 photo_panel≥2 时 feature_points 正好 N 项）"
    ),
    "product_material": (
        "必须全部填满：材质名称、纹理焦点、craft_details、底部总结。"
        "craft_details：无模板正好 4 项；有模板且 photo_panel≥2 时正好 N 项。"
        "有「细节1–N」则同序对齐；无编号则自拟对应条数互异短标签；禁止因缺编号留空"
    ),
    "operation_steps": (
        "必须全部填满：步骤标题 + 操作步骤 list + 注意事项。"
        "operation_steps：无模板正好 3 项；有模板且 photo_panel≥2 时正好 N 项。"
        "有步骤编号则对齐；否则自拟对应条数含部位/方向的指令短句；禁止因缺编号留空"
    ),
    "product_purpose": (
        "必须全部填满：主标题 + 副标题 + use_cases 上屏短利益标签。"
        "use_cases：无模板正好 4 项；有模板且 photo_panel≥2 时正好 N 项。"
        "有「小景1–N」则同序对齐；无编号则自拟对应条数；禁止因缺编号留空，禁止粘贴整段创意描述"
    ),
    "product_scene": (
        "必须全部填满：主标题 + 情感卖点 list"
        "（无模板≥2 项；有模板且 photo_panel≥2 时正好 N 项）；勿填长段场景/人物氛围元数据"
    ),
    "aplus_brand_story": (
        "必须全部填满：主标题、品牌标语、品牌故事要点 list"
        "（无模板≥2 项；有模板且 photo_panel≥2 时正好 N 项）"
    ),
    "aplus_selling_points": (
        "必须全部填满：主标题 + 核心卖点 list + 副标题。"
        "selling_points：无模板 3–5 项；有模板且 photo_panel≥2 时正好 N 项"
    ),
    "aplus_product_details": (
        "必须全部填满：细节标题 + 工艺/材质/部件 list。"
        "detail_points：无模板≥3 项；有模板且 photo_panel≥2 时正好 N 项"
    ),
    "aplus_advantage_comparison": (
        "必须全部填满：对比标题 + 本品优势 list + 竞品劣势 list。"
        "无模板各≥2 项；有模板且 photo_panel≥2 时两列各正好 N 项"
    ),
    "aplus_usage_scene": (
        "必须全部填满：主标题 + 场景亮点 list"
        "（无模板≥2 项短卖点；有模板且 photo_panel≥2 时正好 N 项）；勿填长段场景描写"
    ),
    "aplus_operation_steps": (
        "必须全部填满：主标题 + 操作步骤 list + 注意事项。"
        "steps：无模板正好 3 项；有模板且 photo_panel≥2 时正好 N 项。"
        "有编号则对齐，无编号则自拟；禁止因缺编号留空"
    ),
}


@dataclass(frozen=True)
class ListCountRule:
    image_type: str
    field_key: str
    min_items: int
    max_items: int

    def describe(self) -> str:
        if self.min_items == self.max_items:
            return f"正好 {self.min_items} 项"
        return f"{self.min_items}–{self.max_items} 项"


def is_panel_aligned_list_field(image_type: str, field_key: str) -> bool:
    """True when this list field should follow photo_panel_count under a layout template."""
    keyed = _PANEL_ALIGNED_LIST_FIELDS.get(str(image_type or "").strip()) or frozenset()
    return str(field_key or "").strip() in keyed


def fill_hint_for(image_type: str) -> str:
    return _TEMPLATE_COPY_FILL_HINTS.get(image_type, "必须全部填满所有 text/list 字段")


def list_bound_for(
    image_type: str,
    field_key: str,
    photo_panel_count: int = 0,
) -> ListBound:
    n = max(0, int(photo_panel_count or 0))
    if n >= 2 and is_panel_aligned_list_field(image_type, field_key):
        return (n, n)
    typed = _LIST_COUNT_RULES.get(image_type) or {}
    if field_key in typed:
        return typed[field_key]
    return _DEFAULT_LIST_BOUND


def iter_list_count_rules(
    image_type: str,
    field_keys: Optional[List[str]] = None,
    photo_panel_count: int = 0,
) -> List[ListCountRule]:
    typed = _LIST_COUNT_RULES.get(image_type) or {}
    keys = field_keys if field_keys is not None else list(typed.keys())
    rules: List[ListCountRule] = []
    for key in keys:
        if key not in typed and field_keys is None:
            continue
        lo, hi = list_bound_for(image_type, key, photo_panel_count=photo_panel_count)
        rules.append(ListCountRule(image_type, key, lo, hi))
    return rules


def _field_is_empty(value: Any) -> bool:
    if isinstance(value, list):
        return not any(str(v).strip() for v in value)
    return not str(value or "").strip()


def _list_item_count(value: Any) -> int:
    if isinstance(value, list):
        return sum(1 for v in value if str(v).strip())
    text = str(value or "").strip()
    if not text:
        return 0
    return len([p for p in text.replace("，", ",").split(",") if p.strip()])


def incomplete_fill_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
) -> List[str]:
    """Empty text/list fields on marketing slots (excludes white_bg / empty-field slots)."""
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


def list_count_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> List[str]:
    """Validate list lengths against per-type rules; skip empty fields (handled elsewhere)."""
    counts = {str(k): int(v or 0) for k, v in (panel_counts_by_type or {}).items()}
    errors: List[str] = []
    for slot in slot_contexts:
        if slot.skipped or slot.image_type == "white_bg" or not slot.fields:
            continue
        slot_inputs = inputs_map.get(slot.image_type)
        if not isinstance(slot_inputs, dict):
            continue
        panel_n = counts.get(slot.image_type, 0)
        for field in slot.fields:
            if field.type != "list":
                continue
            raw = slot_inputs.get(field.key)
            if _field_is_empty(raw):
                continue
            count = _list_item_count(raw)
            lo, hi = list_bound_for(
                slot.image_type, field.key, photo_panel_count=panel_n
            )
            if count < lo or count > hi:
                rule = ListCountRule(slot.image_type, field.key, lo, hi)
                label = field.label or field.key
                errors.append(
                    f"「{slot.slot_label}」字段「{label}」须{rule.describe()}，当前 {count} 项"
                )
    return errors


def missing_zh_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    zh_hints_map: Dict[str, Dict[str, str]],
    language_code: str,
) -> List[str]:
    """Non-zh marketplaces require template_inputs_zh for every non-empty copy field."""
    if (language_code or "").strip().lower() == "zh":
        return []
    errors: List[str] = []
    for slot in slot_contexts:
        if slot.skipped:
            continue
        slot_inputs = inputs_map.get(slot.image_type)
        if not isinstance(slot_inputs, dict):
            continue
        slot_zh = zh_hints_map.get(slot.image_type) or {}
        missing: List[str] = []
        for field in slot.fields:
            if not is_zh_hint_eligible_field(field):
                continue
            if _field_is_empty(slot_inputs.get(field.key)):
                continue
            if not normalize_template_field_value(slot_zh.get(field.key)):
                missing.append(field.label or field.key)
        if missing:
            errors.append(
                f"「{slot.slot_label}」缺少中文对照（template_inputs_zh）：{', '.join(missing)}"
            )
    return errors


def collect_fill_validation_errors(
    inputs_map: Dict[str, Dict[str, Any]],
    slot_contexts: List[SlotFormContext],
    zh_hints_map: Dict[str, Dict[str, str]],
    language_code: str,
    *,
    require_zh: bool = True,
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> List[str]:
    """All hard validation errors that should trigger one LLM retry."""
    errors = incomplete_fill_errors(inputs_map, slot_contexts)
    errors.extend(
        list_count_errors(
            inputs_map, slot_contexts, panel_counts_by_type=panel_counts_by_type
        )
    )
    if require_zh:
        errors.extend(
            missing_zh_errors(inputs_map, slot_contexts, zh_hints_map, language_code)
        )
    return errors


def format_list_count_rules_block(
    slot_contexts: List[SlotFormContext],
    panel_counts_by_type: Optional[Dict[str, int]] = None,
) -> str:
    """Runtime injection: exact/min–max list counts for active slots."""
    counts = {str(k): int(v or 0) for k, v in (panel_counts_by_type or {}).items()}
    lines = ["", "运行时 list 条数硬约束（CRITICAL，校验失败会重试）："]
    any_rule = False
    for slot in slot_contexts:
        if slot.skipped or not slot.fields:
            continue
        list_keys = [f.key for f in slot.fields if f.type == "list"]
        if not list_keys:
            continue
        panel_n = counts.get(slot.image_type, 0)
        parts: List[str] = []
        for key in list_keys:
            lo, hi = list_bound_for(slot.image_type, key, photo_panel_count=panel_n)
            rule = ListCountRule(slot.image_type, key, lo, hi)
            parts.append(f"{key} {rule.describe()}")
        lines.append(f"- {slot.image_type}：{'; '.join(parts)}")
        any_rule = True
    if not any_rule:
        return ""
    return "\n".join(lines)

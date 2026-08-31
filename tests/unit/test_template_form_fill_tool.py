"""Unit tests for TemplateFormFillTool."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.template.bulk_form_parser import SlotFormContext, build_slot_form_contexts
from backend.app.domain.image_generation.dto import (
    CreativePlanningResult,
    DEFAULT_IMAGE_TYPES,
    ImagePlanItem,
    ProductAnalysis,
    ProductImageRequest,
)
from backend.app.domain.image_generation.template.template_form_fill_tool import (
    TemplateFormFillTool,
    _build_template_copy_rules,
    _fill_is_incomplete,
    _incomplete_fill_errors,
    _warn_empty_copy_fields,
    _warn_missing_zh_hints,
)
from backend.app.domain.image_generation.template.template_copy_rules import (
    SCHEMA_KEY_INPUTS,
    SCHEMA_KEY_INPUTS_ZH,
    list_bound_for,
    list_count_errors,
    missing_zh_errors,
)
from backend.app.domain.image_generation.template.template_loader import get_default_template_id, get_template


def _slot_for_image_type(image_type: str, generation_mode: str | None = None) -> SlotFormContext:
    template_id = get_default_template_id(image_type, generation_mode)
    assert template_id, f"no default template for {image_type}"
    template = get_template(template_id)
    return SlotFormContext(
        image_type=image_type,
        slot_label=template.display_name,
        template_id=template.template_id,
        fields=list(template.fields),
    )


def _all_eight_slots() -> list[SlotFormContext]:
    return [_slot_for_image_type(image_type) for image_type in DEFAULT_IMAGE_TYPES]


def _white_bg_fill() -> dict[str, str]:
    return {}


def _non_white_bg_fill(image_type: str) -> dict:
    fills: dict[str, dict] = {
        "product_dimensions": {
            "dimension_labels": ["Height 8 in", "Diameter 3 in", "Capacity 16 oz"],
            "unit": "inches",
        },
        "usage_scenario": {
            "headline": "Ready for Every Moment",
            "scene_labels": ["Commute sip", "Desk sidekick"],
        },
        "features_attributes": {
            "headline": "Built for Daily Performance",
            "feature_points": ["Leak-proof lid", "12-hour heat retention"],
            "attribute_specs": ["316 stainless steel", "BPA-free lid"],
        },
        "product_material": {
            "material_name": "316 Stainless Steel",
            "texture_focus": "Brushed matte finish",
            "craft_details": [
                "Brushed sidewall grain",
                "Precision weld seam",
                "Lid seal ring silicone",
                "Matte powder-coat base",
            ],
            "summary_text": "Premium materials for lasting durability",
        },
        "operation_steps": {
            "steps_title": "How to Use",
            "operation_steps": [
                "Twist the lid counterclockwise until it clicks open",
                "Pour your drink into the bottle to the fill line",
                "Twist the lid clockwise until fully sealed",
            ],
            "usage_note": "Hand wash recommended; do not microwave",
        },
        "product_purpose": {
            "headline": "Perfect For Every Moment",
            "subheadline": "One mug, many ways to stay fueled",
            "use_cases": ["Office desk", "Morning commute", "Gym bag", "Weekend travel"],
        },
        "product_scene": {
            "headline": "Morning Made Better",
            "emotional_selling_points": ["Start your day right", "Comfort in every sip"],
        },
    }
    return fills[image_type]


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.llm = MagicMock()
    return settings


@pytest.fixture
def planning_result() -> CreativePlanningResult:
    return CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="Travel Mug",
            material="Stainless Steel",
            benefit="Heat Retention",
        ),
        personas=["commuter"],
        scenes=["office"],
        image_plan=[
            ImagePlanItem(
                image_type=image_type,
                persona="commuter",
                scene="office",
                description=f"Creative direction for {image_type}",
            )
            for image_type in DEFAULT_IMAGE_TYPES
        ],
        visual_identity_brief="Matte black mug",
        default_template_bindings={
            image_type: get_default_template_id(image_type) or ""
            for image_type in DEFAULT_IMAGE_TYPES
        },
    )


@pytest.fixture
def product_request() -> ProductImageRequest:
    return ProductImageRequest(
        product_name="Insulated Travel Mug",
        selling_points="12h heat retention",
        product_images=[],
        style_reference_images=[],
    )


class TestTemplateFormFillTool:
    def test_dashboard_slot_contexts_include_all_eight_template_fields(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        bindings = {
            image_type: get_default_template_id(image_type) or ""
            for image_type in DEFAULT_IMAGE_TYPES
        }
        slot_contexts = build_slot_form_contexts(bindings, {})
        active = [slot for slot in slot_contexts if not slot.skipped]

        assert len(active) == len(DEFAULT_IMAGE_TYPES)

        template_inputs = {"white_bg": _white_bg_fill()}
        for image_type in DEFAULT_IMAGE_TYPES:
            if image_type != "white_bg":
                template_inputs[image_type] = _non_white_bg_fill(image_type)

        fill_json = json.dumps({"template_inputs": template_inputs})
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(product_request, planning_result, slot_contexts)

        assert not result.errors
        assert set(result.inputs_map.keys()) == set(DEFAULT_IMAGE_TYPES)
        white_bg_slot = next(s for s in active if s.image_type == "white_bg")
        assert set(result.inputs_map["white_bg"].keys()) == {f.key for f in white_bg_slot.fields}

    def test_build_user_content_includes_runtime_copy_rules(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        tool = TemplateFormFillTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            product_request,
            planning_result,
            _all_eight_slots(),
        )

        assert "运行时模板文案规则" in content
        assert "唯一输出契约" in content
        assert SCHEMA_KEY_INPUTS in content
        assert "运行时 list 条数硬约束" in content
        assert "white_bg（白底图）" in content
        assert "无需填充" in content
        assert "shooting_angle（拍摄角度" not in content
        assert "features_attributes（产品功能和属性）" in content
        assert "feature_points（功能点" in content

    def test_build_template_copy_rules_lists_all_field_keys(self) -> None:
        rules = _build_template_copy_rules(_all_eight_slots())

        assert "product_scene（产品场景）" in rules
        assert "emotional_selling_points（情感卖点" in rules
        assert "无需填充（无图上文案字段）" in rules

    def test_run_white_bg_has_no_copy_fields(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        fill_json = json.dumps({"template_inputs": {"white_bg": {}}})
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        slot = _slot_for_image_type("white_bg")
        result = tool.run(product_request, planning_result, [slot])

        assert not result.errors
        assert slot.fields == []
        assert result.inputs_map["white_bg"] == {}

    def test_run_fills_all_seven_non_white_bg_types(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        template_inputs = {
            image_type: _non_white_bg_fill(image_type)
            for image_type in DEFAULT_IMAGE_TYPES
            if image_type != "white_bg"
        }
        fill_json = json.dumps({"template_inputs": template_inputs})
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        non_white_slots = [
            slot for slot in _all_eight_slots() if slot.image_type != "white_bg"
        ]
        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(product_request, planning_result, non_white_slots)

        assert not result.errors
        for slot in non_white_slots:
            slot_inputs = result.inputs_map[slot.image_type]
            for field in slot.fields:
                value = slot_inputs.get(field.key)
                if field.type == "list":
                    assert isinstance(value, list) and len(value) >= 2, field.key
                else:
                    assert str(value or "").strip(), field.key

    def test_run_parses_template_inputs_zh_for_usage_scenario_marketing_fields(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        usage = _non_white_bg_fill("usage_scenario")
        fill_json = json.dumps(
            {
                "template_inputs": {"usage_scenario": usage},
                "template_inputs_zh": {
                    "usage_scenario": {
                        "headline": "随时随地正合适",
                        "scene_labels": "通勤畅饮，桌边拍档",
                    }
                },
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("usage_scenario")],
        )

        assert not result.errors
        assert result.zh_hints_map["usage_scenario"]["headline"] == "随时随地正合适"
        assert "scene_labels" in result.zh_hints_map["usage_scenario"]

    def test_run_parses_template_inputs_zh_for_product_dimensions_unit(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        dims = _non_white_bg_fill("product_dimensions")
        fill_json = json.dumps(
            {
                "template_inputs": {"product_dimensions": dims},
                "template_inputs_zh": {
                    "product_dimensions": {
                        "dimension_labels": "高度8英寸，直径3英寸",
                        "unit": "英寸",
                    }
                },
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("product_dimensions")],
        )

        assert not result.errors
        assert result.zh_hints_map["product_dimensions"]["unit"] == "英寸"
        assert "reference_object" not in result.zh_hints_map["product_dimensions"]

    def test_run_parses_template_inputs_zh_for_extended_labels(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        fill_json = json.dumps(
            {
                "template_inputs": {
                    "features_attributes": _non_white_bg_fill("features_attributes"),
                },
                "template_inputs_zh": {
                    "features_attributes": {
                        "headline": "为日常表现而生",
                        "feature_points": "防漏杯盖，12小时保温",
                        "attribute_specs": "316不锈钢，不含BPA杯盖",
                        "brand_message": "ignored",
                    }
                },
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("features_attributes")],
        )

        assert not result.errors
        assert result.zh_hints_map["features_attributes"]["headline"] == "为日常表现而生"
        assert "feature_points" in result.zh_hints_map["features_attributes"]
        assert "brand_message" not in result.zh_hints_map.get("features_attributes", {})

    def test_run_parses_template_inputs_zh_for_aplus_selling_points(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        fill_json = json.dumps(
            {
                "template_inputs": {
                    "aplus_selling_points": {
                        "headline": "Built for Daily Performance",
                        "subheadline": "Stay hot all day",
                        "selling_points": [
                            "Leak-proof lid",
                            "12-hour heat retention",
                            "Easy-clean design",
                        ],
                    }
                },
                "template_inputs_zh": {
                    "aplus_selling_points": {
                        "headline": "为日常表现而生",
                        "subheadline": "全天保温",
                        "selling_points": "防漏杯盖，12小时保温，易清洁设计",
                    }
                },
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("aplus_selling_points", "aplus")],
        )

        assert not result.errors
        assert result.zh_hints_map["aplus_selling_points"]["headline"] == "为日常表现而生"
        assert result.zh_hints_map["aplus_selling_points"]["subheadline"] == "全天保温"
        assert "selling_points" in result.zh_hints_map["aplus_selling_points"]

    def test_warn_missing_zh_hints_for_foreign_marketplace(self) -> None:
        slot = _slot_for_image_type("aplus_selling_points", "aplus")
        inputs_map = {
            "aplus_selling_points": {
                "headline": "Built for Daily Performance",
                "subheadline": "Stay hot all day",
                "selling_points": ["Leak-proof lid", "12-hour heat retention"],
            }
        }
        warnings: list[str] = []
        _warn_missing_zh_hints(
            inputs_map,
            [slot],
            {"aplus_selling_points": {"headline": "为日常表现而生"}},
            "en",
            warnings,
        )

        assert any("副标题" in w for w in warnings)
        assert any("核心卖点" in w for w in warnings)
        assert not any("主标题" in w for w in warnings)

    def test_warn_missing_zh_hints_skips_chinese_marketplace(self) -> None:
        slot = _slot_for_image_type("features_attributes")
        inputs_map = {
            "features_attributes": {
                "headline": "标题",
                "feature_points": ["A", "B"],
                "attribute_specs": ["C", "D"],
            }
        }
        warnings: list[str] = []
        _warn_missing_zh_hints(inputs_map, [slot], {}, "zh", warnings)

        assert warnings == []

    def test_run_warns_when_template_inputs_zh_missing(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        fill_json = json.dumps(
            {
                "template_inputs": {
                    "aplus_selling_points": {
                        "headline": "Built for Daily Performance",
                        "subheadline": "Stay hot all day",
                        "selling_points": [
                            "Leak-proof lid",
                            "12-hour heat retention",
                            "Easy-clean design",
                        ],
                    }
                }
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("aplus_selling_points", "aplus")],
        )

        assert not result.errors
        assert any("缺少中文对照" in w for w in result.warnings)

    def test_warn_empty_copy_fields_for_non_white_bg(self) -> None:
        slot = _slot_for_image_type("product_purpose")
        inputs_map = {
            "product_purpose": {
                "headline": "Perfect For Every Moment",
                "subheadline": "",
                "use_cases": ["Office desk", "Morning commute", "Gym bag"],
            }
        }
        warnings: list[str] = []
        _warn_empty_copy_fields(inputs_map, [slot], warnings)

        assert warnings
        assert "副标题" in warnings[0]
        assert _fill_is_incomplete(inputs_map, [slot])
        assert any("副标题" in e for e in _incomplete_fill_errors(inputs_map, [slot]))

    def test_build_rules_require_marketing_fill_even_without_numbers(self) -> None:
        rules = _build_template_copy_rules(_all_eight_slots())
        assert "必须全部写出" in rules
        assert "禁止因缺编号留空" in rules
        assert "自拟对应条数" in rules
        assert "唯一输出契约" in rules
        assert "运行时 list 条数硬约束" in rules
        assert "craft_details 正好 4 项" in rules or "craft_details" in rules

    def test_list_count_errors_for_craft_details(self) -> None:
        slot = _slot_for_image_type("product_material")
        inputs_map = {
            "product_material": {
                "material_name": "316 Stainless Steel",
                "texture_focus": "Brushed matte",
                "craft_details": ["A", "B"],
                "summary_text": "Durable build",
            }
        }
        errors = list_count_errors(inputs_map, [slot])
        assert errors
        assert any("正好 4 项" in e for e in errors)
        assert list_bound_for("product_material", "craft_details") == (4, 4)

    def test_run_retries_when_list_count_invalid(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        incomplete = {
            "template_inputs": {
                "product_material": {
                    "material_name": "316 Stainless Steel",
                    "texture_focus": "Brushed matte finish",
                    "craft_details": ["Sidewall grain", "Weld seam"],
                    "summary_text": "Premium materials for lasting durability",
                }
            },
            "template_inputs_zh": {
                "product_material": {
                    "material_name": "316不锈钢",
                    "texture_focus": "拉丝哑光",
                    "craft_details": "侧壁纹理，焊接缝",
                    "summary_text": "经久耐用",
                }
            },
        }
        complete = {
            "template_inputs": {
                "product_material": _non_white_bg_fill("product_material"),
            },
            "template_inputs_zh": {
                "product_material": {
                    "material_name": "316不锈钢",
                    "texture_focus": "拉丝哑光表面",
                    "craft_details": "侧壁拉丝，精密焊缝，硅胶盖封，粉末涂层底座",
                    "summary_text": "优质材料经久耐用",
                }
            },
        }
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content=json.dumps(incomplete), model="test-llm"),
            ChatResponse(content=json.dumps(complete), model="test-llm"),
        ]

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("product_material")],
        )

        assert mock_llm.chat.call_count == 2
        assert not result.errors
        assert len(result.inputs_map["product_material"]["craft_details"]) == 4
        retry_user = mock_llm.chat.call_args_list[1].args[0][1].content
        assert "正好 4 项" in retry_user or "须正好 4 项" in retry_user
        assert SCHEMA_KEY_INPUTS_ZH in retry_user

    def test_missing_zh_triggers_retry_but_stays_warning(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        payload = {
            "template_inputs": {
                "usage_scenario": _non_white_bg_fill("usage_scenario"),
            }
        }
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(payload), model="test-llm"
        )

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("usage_scenario")],
        )

        assert mock_llm.chat.call_count == 2
        assert not result.errors
        assert any("缺少中文对照" in w for w in result.warnings)
        zh_retry_msgs = missing_zh_errors(
            result.inputs_map,
            [_slot_for_image_type("usage_scenario")],
            result.zh_hints_map,
            "en",
        )
        assert zh_retry_msgs

    def test_prompt_requires_marketing_and_no_empty_for_missing_numbers(self) -> None:
        from pathlib import Path

        prompt = Path("config/prompts/template_form_fill.txt").read_text(encoding="utf-8")
        assert "禁止因缺编号" in prompt or "禁止因为创意描述缺少" in prompt
        assert "必须填满" in prompt or "必须全部" in prompt
        assert "利于转化" in prompt
        assert "唯一输出契约" in prompt
        assert SCHEMA_KEY_INPUTS in prompt
        assert SCHEMA_KEY_INPUTS_ZH in prompt
        assert "正例" in prompt
        assert "反例" in prompt

    def test_run_retries_when_empty_template_inputs(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        complete = {
            "template_inputs": {
                "features_attributes": _non_white_bg_fill("features_attributes"),
            },
            "template_inputs_zh": {
                "features_attributes": {
                    "headline": "专为每日表现打造",
                    "feature_points": "防漏杯盖、12小时保温",
                    "attribute_specs": "316不锈钢、BPA-free杯盖",
                }
            },
        }
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content='{"template_inputs": {}}', model="test-llm"),
            ChatResponse(content=json.dumps(complete), model="test-llm"),
        ]

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("features_attributes")],
        )

        assert mock_llm.chat.call_count == 2
        assert not result.errors
        assert result.inputs_map["features_attributes"]["headline"] == "Built for Daily Performance"
        assert "禁止因缺编号留空" in mock_llm.chat.call_args_list[1].args[0][1].content

    def test_run_reports_incomplete_after_failed_retry(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        incomplete = json.dumps(
            {
                "template_inputs": {
                    "features_attributes": {
                        "headline": "Only Headline",
                    }
                }
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=incomplete, model="test-llm")

        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            product_request,
            planning_result,
            [_slot_for_image_type("features_attributes")],
        )

        assert mock_llm.chat.call_count == 2
        assert result.errors
        assert any("功能点" in e or "属性参数" in e or "营销文案" in e for e in result.errors)
        assert result.inputs_map["features_attributes"]["headline"] == "Only Headline"

    def test_uses_llm_factory_when_llm_not_injected(self, mock_settings) -> None:
        with patch(
            "backend.app.domain.image_generation.template.template_form_fill_tool.LLMFactory.create"
        ) as mock_create:
            mock_llm = MagicMock()
            mock_llm.chat.return_value = ChatResponse(
                content='{"template_inputs": {}}',
                model="factory-llm",
            )
            mock_create.return_value = mock_llm

            tool = TemplateFormFillTool(settings=mock_settings)
            _ = tool.llm

            mock_create.assert_called_once_with(mock_settings)

    def test_skips_when_no_active_slots(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
        product_request: ProductImageRequest,
    ) -> None:
        skipped = SlotFormContext(
            image_type="product_scene",
            slot_label="单人",
            template_id="",
            skipped=True,
        )
        mock_llm = MagicMock()
        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(product_request, planning_result, [skipped])

        assert not result.inputs_map
        assert any("跳过" in w for w in result.warnings)
        mock_llm.chat.assert_not_called()

    def test_run_includes_marketplace_in_llm_payload(
        self,
        mock_settings,
        planning_result: CreativePlanningResult,
    ) -> None:
        fill_json = json.dumps(
            {
                "template_inputs": {
                    "features_attributes": {
                        "headline": "Gebaut für den Alltag",
                        "feature_points": ["Auslaufsicherer Deckel", "12 Stunden warm"],
                        "attribute_specs": ["316 Edelstahl", "BPA-frei"],
                    }
                },
                "template_inputs_zh": {
                    "features_attributes": {
                        "headline": "为日常而生",
                        "feature_points": "防漏杯盖，12小时保温",
                        "attribute_specs": "316不锈钢，不含BPA",
                    }
                },
            }
        )
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=fill_json, model="test-llm")

        request = ProductImageRequest(
            product_name="Insulated Travel Mug",
            selling_points="12h heat retention",
            marketplace_site_id="amazon_de",
        )
        tool = TemplateFormFillTool(settings=mock_settings, llm=mock_llm)
        result = tool.run(
            request,
            planning_result,
            [_slot_for_image_type("features_attributes")],
        )

        assert not result.errors
        assert result.inputs_map["features_attributes"]["headline"] == "Gebaut für den Alltag"

        call_args = mock_llm.chat.call_args_list[0][0][0]
        system_message = call_args[0].content
        user_message = call_args[1].content
        assert "亚马逊德国站" in system_message
        assert "德语" in system_message
        assert '"site_id": "amazon_de"' in user_message
        assert '"on_image_copy_language": "German"' in user_message
        assert "运行时模板文案规则" in user_message
        assert "运行时 list 条数硬约束" in user_message

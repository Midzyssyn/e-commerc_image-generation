"""Unit tests for product_analysis_tool."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.app.domain.image_generation.dto import ImagePlanItem, ProductInfo, StyleProfile
from backend.app.domain.image_generation.planning.product_analysis_tool import (
    ProductAnalysisTool,
    _IMAGE_TYPE_CREATIVE_FOCUS,
    _build_image_type_rules,
    _parse_repair_description_payload,
    description_has_panel_markers,
    panel_unit_prefix,
)


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = None
    return settings


class TestProductAnalysisToolUserContent:
    def test_build_user_content_without_style_profile(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            ProductInfo(
                product_name="Cup",
                product_images=["/tmp/a.jpg"],
                selling_points="Cup\n12h heat retention",
            ),
            visual_notes="红色杯身",
        )
        assert "商品名称: Cup" in content
        assert "商品信息: Cup" in content
        assert "12h heat retention" in content
        assert "红色杯身" in content
        assert '"style_ids"' not in content

    def test_build_user_content_includes_style_profile(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        profile = StyleProfile(
            style_ids=["amazon"],
            display_names=["亚马逊电商风"],
            lighting="bright studio",
            mood="professional",
        )
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            style_profile=profile,
        )
        assert "品牌氛围配置" in content
        assert '"style_ids"' in content
        assert "bright studio" in content
        assert "professional" in content

    def test_build_user_content_includes_upload_brand_profile_without_style_ids(
        self, mock_settings
    ) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        profile = StyleProfile(
            lighting="soft studio key light",
            color_palette="C1 background #FFFFFF; LOCK: text/UI only",
            typography="bold condensed sans-serif titles",
            palette_hex=["#FFFFFF", "#111827", "#2563EB", "#111827", "#2563EB", "#FFFFFF"],
        )
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            style_profile=profile,
        )
        assert "品牌氛围配置" in content
        assert "bold condensed sans-serif" in content
        assert "#FFFFFF" in content

    def test_build_user_content_includes_layout_reference_brief(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            layout_reference_brief="Four panel grid with centered product.",
        )
        assert "排版参考描述" in content
        assert "Four panel grid" in content

    def test_build_user_content_includes_layout_reference_by_type(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            layout_reference_by_type={
                "white_bg": "纯白底主图布局",
                "product_scene": "生活方式场景布局",
            },
        )
        assert "店铺排版约束" in content or "layout_intent_zh" in content
        assert "纯白底主图布局" in content
        assert "生活方式场景布局" in content
        assert "photo_panel_count" in content

    def test_build_user_content_injects_panel_metadata(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            layout_reference_by_type={
                "usage_scenario": {
                    "layout_brief_zh": (
                        "模板描述:\n四格横向运用场景模板\n\n"
                        "模板分区:\n"
                        "- photo_panel_1: x=6\n"
                        "- photo_panel_2: x=27\n"
                        "- photo_panel_3: x=48\n"
                        "- photo_panel_4: x=69"
                    ),
                    "photo_panel_count": 4,
                    "photo_panel_ids": [
                        "photo_panel_1",
                        "photo_panel_2",
                        "photo_panel_3",
                        "photo_panel_4",
                    ],
                }
            },
        )
        assert "photo_panel_count" in content
        assert "photo_panel_1" in content
        assert "多面板硬约束" in content
        assert "正好 4 路" in content or "正好 4 条" in content
        assert "场景1" in content
        assert "场景4" in content
        assert "禁止整幅单场景" in content
        assert "模板 photo_panel_count=4" in content
        assert "layout_intent_zh" in content
        # Full bbox dump must not be fed as layout_intent (prompt may still mention 模板分区 as ban)
        assert '"layout_intent_zh": "四格横向运用场景模板"' in content or "四格横向运用场景模板" in content
        assert "- photo_panel_1: x=6" not in content
        assert "禁止粘贴" in content or "禁止把 layout_intent" in content

    def test_compact_layout_intent_drops_region_grid(self) -> None:
        from backend.app.domain.image_generation.planning.product_analysis_tool import compact_layout_intent_zh

        brief = (
            "模板描述:\n四张图片横向等距排列。\n\n"
            "模板分区:\n- photo_panel_1[product/rounded_rect]: x=6 y=15 w=17 h=35"
        )
        intent = compact_layout_intent_zh(brief)
        assert "横向等距" in intent
        assert "x=6" not in intent
        assert "模板分区" not in intent


    def test_build_user_content_includes_image_type_rules(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
        )
        assert "运行时图片类型规则" in content
        assert "white_bg" in content
        assert "product_scene" in content
        assert "image_plan 必须按顺序包含且仅包含这 8 个 image_type" in content

    def test_aplus_rules_exclude_pixel_dimensions(self, mock_settings) -> None:
        tool = ProductAnalysisTool(
            settings=mock_settings,
            llm=MagicMock(),
            generation_mode="aplus",
        )
        content = tool._build_user_content(
            ProductInfo(product_name="Cup", product_images=["/tmp/a.jpg"]),
            visual_notes="红色杯身",
            layout_reference_by_type={
                "aplus_selling_points": "Amazon A+ 产品卖点横幅，970×600 横版。",
            },
        )
        assert "产品卖点横幅，970×600" not in content
        assert "横版" in content
        assert "槽位尺寸配置" in content

    def test_parse_analysis_returns_eight_plan_items(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        raw = {
            "product_analysis": {"category": "Cup"},
            "personas": ["买家"],
            "scenes": ["厨房"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "买家",
                    "scene": "厨房",
                    "description": "【主体位置】\\n居中\\n\\n【产品展示角度】\\n正面\\n\\n【背景元素】\\n纯白\\n\\n【氛围】\\n棚拍\\n\\n【人物】\\n无",
                }
            ],
        }
        analysis, personas, scenes, plan_items = tool._parse_analysis(raw, "视觉锁定")
        assert len(plan_items) == 8
        assert personas == ["买家"]
        assert scenes == ["厨房"]
        assert analysis.personas == ["买家"]
        assert analysis.scenes == ["厨房"]
        white_bg = next(item for item in plan_items if item.image_type == "white_bg")
        assert "主体位置" in white_bg.description
        assert white_bg.persona == "买家"
        assert white_bg.scene == "厨房"
        material = next(item for item in plan_items if item.image_type == "product_material")
        assert material.description == ""
        assert material.persona == "买家"

    def test_parse_analysis_prefers_product_analysis_personas_scenes(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        raw = {
            "product_analysis": {
                "category": "Cutting Board",
                "personas": ["居家烹饪爱好者", "注重厨房整洁的宝妈"],
                "scenes": ["厨房台面备餐区", "开放式餐厅"],
            },
            "personas": ["legacy buyer"],
            "scenes": ["legacy bedroom"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "should_be_ignored",
                    "scene": "should_be_ignored",
                    "description": "【主体位置】\\n居中\\n\\n【产品展示角度】\\n正面\\n\\n【背景元素】\\n纯白\\n\\n【氛围】\\n棚拍\\n\\n【人物】\\n无",
                },
                {
                    "image_type": "product_scene",
                    "persona": "other_slot",
                    "scene": "bedroom",
                    "description": "【主体位置】\\n场景\\n\\n【产品展示角度】\\n侧面\\n\\n【背景元素】\\n厨房\\n\\n【氛围】\\n自然光\\n\\n【人物】\\n手部操作",
                },
            ],
        }
        analysis, personas, scenes, plan_items = tool._parse_analysis(raw, "视觉锁定")
        assert personas == ["居家烹饪爱好者", "注重厨房整洁的宝妈"]
        assert scenes == ["厨房台面备餐区", "开放式餐厅"]
        assert analysis.personas == personas
        assert analysis.scenes == scenes
        assert all(item.persona == "居家烹饪爱好者" for item in plan_items)
        assert all(item.scene == "厨房台面备餐区" for item in plan_items)

    def test_parse_analysis_strips_pixel_dimensions(self, mock_settings) -> None:
        tool = ProductAnalysisTool(
            settings=mock_settings,
            llm=MagicMock(),
            generation_mode="aplus",
        )
        raw = {
            "product_analysis": {"category": "Cup"},
            "personas": ["买家"],
            "scenes": ["厨房"],
            "image_plan": [
                {
                    "image_type": "aplus_selling_points",
                    "persona": "买家",
                    "scene": "厨房",
                    "description": (
                        "【主体位置】\\n970×600 横版，产品居中\\n\\n"
                        "【产品展示角度】\\n正面\\n\\n"
                        "【背景元素】\\n浅底\\n\\n"
                        "【氛围】\\n棚拍\\n\\n"
                        "【人物】\\n无"
                    ),
                }
            ],
        }
        _, _, _, plan_items = tool._parse_analysis(raw, "视觉锁定")
        item = next(i for i in plan_items if i.image_type == "aplus_selling_points")
        assert "970" not in item.description
        assert "产品居中" in item.description

    def test_parse_analysis_reads_description_summary(self, mock_settings) -> None:
        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock())
        raw = {
            "product_analysis": {"category": "Cup"},
            "personas": ["买家"],
            "scenes": ["厨房"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "description": "【主体位置】\\n居中\\n\\n【产品展示角度】\\n正面\\n\\n【背景元素】\\n纯白\\n\\n【氛围】\\n棚拍\\n\\n【人物】\\n无",
                    "description_summary": "模块1：纯白背景，产品居中摆放，无人物",
                }
            ],
        }
        _, _, _, plan_items = tool._parse_analysis(raw, "视觉锁定")
        white_bg = next(item for item in plan_items if item.image_type == "white_bg")
        assert white_bg.description_summary == "模块1：纯白背景，产品居中摆放，无人物"
        material = next(item for item in plan_items if item.image_type == "product_material")
        assert material.description_summary == ""

    def test_image_plan_item_summary_roundtrip(self) -> None:
        item = ImagePlanItem(
            image_type="usage_scenario",
            persona="买家",
            scene="厨房",
            description="【主体位置】\n…",
            description_summary="模块1：厨房备餐\n模块2：餐桌摆放",
        )
        payload = item.to_dict()
        assert payload["description_summary"].startswith("模块1：")
        restored = ImagePlanItem(
            image_type=payload["image_type"],
            persona=payload["persona"],
            scene=payload["scene"],
            description=payload["description"],
            description_summary=payload.get("description_summary", ""),
        )
        assert restored.description_summary == item.description_summary


class TestDescriptionSummaryRepair:
    def test_parse_repair_payload_json(self) -> None:
        raw = (
            '{"description":"【主体位置】\\n居中\\n\\n【产品展示角度】\\n正面\\n\\n'
            '【背景元素】\\n纯白\\n\\n【氛围】\\n棚拍\\n\\n【人物】\\n无",'
            '"description_summary":"模块1：纯白居中，无人物"}'
        )
        description, summary = _parse_repair_description_payload(raw)
        assert "主体位置" in description
        assert summary == "模块1：纯白居中，无人物"

    def test_parse_repair_payload_plain_text_keeps_empty_summary(self) -> None:
        raw = "【主体位置】\n居中\n\n【产品展示角度】\n正面\n\n【背景元素】\n纯白\n\n【氛围】\n棚拍\n\n【人物】\n无"
        description, summary = _parse_repair_description_payload(raw)
        assert "主体位置" in description
        assert summary == ""

    def test_repair_multi_panel_updates_summary(self, mock_settings) -> None:
        import json

        repaired_desc = (
            "【主体位置】\n产品居中\n\n"
            "【产品展示角度】\n场景1正面；场景2侧面\n\n"
            "【背景元素】\n场景1：厨房台面；场景2：餐桌\n\n"
            "【氛围】\n自然光\n\n"
            "【人物】\n场景1手部；场景2侧身"
        )
        llm = MagicMock()
        llm.chat.return_value = MagicMock(
            content=json.dumps(
                {
                    "description": repaired_desc,
                    "description_summary": "模块1：厨房备餐\n模块2：餐桌摆放",
                },
                ensure_ascii=False,
            )
        )
        tool = ProductAnalysisTool(settings=mock_settings, llm=llm)
        item = ImagePlanItem(
            image_type="usage_scenario",
            persona="买家",
            scene="厨房",
            description="缺编号的旧描述",
            description_summary="旧摘要",
        )
        out = tool._repair_multi_panel_slot(
            item,
            2,
            product_name="砧板",
            selling_points="防滑",
            personas=["买家"],
            scenes=["厨房"],
            visual_notes="木纹",
        )
        assert "场景1" in out.description
        assert out.description_summary == "模块1：厨房备餐\n模块2：餐桌摆放"


class TestProductPurposeImageTypeRules:
    def test_purpose_focus_requires_numbered_vignettes_with_action(self) -> None:
        focus = _IMAGE_TYPE_CREATIVE_FOCUS["product_purpose"]
        assert isinstance(focus, str)
        assert "小景1" in focus
        assert "小景N" in focus or "默认 N=4" in focus
        assert "正在对产品做什么" in focus
        assert "参考图" in focus
        assert "仅本类型" in focus

    def test_build_image_type_rules_scopes_purpose_not_white_bg_no_people(self) -> None:
        rules = _build_image_type_rules("main_image")
        assert "product_purpose" in rules
        assert "小景1–N" in rules or "小景1-N" in rules or "默认 N=4" in rules
        assert "white_bg 人物写「无」" in rules
        # Global creative_planning body is not rewritten; purpose line must not apply to white_bg vignette script
        assert "勿把参考图场景当必须复刻剧本" in _IMAGE_TYPE_CREATIVE_FOCUS["product_purpose"]

    def test_build_image_type_rules_overrides_with_panel_count(self) -> None:
        rules = _build_image_type_rules(
            "main_image",
            panel_counts_by_type={"usage_scenario": 4, "operation_steps": 3},
        )
        assert "模板 photo_panel_count=4" in rules
        assert "场景1" in rules and "场景4" in rules
        assert "正好 4 条" in rules or "正好 4 路" in rules
        assert "禁止整幅单场景" in rules
        assert "步骤1" in rules


class TestPanelMarkerValidation:
    def test_panel_unit_prefix_by_type(self) -> None:
        assert panel_unit_prefix("usage_scenario") == "场景"
        assert panel_unit_prefix("product_purpose") == "小景"
        assert panel_unit_prefix("product_material") == "细节"
        assert panel_unit_prefix("operation_steps") == "步骤"
        assert panel_unit_prefix("aplus_selling_points") == "面板"

    def test_description_has_panel_markers(self) -> None:
        ok = (
            "【背景元素】\n场景1：厨房台面；场景2：餐桌；场景3：客厅边桌；场景4：浴室台\n\n"
            "【人物】\n场景1 手部；场景2 侧身；场景3 背影；场景4 手持"
        )
        assert description_has_panel_markers(ok, "usage_scenario", 4) is True
        bad = "【背景元素】\n新房客厅边桌，一本米色精装书"
        assert description_has_panel_markers(bad, "usage_scenario", 4) is False
        assert description_has_panel_markers(bad, "usage_scenario", 1) is True

    def test_description_rejects_excess_panel_marker(self) -> None:
        three_ok = (
            "【背景元素】\n小景1厨房；小景2餐桌；小景3客厅\n\n"
            "【人物】\n小景1 手部；小景2 侧身；小景3 背影"
        )
        assert description_has_panel_markers(three_ok, "product_purpose", 3) is True
        with_extra = three_ok + "\n小景4 阳台"
        assert description_has_panel_markers(with_extra, "product_purpose", 3) is False

    def test_hard_constraints_forbid_n_plus_one(self) -> None:
        from backend.app.domain.image_generation.planning.product_analysis_tool import (
            _build_multi_panel_hard_constraints,
        )

        block = _build_multi_panel_hard_constraints({"product_purpose": 3})
        assert "正好 3 条" in block
        assert "小景4" in block or "禁止出现" in block
        assert "N+1" in block or "禁止再虚构" in block


class TestOperationStepsImageTypeRules:
    def test_steps_focus_requires_three_detailed_actions(self) -> None:
        focus = _IMAGE_TYPE_CREATIVE_FOCUS["operation_steps"]
        assert isinstance(focus, str)
        assert "步骤1" in focus
        assert "步骤N" in focus or "默认正好 3" in focus
        assert "部位" in focus
        assert "文本框" in focus
        assert "仅本类型" in focus

    def test_steps_layout_requires_text_boxes(self) -> None:
        from backend.app.domain.image_generation.layout.layout_dsl_loader import get_layout_asset

        layout = get_layout_asset("step_by_step_instruction")
        text = f"{layout.prompt_fragment}\n{layout.prompt_fragment_zh}"
        assert "text box" in text.lower() or "caption panel" in text.lower()
        assert "文本框" in text
        assert "exactly THREE" in layout.prompt_fragment or "正好 3" in layout.prompt_fragment_zh


class TestProductMaterialImageTypeRules:
    def test_material_focus_requires_four_unique_details(self) -> None:
        focus = _IMAGE_TYPE_CREATIVE_FOCUS["product_material"]
        assert isinstance(focus, str)
        assert "细节1" in focus
        assert "细节N" in focus or "默认正好 4" in focus
        assert "互不重复" in focus or "同义重复" in focus
        assert "锚定部位" in focus
        assert "仅本类型" in focus

    def test_material_layout_requires_unique_callouts(self) -> None:
        from backend.app.domain.image_generation.layout.layout_dsl_loader import get_layout_asset

        layout = get_layout_asset("material_closeup_breakdown")
        text = f"{layout.prompt_fragment}\n{layout.prompt_fragment_zh}"
        assert "mutually distinct" in layout.prompt_fragment.lower() or "UNIQUE" in layout.prompt_fragment
        assert "互不重复" in text
        assert "exactly FOUR" in layout.prompt_fragment or "正好 4" in layout.prompt_fragment_zh


class TestAplusImageTypeDensity:
    def test_all_aplus_focus_require_main_image_density_cues(self) -> None:
        expected = {
            "aplus_brand_story": ("光影五要素", "分行"),
            "aplus_selling_points": ("接触阴影", "微纹理"),
            "aplus_product_details": ("微纹理", "分行"),
            "aplus_advantage_comparison": ("光影五要素", "接触阴影"),
            "aplus_usage_scene": ("对齐主图", "分行"),
            "aplus_operation_steps": ("光影", "分行"),
        }
        for image_type, needles in expected.items():
            focus = _IMAGE_TYPE_CREATIVE_FOCUS[image_type]
            assert isinstance(focus, str)
            assert any(n in focus for n in needles), f"{image_type} missing density cues: {focus}"

    def test_aplus_rules_footer_requires_density_alignment(self) -> None:
        rules = _build_image_type_rules("aplus")
        assert "对齐主图" in rules
        assert "短清单" in rules or "清单" in rules
        assert "光影五要素" in rules

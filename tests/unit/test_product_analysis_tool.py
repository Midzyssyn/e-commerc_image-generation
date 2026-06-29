"""Unit tests for product_analysis_tool."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.listing.image_generation.dto import ProductInfo, StyleProfile
from src.listing.image_generation.product_analysis_tool import ProductAnalysisTool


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
        assert "店铺风格配置" in content
        assert '"style_ids"' in content
        assert "bright studio" in content
        assert "professional" in content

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
        assert "layout_reference_by_type" in content
        assert "纯白底主图布局" in content
        assert "生活方式场景布局" in content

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
        _, _, _, plan_items = tool._parse_analysis(raw, "视觉锁定")
        assert len(plan_items) == 8
        white_bg = next(item for item in plan_items if item.image_type == "white_bg")
        assert "主体位置" in white_bg.description
        material = next(item for item in plan_items if item.image_type == "product_material")
        assert material.description == ""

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

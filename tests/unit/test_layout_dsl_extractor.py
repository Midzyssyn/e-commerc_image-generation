"""Unit tests for layout_dsl_extractor."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.dto import LayoutReferenceResult
from backend.app.domain.image_generation.layout.layout_dsl_extractor import (
    LayoutDslExtractor,
    LayoutDslParseError,
    LayoutDslRegionsError,
)

_VALID_REGIONS = {
    "canvas": {"orientation": "landscape"},
    "regions": [
        {
            "id": "product_main",
            "role": "product",
            "bbox": {"x": 10, "y": 15, "w": 40, "h": 60},
        },
        {
            "id": "headline",
            "role": "text",
            "bbox": {"x": 55, "y": 10, "w": 40, "h": 20},
            "text_level": 1,
        },
    ],
}


class TestLayoutDslExtractor:
    def test_extract_from_brief(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "asset_id": "user_split_banner",
                    "display_name": "分栏横幅",
                    "image_types": ["white_bg"],
                    "layout_variant": "user_split_banner",
                    "tags": ["white_bg"],
                    "rules": _VALID_REGIONS,
                    "prompt_fragment_lines": ["Split banner with product left 40%."],
                    "prompt_fragment_zh_lines": ["版式：左右分栏", "产品区：左侧"],
                }
            ),
            model="test",
        )
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        asset = extractor.extract_from_brief(
            "左侧产品，右侧文案",
            display_name="分栏横幅",
            image_types=["white_bg"],
        )
        assert asset.asset_id == "user_split_banner"
        assert asset.display_name == "分栏横幅"
        assert asset.version == "1.1"
        assert asset.structure_prompt_en
        assert asset.structure_prompt_zh
        # Structure Prompt backfills prompt_fragment*
        assert asset.prompt_fragment == asset.structure_prompt_en
        assert asset.prompt_fragment_zh == asset.structure_prompt_zh
        assert asset.source == "user"
        assert asset.rules["regions"][0]["role"] == "product"
        assert asset.rules["regions"][0]["shape_type"] == "rect"
        assert asset.rules["layer_sequence"]

    def test_extract_from_images(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "asset_id": "user_from_image",
                    "display_name": "图入库",
                    "prompt_fragment": "Grid layout from image.",
                    "prompt_fragment_zh": "四宫格网格布局",
                    "rules": _VALID_REGIONS,
                }
            ),
            model="test",
        )
        mock_layout = MagicMock()
        mock_layout.run.return_value = LayoutReferenceResult(
            layout_reference_brief_zh="四宫格布局",
            source_image_count=1,
        )
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock(), layout_reference=mock_layout)
        asset = extractor.extract_from_images(["/tmp/ref.png"], display_name="图入库")
        assert asset.structure_prompt_en
        assert asset.structure_prompt_zh
        assert asset.prompt_fragment
        assert asset.prompt_fragment_zh
        assert asset.reference_images == ["/tmp/ref.png"]
        assert asset.rules["regions"]

    def test_extract_from_brief_empty_raises(self) -> None:
        extractor = LayoutDslExtractor(llm=MagicMock(), settings=MagicMock())
        with pytest.raises(ValueError, match="为空"):
            extractor.extract_from_brief("")

    def test_extract_retries_then_fails_without_regions(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "asset_id": "user_bad",
                    "display_name": "坏",
                    "rules": {"regions": []},
                    "prompt_fragment_lines": ["x"],
                }
            ),
            model="test",
        )
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        with pytest.raises(LayoutDslRegionsError, match="regions"):
            extractor.extract_from_brief("任意 brief")
        assert mock_llm.chat.call_count == 2
        call_kwargs = mock_llm.chat.call_args.kwargs
        assert call_kwargs.get("thinking_disabled") is True
        assert call_kwargs.get("max_tokens") == 8192
        assert call_kwargs.get("response_format") == {"type": "json_object"}

    def test_extract_repairs_raw_newlines_in_prompt_fragment_zh(self) -> None:
        broken = """{
  "asset_id": "user_split_banner",
  "display_name": "分栏横幅",
  "image_types": ["white_bg"],
  "layout_variant": "user_split_banner",
  "tags": ["white_bg"],
  "rules": {
    "canvas": {"orientation": "landscape"},
    "regions": [
      {"id": "product_main", "role": "product", "bbox": {"x": 10, "y": 15, "w": 40, "h": 60}},
      {"id": "headline", "role": "text", "bbox": {"x": 55, "y": 10, "w": 40, "h": 20}, "text_level": 1}
    ]
  },
  "prompt_fragment": "Split banner.",
  "prompt_fragment_zh": "版式：左右分栏
产品区：左侧
文字层级：右侧标题"
}"""
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=broken, model="test")
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        asset = extractor.extract_from_brief("左侧产品，右侧文案", display_name="分栏横幅")
        assert asset.rules["regions"][0]["role"] == "product"
        assert asset.structure_prompt_zh
        assert asset.prompt_fragment_zh == asset.structure_prompt_zh
        assert mock_llm.chat.call_count == 1

    def test_extract_preserves_curved_geometry_fields(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "asset_id": "user_curved_stagger",
                    "display_name": "弧形错落",
                    "rules": {
                        "canvas": {
                            "orientation": "landscape",
                            "aspect_ratio": "21:9",
                            "background": "light_ivory",
                        },
                        "global_layout": "错落交错排布",
                        "layer_sequence": ["panel_left", "headline"],
                        "regions": [
                            {
                                "id": "panel_left",
                                "role": "product",
                                "content_type": "photo_panel",
                                "bbox": {"x": 5, "y": 20, "w": 35, "h": 60},
                                "z_index": 1,
                                "shape_type": "curved_panel",
                                "corner_radius": 0,
                                "geometry_notes": "上下边缘平缓外凸弧形",
                                "text_style": "dark_translucent_bar",
                            },
                            {
                                "id": "headline",
                                "role": "text",
                                "content_type": "text_header",
                                "bbox": {"x": 20, "y": 2, "w": 60, "h": 12},
                                "z_index": 2,
                                "shape_type": "rect",
                                "text_level": 1,
                            },
                        ],
                    },
                    "prompt_fragment_lines": ["Staggered curved panels."],
                    "prompt_fragment_zh_lines": ["版式：错落弧形"],
                }
            ),
            model="test",
        )
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        asset = extractor.extract_from_brief("弧形错落模板", display_name="弧形错落")
        region = asset.rules["regions"][0]
        assert region["shape_type"] == "curved_panel"
        assert "弧形" in region["geometry_notes"]
        assert asset.rules["global_layout"] == "错落交错排布"
        assert asset.rules["layer_sequence"] == ["panel_left", "headline"]
        assert "curved_panel" in asset.structure_prompt_en
        assert "错落" in asset.structure_prompt_zh

    def test_extract_salvages_when_prose_has_unescaped_quotes(self) -> None:
        broken = """{
  "asset_id": "user_quote_break",
  "rules": {
    "canvas": {"orientation": "landscape"},
    "regions": [
      {"id": "product_main", "role": "product", "bbox": {"x": 10, "y": 15, "w": 40, "h": 60}}
    ]
  },
  "prompt_fragment_zh": "版式：所谓"精品"分栏
产品区：左侧"
}"""
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=broken, model="test")
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        asset = extractor.extract_from_brief("VLM brief 回退文案", display_name="报价坏JSON")
        assert asset.rules["regions"][0]["role"] == "product"
        # Regions salvage succeeds → Structure Prompt fills fragments (not raw VLM brief).
        assert asset.structure_prompt_zh
        assert asset.prompt_fragment_zh == asset.structure_prompt_zh
        assert mock_llm.chat.call_count == 1

    def test_extract_salvages_garbage_tail_with_brief_fallback(self) -> None:
        broken = """{
  "rules": {
    "canvas": {"orientation": "landscape"},
    "regions": [
      {"id": "product_main", "role": "product", "bbox": {"x": 8, "y": 8, "w": 35, "h": 55}}
    ]
  },
  "prompt_fragment": "oops
not json anymore
"""
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=broken, model="test")
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        asset = extractor.extract_from_brief("完整VLM描述作为文案", display_name="尾部垃圾")
        assert asset.rules["regions"][0]["id"] == "product_main"
        assert asset.structure_prompt_en
        assert asset.prompt_fragment == asset.structure_prompt_en
        assert asset.prompt_fragment_zh == asset.structure_prompt_zh

    def test_extract_empty_llm_content_raises_parse_error(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content="", model="test")
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        with pytest.raises(LayoutDslParseError, match="解析失败"):
            extractor.extract_from_brief("左侧产品，右侧文案")
        assert mock_llm.chat.call_count == 2

    def test_extract_llm_call_failure_raises_parse_error(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = RuntimeError("API returned empty content")
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        with pytest.raises(LayoutDslParseError, match="LLM 调用失败"):
            extractor.extract_from_brief("左侧产品，右侧文案")

    def test_parse_error_message_never_wrapped_as_regions(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content='{"totally": "broken", "no_rules": true',
            model="test",
        )
        extractor = LayoutDslExtractor(llm=mock_llm, settings=MagicMock())
        with pytest.raises(LayoutDslParseError, match="解析失败") as exc_info:
            extractor.extract_from_brief("brief")
        assert "缺少有效 regions/bbox" not in str(exc_info.value)

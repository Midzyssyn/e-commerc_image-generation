"""Unit tests for layout_dsl_extractor."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from src.libs.llm.base_llm import ChatResponse
from src.listing.image_generation.dto import LayoutReferenceResult
from src.listing.image_generation.layout_dsl_extractor import LayoutDslExtractor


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
                    "rules": {"grid": {"type": "split"}},
                    "prompt_fragment": "Split banner with product left 40%.",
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
        assert "Split banner" in asset.prompt_fragment
        assert asset.source == "user"

    def test_extract_from_images(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "asset_id": "user_from_image",
                    "display_name": "图入库",
                    "prompt_fragment": "Grid layout from image.",
                    "prompt_fragment_zh": "四宫格网格布局",
                    "rules": {},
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
        assert asset.prompt_fragment
        assert asset.prompt_fragment_zh
        assert asset.reference_images == ["/tmp/ref.png"]

    def test_extract_from_brief_empty_raises(self) -> None:
        extractor = LayoutDslExtractor(llm=MagicMock(), settings=MagicMock())
        with pytest.raises(ValueError, match="为空"):
            extractor.extract_from_brief("")

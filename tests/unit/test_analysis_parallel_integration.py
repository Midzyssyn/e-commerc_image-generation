"""Unit tests for product/style analysis parallel VLM integration."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.image_generation.dto import ProductInfo
from backend.app.domain.image_generation.planning.product_analysis_tool import ProductAnalysisTool
from backend.app.domain.image_generation.planning.product_identity import VLM_SINGLE_IMAGE_PROMPT
from backend.app.domain.image_generation.planning.style_analysis_tool import StyleAnalysisTool, VLM_STYLE_PROMPT


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = MagicMock()
    settings.vision_llm.enabled = True
    settings.vision_llm.vlm_max_concurrency = 3
    return settings


class TestProductAnalysisParallelIntegration:
    def test_extract_visual_identity_uses_parallel_helper(self, mock_settings, tmp_path) -> None:
        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.product_analysis_tool.analyze_images_parallel",
            return_value=(["visual note"], [None]),
        ) as parallel_mock:
            result = tool.extract_visual_identity(
                ProductInfo(product_name="Pillow", product_images=[str(ref)])
            )

        assert result == "【参考图 1】\nvisual note"
        parallel_mock.assert_called_once()
        args, kwargs = parallel_mock.call_args
        assert args[2] == VLM_SINGLE_IMAGE_PROMPT
        assert kwargs["max_concurrency"] == 3

    def test_extract_visual_identity_all_failed_raises(self, mock_settings, tmp_path) -> None:
        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.product_analysis_tool.analyze_images_parallel",
            return_value=([None], ["401 Invalid API key"]),
        ):
            with pytest.raises(ValueError, match="参考图视觉分析失败: 401 Invalid API key"):
                tool.extract_visual_identity(
                    ProductInfo(product_name="Pillow", product_images=[str(ref)])
                )

    def test_extract_visual_identity_empty_content_raises(self, mock_settings, tmp_path) -> None:
        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = ProductAnalysisTool(settings=mock_settings, llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.product_analysis_tool.analyze_images_parallel",
            return_value=([None], [None]),
        ):
            with pytest.raises(ValueError, match="参考图视觉分析失败: 模型返回空内容"):
                tool.extract_visual_identity(
                    ProductInfo(product_name="Pillow", product_images=[str(ref)])
                )


class TestStyleAnalysisParallelIntegration:
    def test_extract_style_description_uses_parallel_helper(self, mock_settings, tmp_path) -> None:
        paths = []
        for name in ("a.png", "b.png"):
            p = tmp_path / name
            p.write_bytes(b"fake")
            paths.append(str(p))

        tool = StyleAnalysisTool(settings=mock_settings, llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.style_analysis_tool.analyze_images_parallel",
            return_value=(["warm lighting", "beige tones"], [None, None]),
        ) as parallel_mock:
            result = tool._extract_style_description(paths)

        assert result == "[Ref 1] warm lighting [Ref 2] beige tones"
        parallel_mock.assert_called_once()
        args, kwargs = parallel_mock.call_args
        assert args[2] == VLM_STYLE_PROMPT
        assert kwargs["max_concurrency"] == 3

    def test_extract_style_description_all_failed_raises(self, mock_settings, tmp_path) -> None:
        paths = []
        for name in ("a.png", "b.png"):
            p = tmp_path / name
            p.write_bytes(b"fake")
            paths.append(str(p))

        tool = StyleAnalysisTool(settings=mock_settings, llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.style_analysis_tool.analyze_images_parallel",
            return_value=([None, None], ["timeout", None]),
        ):
            with pytest.raises(ValueError, match="风格参考图分析失败: timeout"):
                tool._extract_style_description(paths)

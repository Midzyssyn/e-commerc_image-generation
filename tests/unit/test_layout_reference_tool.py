"""Unit tests for layout_reference_tool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.image_generation.planning.layout_reference_tool import (
    VLM_LAYOUT_PROMPT,
    LayoutReferenceTool,
)


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = MagicMock()
    settings.vision_llm.enabled = True
    return settings


class TestLayoutReferenceTool:
    def test_run_returns_empty_without_images(self, mock_settings) -> None:
        tool = LayoutReferenceTool(settings=mock_settings)
        result = tool.run([])
        assert result.layout_reference_brief == ""
        assert result.source_image_count == 0

    def test_vlm_layout_prompt_requires_chinese(self) -> None:
        assert "简体中文" in VLM_LAYOUT_PROMPT

    def test_vlm_layout_prompt_requires_shape_and_layer_fields(self) -> None:
        assert "shape_type" in VLM_LAYOUT_PROMPT
        assert "curved_panel" in VLM_LAYOUT_PROMPT
        assert "layer_sequence" in VLM_LAYOUT_PROMPT
        assert "错落" in VLM_LAYOUT_PROMPT
        assert "geometry_notes" in VLM_LAYOUT_PROMPT
        assert "global_layout" in VLM_LAYOUT_PROMPT

    def test_run_extracts_layout_brief(self, mock_settings, tmp_path) -> None:
        ref = tmp_path / "layout.png"
        ref.write_bytes(b"fake")

        tool = LayoutReferenceTool(settings=mock_settings, vision_llm=MagicMock())
        with patch(
            "backend.app.domain.image_generation.planning.layout_reference_tool.resolve_style_images"
        ) as mock_resolve:
            mock_resolve.return_value = [MagicMock()]
            with patch(
                "backend.app.domain.image_generation.planning.layout_reference_tool.analyze_images_parallel",
                return_value=(["顶部标题区，下方双栏网格布局。"], [None]),
            ) as mock_analyze:
                result = tool.run([str(ref)])

        assert result.source_image_count == 1
        assert "网格布局" in result.layout_reference_brief_zh
        assert "【排版参考图 1】" in result.layout_reference_brief_zh
        assert result.layout_reference_brief == ""
        mock_analyze.assert_called_once()
        assert mock_analyze.call_args[0][2] == VLM_LAYOUT_PROMPT

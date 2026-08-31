"""Unit tests for style_analysis_tool."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.planning.style_analysis_tool import StyleAnalysisTool


STYLE_JSON = json.dumps(
    {
        "style_description": "warm cozy home lighting with beige tones",
        "detected_style_ids": ["warm_home", "luxury"],
        "confidence_map": {"warm_home": 0.9, "luxury": 0.7},
    }
)


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = MagicMock()
    settings.vision_llm.enabled = True
    return settings


class TestStyleAnalysisTool:
    def test_run_empty_paths_returns_empty_result(self, mock_settings) -> None:
        tool = StyleAnalysisTool(settings=mock_settings, llm=MagicMock())
        result = tool.run([])
        assert result.detected_style_ids == []
        assert result.style_description == ""

    def test_run_parses_llm_classification(self, mock_settings) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=STYLE_JSON, model="test")

        tool = StyleAnalysisTool(settings=mock_settings, llm=mock_llm)
        with patch.object(tool, "_extract_style_description", return_value="warm cozy scene"):
            result = tool.run(["/tmp/style.png"])

        assert result.detected_style_ids == ["warm_home", "luxury"]
        assert "warm cozy" in result.style_description
        assert result.confidence_map["warm_home"] == pytest.approx(0.9)

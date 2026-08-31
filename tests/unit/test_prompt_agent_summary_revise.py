"""Unit tests for PromptAgent.revise_description_from_summary."""

from __future__ import annotations

from unittest.mock import MagicMock

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.prompt.prompt_agent import PromptAgent


class TestPromptAgentReviseDescriptionFromSummary:
    def test_empty_summary_returns_base(self) -> None:
        mock_llm = MagicMock()
        agent = PromptAgent(llm=mock_llm)
        assert (
            agent.revise_description_from_summary("【主体位置】原描述", "")
            == "【主体位置】原描述"
        )
        mock_llm.chat.assert_not_called()

    def test_empty_description_returns_summary(self) -> None:
        mock_llm = MagicMock()
        agent = PromptAgent(llm=mock_llm)
        assert (
            agent.revise_description_from_summary("", "模块1：不倾斜")
            == "模块1：不倾斜"
        )
        mock_llm.chat.assert_not_called()

    def test_calls_llm_and_returns_description(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content='{"description": "【主体位置】\\n正放矩形模块，不倾斜\\n\\n【产品展示角度】\\n正面"}',
            model="mock",
        )
        agent = PromptAgent(llm=mock_llm)
        result = agent.revise_description_from_summary(
            "【主体位置】\n斜切模块\n\n【产品展示角度】\n正面",
            "模块1：正放矩形，不要倾斜",
        )
        assert "不倾斜" in result
        assert "【主体位置】" in result
        mock_llm.chat.assert_called_once()
        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "edited_summary" in user_message
        assert "existing_description" in user_message

    def test_parse_failure_returns_base(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content="not json", model="mock")
        agent = PromptAgent(llm=mock_llm)
        base = "【主体位置】\n保留原文"
        assert agent.revise_description_from_summary(base, "模块1：改动") == base

"""Unit tests for PromptAgent.revise_from_zh."""

from __future__ import annotations

from unittest.mock import MagicMock

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.prompt.prompt_agent import PromptAgent


class TestPromptAgentReviseFromZh:
    def test_revise_from_zh_empty_chinese_returns_base(self) -> None:
        mock_llm = MagicMock()
        agent = PromptAgent(llm=mock_llm)
        assert agent.revise_from_zh("English base", "") == "English base"
        mock_llm.chat.assert_not_called()

    def test_revise_from_zh_calls_llm(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content='{"prompt": "REVISED ENGLISH PROMPT with enough words for product fidelity lock section"}',
            model="mock",
        )
        agent = PromptAgent(llm=mock_llm)
        result = agent.revise_from_zh(
            "CRITICAL PRODUCT FIDELITY: keep identical",
            "【产品保真要求】必须与参考图完全一致",
        )
        assert "REVISED ENGLISH" in result
        mock_llm.chat.assert_called_once()
        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "edited_chinese_prompt" in user_message

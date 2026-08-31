"""Unit tests for PromptTranslator."""

from __future__ import annotations

from unittest.mock import MagicMock

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.prompt.prompt_translator import PromptTranslator


class TestPromptTranslator:
    def test_translate_empty_prompt(self) -> None:
        mock_llm = MagicMock()
        translator = PromptTranslator(llm=mock_llm)
        assert translator.translate("") == ""
        assert translator.translate("   ") == ""
        mock_llm.chat.assert_not_called()

    def test_translate_calls_llm(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content="【产品保真要求】\n保持与参考图一致", model="mock")
        translator = PromptTranslator(llm=mock_llm)
        result = translator.translate("CRITICAL PRODUCT FIDELITY: keep identical")
        assert "产品保真" in result
        mock_llm.chat.assert_called_once()
        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "CRITICAL PRODUCT FIDELITY" in user_message

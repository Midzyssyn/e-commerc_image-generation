"""Unit tests for PromptAgent user copy injection."""

from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.dto import ProductAnalysis, TemplateField
from backend.app.domain.image_generation.prompt.prompt_agent import PromptAgent


LONG_PROMPT = " ".join(["word"] * 120)


class TestPromptAgentCopyInjection(unittest.TestCase):
    def test_injects_user_copy_when_llm_omits_it(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "title": "礼物",
                    "subtitle": "送给爸爸",
                    "prompt": (
                        "CRITICAL PRODUCT FIDELITY: exact product.\n\n"
                        "SCENE & COMPOSITION: four panel layout.\n\n"
                        f"{LONG_PROMPT}"
                    ),
                }
            ),
            model="test",
        )

        agent = PromptAgent(settings=MagicMock(), llm=mock_llm)
        fields = [
            TemplateField(key="title", label="Main Title", type="text"),
            TemplateField(key="holiday", label="Holiday", type="select"),
        ]
        result = agent.run(
            ProductAnalysis(
                category="Gift",
                material="Metal",
                benefit="Love",
            ),
            image_type="product_purpose",
            template_inputs={
                "title": "A Gift Full of Love",
                "holiday": "Father's Day",
            },
            template_fields=fields,
        )

        assert "A Gift Full of Love" in result.prompt
        assert "Father's Day" in result.prompt
        assert "ON-IMAGE TEXT / COPY REQUIREMENTS" in result.prompt

    def test_context_excludes_layout_fields(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "title": "标题",
                    "subtitle": "副标题",
                    "prompt": f"CRITICAL PRODUCT FIDELITY: lock.\n\n{LONG_PROMPT}",
                }
            ),
            model="test",
        )

        agent = PromptAgent(settings=MagicMock(), llm=mock_llm)
        agent.run(
            ProductAnalysis(category="c", material="m", benefit="b"),
            image_type="white_bg",
        )

        user_message = mock_llm.chat.call_args[0][0][1].content
        self.assertNotIn("effective_layout_rules", user_message)
        self.assertNotIn("layout_reference_brief", user_message)
        self.assertNotIn("layout_overrides_template", user_message)

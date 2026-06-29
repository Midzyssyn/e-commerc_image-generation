"""Unit tests for PromptAgent user copy injection."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from src.libs.llm.base_llm import ChatResponse
from src.listing.image_generation.dto import ProductAnalysis, TemplateField
from src.listing.image_generation.prompt_agent import PromptAgent


LONG_PROMPT = " ".join(["word"] * 120)


class TestPromptAgentCopyInjection:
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

"""Unit tests for listing_optimizer MCP tool and listing helpers."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.response.response_builder import MCPToolResponse
from src.libs.llm.base_llm import ChatResponse, Message
from src.listing.compliance import run_rules
from src.listing.rag_queries import build_listing_rag_query
from src.listing.seo import score_seo
from src.mcp_server.tools.listing_optimizer import (
    ListingDraft,
    ListingOptimizerTool,
    TOOL_NAME,
    register_tool,
)


class TestRagQueries:
    def test_build_listing_rag_query_unified_copy_and_compliance(self):
        q = build_listing_rag_query(
            "Water Bottle",
            "BPA-free; 32oz",
            "insulated flask",
        )
        assert "Water Bottle" in q
        assert "insulated flask" in q
        assert "listing copy" in q
        assert "seller policy" in q
        assert "prohibited claims" in q
        assert "compliance=" in q


class TestCompliance:
    def test_run_rules_passes_clean_draft(self):
        payload = {
            "platform": "Amazon",
            "titles": ["A" * 50, "B" * 50, "C" * 50],
            "bullets": ["b1", "b2", "b3", "b4", "b5"],
            "description": "Safe product description.",
            "backend_keywords": "word1 word2",
        }
        result = run_rules(payload)
        assert not any("best" in f.message for f in result.findings)

    def test_run_rules_flags_prohibited_word(self):
        payload = {
            "platform": "Amazon",
            "titles": ["The best water bottle ever"],
            "bullets": ["b1", "b2", "b3", "b4", "b5"],
            "description": "Desc",
            "backend_keywords": "kw",
        }
        result = run_rules(payload)
        assert result.errors


class TestSeo:
    def test_score_seo_keyword_coverage(self):
        seo = score_seo(
            "bottle, insulated",
            titles=["Insulated Steel Water Bottle 32oz"],
            bullets=["Keeps drinks cold"],
            description="Premium insulated bottle",
        )
        assert seo["keyword_coverage"] >= 5
        assert "title_score" in seo


class TestListingOptimizerTool:
    def test_execute_end_to_end_mocked(self):
        async def _run():
            mock_query = MagicMock()
            mock_query.execute = AsyncMock(
                return_value=MCPToolResponse(
                    content="RAG snippet about Amazon titles.",
                    citations=[],
                    is_empty=False,
                )
            )

            draft_json = {
                "titles": ["T1", "T2", "T3"],
                "bullets": ["B1", "B2", "B3", "B4", "B5"],
                "description": "Long desc.",
                "backend_keywords": "kw1 kw2",
            }

            mock_llm = MagicMock()
            mock_llm.chat.return_value = ChatResponse(
                content=__import__("json").dumps(draft_json),
                model="test",
            )

            tool = ListingOptimizerTool(
                settings=MagicMock(),
                query_tool=mock_query,
                llm=mock_llm,
            )
            tool._default_collection = lambda: "test_collection"  # type: ignore[method-assign]

            result = await tool.execute(
                product="Bottle",
                features="32oz",
                keywords="insulated bottle",
                skip_rag=False,
                compliance_llm=False,
            )

            assert not result.isError
            text = result.content[0].text
            assert "【标题】" in text
            assert "【五点描述】" in text
            assert "【合规检测报告】" in text
            assert "【SEO评分】" in text
            assert mock_query.execute.await_count == 1
            mock_llm.chat.assert_called_once()
            call_query = mock_query.execute.await_args_list[0].kwargs.get("query") or mock_query.execute.await_args_list[0].args[0]
            assert "listing copy" in call_query
            assert "prohibited claims" in call_query
            for call in mock_query.execute.await_args_list:
                assert call.kwargs.get("source") == "listing_optimizer"

        asyncio.run(_run())

    def test_format_final_output_structure(self):
        draft = ListingDraft(
            titles=["A", "B", "C"],
            bullets=["1", "2", "3", "4", "5"],
            description="Desc",
            backend_keywords="k1 k2",
        )
        out = ListingOptimizerTool.format_final_output(
            draft,
            "【合规检测报告】\n\n**总体状态**: 通过",
            {"title_score": 8, "keyword_coverage": 7, "suggestions": ["ok"]},
        )
        assert "⭐️ 1" in out
        assert "标题优化度：8/10" in out


class TestRegistration:
    def test_register_tool_adds_listing_optimizer(self):
        from src.mcp_server.protocol_handler import ProtocolHandler

        handler = ProtocolHandler(
            server_name="test-server",
            server_version="1.0.0",
        )
        register_tool(handler)
        assert TOOL_NAME in handler.tools

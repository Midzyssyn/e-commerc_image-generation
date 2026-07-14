"""Unit tests for listing_optimizer MCP tool and listing helpers."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.response.citation_generator import Citation
from src.core.response.response_builder import MCPToolResponse
from src.libs.llm.base_llm import ChatResponse, Message
from src.listing.compliance import run_rules
from src.listing.rag_queries import build_listing_rag_query
from src.listing.seo import score_seo
from src.mcp_server.tools.listing_optimizer import (
    GENERATION_SYSTEM_PROMPT,
    GENERATION_TEMPERATURE,
    ListingDraft,
    ListingOptimizerResult,
    ListingOptimizerTool,
    RAG_SNIPPET_MAX,
    RAG_USAGE_INSTRUCTION,
    TOOL_NAME,
    register_tool,
)


CONSTRAINTS_JSON = {
    "must_follow_rules": ["Title must be under 200 characters."],
    "style_hints": ["Use concise bullets"],
    "allowed_facts": ["32oz capacity"],
    "forbidden_claims": ["best"],
    "adopted_sources": ["amazon-rules.pdf"],
}

DRAFT_JSON = {
    "titles": ["T1", "T2", "T3"],
    "bullets": ["B1", "B2", "B3", "B4", "B5"],
    "description": "Long desc.",
    "backend_keywords": "kw1 kw2",
}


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
    def test_merge_chunks_keeps_highest_score(self):
        chunks_a = [
            {"source": "doc.pdf", "snippet": "same text prefix", "score": 0.7, "role": "STYLE"}
        ]
        chunks_b = [
            {"source": "doc.pdf", "snippet": "same text prefix", "score": 0.9, "role": "RULE"}
        ]
        merged = ListingOptimizerTool._merge_chunks([chunks_a, chunks_b])
        assert len(merged) == 1
        assert merged[0]["score"] == 0.9

    def test_format_rag_context_from_chunks_includes_role(self):
        context = ListingOptimizerTool._format_rag_context_from_chunks(
            [
                {
                    "source": "amazon-rules.pdf",
                    "score": 0.91,
                    "snippet": "Title must be under 200 characters.",
                    "role": "RULE",
                }
            ]
        )
        assert "[RULE|来源: amazon-rules.pdf]" in context
        assert "Title must be under 200 characters." in context

    def test_execute_end_to_end_mocked(self):
        async def _run():
            mock_query = MagicMock()
            mock_query.execute = AsyncMock(
                return_value=MCPToolResponse(
                    content="RAG snippet about Amazon titles.",
                    citations=[
                        Citation(
                            index=1,
                            chunk_id="chunk-1",
                            source="amazon-rules.pdf",
                            score=0.91,
                            text_snippet="Title must be under 200 characters.",
                        )
                    ],
                    is_empty=False,
                )
            )

            mock_llm = MagicMock()
            mock_llm.chat.side_effect = [
                ChatResponse(content=json.dumps(CONSTRAINTS_JSON), model="test"),
                ChatResponse(content=json.dumps(DRAFT_JSON), model="test"),
                ChatResponse(content=json.dumps({"warnings": []}), model="test"),
            ]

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
                grounding_audit=True,
            )

            assert isinstance(result, ListingOptimizerResult)
            assert not result.is_error
            text = result.text
            assert "【标题】" in text
            assert "【五点描述】" in text
            assert "【合规检测报告】" in text
            assert "【SEO评分】" in text
            assert result.rag_evidence.hit_count >= 1
            assert result.rag_evidence.chunks[0]["source"] == "amazon-rules.pdf"
            assert result.rag_evidence.chunks[0]["role"] == "RULE"
            assert len(result.rag_evidence.queries) >= 2
            assert result.rag_evidence.extracted_constraints == CONSTRAINTS_JSON
            assert RAG_USAGE_INSTRUCTION in result.rag_evidence.llm_context
            assert "Title must be under 200 characters." in result.rag_evidence.llm_context
            assert "### Listing 文案 / SEO / 合规参考" in result.rag_evidence.llm_context
            assert mock_query.execute.await_count >= 2
            assert mock_llm.chat.call_count == 3

            draft_call = mock_llm.chat.call_args_list[1]
            messages = draft_call[0][0]
            assert "已抽取约束" in messages[1].content
            assert draft_call[1]["temperature"] == GENERATION_TEMPERATURE

            for call in mock_query.execute.await_args_list:
                assert call.kwargs.get("source") == "listing_optimizer"

        asyncio.run(_run())

    def test_execute_grounding_warning_in_report(self):
        async def _run():
            mock_query = MagicMock()
            mock_query.execute = AsyncMock(
                return_value=MCPToolResponse(
                    content="RAG snippet",
                    citations=[
                        Citation(
                            index=1,
                            chunk_id="chunk-1",
                            source="amazon-rules.pdf",
                            score=0.91,
                            text_snippet="No medical claims.",
                        )
                    ],
                    is_empty=False,
                )
            )

            mock_llm = MagicMock()
            mock_llm.chat.side_effect = [
                ChatResponse(content=json.dumps(CONSTRAINTS_JSON), model="test"),
                ChatResponse(content=json.dumps(DRAFT_JSON), model="test"),
                ChatResponse(
                    content=json.dumps(
                        {
                            "warnings": [
                                {
                                    "field": "bullets[0]",
                                    "issue": "Unsupported claim",
                                    "unsupported_text": "FDA approved",
                                }
                            ]
                        }
                    ),
                    model="test",
                ),
            ]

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
                grounding_audit=True,
            )

            assert "Grounding:" in result.text
            assert result.rag_evidence.grounding_warnings
            assert result.rag_evidence.grounding_warnings[0]["field"] == "bullets[0]"

        asyncio.run(_run())

    def test_execute_skip_rag_marks_evidence_skipped(self):
        async def _run():
            mock_query = MagicMock()
            mock_query.execute = AsyncMock()

            mock_llm = MagicMock()
            mock_llm.chat.return_value = ChatResponse(
                content=json.dumps(DRAFT_JSON),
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
                skip_rag=True,
                compliance_llm=False,
            )

            assert result.rag_evidence.skipped is True
            assert result.rag_evidence.hit_count == 0
            assert RAG_USAGE_INSTRUCTION in result.rag_evidence.llm_context
            assert "RAG skipped by request." in result.rag_evidence.llm_context
            mock_query.execute.assert_not_called()
            mock_llm.chat.assert_called_once()

        asyncio.run(_run())

    def test_format_llm_rag_block_matches_user_prompt_section(self):
        block = ListingOptimizerTool._format_llm_rag_block(
            "### Listing 文案 / SEO / 合规参考\n[RULE|来源: doc.pdf] (score: 0.9000)\nSnippet text"
        )
        assert block.startswith(RAG_USAGE_INSTRUCTION)
        assert "### Listing 文案 / SEO / 合规参考" in block

    def test_format_rag_context_uses_600_char_snippet_cap(self):
        long_snippet = "x" * 800
        citations = [
            Citation(
                index=1,
                chunk_id="c1",
                source="doc.pdf",
                score=0.8,
                text_snippet=long_snippet,
            )
        ]
        context = ListingOptimizerTool._format_rag_context("", citations)
        assert "x" * RAG_SNIPPET_MAX in context
        assert "x" * (RAG_SNIPPET_MAX + 1) not in context

    def test_generation_system_prompt_requires_rag_grounding(self):
        assert "知识库中的规则/合规片段必须遵守" in GENERATION_SYSTEM_PROMPT
        assert "以知识库合规规则为准" in GENERATION_SYSTEM_PROMPT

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

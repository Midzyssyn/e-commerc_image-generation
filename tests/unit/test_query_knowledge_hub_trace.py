"""Tests for query_knowledge_hub trace recording and concurrent execute safety."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from src.core.response.response_builder import MCPToolResponse
from src.core.types import RetrievalResult
from src.mcp_server.tools.query_knowledge_hub import QueryKnowledgeHubTool


class _FakeHybridSearch:
    def search(self, query, top_k, filters=None, trace=None, return_details=False):
        if trace is not None:
            trace.record_stage(
                "query_processing",
                {
                    "method": "query_processor",
                    "original_query": query,
                    "keywords": query.split()[:5],
                },
                elapsed_ms=1.0,
            )
            trace.record_stage(
                "dense_retrieval",
                {"method": "dense", "result_count": 1, "chunks": []},
                elapsed_ms=2.0,
            )
        return [
            RetrievalResult(chunk_id="c1", score=0.9, text="hit", metadata={}),
        ]


def test_concurrent_execute_records_query_processing_stage(tmp_path):
    """Parallel RAG (listing_optimizer) must not produce empty-stage traces."""
    async def _run():
        tool = QueryKnowledgeHubTool(settings=MagicMock())
        tool._hybrid_search = _FakeHybridSearch()
        tool._initialized = True
        tool._current_collection = "test"

        collected: list = []

        def _fake_collect(trace):
            collected.append(trace.to_dict())

        with patch(
            "src.mcp_server.tools.query_knowledge_hub.TraceCollector"
        ) as mock_collector_cls:
            mock_collector_cls.return_value.collect.side_effect = _fake_collect
            with patch.object(
                tool,
                "_ensure_initialized",
                lambda collection: None,
            ):
                with patch.object(
                    tool._response_builder,
                    "build",
                    return_value=MCPToolResponse(
                        content="ok",
                        citations=[],
                        metadata={},
                        is_empty=False,
                    ),
                ):
                    await asyncio.gather(
                        tool.execute("query one", top_k=3, source="listing_optimizer"),
                        tool.execute("query two", top_k=3, source="listing_optimizer"),
                    )

        assert len(collected) == 2
        for trace_dict in collected:
            stage_names = [s["stage"] for s in trace_dict["stages"]]
            assert "query_processing" in stage_names, stage_names
            assert trace_dict["metadata"]["source"] == "listing_optimizer"

    asyncio.run(_run())


def test_execute_survives_successive_asyncio_run_loops():
    """Dashboard calls asyncio.run() per click; singleton lock must not stick to an old loop."""
    tool = QueryKnowledgeHubTool(settings=MagicMock())
    tool._hybrid_search = _FakeHybridSearch()
    tool._initialized = True
    tool._current_collection = "test"

    async def _once(label: str) -> MCPToolResponse:
        with patch(
            "src.mcp_server.tools.query_knowledge_hub.TraceCollector"
        ) as mock_collector_cls:
            mock_collector_cls.return_value.collect = MagicMock()
            with patch.object(tool, "_ensure_initialized", lambda collection: None):
                with patch.object(
                    tool._response_builder,
                    "build",
                    return_value=MCPToolResponse(
                        content=label,
                        citations=[],
                        metadata={},
                        is_empty=False,
                    ),
                ):
                    return await tool.execute(label, top_k=3, source="listing_optimizer")

    first = asyncio.run(_once("first click"))
    second = asyncio.run(_once("second click"))

    assert first.content == "first click"
    assert second.content == "second click"
    assert tool._lock_loop is None or not tool._lock_loop.is_running()


def test_execute_records_error_stage_on_init_failure(tmp_path):
    async def _run():
        tool = QueryKnowledgeHubTool(settings=MagicMock())

        collected: list = []

        with patch(
            "src.mcp_server.tools.query_knowledge_hub.TraceCollector"
        ) as mock_collector_cls:
            mock_collector_cls.return_value.collect.side_effect = (
                lambda t: collected.append(t.to_dict())
            )
            with patch.object(
                tool,
                "_ensure_initialized",
                side_effect=RuntimeError("init failed"),
            ):
                response = await tool.execute("broken query")

        assert response.is_empty
        assert len(collected) == 1
        trace_dict = collected[0]
        assert trace_dict["metadata"].get("error") == "init failed"
        assert any(s["stage"] == "error" for s in trace_dict["stages"])

    asyncio.run(_run())

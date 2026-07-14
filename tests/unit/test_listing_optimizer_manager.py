"""Unit tests for Listing Optimizer Manager dashboard page."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mcp_server.tools.listing_optimizer import (
    ListingOptimizerResult,
    RagEvidence,
    RAG_USAGE_INSTRUCTION,
)


SAMPLE_OUTPUT = """【标题】
1. Title One
2. Title Two
3. Title Three

【五点描述】
⭐️ Bullet 1
⭐️ Bullet 2
⭐️ Bullet 3
⭐️ Bullet 4
⭐️ Bullet 5

【产品描述】
Long product description here.

【后端关键词】
kw1 kw2 kw3

【合规检测报告】
✅ 合规检测通过

【SEO评分】
- 标题优化度：8/10
- 关键词覆盖度：7/10
- 建议：Add more keywords
"""

SAMPLE_RAG_EVIDENCE = RagEvidence(
    query="copy query | compliance query",
    queries=["copy query", "compliance query"],
    collection="default",
    hit_count=1,
    chunks=[
        {
            "source": "amazon-rules.pdf",
            "score": 0.91,
            "snippet": "Title must be under 200 characters.",
            "role": "RULE",
        }
    ],
    skipped=False,
    llm_context=(
        f"{RAG_USAGE_INSTRUCTION}\n\n"
        "### Listing 文案 / SEO / 合规参考\n"
        "[RULE|来源: amazon-rules.pdf] (score: 0.9100)\n"
        "Title must be under 200 characters."
    ),
    extracted_constraints={
        "must_follow_rules": ["Title must be under 200 characters."],
        "allowed_facts": ["32oz"],
        "style_hints": [],
        "forbidden_claims": [],
        "adopted_sources": ["amazon-rules.pdf"],
    },
    grounding_warnings=None,
)


def _sample_result(*, is_error: bool = False) -> ListingOptimizerResult:
    return ListingOptimizerResult(
        text=SAMPLE_OUTPUT,
        rag_evidence=SAMPLE_RAG_EVIDENCE,
        is_error=is_error,
    )


class TestParseListingOutput:
    def test_parse_listing_output_splits_sections(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        sections = lom._parse_listing_output(SAMPLE_OUTPUT)

        assert "Title One" in sections["titles"]
        assert "Bullet 1" in sections["bullets"]
        assert "Long product description" in sections["description"]
        assert "kw1 kw2 kw3" in sections["backend_keywords"]
        assert "合规检测通过" in sections["compliance"]
        assert "标题优化度" in sections["seo"]

    def test_parse_listing_output_empty_text(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        sections = lom._parse_listing_output("")
        assert sections["titles"] == ""
        assert sections["bullets"] == ""


class TestRunListingOptimizer:
    def test_run_listing_optimizer_returns_payload(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.mcp_server.tools.listing_optimizer.ListingOptimizerTool.execute",
            new_callable=AsyncMock,
            return_value=_sample_result(),
        ):
            payload = lom._run_listing_optimizer(
                product="Water Bottle",
                features="32oz",
                keywords="insulated bottle",
                platform="Amazon",
                collection="default",
                top_k=5,
                compliance_llm=False,
                skip_rag=False,
                grounding_audit=True,
                progress_bar=progress_bar,
                status_text=status_text,
            )

        assert payload is not None
        assert payload["passed"] is True
        assert payload["text"] == SAMPLE_OUTPUT
        assert "Title One" in payload["sections"]["titles"]
        assert payload["download_name"] == "listing_Water_Bottle.md"
        assert payload["rag_evidence"]["hit_count"] == 1
        assert payload["rag_evidence"]["chunks"][0]["source"] == "amazon-rules.pdf"
        assert RAG_USAGE_INSTRUCTION in payload["rag_evidence"]["llm_context"]
        status_text.success.assert_called_once()

    def test_run_listing_optimizer_compliance_failed(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.mcp_server.tools.listing_optimizer.ListingOptimizerTool.execute",
            new_callable=AsyncMock,
            return_value=_sample_result(is_error=True),
        ):
            payload = lom._run_listing_optimizer(
                product="Bottle",
                features="32oz",
                keywords="bottle",
                platform="Amazon",
                collection="default",
                top_k=5,
                compliance_llm=False,
                skip_rag=False,
                grounding_audit=True,
                progress_bar=progress_bar,
                status_text=status_text,
            )

        assert payload is not None
        assert payload["passed"] is False
        status_text.warning.assert_called_once()

    def test_run_listing_optimizer_handles_failure(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.mcp_server.tools.listing_optimizer.ListingOptimizerTool.execute",
            new_callable=AsyncMock,
            side_effect=RuntimeError("LLM unavailable"),
        ):
            payload = lom._run_listing_optimizer(
                product="Bottle",
                features="32oz",
                keywords="bottle",
                platform="Amazon",
                collection="default",
                top_k=5,
                compliance_llm=False,
                skip_rag=False,
                grounding_audit=True,
                progress_bar=progress_bar,
                status_text=status_text,
            )

        assert payload is None
        status_text.error.assert_called_once()


class TestListingHistory:
    def test_build_listing_snapshot_includes_rag_evidence(self) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        payload = {
            "text": "listing text",
            "passed": True,
            "sections": {},
            "product": "Water Bottle",
            "platform": "Amazon",
            "collection": "default",
            "download_name": "listing_Water_Bottle.md",
            "rag_evidence": SAMPLE_RAG_EVIDENCE.to_dict(),
        }
        snapshot = lom._build_listing_snapshot(
            product="Water Bottle",
            features="32oz",
            keywords="insulated bottle",
            platform="Amazon",
            collection="default",
            top_k=5,
            compliance_llm=False,
            skip_rag=False,
            grounding_audit=True,
            payload=payload,
        )

        assert snapshot["result"]["rag_evidence"]["hit_count"] == 1
        assert snapshot["input"]["product"] == "Water Bottle"

    def test_restore_listing_session_writes_session_state(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom
        from src.listing.listing_session_store import clear_listing_sessions, save_listing_session

        db_path = tmp_path / "listing_sessions.db"
        monkeypatch.setattr(
            "src.listing.listing_session_store.LISTING_SESSIONS_DB_PATH",
            db_path,
        )
        clear_listing_sessions()

        snapshot = {
            "title": "Water Bottle",
            "input": {
                "product": "Water Bottle",
                "features": "32oz",
                "keywords": "insulated bottle",
                "platform": "Amazon",
                "collection": "default",
                "top_k": 5,
                "compliance_llm": False,
                "skip_rag": False,
            },
            "result": {
                "text": SAMPLE_OUTPUT,
                "passed": True,
                "sections": {},
                "product": "Water Bottle",
                "platform": "Amazon",
                "collection": "default",
                "download_name": "listing_Water_Bottle.md",
                "rag_evidence": SAMPLE_RAG_EVIDENCE.to_dict(),
            },
        }

        fake_state: dict = {
            "operator_id": "alice",
            "dashboard_authenticated": True,
        }
        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)

        record = save_listing_session(snapshot, operator_id="alice")
        assert lom.restore_listing_session(record.id) is True

        assert fake_state["listing_product"] == "Water Bottle"
        assert fake_state["listing_features"] == "32oz"
        assert fake_state["listing_keywords"] == "insulated bottle"
        assert fake_state["listing_optimizer_result"]["rag_evidence"]["hit_count"] == 1
        assert fake_state["current_listing_session_id"] == record.id

    def test_persist_listing_generation_saves_record(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.observability.dashboard.pages import listing_optimizer_manager as lom

        fake_state: dict = {
            "operator_id": "alice",
            "dashboard_authenticated": True,
        }
        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)

        payload = {
            "text": SAMPLE_OUTPUT,
            "passed": True,
            "sections": {},
            "product": "Water Bottle",
            "platform": "Amazon",
            "collection": "default",
            "download_name": "listing_Water_Bottle.md",
            "rag_evidence": SAMPLE_RAG_EVIDENCE.to_dict(),
        }

        with patch(
            "src.observability.dashboard.pages.listing_optimizer_manager.save_listing_session"
        ) as mock_save:
            mock_save.return_value = MagicMock(id="saved123")
            record = lom._persist_listing_generation(
                product="Water Bottle",
                features="32oz",
                keywords="insulated bottle",
                platform="Amazon",
                collection="default",
                top_k=5,
                compliance_llm=False,
                skip_rag=False,
                grounding_audit=True,
                payload=payload,
            )

        assert record.id == "saved123"
        mock_save.assert_called_once()
        assert mock_save.call_args.kwargs.get("operator_id") == "alice"
        saved_snapshot = mock_save.call_args[0][0]
        assert saved_snapshot["result"]["rag_evidence"]["hit_count"] == 1
        assert fake_state["current_listing_session_id"] == "saved123"

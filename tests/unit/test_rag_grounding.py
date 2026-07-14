"""Unit tests for RAG grounding helpers."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from src.libs.llm.base_llm import ChatResponse
from src.listing.rag_grounding import (
    EMPTY_CONSTRAINTS,
    audit_listing_grounding,
    extract_rag_constraints,
    normalize_constraints,
)
from src.listing.rag_queries import (
    build_category_rag_query,
    build_compliance_rag_query,
    build_copy_rag_query,
    infer_chunk_role,
)


class TestRagQueries:
    def test_build_copy_rag_query_includes_product_and_keywords(self) -> None:
        query = build_copy_rag_query(
            "Water Bottle",
            "BPA-free; 32oz; leak proof",
            "insulated flask",
        )
        assert "Water Bottle" in query
        assert "insulated flask" in query
        assert "listing copy" in query
        assert "BPA-free" in query

    def test_build_compliance_rag_query_focuses_on_policy(self) -> None:
        query = build_compliance_rag_query("Water Bottle", "Amazon")
        assert "seller policy" in query
        assert "prohibited claims" in query
        assert "Water Bottle" in query

    def test_build_category_rag_query_uses_top_features(self) -> None:
        query = build_category_rag_query(
            "Water Bottle",
            "A; B; C; D",
            "Amazon",
        )
        assert "attribute requirements" in query
        assert "A" in query
        assert "D" not in query

    def test_infer_chunk_role_by_query_kind(self) -> None:
        assert infer_chunk_role("doc.pdf", "compliance") == "RULE"
        assert infer_chunk_role("doc.pdf", "category") == "FACT"
        assert infer_chunk_role("amazon-policy.pdf", "copy") == "RULE"
        assert infer_chunk_role("style-guide.pdf", "copy") == "STYLE"


class TestNormalizeConstraints:
    def test_normalize_constraints_coerces_lists(self) -> None:
        data = normalize_constraints(
            {
                "must_follow_rules": "No medical claims",
                "style_hints": ["Use short bullets"],
                "allowed_facts": [],
                "forbidden_claims": None,
                "adopted_sources": ["rules.pdf"],
            }
        )
        assert data["must_follow_rules"] == ["No medical claims"]
        assert data["style_hints"] == ["Use short bullets"]
        assert data["forbidden_claims"] == []
        assert data["adopted_sources"] == ["rules.pdf"]


class TestExtractRagConstraints:
    def test_extract_rag_constraints_parses_llm_json(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "must_follow_rules": ["Title under 200 chars"],
                    "style_hints": ["Lead with brand"],
                    "allowed_facts": ["32oz capacity"],
                    "forbidden_claims": ["best"],
                    "adopted_sources": ["amazon-rules.pdf"],
                }
            ),
            model="test",
        )

        result = extract_rag_constraints(
            mock_llm,
            "Bottle",
            "32oz",
            "insulated",
            "Amazon",
            "[RULE|来源: amazon-rules.pdf] Title under 200 chars",
        )

        assert result["must_follow_rules"] == ["Title under 200 chars"]
        assert result["allowed_facts"] == ["32oz capacity"]
        mock_llm.chat.assert_called_once()

    def test_extract_rag_constraints_returns_empty_on_parse_error(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content="not json", model="test")

        result = extract_rag_constraints(
            mock_llm,
            "Bottle",
            "32oz",
            "insulated",
            "Amazon",
            "context",
        )

        assert result == {key: [] for key in EMPTY_CONSTRAINTS}


class TestAuditListingGrounding:
    def test_audit_listing_grounding_maps_warnings_to_findings(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "warnings": [
                        {
                            "field": "bullets[0]",
                            "issue": "Unsupported FDA claim",
                            "unsupported_text": "FDA approved",
                        }
                    ]
                }
            ),
            model="test",
        )

        findings = audit_listing_grounding(
            mock_llm,
            {
                "titles": ["T1", "T2", "T3"],
                "bullets": ["FDA approved bottle", "B2", "B3", "B4", "B5"],
                "description": "Desc",
                "backend_keywords": "kw",
            },
            {"allowed_facts": ["32oz"], "must_follow_rules": [], "style_hints": [], "forbidden_claims": [], "adopted_sources": []},
            "Bottle",
            "32oz",
            "insulated",
            ["Title under 200 chars"],
        )

        assert len(findings) == 1
        assert findings[0].level == "warning"
        assert findings[0].field == "bullets[0]"
        assert "Grounding:" in findings[0].message
        assert "FDA approved" in findings[0].message

    def test_audit_listing_grounding_empty_warnings(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps({"warnings": []}),
            model="test",
        )

        findings = audit_listing_grounding(
            mock_llm,
            {
                "titles": ["T1", "T2", "T3"],
                "bullets": ["B1", "B2", "B3", "B4", "B5"],
                "description": "Desc",
                "backend_keywords": "kw",
            },
            {key: [] for key in EMPTY_CONSTRAINTS},
            "Bottle",
            "32oz",
            "insulated",
            [],
        )

        assert findings == []

"""RAG retrieval query builders for listing optimization (skill: rag-knowledge-guide)."""

from __future__ import annotations

import re
from typing import Literal

QueryKind = Literal["copy", "compliance", "category"]
ChunkRole = Literal["RULE", "STYLE", "FACT"]

_RULE_SOURCE_KEYWORDS = (
    "compliance",
    "policy",
    "prohibited",
    "rule",
    "guideline",
    "regulation",
)


def _top_features(features: str, max_items: int = 3) -> str:
    parts = re.split(r"[;\n,|]+", (features or "").strip())
    items = [p.strip() for p in parts if p.strip()]
    return "; ".join(items[:max_items])


def build_copy_rag_query(
    product: str,
    features: str,
    keywords: str,
    platform: str = "Amazon",
    task: str = "Generate Amazon listing (title, bullets, description)",
) -> str:
    """Template A — copy structure, SEO, and listing format."""
    top_features = _top_features(features)
    return (
        f"{platform} listing copy best practices SEO title bullet description: "
        f'product={product}; key_features={top_features}; '
        f"keywords={keywords}; "
        f"output=title bullets description search terms; "
        f"task={task}"
    )


def build_compliance_rag_query(
    product: str,
    platform: str = "Amazon",
    category_hint: str = "",
) -> str:
    """Template B — prohibited claims and platform seller policy."""
    category_part = f" category={category_hint};" if category_hint.strip() else ""
    return (
        f"{platform} seller policy prohibited claims title bullet rules:{category_part} "
        f"product_type={product}; "
        f"compliance=prohibited claims superlatives medical pricing contact info"
    )


def build_category_rag_query(
    product: str,
    features: str,
    platform: str = "Amazon",
) -> str:
    """Template C — category attributes and common listing mistakes."""
    top_features = _top_features(features)
    return (
        f"{product} attribute requirements and common listing mistakes on {platform}: "
        f"key_features={top_features}"
    )


def build_listing_rag_query(
    product: str,
    features: str,
    keywords: str,
    platform: str = "Amazon",
    task: str = "Generate Amazon listing (title, bullets, description)",
) -> str:
    """Unified retrieval query (legacy); prefer multi-query builders for listing flow."""
    return (
        f"{platform} listing copy SEO best practices and seller policy compliance "
        f"prohibited claims title bullet rules: "
        f'product="{product}"; features={features}; '
        f"keywords={keywords}; "
        f"output=title bullets description search terms; "
        f"compliance=prohibited claims title bullet product description rules; "
        f"task={task}"
    )


def infer_chunk_role(source: str, query_kind: str) -> ChunkRole:
    """Infer chunk role from retrieval intent and source filename."""
    source_lower = (source or "").lower()
    if query_kind == "compliance":
        return "RULE"
    if query_kind == "category":
        return "FACT"
    if any(keyword in source_lower for keyword in _RULE_SOURCE_KEYWORDS):
        return "RULE"
    return "STYLE"

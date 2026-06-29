"""RAG retrieval query builders for listing optimization (skill: rag-knowledge-guide)."""

from __future__ import annotations


def build_listing_rag_query(
    product: str,
    features: str,
    keywords: str,
    platform: str = "Amazon",
    task: str = "Generate Amazon listing (title, bullets, description)",
) -> str:
    """Unified retrieval query: copy / structure / SEO + platform compliance policy."""
    return (
        f"{platform} listing copy SEO best practices and seller policy compliance "
        f"prohibited claims title bullet rules: "
        f'product="{product}"; features={features}; '
        f"keywords={keywords}; "
        f"output=title bullets description search terms; "
        f"compliance=prohibited claims title bullet product description rules; "
        f"task={task}"
    )

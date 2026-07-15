"""Modular RAG Dashboard – multi-page Streamlit application.

Entry-point: ``streamlit run src/observability/dashboard/app.py`` (default port 8502 via ``.streamlit/config.toml``)

Alternatively: ``python scripts/start_dashboard.py``

Pages are registered via ``st.navigation()`` and rendered by their
respective modules under ``pages/``.  Pages not yet implemented show
a placeholder message.
"""

from __future__ import annotations

import streamlit as st


# ── Page definitions ─────────────────────────────────────────────────

def _page_overview() -> None:
    from src.observability.dashboard.pages.overview import render
    render()


def _page_data_browser() -> None:
    from src.observability.dashboard.pages.data_browser import render
    render()


def _page_ingestion_manager() -> None:
    from src.observability.dashboard.pages.ingestion_manager import render
    render()


def _page_ingestion_traces() -> None:
    from src.observability.dashboard.pages.ingestion_traces import render
    render()


def _page_query_traces() -> None:
    from src.observability.dashboard.pages.query_traces import render
    render()


def _page_evaluation_panel() -> None:
    from src.observability.dashboard.pages.evaluation_panel import render
    render()


def _page_copy_analysis_manager() -> None:
    from src.observability.dashboard.pages.copy_analysis_manager import render
    render()


def _page_listing_optimizer_manager() -> None:
    from src.observability.dashboard.pages.listing_optimizer_manager import render
    render()


def _page_product_image_manager() -> None:
    from src.observability.dashboard.pages.product_image_manager import render
    render()


def _page_advertising_overview() -> None:
    from src.observability.dashboard.pages.advertising_overview import render
    render()


# ── Navigation ───────────────────────────────────────────────────────

pages = [
    st.Page(_page_overview, title="Overview", icon="📊", default=True),
    st.Page(_page_data_browser, title="Data Browser", icon="🔍"),
    st.Page(_page_ingestion_manager, title="Ingestion Manager", icon="📥"),
    st.Page(_page_copy_analysis_manager, title="Copy Analysis Manager", icon="📋"),
    st.Page(_page_listing_optimizer_manager, title="Listing 优化", icon="🛒"),
    st.Page(_page_product_image_manager, title="商品图生成", icon="🖼️"),
    st.Page(_page_advertising_overview, title="广告辅助", icon="📢"),
    st.Page(_page_ingestion_traces, title="Ingestion Traces", icon="🔬"),
    st.Page(_page_query_traces, title="Query Traces", icon="🔎"),
    st.Page(_page_evaluation_panel, title="Evaluation Panel", icon="📏"),
]


def main() -> None:
    st.set_page_config(
        page_title="Modular RAG Dashboard",
        page_icon="📊",
        layout="wide",
    )

    from src.observability.dashboard.auth import require_login

    require_login()

    nav = st.navigation(pages)
    nav.run()


if __name__ == "__main__":
    main()
else:
    # When run directly via `streamlit run app.py`
    main()

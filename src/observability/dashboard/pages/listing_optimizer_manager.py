"""Listing Optimizer Manager page – generate e-commerce listing copy via RAG + LLM.

Layout:
1. Product info form (product, features, keywords) + advanced options
2. Generate button → progress bar
3. Structured result tabs + download Markdown
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any, Dict, Optional

import streamlit as st

from src.listing.listing_session_store import (
    LISTING_HISTORY_UI_LIMIT,
    ListingSessionRecord,
    delete_listing_session,
    list_listing_sessions,
    save_listing_session,
)
from src.observability.dashboard.auth import current_operator_id

_STAGE_LABELS = {
    "rag": "🔍 知识库检索中…",
    "llm": "✍️ LLM 生成文案中…",
    "compliance": "✅ 合规校验中…",
    "seo": "📊 SEO 评分中…",
}

_SECTION_MARKERS = [
    ("titles", "【标题】"),
    ("bullets", "【五点描述】"),
    ("description", "【产品描述】"),
    ("backend_keywords", "【后端关键词】"),
    ("compliance", "【合规检测报告】"),
    ("seo", "【SEO评分】"),
]

_TAB_LABELS = {
    "titles": "标题",
    "bullets": "五点描述",
    "description": "产品描述",
    "backend_keywords": "后端关键词",
    "compliance": "合规报告",
    "seo": "SEO评分",
}

DEFAULT_LISTING_SESSION_TITLE = "未命名 Listing"
_LISTING_TITLE_MAX_LEN = 40
_LISTING_CARD_TITLE_MAX_LEN = 28


def _generate_listing_session_title(product: str) -> str:
    first_line = str(product or "").strip().splitlines()[0].strip()
    if first_line:
        return first_line[:_LISTING_TITLE_MAX_LEN]
    return DEFAULT_LISTING_SESSION_TITLE


def _format_listing_timestamp(ts: str) -> str:
    value = str(ts or "").strip()
    if not value:
        return ""
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value[:16] if len(value) >= 16 else value


def _truncate_listing_title(title: str, max_len: int = _LISTING_CARD_TITLE_MAX_LEN) -> str:
    text = str(title or "").strip() or DEFAULT_LISTING_SESSION_TITLE
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def _build_listing_snapshot(
    *,
    product: str,
    features: str,
    keywords: str,
    platform: str,
    collection: str,
    top_k: int,
    compliance_llm: bool,
    skip_rag: bool,
    grounding_audit: bool,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "title": _generate_listing_session_title(product),
        "input": {
            "product": product,
            "features": features,
            "keywords": keywords,
            "platform": platform,
            "collection": collection,
            "top_k": int(top_k),
            "compliance_llm": bool(compliance_llm),
            "skip_rag": bool(skip_rag),
            "grounding_audit": bool(grounding_audit),
        },
        "result": dict(payload),
    }


def _apply_listing_snapshot_to_session(snapshot: Dict[str, Any]) -> None:
    input_data = snapshot.get("input") or {}
    result = snapshot.get("result") or {}

    st.session_state["listing_product"] = str(input_data.get("product") or "")
    st.session_state["listing_features"] = str(input_data.get("features") or "")
    st.session_state["listing_keywords"] = str(input_data.get("keywords") or "")
    st.session_state["listing_platform"] = str(input_data.get("platform") or "Amazon")
    st.session_state["listing_collection"] = str(input_data.get("collection") or "default")
    st.session_state["listing_top_k"] = int(input_data.get("top_k") or 5)
    st.session_state["listing_compliance_llm"] = bool(input_data.get("compliance_llm"))
    st.session_state["listing_skip_rag"] = bool(input_data.get("skip_rag"))
    st.session_state["listing_grounding_audit"] = bool(
        input_data.get("grounding_audit", True)
    )
    st.session_state["listing_optimizer_result"] = dict(result)
    st.session_state["current_listing_session_id"] = str(snapshot.get("id") or "")


def restore_listing_session(session_id: str) -> bool:
    from src.listing.listing_session_store import get_listing_session

    record = get_listing_session(session_id, operator_id=current_operator_id())
    if record is None:
        return False
    _apply_listing_snapshot_to_session(record.snapshot)
    return True


def _listing_rag_meta_label(rag_evidence: Dict[str, Any]) -> str:
    if rag_evidence.get("skipped"):
        return "已跳过 RAG"
    hit_count = int(rag_evidence.get("hit_count") or 0)
    return f"RAG 命中 {hit_count} 条"


def _render_listing_history_card(
    record: ListingSessionRecord,
    current_id: Optional[str],
) -> None:
    snapshot = record.snapshot or {}
    input_data = snapshot.get("input") or {}
    result = snapshot.get("result") or {}
    rag_evidence = result.get("rag_evidence") or {}

    platform = str(input_data.get("platform") or result.get("platform") or "—")
    collection = str(input_data.get("collection") or result.get("collection") or "—")
    compliance_label = "合规通过" if result.get("passed") else "合规未通过"
    meta = (
        f"{_format_listing_timestamp(record.updated_at)} · {platform} · "
        f"{collection} · {compliance_label} · {_listing_rag_meta_label(rag_evidence)}"
    )
    if record.id == current_id:
        meta += " · 当前"

    with st.container(border=True):
        st.markdown(f"**{_truncate_listing_title(record.title)}**")
        st.caption(meta)
        restore_col, delete_col = st.columns(2)
        with restore_col:
            if st.button(
                "恢复",
                key=f"btn_restore_listing_{record.id}",
                width="stretch",
            ):
                if restore_listing_session(record.id):
                    st.session_state["listing_history_open"] = False
                    st.success("生成历史已恢复")
                    st.rerun()
                else:
                    st.error("恢复失败，记录可能已损坏。")
        with delete_col:
            if st.button(
                "删除",
                key=f"btn_delete_listing_{record.id}",
                width="stretch",
            ):
                delete_listing_session(record.id, operator_id=current_operator_id())
                if st.session_state.get("current_listing_session_id") == record.id:
                    st.session_state.pop("current_listing_session_id", None)
                st.rerun()


def _render_listing_history_panel() -> None:
    if not st.session_state.get("listing_history_open"):
        return

    with st.container(border=True):
        st.markdown("**生成历史**")
        sessions = list_listing_sessions(
            operator_id=current_operator_id(),
            limit=LISTING_HISTORY_UI_LIMIT,
        )
        if not sessions:
            st.caption("暂无生成历史。成功生成 Listing 后会自动保存。")
            return

        current_id = st.session_state.get("current_listing_session_id")
        for index in range(0, len(sessions), 2):
            col_left, col_right = st.columns(2, gap="small")
            with col_left:
                _render_listing_history_card(sessions[index], current_id)
            if index + 1 < len(sessions):
                with col_right:
                    _render_listing_history_card(sessions[index + 1], current_id)


def _persist_listing_generation(
    *,
    product: str,
    features: str,
    keywords: str,
    platform: str,
    collection: str,
    top_k: int,
    compliance_llm: bool,
    skip_rag: bool,
    grounding_audit: bool,
    payload: Dict[str, Any],
) -> ListingSessionRecord:
    snapshot = _build_listing_snapshot(
        product=product,
        features=features,
        keywords=keywords,
        platform=platform,
        collection=collection,
        top_k=top_k,
        compliance_llm=compliance_llm,
        skip_rag=skip_rag,
        grounding_audit=grounding_audit,
        payload=payload,
    )
    record = save_listing_session(snapshot, operator_id=current_operator_id())
    st.session_state["current_listing_session_id"] = record.id
    return record


def _parse_listing_output(text: str) -> Dict[str, str]:
    """Split formatted listing output into named sections."""
    sections: Dict[str, str] = {key: "" for key, _ in _SECTION_MARKERS}
    if not text:
        return sections

    positions: list[tuple[int, str, str]] = []
    for key, marker in _SECTION_MARKERS:
        idx = text.find(marker)
        if idx >= 0:
            positions.append((idx, key, marker))

    positions.sort(key=lambda item: item[0])
    for i, (start, key, marker) in enumerate(positions):
        content_start = start + len(marker)
        content_end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        sections[key] = text[content_start:content_end].strip()

    return sections


def _safe_filename_stem(product: str) -> str:
    stem = re.sub(r"[^\w\-]+", "_", (product or "listing").strip(), flags=re.UNICODE)
    stem = stem.strip("_") or "listing"
    return stem[:60]


def _list_collection_options() -> list[str]:
    from src.observability.dashboard.services.data_service import DataService

    try:
        collections = DataService().list_collections()
    except Exception:
        collections = []
    if "default" not in collections:
        collections.insert(0, "default")
    return collections


def _default_collection() -> str:
    from src.core.settings import load_settings

    try:
        return getattr(load_settings().vector_store, "collection_name", "default")
    except Exception:
        return "default"


def _run_listing_optimizer(
    product: str,
    features: str,
    keywords: str,
    platform: str,
    collection: str,
    top_k: int,
    compliance_llm: bool,
    skip_rag: bool,
    grounding_audit: bool,
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
) -> Optional[Dict[str, Any]]:
    """Run listing generation pipeline and return result payload."""
    from src.mcp_server.tools.listing_optimizer import ListingOptimizerTool

    progress_bar.progress(0.05, text="准备中…")
    status_text.caption("准备中…")

    if not skip_rag:
        progress_bar.progress(0.15, text=_STAGE_LABELS["rag"])
        status_text.caption(_STAGE_LABELS["rag"])
    else:
        progress_bar.progress(0.15, text="⏭️ 跳过 RAG 检索…")
        status_text.caption("⏭️ 跳过 RAG 检索…")

    progress_bar.progress(0.35, text=_STAGE_LABELS["llm"])
    status_text.caption(_STAGE_LABELS["llm"])

    tool = ListingOptimizerTool()

    try:
        result = asyncio.run(
            tool.execute(
                product=product,
                features=features,
                keywords=keywords,
                platform=platform,
                collection=collection or None,
                top_k=top_k,
                compliance_llm=compliance_llm,
                skip_rag=skip_rag,
                grounding_audit=grounding_audit,
            )
        )

        progress_bar.progress(0.75, text=_STAGE_LABELS["compliance"])
        status_text.caption(_STAGE_LABELS["compliance"])

        progress_bar.progress(0.9, text=_STAGE_LABELS["seo"])
        status_text.caption(_STAGE_LABELS["seo"])

        text = result.text
        passed = not result.is_error
        sections = _parse_listing_output(text)

        progress_bar.progress(1.0, text="✅ 完成")
        if passed:
            status_text.success("Listing 生成完成，合规检测通过。")
        else:
            status_text.warning("Listing 已生成，但合规检测发现问题，请查看合规报告。")

        return {
            "text": text,
            "passed": passed,
            "sections": sections,
            "product": product,
            "platform": platform,
            "collection": collection,
            "download_name": f"listing_{_safe_filename_stem(product)}.md",
            "rag_evidence": result.rag_evidence.to_dict(),
        }
    except Exception as exc:
        status_text.error(f"Listing 生成失败: {exc}")
        return None


def _render_rag_evidence_section(rag_evidence: Dict[str, Any]) -> None:
    """Show retrieval summary passed to the LLM for this generation run."""
    constraints = rag_evidence.get("extracted_constraints") or {}
    grounding_warnings = rag_evidence.get("grounding_warnings") or []

    if constraints and any(constraints.get(key) for key in (
        "must_follow_rules",
        "style_hints",
        "allowed_facts",
        "forbidden_claims",
    )):
        with st.expander("已抽取 RAG 约束", expanded=False):
            for label, key in (
                ("必须遵守规则", "must_follow_rules"),
                ("可写入事实", "allowed_facts"),
                ("话术/结构参考", "style_hints"),
                ("禁止表述", "forbidden_claims"),
            ):
                items = constraints.get(key) or []
                if items:
                    st.markdown(f"**{label}**")
                    for item in items:
                        st.markdown(f"- {item}")

    if grounding_warnings:
        st.warning("Grounding 审计发现以下可能未 grounded 的表述（不阻断输出）：")
        for warning in grounding_warnings:
            field = str(warning.get("field") or "grounding")
            issue = str(warning.get("issue") or "")
            st.markdown(f"- `[{field}]` {issue}")

    with st.expander("RAG 检索摘要", expanded=True):
        if rag_evidence.get("skipped"):
            st.info("本次生成已跳过 RAG 检索，仅使用用户输入与 LLM 生成。")
            llm_context = str(rag_evidence.get("llm_context") or "").strip()
            if llm_context:
                with st.expander("传给 LLM 的完整 RAG 上下文", expanded=False):
                    st.code(llm_context, language=None)
            return

        hit_count = int(rag_evidence.get("hit_count") or 0)
        collection = str(rag_evidence.get("collection") or "—")
        queries = rag_evidence.get("queries") or []
        query = str(rag_evidence.get("query") or "").strip()
        if not queries and query:
            queries = [query]

        query_label = ""
        if len(queries) == 1:
            query_label = queries[0][:120] + ("…" if len(queries[0]) > 120 else "")
        elif len(queries) > 1:
            query_label = f"{len(queries)} 路检索"

        st.caption(
            f"Collection: `{collection}` · 命中 **{hit_count}** 条"
            + (f" · Query: `{query_label}`" if query_label else "")
        )

        if hit_count == 0:
            st.warning(
                "知识库未返回命中结果，生成主要依赖用户输入。"
                "请检查 Collection 是否有相关文档，或在 Query Traces 查看详情。"
            )
            llm_context = str(rag_evidence.get("llm_context") or "").strip()
            if llm_context:
                with st.expander("传给 LLM 的完整 RAG 上下文", expanded=False):
                    st.code(llm_context, language=None)
            return

        st.caption(
            "以下为传给 LLM 的检索片段（与 prompt 中 snippet 长度一致，至多 600 字/条）。"
        )

        for index, chunk in enumerate(rag_evidence.get("chunks") or [], start=1):
            source = str(chunk.get("source") or "—")
            score = chunk.get("score")
            score_label = f"{score:.4f}" if isinstance(score, (int, float)) else "—"
            role = str(chunk.get("role") or "STYLE")
            snippet = str(chunk.get("snippet") or "").strip()
            with st.container(border=True):
                st.markdown(f"**{index}. [{role}] {source}** · score `{score_label}`")
                if snippet:
                    st.text(snippet)
                else:
                    st.caption("（无片段文本）")

    llm_context = str(rag_evidence.get("llm_context") or "").strip()
    if llm_context:
        with st.expander("传给 LLM 的完整 RAG 上下文", expanded=False):
            st.code(llm_context, language=None)


def _render_result_section(result: Dict[str, Any]) -> None:
    """Render structured listing result with tabs and download."""
    if result.get("passed"):
        st.success("合规检测通过")
    else:
        st.warning("合规检测未完全通过，请查看合规报告")

    col_a, col_b, col_c = st.columns(3)
    col_a.metric("商品", result.get("product", "—"))
    col_b.metric("平台", result.get("platform", "—"))
    col_c.metric("知识库", result.get("collection", "—"))

    _render_rag_evidence_section(result.get("rag_evidence") or {})

    sections = result.get("sections") or {}
    tab_labels = [_TAB_LABELS[key] for key, _ in _SECTION_MARKERS]
    tabs = st.tabs(tab_labels)

    for tab, (key, _) in zip(tabs, _SECTION_MARKERS):
        with tab:
            content = sections.get(key, "").strip()
            if content:
                st.markdown(content)
            else:
                st.info("（无内容）")

    with st.expander("原始 Markdown", expanded=False):
        st.code(result.get("text", ""), language="markdown")

    st.download_button(
        label="⬇️ 下载 Listing Markdown",
        data=result.get("text", "").encode("utf-8"),
        file_name=result.get("download_name", "listing.md"),
        mime="text/markdown",
        key="btn_download_listing_optimizer",
    )


def render() -> None:
    """Render the Listing Optimizer Manager page."""
    st.header("🛒 Listing 优化")

    st.markdown(
        "填写商品信息后，系统将自动执行 **RAG 知识库检索 → LLM 文案生成 → "
        "合规校验 → SEO 评分**，输出标题、五点描述、产品描述与后端关键词。"
    )

    history_col = st.columns([4, 1])[1]
    with history_col:
        if st.button("生成历史", key="btn_listing_history", width="stretch"):
            st.session_state["listing_history_open"] = not st.session_state.get(
                "listing_history_open", False
            )

    _render_listing_history_panel()

    st.subheader("商品信息")

    with st.container(border=True):
        product = st.text_input(
            "商品名称 (Product) *",
            value="",
            key="listing_product",
            placeholder="例如：Insulated Stainless Steel Water Bottle",
        )
        features = st.text_area(
            "卖点 / 特性 (Features) *",
            value="",
            height=120,
            key="listing_features",
            placeholder="例如：32oz capacity, BPA-free, double-wall vacuum insulation",
        )
        keywords = st.text_area(
            "SEO 关键词 (Keywords) *",
            value="",
            height=80,
            key="listing_keywords",
            placeholder="例如：insulated bottle, stainless steel, leak proof",
        )

    with st.expander("高级选项", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            platform = st.text_input(
                "平台",
                value="Amazon",
                key="listing_platform",
            )
            top_k = st.number_input(
                "RAG Top-K",
                min_value=1,
                max_value=20,
                value=5,
                key="listing_top_k",
            )
        with col2:
            collections = _list_collection_options()
            default_coll = _default_collection()
            default_idx = collections.index(default_coll) if default_coll in collections else 0
            collection = st.selectbox(
                "知识库 Collection",
                options=collections,
                index=default_idx,
                key="listing_collection",
            )
            compliance_llm = st.checkbox(
                "启用 LLM 语义合规复审",
                value=False,
                key="listing_compliance_llm",
                help="规则检测通过后再调用 LLM 做语义合规审查（更慢，消耗更多 token）。",
            )
            skip_rag = st.checkbox(
                "跳过 RAG 检索",
                value=False,
                key="listing_skip_rag",
                help="不推荐。跳过知识库参考，仅依赖 LLM 与输入信息生成。",
            )
            grounding_audit = st.checkbox(
                "启用 RAG Grounding 审计",
                value=True,
                key="listing_grounding_audit",
                help="生成后对照 RAG 与用户输入检查未支持表述，仅写入 warning，不阻断输出。",
            )

    can_generate = bool(product.strip() and features.strip() and keywords.strip())
    if not can_generate:
        st.caption("请填写商品名称、卖点和关键词后点击生成。")

    if st.button("🚀 生成 Listing", key="btn_listing_optimizer", disabled=not can_generate):
        progress_bar = st.progress(0, text="准备中…")
        status_text = st.empty()
        payload = _run_listing_optimizer(
            product=product.strip(),
            features=features.strip(),
            keywords=keywords.strip(),
            platform=platform.strip() or "Amazon",
            collection=collection,
            top_k=int(top_k),
            compliance_llm=compliance_llm,
            skip_rag=skip_rag,
            grounding_audit=grounding_audit,
            progress_bar=progress_bar,
            status_text=status_text,
        )
        if payload:
            _persist_listing_generation(
                product=product.strip(),
                features=features.strip(),
                keywords=keywords.strip(),
                platform=platform.strip() or "Amazon",
                collection=collection,
                top_k=int(top_k),
                compliance_llm=compliance_llm,
                skip_rag=skip_rag,
                grounding_audit=grounding_audit,
                payload=payload,
            )
            st.session_state["listing_optimizer_result"] = payload

    st.divider()

    st.subheader("生成结果")

    result = st.session_state.get("listing_optimizer_result")
    if not result:
        st.info(
            "**尚无生成结果。** "
            "在上方填写商品信息并点击「生成 Listing」开始。"
        )
        return

    _render_result_section(result)

"""Advertising Overview page – Phase 1 Dashboard.

Shows:
- Excel/CSV upload
- Core KPIs (Spend, Sales, ACOS, ROAS, CTR, CVR)
- Advertising Health Score
- Today's issues (lightweight heuristics)
"""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import streamlit as st

from src.advertising.metrics import analyze_report
from src.advertising.models import ReportAnalysis
from src.advertising.report_loader import ReportLoadError, load_advertising_report

_SESSION_DF = "adv_report_df"
_SESSION_ANALYSIS = "adv_report_analysis"
_SESSION_FILENAME = "adv_report_filename"

_REQUIRED_HINT = (
    "至少包含列（中英文别名均可）："
    "Spend/花费、Sales/销售额、Clicks/点击、Impressions/曝光、Orders/订单。"
    "可选：Keyword/关键词、Campaign/广告活动、Budget/预算。"
)


def _format_money(value: float) -> str:
    return f"${value:,.2f}"


def _format_pct(value: Optional[float]) -> str:
    if value is None:
        return "—"
    if value == float("inf"):
        return "∞"
    return f"{value:.2%}"


def _format_ratio(value: Optional[float]) -> str:
    if value is None:
        return "—"
    if value == float("inf"):
        return "∞"
    return f"{value:.2f}"


def _clear_session() -> None:
    for key in (_SESSION_DF, _SESSION_ANALYSIS, _SESSION_FILENAME):
        st.session_state.pop(key, None)


def _load_uploaded(file: Any) -> None:
    try:
        df = load_advertising_report(file.getvalue(), filename=file.name)
        analysis = analyze_report(df)
    except ReportLoadError as exc:
        st.error(str(exc))
        return
    except Exception as exc:
        st.error(f"分析失败: {exc}")
        return

    st.session_state[_SESSION_DF] = df
    st.session_state[_SESSION_ANALYSIS] = analysis
    st.session_state[_SESSION_FILENAME] = file.name
    st.success(f"已加载 **{file.name}**（{len(df)} 行）")


def _render_empty_state() -> None:
    st.info(
        "请上传 Amazon 广告报表（Keyword / Campaign 报表的 Excel 或 CSV）以查看 Overview。\n\n"
        + _REQUIRED_HINT
    )


def _render_metrics(analysis: ReportAnalysis) -> None:
    m = analysis.metrics
    st.subheader("广告核心指标")
    cols = st.columns(6)
    cols[0].metric("Spend", _format_money(m.spend))
    cols[1].metric("Sales", _format_money(m.sales))
    cols[2].metric("ACOS", _format_pct(m.acos))
    cols[3].metric("ROAS", _format_ratio(m.roas))
    cols[4].metric("CTR", _format_pct(m.ctr))
    cols[5].metric("CVR", _format_pct(m.cvr))
    st.caption(
        f"汇总自 {m.row_count} 行 · "
        f"Clicks={m.clicks:,} · Impressions={m.impressions:,} · Orders={m.orders:,}"
    )


def _render_health(analysis: ReportAnalysis) -> None:
    h = analysis.health
    st.subheader("广告健康评分")
    st.markdown(
        f"### Advertising Health Score  \n"
        f"# **{h.score}/100**"
    )
    st.caption(h.rationale)


def _render_issues(analysis: ReportAnalysis) -> None:
    issues = analysis.issues
    st.subheader("今日问题")
    c1, c2, c3 = st.columns(3)
    c1.metric("高花费无订单关键词", issues.waste_keyword_count)
    c2.metric("Campaign ACOS 异常", issues.high_acos_campaign_count)
    c3.metric("预算不足", issues.budget_pressure_count)

    if issues.total == 0:
        st.success("未检测到高风险问题（基于 Phase 1 轻量规则）")
    else:
        st.warning(
            f"共 {issues.total} 项问题："
            f"{issues.waste_keyword_count} 个关键词高花费无订单 · "
            f"{issues.high_acos_campaign_count} 个 Campaign ACOS 异常 · "
            f"{issues.budget_pressure_count} 个预算不足"
        )

    for warning in analysis.warnings:
        st.caption(f"⚠️ {warning}")


def _render_preview(df: pd.DataFrame) -> None:
    with st.expander("数据预览（前 50 行）", expanded=False):
        st.dataframe(df.head(50), use_container_width=True)


def render() -> None:
    """Render the Advertising Overview page."""
    st.header("📢 广告辅助 · Overview")
    st.caption("Advertising Intelligence Copilot · Phase 1 MVP")

    top = st.columns([3, 1])
    with top[0]:
        uploaded = st.file_uploader(
            "上传广告报表",
            type=["xlsx", "xls", "csv"],
            help=_REQUIRED_HINT,
            key="adv_file_uploader",
        )
    with top[1]:
        st.write("")
        st.write("")
        if st.button("清除数据", use_container_width=True):
            _clear_session()
            st.rerun()

    if uploaded is not None:
        # Reload when a new file is chosen
        prev = st.session_state.get(_SESSION_FILENAME)
        if prev != uploaded.name or _SESSION_ANALYSIS not in st.session_state:
            _load_uploaded(uploaded)

    analysis: Optional[ReportAnalysis] = st.session_state.get(_SESSION_ANALYSIS)
    df: Optional[pd.DataFrame] = st.session_state.get(_SESSION_DF)

    if analysis is None or df is None:
        _render_empty_state()
        return

    filename = st.session_state.get(_SESSION_FILENAME, "")
    if filename:
        st.caption(f"当前报表：`{filename}`")

    _render_metrics(analysis)
    st.divider()
    _render_health(analysis)
    st.divider()
    _render_issues(analysis)
    _render_preview(df)

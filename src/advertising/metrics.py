"""Compute advertising KPIs, health score, and lightweight issue counts."""

from __future__ import annotations

from typing import Optional

import pandas as pd

from src.advertising.models import (
    HealthScore,
    IssueSummary,
    MetricSummary,
    ReportAnalysis,
)

# Targets used for health score scoring
_TARGET_ACOS = 0.30
_TARGET_CTR = 0.02
_TARGET_CVR = 0.05

_DEFAULT_WASTE_SPEND_THRESHOLD = 20.0
_HIGH_ACOS_THRESHOLD = 0.40
_BUDGET_PRESSURE_RATIO = 0.90


def _safe_div(numerator: float, denominator: float) -> Optional[float]:
    if denominator == 0:
        return None
    return numerator / denominator


def summarize_metrics(df: pd.DataFrame) -> MetricSummary:
    spend = float(df["spend"].sum())
    sales = float(df["sales"].sum())
    clicks = int(df["clicks"].sum())
    impressions = int(df["impressions"].sum())
    orders = int(df["orders"].sum())

    ctr = _safe_div(float(clicks), float(impressions))
    cvr = _safe_div(float(orders), float(clicks))
    if sales > 0:
        acos: Optional[float] = spend / sales
    elif spend > 0:
        acos = float("inf")
    else:
        acos = None
    roas = _safe_div(sales, spend)

    return MetricSummary(
        spend=spend,
        sales=sales,
        clicks=clicks,
        impressions=impressions,
        orders=orders,
        ctr=ctr,
        cvr=cvr,
        acos=acos,
        roas=roas,
        row_count=len(df),
    )


def compute_health_score(
    metrics: MetricSummary,
    *,
    waste_keyword_count: int = 0,
) -> HealthScore:
    """Score 0–100 from ACOS/CTR/CVR deviation + waste-keyword penalty."""
    score = 100.0
    parts: list[str] = []

    acos = metrics.acos
    if acos is None:
        parts.append("无花费/销售额，ACOS 不计分")
    elif acos == float("inf"):
        score -= 40
        parts.append("有花费无销售额，ACOS 重罚 -40")
    else:
        # Each 10pp above target → -8 (cap -40); below target slightly rewards
        delta = acos - _TARGET_ACOS
        if delta > 0:
            penalty = min(40.0, (delta / 0.10) * 8.0)
            score -= penalty
            parts.append(f"ACOS={acos:.1%} 高于目标 {_TARGET_ACOS:.0%}，扣 {penalty:.0f}")
        else:
            bonus = min(10.0, (-delta / 0.10) * 3.0)
            score += bonus
            parts.append(f"ACOS={acos:.1%} 优于目标，加 {bonus:.0f}")

    if metrics.ctr is None:
        parts.append("无曝光，CTR 不计分")
    else:
        delta_ctr = metrics.ctr - _TARGET_CTR
        if delta_ctr < 0:
            penalty = min(20.0, (-delta_ctr / _TARGET_CTR) * 15.0)
            score -= penalty
            parts.append(f"CTR={metrics.ctr:.2%} 低于目标，扣 {penalty:.0f}")
        else:
            parts.append(f"CTR={metrics.ctr:.2%} 达标")

    if metrics.cvr is None:
        parts.append("无点击，CVR 不计分")
    else:
        delta_cvr = metrics.cvr - _TARGET_CVR
        if delta_cvr < 0:
            penalty = min(20.0, (-delta_cvr / _TARGET_CVR) * 15.0)
            score -= penalty
            parts.append(f"CVR={metrics.cvr:.2%} 低于目标，扣 {penalty:.0f}")
        else:
            parts.append(f"CVR={metrics.cvr:.2%} 达标")

    if metrics.row_count > 0 and waste_keyword_count > 0:
        ratio = waste_keyword_count / metrics.row_count
        penalty = min(25.0, ratio * 50.0)
        score -= penalty
        parts.append(
            f"高花费无订单词 {waste_keyword_count}/{metrics.row_count}，扣 {penalty:.0f}"
        )

    clamped = int(max(0, min(100, round(score))))
    rationale = "；".join(parts) if parts else "数据不足"
    return HealthScore(score=clamped, rationale=rationale)


def detect_issues(
    df: pd.DataFrame,
    *,
    waste_spend_threshold: float = _DEFAULT_WASTE_SPEND_THRESHOLD,
    high_acos_threshold: float = _HIGH_ACOS_THRESHOLD,
) -> IssueSummary:
    waste = int(
        (
            (df["spend"] > waste_spend_threshold) & (df["orders"] == 0)
        ).sum()
    )

    high_acos_campaigns = 0
    if "campaign" in df.columns and df["campaign"].astype(str).str.strip().ne("").any():
        grouped = df.groupby(df["campaign"].astype(str).str.strip(), dropna=False).agg(
            spend=("spend", "sum"),
            sales=("sales", "sum"),
        )
        for _, row in grouped.iterrows():
            spend = float(row["spend"])
            sales = float(row["sales"])
            if sales > 0:
                acos = spend / sales
            elif spend > 0:
                acos = float("inf")
            else:
                continue
            if acos > high_acos_threshold:
                high_acos_campaigns += 1

    budget_pressure = 0
    if "budget" in df.columns:
        # Prefer campaign-level if campaign present: sum spend vs max budget
        if "campaign" in df.columns and df["campaign"].astype(str).str.strip().ne("").any():
            grouped = df.groupby(df["campaign"].astype(str).str.strip(), dropna=False).agg(
                spend=("spend", "sum"),
                budget=("budget", "max"),
            )
            for _, row in grouped.iterrows():
                budget = float(row["budget"])
                spend = float(row["spend"])
                if budget > 0 and spend / budget > _BUDGET_PRESSURE_RATIO:
                    budget_pressure += 1
        else:
            budget_pressure = int(
                (
                    (df["budget"] > 0)
                    & (df["spend"] / df["budget"] > _BUDGET_PRESSURE_RATIO)
                ).sum()
            )

    return IssueSummary(
        waste_keyword_count=waste,
        high_acos_campaign_count=high_acos_campaigns,
        budget_pressure_count=budget_pressure,
    )


def analyze_report(
    df: pd.DataFrame,
    *,
    waste_spend_threshold: float = _DEFAULT_WASTE_SPEND_THRESHOLD,
) -> ReportAnalysis:
    """Run Phase-1 analysis on a normalized advertising DataFrame."""
    warnings: list[str] = []
    if "keyword" not in df.columns or df["keyword"].astype(str).str.strip().eq("").all():
        warnings.append("报表未提供 Keyword，浪费词统计按行级 Spend/Orders 计算")
    if "campaign" not in df.columns or df["campaign"].astype(str).str.strip().eq("").all():
        warnings.append("报表未提供 Campaign，无法统计 Campaign ACOS 异常")
    if "budget" not in df.columns:
        warnings.append("报表未提供 Budget，跳过预算不足检测")

    metrics = summarize_metrics(df)
    issues = detect_issues(df, waste_spend_threshold=waste_spend_threshold)
    health = compute_health_score(metrics, waste_keyword_count=issues.waste_keyword_count)
    return ReportAnalysis(
        metrics=metrics,
        health=health,
        issues=issues,
        warnings=warnings,
    )

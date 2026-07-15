"""Unit tests for advertising metrics and issue detection."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.advertising.metrics import (
    analyze_report,
    compute_health_score,
    detect_issues,
    summarize_metrics,
)
from src.advertising.models import MetricSummary
from src.advertising.report_loader import load_advertising_report

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "advertising"
    / "sample_keyword_report.csv"
)


def test_summarize_metrics_formulas() -> None:
    df = pd.DataFrame(
        {
            "spend": [100.0, 50.0],
            "sales": [200.0, 100.0],
            "clicks": [40, 10],
            "impressions": [1000, 500],
            "orders": [4, 1],
        }
    )
    m = summarize_metrics(df)
    assert m.spend == 150.0
    assert m.sales == 300.0
    assert m.clicks == 50
    assert m.impressions == 1500
    assert m.orders == 5
    assert m.ctr == pytest.approx(50 / 1500)
    assert m.cvr == pytest.approx(5 / 50)
    assert m.acos == pytest.approx(150 / 300)
    assert m.roas == pytest.approx(300 / 150)


def test_acos_infinite_when_spend_without_sales() -> None:
    df = pd.DataFrame(
        {
            "spend": [10.0],
            "sales": [0.0],
            "clicks": [1],
            "impressions": [100],
            "orders": [0],
        }
    )
    m = summarize_metrics(df)
    assert m.acos == float("inf")
    assert m.roas == pytest.approx(0.0)


def test_zero_impressions_ctr_none() -> None:
    df = pd.DataFrame(
        {
            "spend": [0.0],
            "sales": [0.0],
            "clicks": [0],
            "impressions": [0],
            "orders": [0],
        }
    )
    m = summarize_metrics(df)
    assert m.ctr is None
    assert m.cvr is None
    assert m.acos is None
    assert m.roas is None


def test_health_score_clamped() -> None:
    bad = MetricSummary(
        spend=100,
        sales=0,
        clicks=1,
        impressions=10000,
        orders=0,
        ctr=0.0001,
        cvr=0.0,
        acos=float("inf"),
        roas=None,
        row_count=10,
    )
    h = compute_health_score(bad, waste_keyword_count=8)
    assert 0 <= h.score <= 100
    assert h.score < 50

    good = MetricSummary(
        spend=50,
        sales=500,
        clicks=100,
        impressions=2000,
        orders=20,
        ctr=0.05,
        cvr=0.20,
        acos=0.10,
        roas=10.0,
        row_count=10,
    )
    h2 = compute_health_score(good, waste_keyword_count=0)
    assert h2.score >= 90


def test_detect_issues_on_fixture() -> None:
    df = load_advertising_report(FIXTURE)
    issues = detect_issues(df, waste_spend_threshold=20.0)
    # water bottle 55, cheap phone case 45 → 2 waste keywords
    assert issues.waste_keyword_count == 2
    # SP-Yoga-Broad: spend 90 / sales 120 = 0.75 > 0.40
    # SP-Bottle-Exact: 85/120 ≈ 0.708 > 0.40
    # SP-Case-Exact: 50/50 = 1.0 > 0.40
    assert issues.high_acos_campaign_count >= 2
    # water bottle campaign budget 50, spend 85 → pressure
    assert issues.budget_pressure_count >= 1


def test_analyze_report_end_to_end() -> None:
    df = load_advertising_report(FIXTURE)
    result = analyze_report(df)
    assert result.metrics.row_count == 7
    assert 0 <= result.health.score <= 100
    assert result.issues.waste_keyword_count == 2
    assert result.health.rationale

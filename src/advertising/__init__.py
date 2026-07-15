"""Advertising Intelligence Copilot – Phase 1 metrics & report loading."""

from src.advertising.metrics import analyze_report
from src.advertising.models import (
    HealthScore,
    IssueSummary,
    MetricSummary,
    ReportAnalysis,
)
from src.advertising.report_loader import load_advertising_report

__all__ = [
    "HealthScore",
    "IssueSummary",
    "MetricSummary",
    "ReportAnalysis",
    "analyze_report",
    "load_advertising_report",
]

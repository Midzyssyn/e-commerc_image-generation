"""Data models for advertising report metrics (Phase 1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class MetricSummary:
    """Aggregated advertising KPIs."""

    spend: float
    sales: float
    clicks: int
    impressions: int
    orders: int
    ctr: Optional[float]
    cvr: Optional[float]
    acos: Optional[float]
    roas: Optional[float]
    row_count: int


@dataclass(frozen=True)
class HealthScore:
    """Advertising health score with short explanation."""

    score: int
    rationale: str


@dataclass(frozen=True)
class IssueSummary:
    """Lightweight Phase-1 issue counts (not full Rule Engine)."""

    waste_keyword_count: int
    high_acos_campaign_count: int
    budget_pressure_count: int

    @property
    def total(self) -> int:
        return (
            self.waste_keyword_count
            + self.high_acos_campaign_count
            + self.budget_pressure_count
        )


@dataclass
class ReportAnalysis:
    """Full analysis result for one uploaded report."""

    metrics: MetricSummary
    health: HealthScore
    issues: IssueSummary
    warnings: List[str] = field(default_factory=list)

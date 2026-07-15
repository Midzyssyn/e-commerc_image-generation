"""Load and normalize Amazon-style advertising reports (Excel / CSV)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Mapping, Optional, Union

import pandas as pd

# Canonical column -> accepted aliases (case-insensitive after strip)
_COLUMN_ALIASES: Mapping[str, tuple[str, ...]] = {
    "keyword": ("keyword", "keywords", "search term", "search_term", "关键词", "搜索词"),
    "campaign": ("campaign", "campaign name", "campaign_name", "广告活动", "广告组合"),
    "spend": ("spend", "cost", "ad spend", "花费", "支出", "广告花费"),
    "sales": ("sales", "ad sales", "revenue", "销售额", "广告销售额", "7 day total sales"),
    "clicks": ("clicks", "click", "点击", "点击量"),
    "impressions": ("impressions", "impression", "imps", "曝光", "展示", "展示量"),
    "orders": ("orders", "order", "purchases", "conversions", "订单", "转化", "7 day total orders (#)"),
    "budget": ("budget", "daily budget", "daily_budget", "预算", "日预算"),
}

_REQUIRED = ("spend", "sales", "clicks", "impressions", "orders")

PathLike = Union[str, Path]
Source = Union[PathLike, bytes, BinaryIO]


class ReportLoadError(ValueError):
    """Raised when a report cannot be parsed or lacks required columns."""


def _normalize_header(name: object) -> str:
    text = str(name).strip().lower()
    # Collapse whitespace / underscores for fuzzy match
    return " ".join(text.replace("_", " ").split())


def _build_rename_map(columns: list[object]) -> dict[str, str]:
    """Map original column names -> canonical names."""
    alias_to_canonical: dict[str, str] = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            alias_to_canonical[_normalize_header(alias)] = canonical

    rename: dict[str, str] = {}
    seen_canonical: set[str] = set()
    for col in columns:
        key = _normalize_header(col)
        canonical = alias_to_canonical.get(key)
        if canonical is None:
            continue
        if canonical in seen_canonical:
            continue
        rename[str(col)] = canonical
        seen_canonical.add(canonical)
    return rename


def _read_dataframe(source: Source, filename: Optional[str] = None) -> pd.DataFrame:
    name = (filename or "").lower()
    if isinstance(source, (str, Path)):
        path = Path(source)
        name = path.suffix.lower()
        if name in {".xlsx", ".xls"}:
            return pd.read_excel(path)
        if name == ".csv":
            return pd.read_csv(path)
        # Fallback: try csv then excel
        try:
            return pd.read_csv(path)
        except Exception:
            return pd.read_excel(path)

    if isinstance(source, bytes):
        buffer: BinaryIO = BytesIO(source)
    else:
        buffer = source  # type: ignore[assignment]
        if hasattr(buffer, "seek"):
            buffer.seek(0)

    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(buffer)
    if name.endswith(".csv") or not name:
        try:
            if hasattr(buffer, "seek"):
                buffer.seek(0)
            return pd.read_csv(buffer)
        except Exception:
            if hasattr(buffer, "seek"):
                buffer.seek(0)
            return pd.read_excel(buffer)
    if hasattr(buffer, "seek"):
        buffer.seek(0)
    return pd.read_excel(buffer)


def _to_numeric(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("%", "", regex=False)
        .str.replace("$", "", regex=False)
        .str.strip()
    )
    return pd.to_numeric(cleaned, errors="coerce")


def load_advertising_report(
    source: Source,
    *,
    filename: Optional[str] = None,
) -> pd.DataFrame:
    """Load a report and return a normalized DataFrame with canonical columns.

    Required canonical columns: spend, sales, clicks, impressions, orders.
    Optional: keyword, campaign, budget.
    """
    try:
        raw = _read_dataframe(source, filename=filename)
    except Exception as exc:
        raise ReportLoadError(f"无法读取广告报表: {exc}") from exc

    if raw.empty:
        raise ReportLoadError("报表为空，没有可分析的数据行")

    rename = _build_rename_map(list(raw.columns))
    df = raw.rename(columns=rename)

    missing = [col for col in _REQUIRED if col not in df.columns]
    if missing:
        raise ReportLoadError(
            "缺少必要列: "
            + ", ".join(missing)
            + "。需要至少包含 Spend/花费、Sales/销售额、Clicks/点击、"
            "Impressions/曝光、Orders/订单（支持中英文别名）"
        )

    out = pd.DataFrame()
    for col in ("keyword", "campaign"):
        if col in df.columns:
            out[col] = df[col].astype(str).str.strip()
        else:
            out[col] = ""

    for col in ("spend", "sales", "clicks", "impressions", "orders"):
        out[col] = _to_numeric(df[col]).fillna(0)

    out["clicks"] = out["clicks"].clip(lower=0).round().astype(int)
    out["impressions"] = out["impressions"].clip(lower=0).round().astype(int)
    out["orders"] = out["orders"].clip(lower=0).round().astype(int)
    out["spend"] = out["spend"].clip(lower=0).astype(float)
    out["sales"] = out["sales"].clip(lower=0).astype(float)

    if "budget" in df.columns:
        out["budget"] = _to_numeric(df["budget"]).fillna(0).clip(lower=0).astype(float)

    return out.reset_index(drop=True)

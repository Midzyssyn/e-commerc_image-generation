"""Unit tests for advertising report loader."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.advertising.report_loader import ReportLoadError, load_advertising_report

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "advertising"
    / "sample_keyword_report.csv"
)


def test_load_sample_csv() -> None:
    df = load_advertising_report(FIXTURE)
    assert len(df) == 7
    assert set(df.columns) >= {
        "keyword",
        "campaign",
        "spend",
        "sales",
        "clicks",
        "impressions",
        "orders",
        "budget",
    }
    assert df["spend"].sum() == pytest.approx(245.0)
    assert df.loc[0, "keyword"] == "water bottle"


def test_chinese_aliases(tmp_path: Path) -> None:
    path = tmp_path / "cn.csv"
    path.write_text(
        "关键词,广告活动,花费,销售额,点击,曝光,订单\n"
        "test,camp,10,20,5,100,1\n",
        encoding="utf-8",
    )
    df = load_advertising_report(path)
    assert df.iloc[0]["keyword"] == "test"
    assert df.iloc[0]["spend"] == 10.0
    assert df.iloc[0]["orders"] == 1


def test_missing_required_columns(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("Keyword,Spend\na,1\n", encoding="utf-8")
    with pytest.raises(ReportLoadError, match="缺少必要列"):
        load_advertising_report(path)


def test_empty_report(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text(
        "Keyword,Campaign,Spend,Sales,Clicks,Impressions,Orders\n",
        encoding="utf-8",
    )
    with pytest.raises(ReportLoadError, match="报表为空"):
        load_advertising_report(path)


def test_load_from_bytes() -> None:
    raw = FIXTURE.read_bytes()
    df = load_advertising_report(raw, filename="sample_keyword_report.csv")
    assert len(df) == 7


def test_currency_and_comma_cleanup(tmp_path: Path) -> None:
    path = tmp_path / "fmt.csv"
    path.write_text(
        "Spend,Sales,Clicks,Impressions,Orders\n"
        '"$1,200.50","$3,000",10,"10,000",2\n',
        encoding="utf-8",
    )
    df = load_advertising_report(path)
    assert df.iloc[0]["spend"] == pytest.approx(1200.50)
    assert df.iloc[0]["impressions"] == 10000

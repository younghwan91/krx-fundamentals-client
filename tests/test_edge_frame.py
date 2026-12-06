"""to_dataframe 경계 사례 — 빈 값, 배당 목록, enum·None 섞임, 다른 모델 섞임."""

from __future__ import annotations

import pytest

from krx_fundamentals_client import frame
from krx_fundamentals_client.models.schemas import (
    Dividend,
    InvestmentRatio,
    Market,
    ReportType,
    SharesOutstanding,
)

pd = pytest.importorskip("pandas")


def test_single_model_with_all_optional_fields_missing():
    df = frame.to_dataframe(InvestmentRatio(ticker="005930"))
    assert df.shape == (1, len(InvestmentRatio.model_fields))
    assert list(df.columns) == list(InvestmentRatio.model_fields)
    assert df["ticker"].iloc[0] == "005930"
    assert df["name"].iloc[0] == ""
    for col in ("market", "per", "pbr", "roe", "market_cap", "volume", "high_52w"):
        assert pd.isna(df[col].iloc[0]), col


def test_dividend_list_columns_and_missing_values():
    divs = [
        Dividend(ticker="005930", year=2023, dividend_per_share=1444.0, stlm_dt="2023-12-31"),
        Dividend(ticker="005930", year=2024),
    ]
    df = frame.to_dataframe(divs)
    assert list(df.columns) == list(Dividend.model_fields)
    assert df["year"].tolist() == [2023, 2024]
    assert df["dividend_per_share"].iloc[0] == 1444.0
    assert pd.isna(df["dividend_per_share"].iloc[1])
    assert df["stlm_dt"].tolist() == ["2023-12-31", ""]  # 빈 문자열은 결측이 아니다


def test_enum_and_none_in_same_column():
    rows = [
        SharesOutstanding(ticker="A", year=2024, report_type=ReportType.Q3),
        SharesOutstanding(ticker="B", year=2024),
    ]
    df = frame.to_dataframe(rows)
    assert df["report_type"].iloc[0] == "q3"
    assert not isinstance(df["report_type"].iloc[0], ReportType)
    assert pd.isna(df["report_type"].iloc[1])
    assert df["shares_outstanding"].tolist() == [0, 0]


def test_tuple_and_generator_inputs():
    ratios = (
        InvestmentRatio(ticker="A", market=Market.KOSDAQ),
        InvestmentRatio(ticker="B", market=Market.KONEX),
    )
    assert frame.to_dataframe(ratios)["ticker"].tolist() == ["A", "B"]
    df = frame.to_dataframe(r for r in ratios)
    assert df["market"].tolist() == ["kosdaq", "konex"]


def test_mixed_model_types_union_columns():
    rows = [InvestmentRatio(ticker="A", per=5.0), Dividend(ticker="B", year=2024)]
    df = frame.to_dataframe(rows)
    assert df.shape[0] == 2
    assert set(df.columns) == set(InvestmentRatio.model_fields) | set(Dividend.model_fields)
    assert df["ticker"].tolist() == ["A", "B"]
    assert df["per"].iloc[0] == 5.0
    assert pd.isna(df["per"].iloc[1])  # 배당 행에는 per 가 없다
    assert pd.isna(df["year"].iloc[0])  # 투자지표 행에는 year 가 없다
    assert df["year"].iloc[1] == 2024

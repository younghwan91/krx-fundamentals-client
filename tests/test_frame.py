"""to_dataframe — 모델 리스트를 pandas DataFrame 으로."""

from __future__ import annotations

import sys
from datetime import datetime

import pytest

from krx_fundamentals_client import frame
from krx_fundamentals_client.models.schemas import (
    FinancialStatement,
    InvestmentRatio,
    Market,
    ReportType,
)

pd = pytest.importorskip("pandas")


def _ratios() -> list[InvestmentRatio]:
    return [
        InvestmentRatio(ticker="005930", name="삼성전자", market=Market.KOSPI, per=6.0),
        InvestmentRatio(ticker="000660", name="SK하이닉스", market=None, per=None),
    ]


def test_to_dataframe_columns_match_model_fields():
    df = frame.to_dataframe(_ratios())
    assert df.shape[0] == 2
    assert list(df.columns) == list(InvestmentRatio.model_fields)
    assert df["market"].iloc[0] == "kospi"  # enum 은 값 문자열로
    assert not isinstance(df["market"].iloc[0], Market)
    assert df["per"].iloc[0] == 6.0 and pd.isna(df["per"].iloc[1])


def test_to_dataframe_keeps_datetime():
    fs = FinancialStatement(
        ticker="005930", year=2025, report_type=ReportType.ANNUAL,
        collected_at=datetime(2026, 12, 6, 9, 0),
    )
    df = frame.to_dataframe(fs)  # 모델 하나도 받는다
    assert df.shape[0] == 1
    assert df["report_type"].iloc[0] == "annual"
    assert pd.api.types.is_datetime64_any_dtype(df["collected_at"])


def test_to_dataframe_empty_list():
    df = frame.to_dataframe([])
    assert isinstance(df, pd.DataFrame) and df.empty


def test_to_dataframe_without_pandas_hints_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "pandas", None)  # import pandas → ImportError
    with pytest.raises(ImportError, match=r"krx-fundamentals-client\[pandas\]"):
        frame.to_dataframe(_ratios())


def test_to_dataframe_exported_at_top_level():
    import krx_fundamentals_client as k

    assert k.to_dataframe is frame.to_dataframe

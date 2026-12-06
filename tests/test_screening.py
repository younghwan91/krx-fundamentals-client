from __future__ import annotations

import pytest

from krx_fundamentals_client.models.schemas import Company, InvestmentRatio, Market, RankingMetric
from krx_fundamentals_client.screening import rank_stocks, screen_stocks

_RATIOS = [
    InvestmentRatio(
        ticker="005930", name="삼성전자", market=Market.KOSPI,
        per=12.0, pbr=1.3, roe=15.0, market_cap=500000.0, dividend_yield=2.1,
    ),
    InvestmentRatio(
        ticker="000660", name="SK하이닉스", market=Market.KOSPI,
        per=20.0, pbr=2.0, roe=8.0, market_cap=100000.0, dividend_yield=0.5,
    ),
    InvestmentRatio(
        ticker="035420", name="NAVER", market=Market.KOSDAQ,
        per=None, pbr=3.0, roe=10.0, market_cap=50000.0, dividend_yield=None,
    ),
]

_COMPANIES = [
    Company(ticker="005930", name="삼성전자", sector="반도체"),
    Company(ticker="000660", name="SK하이닉스", sector="반도체"),
    Company(ticker="035420", name="NAVER", sector="IT서비스"),
]


def test_screen_stocks_no_filters_returns_all():
    assert screen_stocks(_RATIOS) == _RATIOS


def test_screen_stocks_by_market():
    result = screen_stocks(_RATIOS, market="kosdaq")
    assert [r.ticker for r in result] == ["035420"]


@pytest.mark.parametrize(
    "market", ["kospi", "KOSPI", "KoSpI", Market.KOSPI], ids=["lower", "upper", "mixed", "enum"]
)
def test_screen_stocks_by_market_accepts_case_and_enum(market):
    result = screen_stocks(_RATIOS, market=market)
    assert [r.ticker for r in result] == ["005930", "000660"]


def test_screen_stocks_rejects_unknown_market():
    with pytest.raises(ValueError, match="NASDAQ|nasdaq"):
        screen_stocks(_RATIOS, market="NASDAQ")


def test_screen_stocks_rejects_empty_market_string():
    with pytest.raises(ValueError):
        screen_stocks(_RATIOS, market="")


def test_screen_stocks_excludes_missing_market_only_when_filtering():
    unknown_market = InvestmentRatio(ticker="000001")
    ratios = [unknown_market, *_RATIOS]

    assert screen_stocks(ratios, market="kospi") == _RATIOS[:2]
    assert screen_stocks(ratios, market=None) == ratios


def test_screen_stocks_by_per_range_excludes_missing_values():
    result = screen_stocks(_RATIOS, per_min=10.0, per_max=15.0)
    assert [r.ticker for r in result] == ["005930"]


# PBR·ROE·시가총액이 모두 비어 있는 종목. 필터를 걸면 빠져야 한다.
_MISSING = InvestmentRatio(ticker="999999", name="값없음", market=Market.KOSPI)


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        # 경계값과 같은 종목은 통과한다 (pbr 2.0, roe 10.0, market_cap 100000.0)
        ({"pbr_min": 2.0}, ["000660", "035420"]),
        ({"pbr_max": 2.0}, ["005930", "000660"]),
        ({"pbr_min": 1.5, "pbr_max": 2.5}, ["000660"]),
        ({"roe_min": 10.0}, ["005930", "035420"]),
        ({"roe_max": 10.0}, ["000660", "035420"]),
        ({"roe_min": 9.0, "roe_max": 12.0}, ["035420"]),
        ({"market_cap_min": 100000.0}, ["005930", "000660"]),
    ],
    ids=["pbr_min", "pbr_max", "pbr_range", "roe_min", "roe_max", "roe_range", "market_cap_min"],
)
def test_screen_stocks_by_pbr_roe_market_cap_excludes_missing_values(filters, expected):
    result = screen_stocks([*_RATIOS, _MISSING], **filters)
    assert [r.ticker for r in result] == expected


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        # per_max 만이면 005930, roe_min 만이면 005930·035420(NAVER 는 PER 없음)
        ({"per_max": 15.0, "roe_min": 10.0}, ["005930"]),
        # pbr_max 만이면 005930·000660, roe_min 만이면 005930·035420 — 둘 다 만족하는 건 005930 뿐
        ({"pbr_max": 2.0, "roe_min": 10.0}, ["005930"]),
        # market_cap_min 만이면 005930·000660, roe_max 만이면 000660·035420
        ({"market_cap_min": 100000.0, "roe_max": 10.0}, ["000660"]),
    ],
    ids=["per_roe", "pbr_roe", "market_cap_roe"],
)
def test_screen_stocks_combined_filters_must_all_match(filters, expected):
    result = screen_stocks([*_RATIOS, _MISSING], **filters)
    assert [r.ticker for r in result] == expected


def test_screen_stocks_by_sector_requires_companies():
    result = screen_stocks(_RATIOS, sector="반도체", companies=_COMPANIES)
    assert {r.ticker for r in result} == {"005930", "000660"}


def test_screen_stocks_by_dividend_yield_min():
    result = screen_stocks(_RATIOS, dividend_yield_min=1.0)
    assert [r.ticker for r in result] == ["005930"]


def test_rank_stocks_descending_default():
    result = rank_stocks(_RATIOS, RankingMetric.MARKET_CAP)
    assert [r.ticker for r in result] == ["005930", "000660", "035420"]


def test_rank_stocks_ascending():
    result = rank_stocks(_RATIOS, RankingMetric.PER, ascending=True)
    assert [r.ticker for r in result] == ["005930", "000660"]


def test_rank_stocks_unknown_metric_falls_back_to_market_cap():
    result = rank_stocks(_RATIOS, RankingMetric.REVENUE)
    assert [r.ticker for r in result] == ["005930", "000660", "035420"]

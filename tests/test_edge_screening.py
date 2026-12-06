"""screen_stocks·rank_stocks 경계 사례 — 빈 입력, 값 없음, 동점, 경계값, 잘못된 시장."""

from __future__ import annotations

import pytest

from krx_fundamentals_client.models.schemas import Company, InvestmentRatio, Market, RankingMetric
from krx_fundamentals_client.screening import rank_stocks, screen_stocks


def _r(ticker: str, **kw) -> InvestmentRatio:
    return InvestmentRatio(ticker=ticker, **kw)


def _tickers(ratios: list[InvestmentRatio]) -> list[str]:
    return [r.ticker for r in ratios]


# ---------------------------------------------------------------- screen_stocks


def test_screen_empty_list_returns_empty():
    assert screen_stocks([]) == []
    assert screen_stocks([], per_min=0.0, sector="반도체") == []


def test_screen_invalid_market_raises_even_for_empty_list():
    # 시장 문자열은 반복 전에 Market(...) 으로 바꾼다 — 목록이 비어도 검증된다
    with pytest.raises(ValueError):
        screen_stocks([], market="nasdaq")


def test_screen_market_with_surrounding_space_is_rejected():
    # 공백은 지우지 않는다 (lower() 만 한다)
    with pytest.raises(ValueError):
        screen_stocks([_r("000001", market=Market.KOSPI)], market=" kospi")


def test_screen_market_enum_konex():
    ratios = [_r("A", market=Market.KONEX), _r("B", market=Market.KOSPI), _r("C")]
    assert _tickers(screen_stocks(ratios, market=Market.KONEX)) == ["A"]


def test_screen_returns_new_list_preserving_order():
    ratios = [_r("B"), _r("A"), _r("C")]
    out = screen_stocks(ratios)
    assert out == ratios
    assert out is not ratios


def test_screen_all_none_metrics_pass_without_filters_and_fail_with_any():
    ratios = [_r("A"), _r("B")]
    assert screen_stocks(ratios) == ratios
    for filters in (
        {"per_min": -1e9},
        {"per_max": 1e9},
        {"pbr_min": -1e9},
        {"pbr_max": 1e9},
        {"roe_min": -1e9},
        {"roe_max": 1e9},
        {"dividend_yield_min": -1e9},
        {"market_cap_min": -1e9},
    ):
        assert screen_stocks(ratios, **filters) == [], filters


def test_screen_min_equals_max_equals_value_is_included():
    ratios = [_r("A", per=10.0), _r("B", per=10.000001), _r("C", per=9.999999)]
    assert _tickers(screen_stocks(ratios, per_min=10.0, per_max=10.0)) == ["A"]


def test_screen_min_greater_than_max_matches_nothing():
    ratios = [_r("A", per=10.0), _r("B", per=20.0)]
    assert screen_stocks(ratios, per_min=15.0, per_max=12.0) == []


def test_screen_zero_is_a_value_not_missing():
    ratios = [
        _r("A", per=0.0, dividend_yield=0.0, market_cap=0.0),
        _r("B"),
    ]
    assert _tickers(screen_stocks(ratios, per_min=0.0)) == ["A"]
    assert _tickers(screen_stocks(ratios, dividend_yield_min=0.0)) == ["A"]
    assert _tickers(screen_stocks(ratios, market_cap_min=0.0)) == ["A"]


def test_screen_negative_per_passes_per_max():
    # 적자 기업의 음수 PER 은 per_max 만 걸면 통과한다 (per_min 으로 거른다)
    ratios = [_r("LOSS", per=-5.0), _r("GAIN", per=8.0), _r("PRICEY", per=30.0)]
    assert _tickers(screen_stocks(ratios, per_max=15.0)) == ["LOSS", "GAIN"]
    assert _tickers(screen_stocks(ratios, per_min=0.0, per_max=15.0)) == ["GAIN"]


def test_screen_sector_without_companies_matches_nothing():
    ratios = [_r("005930", per=10.0)]
    assert screen_stocks(ratios, sector="반도체") == []
    assert screen_stocks(ratios, sector="반도체", companies=[]) == []


def test_screen_empty_sector_string_is_no_filter():
    ratios = [_r("005930")]
    assert screen_stocks(ratios, sector="") == ratios


def test_screen_sector_substring_and_case_insensitive():
    companies = [
        Company(ticker="A", name="a", sector="IT서비스"),
        Company(ticker="B", name="b", sector="반도체"),
        Company(ticker="C", name="c"),  # sector 기본값 ""
    ]
    ratios = [_r("A"), _r("B"), _r("C"), _r("D")]
    assert _tickers(screen_stocks(ratios, sector="it", companies=companies)) == ["A"]
    assert _tickers(screen_stocks(ratios, sector="도체", companies=companies)) == ["B"]


def test_screen_sector_combined_with_market():
    companies = [
        Company(ticker="A", name="a", sector="반도체"),
        Company(ticker="B", name="b", sector="반도체"),
    ]
    ratios = [_r("A", market=Market.KOSPI), _r("B", market=Market.KOSDAQ)]
    out = screen_stocks(ratios, market="kosdaq", sector="반도체", companies=companies)
    assert _tickers(out) == ["B"]


# ---------------------------------------------------------------- rank_stocks


def test_rank_empty_list():
    assert rank_stocks([], RankingMetric.PER) == []


def test_rank_all_none_returns_empty():
    ratios = [_r("A"), _r("B")]
    for metric in RankingMetric:
        assert rank_stocks(ratios, metric) == []


def test_rank_drops_none_values():
    ratios = [_r("A", roe=5.0), _r("B"), _r("C", roe=9.0)]
    assert _tickers(rank_stocks(ratios, RankingMetric.ROE)) == ["C", "A"]
    assert _tickers(rank_stocks(ratios, RankingMetric.ROE, ascending=True)) == ["A", "C"]


@pytest.mark.parametrize("ascending", [False, True])
def test_rank_ties_keep_input_order(ascending):
    # list.sort 는 안정 정렬이고 reverse=True 도 동점 순서를 지킨다
    ratios = [_r("X", pbr=1.0), _r("Y", pbr=1.0), _r("Z", pbr=1.0)]
    assert _tickers(rank_stocks(ratios, RankingMetric.PBR, ascending=ascending)) == [
        "X", "Y", "Z",
    ]


def test_rank_zero_value_is_kept():
    ratios = [_r("ZERO", market_cap=0.0), _r("BIG", market_cap=10.0), _r("NONE")]
    assert _tickers(rank_stocks(ratios, RankingMetric.MARKET_CAP)) == ["BIG", "ZERO"]
    assert _tickers(rank_stocks(ratios, RankingMetric.MARKET_CAP, ascending=True)) == [
        "ZERO", "BIG",
    ]


def test_rank_negative_values_order():
    ratios = [_r("A", per=10.0), _r("B", per=-5.0), _r("C", per=3.0)]
    assert _tickers(rank_stocks(ratios, RankingMetric.PER, ascending=True)) == ["B", "C", "A"]
    assert _tickers(rank_stocks(ratios, RankingMetric.PER)) == ["A", "C", "B"]


def test_rank_dividend_yield_metric():
    ratios = [_r("A", dividend_yield=1.0), _r("B", dividend_yield=3.0), _r("C")]
    assert _tickers(rank_stocks(ratios, RankingMetric.DIVIDEND_YIELD)) == ["B", "A"]


def test_rank_net_income_falls_back_to_market_cap():
    ratios = [_r("A", market_cap=1.0), _r("B", market_cap=2.0), _r("C")]
    assert _tickers(rank_stocks(ratios, RankingMetric.NET_INCOME)) == ["B", "A"]


def test_rank_does_not_mutate_input():
    ratios = [_r("A", per=9.0), _r("B", per=4.0), _r("C")]
    before = list(ratios)
    out = rank_stocks(ratios, RankingMetric.PER, ascending=True)
    assert ratios == before
    assert out is not ratios

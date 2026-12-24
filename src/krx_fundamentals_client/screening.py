"""이미 받은 투자지표 목록을 조건으로 거르고 지표로 줄 세운다.

네트워크는 쓰지 않는다. 투자지표는 ``NaverScraper`` 등으로 먼저 받아 넘긴다.
"""

from __future__ import annotations

from operator import attrgetter

from krx_fundamentals_client.models.schemas import Company, InvestmentRatio, Market, RankingMetric

# RankingMetric → InvestmentRatio 필드 이름. REVENUE·NET_INCOME 은 InvestmentRatio 에
# 해당 필드가 없어 여기 빠져 있고, rank_stocks 가 market_cap 으로 대신 정렬한다.
_RANKING_ATTR = {
    RankingMetric.MARKET_CAP: "market_cap",
    RankingMetric.PER: "per",
    RankingMetric.PBR: "pbr",
    RankingMetric.ROE: "roe",
    RankingMetric.DIVIDEND_YIELD: "dividend_yield",
}


def _within(value: float | None, low: float | None, high: float | None) -> bool:
    """지표 값이 주어진 경계 안에 있는지 본다. 경계값은 포함한다.

    Args:
        value: 종목의 지표 값.
        low: 하한. None 이면 하한을 보지 않는다.
        high: 상한. None 이면 상한을 보지 않는다.

    Returns:
        경계를 하나도 주지 않았으면 True. 경계를 줬는데 ``value`` 가 None 이면 False.
        그 밖에는 ``value`` 가 하한보다 작지 않고 상한보다 크지 않으면 True.
    """
    if low is None and high is None:
        return True
    if value is None:
        return False
    return not ((low is not None and value < low) or (high is not None and value > high))


def screen_stocks(
    ratios: list[InvestmentRatio],
    *,
    companies: list[Company] | None = None,
    market: str | None = None,
    sector: str | None = None,
    per_min: float | None = None,
    per_max: float | None = None,
    pbr_min: float | None = None,
    pbr_max: float | None = None,
    roe_min: float | None = None,
    roe_max: float | None = None,
    dividend_yield_min: float | None = None,
    market_cap_min: float | None = None,
) -> list[InvestmentRatio]:
    """주어진 투자지표 목록을 조건으로 필터링한다.

    조건은 모두 AND 다. 경계값은 포함하고, 조건을 준 지표가 ``None`` 인 종목은 빠진다.
    ROE 는 현재 어느 스크레이퍼도 채우지 않으므로 ``roe_min``·``roe_max`` 를 주면
    결과가 빈다.

    Args:
        ratios: 거를 투자지표 목록.
        companies: 섹터 정보를 담은 ``Company`` 목록. ``sector`` 필터를 쓰려면 함께
            넘겨야 한다. 없으면 ``sector`` 를 준 결과는 빈다.
        market: 시장 이름 (``"kospi"``·``"kosdaq"``·``"konex"``, 대소문자 무관).
        sector: ``Company.sector`` 에 이 문자열이 들어간 종목만 남긴다(대소문자 무관).
        per_min: PER 하한 (배).
        per_max: PER 상한 (배).
        pbr_min: PBR 하한 (배).
        pbr_max: PBR 상한 (배).
        roe_min: ROE 하한 (%).
        roe_max: ROE 상한 (%).
        dividend_yield_min: 배당수익률 하한 (%).
        market_cap_min: 시가총액 하한 (억원).

    Returns:
        조건을 모두 만족하는 투자지표. 입력 순서를 따른다.

    Raises:
        ValueError: ``market`` 이 ``Market`` 값이 아닐 때.
    """
    market_filter = Market(market.lower()) if market is not None else None
    sector_tickers: set[str] | None = None
    if sector:
        needle = sector.lower()
        sector_tickers = {c.ticker for c in companies or [] if needle in c.sector.lower()}
    return [
        r
        for r in ratios
        if (market_filter is None or r.market == market_filter)
        and _within(r.per, per_min, per_max)
        and _within(r.pbr, pbr_min, pbr_max)
        and _within(r.roe, roe_min, roe_max)
        and _within(r.dividend_yield, dividend_yield_min, None)
        and _within(r.market_cap, market_cap_min, None)
        and (sector_tickers is None or r.ticker in sector_tickers)
    ]


def rank_stocks(
    ratios: list[InvestmentRatio],
    metric: RankingMetric,
    *,
    ascending: bool = False,
) -> list[InvestmentRatio]:
    """주어진 투자지표 목록을 지정한 지표 기준으로 정렬한다 (값이 없는 종목은 제외).

    ``REVENUE``·``NET_INCOME`` 은 ``InvestmentRatio`` 에 없어 시가총액으로 대신 정렬한다.

    Args:
        ratios: 정렬할 투자지표 목록.
        metric: 정렬 기준 지표.
        ascending: True 면 오름차순, 기본은 내림차순.

    Returns:
        기준 지표 값이 있는 종목만 정렬한 새 리스트.

    Raises:
        ValueError: ``metric`` 이 ``RankingMetric`` 값이 아닐 때(문자열은 ``"per"`` 처럼 소문자).
    """
    value = attrgetter(_RANKING_ATTR.get(RankingMetric(metric), "market_cap"))
    return sorted((r for r in ratios if value(r) is not None), key=value, reverse=not ascending)

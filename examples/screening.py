"""krx-fundamentals-client 종목 스크리닝 예제.

대형주 20여 종목의 투자지표를 네이버에서 받아(API 키 불필요) 가치주·배당주 스크리닝과
랭킹을 인메모리로 계산합니다. 종목당 1~2초 걸립니다. KRX 전 종목 경로는 막혀 있습니다
(docs/krx-blocked.md).

사용법:
    pip install git+https://github.com/younghwan91/krx-fundamentals-client
    python examples/screening.py
"""

from __future__ import annotations

from _display import fmt, print_header, print_table

from krx_fundamentals_client import (
    InvestmentRatio,
    RankingMetric,
    get_ratios,
    rank_stocks,
    screen_stocks,
)

# 코스피 시가총액 상위권과 코스닥 대표 종목 몇 개. 종목명으로 써도 된다.
TICKERS = [
    "005930", "000660", "373220", "207940", "005380", "000270", "068270",
    "105560", "055550", "035420", "005490", "012330", "028260", "086790",
    "032830", "033780", "017670", "030200", "316140", "247540", "196170",
]


def display_ratios(title: str, ratios: list[InvestmentRatio], limit: int = 10) -> None:
    print_header(title)
    if not ratios:
        print("  결과 없음")
        return
    headers = ["종목명", "시가총액", "PER", "PBR", "배당률"]
    widths = [12, 10, 8, 8, 8]
    rows = [
        [
            r.name[:12] or r.ticker,
            fmt(r.market_cap, "억", 0),
            fmt(r.per),
            fmt(r.pbr),
            fmt(r.dividend_yield, "%"),
        ]
        for r in ratios[:limit]
    ]
    print_table(headers, rows, widths)


def main() -> None:
    print("🇰🇷 krx-fundamentals-client - 종목 스크리닝 예제")

    ratios = get_ratios(TICKERS)

    value_stocks = screen_stocks(
        ratios, market="kospi", per_min=0.1, per_max=10, pbr_min=0.1, pbr_max=1.0,
    )
    display_ratios("💎 가치주 (코스피, PER 10 이하, PBR 1 이하)", value_stocks)

    dividend_stocks = screen_stocks(ratios, dividend_yield_min=4.0)
    display_ratios("💰 배당주 (배당수익률 4% 이상)", dividend_stocks)

    top_market_cap = rank_stocks(ratios, RankingMetric.MARKET_CAP)
    display_ratios("🏆 시가총액 상위", top_market_cap)

    top_dividend = rank_stocks(ratios, RankingMetric.DIVIDEND_YIELD)
    display_ratios("📈 배당수익률 상위", top_dividend)

    print_header(f"✅ 스크리닝 완료! (전체 {len(ratios)}종목 중 계산)")


if __name__ == "__main__":
    main()

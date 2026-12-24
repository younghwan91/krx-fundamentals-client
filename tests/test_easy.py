"""동기 헬퍼(get_ratios·get_financials·get_dividends) — 네트워크 없음, 스크레이퍼는 AsyncMock."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from krx_fundamentals_client import easy
from krx_fundamentals_client.models.schemas import (
    Dividend,
    FinancialStatement,
    InvestmentRatio,
    Market,
    ReportType,
)
from krx_fundamentals_client.scrapers.dart import DartScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper
from tests.dart_fakes import batch_from

_SEARCH = {
    "삼성전자": [("005930", "삼성전자", Market.KOSPI), ("005935", "삼성전자우", Market.KOSPI)],
    "sk하이닉스": [("000660", "SK하이닉스", Market.KOSPI)],
    "삼성": [("005930", "삼성전자", Market.KOSPI), ("028260", "삼성물산", Market.KOSPI)],
}


@pytest.fixture
def naver(monkeypatch):
    inst = NaverScraper()
    inst.search = AsyncMock(side_effect=lambda q: _SEARCH.get(q.lower(), []))
    inst.fetch_batch = AsyncMock(
        side_effect=lambda codes: [InvestmentRatio(ticker=c, name=c) for c in codes]
    )
    inst.close = AsyncMock()
    monkeypatch.setattr(easy, "NaverScraper", lambda: inst)
    return inst


@pytest.fixture
def dart(monkeypatch):
    inst = DartScraper(api_key="test")
    inst.fetch_financials = AsyncMock(
        side_effect=lambda t, y, report_type=ReportType.ANNUAL: (
            None if y == 2024 else FinancialStatement(ticker=t, year=y, report_type=report_type)
        )
    )
    inst.fetch_financials_batch = batch_from(inst)
    inst.fetch_dividends = AsyncMock(
        side_effect=lambda t, y, on_status=None: None if y == 2024 else Dividend(ticker=t, year=y)
    )
    inst.load_corp_codes = AsyncMock(return_value={"005930": "00126380"})
    inst.close = AsyncMock()
    keys: list[str] = []

    def factory(api_key: str) -> DartScraper:
        keys.append(api_key)
        return inst

    monkeypatch.setattr(easy, "DartScraper", factory)
    inst.keys = keys
    return inst


def test_get_ratios_accepts_name_and_code(naver):
    ratios = easy.get_ratios(["삼성전자", "000660"])
    assert [r.ticker for r in ratios] == ["005930", "000660"]
    naver.close.assert_awaited_once()


def test_get_ratios_single_string(naver):
    assert [r.ticker for r in easy.get_ratios("005930")] == ["005930"]
    naver.search.assert_not_called()  # 6자리 코드는 검색하지 않는다


def test_get_ratios_name_match_ignores_case(naver):
    assert [r.ticker for r in easy.get_ratios("sk하이닉스")] == ["000660"]


def test_get_ratios_drops_duplicates_keeping_order(naver):
    ratios = easy.get_ratios(["000660", "삼성전자", "005930"])
    assert [r.ticker for r in ratios] == ["000660", "005930"]


_HOLDINGS = ["sk하이닉스", "삼성전자", "sk하이닉스", "005930", "삼성전자"]


def test_get_ratios_repeated_names_keep_first_position(naver):
    # 보유 내역처럼 같은 이름이 여러 줄에 나와도 종목은 처음 나온 순서로 한 번씩 받는다
    assert [r.ticker for r in easy.get_ratios(_HOLDINGS)] == ["000660", "005930"]
    naver.fetch_batch.assert_awaited_once_with(["000660", "005930"])


def test_get_ratios_searches_each_name_once(naver):
    easy.get_ratios(_HOLDINGS)
    assert [c.args for c in naver.search.await_args_list] == [("sk하이닉스",), ("삼성전자",)]


def test_get_financials_searches_each_name_once(naver, dart):
    fs = easy.get_financials(_HOLDINGS, 2023, api_key="k")
    assert [f.ticker for f in fs] == ["000660", "005930"]
    assert [c.args for c in naver.search.await_args_list] == [("sk하이닉스",), ("삼성전자",)]


def test_get_ratios_unknown_name_raises(naver):
    with pytest.raises(easy.StockNotFoundError) as exc:
        easy.get_ratios(["삼성전자", "없는회사"])
    assert exc.value.query == "없는회사"
    naver.close.assert_awaited_once()


def test_get_ratios_ambiguous_name_raises_with_candidates(naver):
    # "삼성" 은 정확히 같은 이름이 없고 여러 종목에 걸린다 — 아무거나 고르지 않는다
    with pytest.raises(easy.StockNotFoundError) as exc:
        easy.get_ratios("삼성")
    assert exc.value.query == "삼성"
    assert exc.value.candidates == ["삼성전자", "삼성물산"]
    assert "삼성물산" in str(exc.value)


def test_get_ratios_warns_for_missing_ratio(naver):
    naver.fetch_batch.side_effect = lambda codes: [InvestmentRatio(ticker="005930")]
    with pytest.warns(UserWarning, match="000660"):
        ratios = easy.get_ratios(["005930", "000660"])
    assert [r.ticker for r in ratios] == ["005930"]


async def test_sync_works_inside_running_loop(naver):
    # Jupyter·Colab 처럼 이벤트 루프가 이미 도는 곳에서 asyncio.run 은 RuntimeError 를 낸다
    assert [r.ticker for r in easy.get_ratios("005930")] == ["005930"]


def test_get_financials_skips_missing_years(naver, dart):
    fs = easy.get_financials("삼성전자", [2023, 2024, 2025], api_key="k")
    assert [(f.ticker, f.year) for f in fs] == [("005930", 2023), ("005930", 2025)]
    assert dart.keys == ["k"]
    dart.close.assert_awaited_once()


def test_get_financials_single_year_and_report_type(naver, dart):
    fs = easy.get_financials("005930", 2023, api_key="k", report_type=ReportType.HALF)
    assert [(f.year, f.report_type) for f in fs] == [(2023, ReportType.HALF)]


def test_get_dividends_skips_missing_years(naver, dart):
    ds = easy.get_dividends("005930", range(2023, 2026), api_key="k")
    assert [d.year for d in ds] == [2023, 2025]


def test_get_financials_closes_dart_on_error(naver, dart):
    dart.fetch_financials.side_effect = RuntimeError("quota")
    with pytest.raises(RuntimeError):
        easy.get_financials("005930", 2023, api_key="k")
    dart.close.assert_awaited_once()


def test_helpers_exported_at_top_level():
    import krx_fundamentals_client as k

    assert k.get_ratios is easy.get_ratios
    assert k.get_financials is easy.get_financials
    assert k.get_dividends is easy.get_dividends
    assert k.StockNotFoundError is easy.StockNotFoundError


@pytest.mark.parametrize("key", ["", "   "])
def test_get_financials_empty_key_raises_before_network(naver, dart, key):
    with pytest.raises(easy.DartKeyError):
        easy.get_financials("삼성전자", 2023, api_key=key)
    naver.search.assert_not_called()
    assert dart.keys == []


def test_get_financials_bad_key_raises(naver, dart):
    # 틀린 키면 DART 가 corp_code 목록을 주지 않는다 — 빈 결과("공시 없음")로 보이면 안 된다
    dart.load_corp_codes.return_value = {}
    with pytest.raises(easy.DartKeyError, match="opendart"):
        easy.get_financials("005930", [2023, 2025], api_key="wrong")
    dart.close.assert_awaited_once()


def test_get_dividends_bad_key_raises(naver, dart):
    dart.load_corp_codes.return_value = {}
    with pytest.raises(easy.DartKeyError):
        easy.get_dividends("005930", 2023, api_key="wrong")


def test_get_financials_empty_stock_list_skips_dart(naver, dart):
    # 종목이 없으면 corpCode(수십 MB)를 받지 않는다 — 빈 키는 그래도 먼저 알린다
    assert easy.get_financials([], 2023, api_key="k") == []
    assert dart.keys == []
    with pytest.raises(easy.DartKeyError):
        easy.get_financials([], 2023, api_key="")

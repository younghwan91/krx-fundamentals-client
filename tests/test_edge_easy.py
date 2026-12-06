"""easy.py 경계 사례 — 코드 판별, 이름 비교, 입력 정규화, 예외 메시지, 한도 전파."""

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
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper
from tests.dart_fakes import batch_from


def _naver_with(hits) -> NaverScraper:
    inst = NaverScraper()
    inst.search = AsyncMock(return_value=hits)
    return inst


# ---------------------------------------------------------------- same_name


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("SK하이닉스", "sk하이닉스"),
        ("SK 하이닉스", "sk하이닉스"),
        (" 삼성 전자 ", "삼성전자"),
        ("NAVER", "naver"),
        ("", ""),
        ("", "   "),
    ],
)
def test_same_name_ignores_spaces_and_case(a, b):
    assert easy.same_name(a, b)
    assert easy.same_name(b, a)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("삼성전자", "삼성전자우"),
        ("삼성\t전자", "삼성전자"),  # 공백(" ")만 지운다 — 탭은 남는다
        ("SK하이닉스", "SK하이닉"),
    ],
)
def test_same_name_differs(a, b):
    assert not easy.same_name(a, b)


# ---------------------------------------------------------------- is_ticker


@pytest.mark.parametrize("query", ["005930", "0126Z0", "0126z0", "ABCDEF", "abcdef"])
def test_is_ticker_true(query):
    assert easy.is_ticker(query)


@pytest.mark.parametrize(
    "query",
    ["", "00593", "0059300", "삼성전자", " 005930", "005930 ", "00-593", "005_30", "A0059"],
)
def test_is_ticker_false(query):
    assert not easy.is_ticker(query)


@pytest.mark.xfail(
    strict=False,
    reason="AUDIT: is_ticker uses '$', so a trailing newline still matches",
)
def test_is_ticker_rejects_trailing_newline():
    assert not easy.is_ticker("005930\n")


# ---------------------------------------------------------------- _as_list / _as_years


def test_as_list_variants():
    assert easy._as_list("005930") == ["005930"]
    assert easy._as_list("") == [""]
    assert easy._as_list(["a", "b"]) == ["a", "b"]
    assert easy._as_list(("a", "b")) == ["a", "b"]
    assert easy._as_list([]) == []


def test_as_list_returns_a_copy():
    src = ["a"]
    out = easy._as_list(src)
    assert out == src and out is not src


def test_as_years_variants():
    assert easy._as_years(2023) == [2023]
    assert easy._as_years(range(2021, 2024)) == [2021, 2022, 2023]
    assert easy._as_years((2025, 2023)) == [2025, 2023]  # 순서를 바꾸지 않는다
    assert easy._as_years(y for y in (2020, 2021)) == [2020, 2021]
    assert easy._as_years([]) == []
    assert easy._as_years(range(0)) == []


# ---------------------------------------------------------------- StockNotFoundError


def test_stock_not_found_no_candidates():
    e = easy.StockNotFoundError("없는회사")
    assert e.query == "없는회사"
    assert e.candidates == []
    assert str(e) == (
        "'없는회사' 에 맞는 종목을 찾지 못했습니다"
        " — 종목명이나 6자리 코드를 확인하세요."
    )
    assert isinstance(e, LookupError)


def test_stock_not_found_single_candidate():
    e = easy.StockNotFoundError("삼성", ["삼성전자"])
    assert e.candidates == ["삼성전자"]
    assert str(e) == (
        "'삼성' 이(가) 여러 종목에 걸립니다: 삼성전자"
        " — 정확한 종목명이나 6자리 코드를 쓰세요."
    )


def test_stock_not_found_shows_only_first_five_candidates():
    names = [f"종목{i}" for i in range(1, 8)]
    e = easy.StockNotFoundError("종목", names)
    assert e.candidates == names  # 속성에는 전부 남는다
    msg = str(e)
    assert "종목1, 종목2, 종목3, 종목4, 종목5 —" in msg
    assert "종목6" not in msg and "종목7" not in msg


def test_stock_not_found_accepts_tuple_and_copies():
    src = ("A", "B")
    e = easy.StockNotFoundError("x", src)
    assert e.candidates == ["A", "B"]
    assert isinstance(e.candidates, list)


def test_stock_not_found_empty_sequence_same_as_none():
    assert str(easy.StockNotFoundError("q", [])) == str(easy.StockNotFoundError("q"))


# ---------------------------------------------------------------- resolve_ticker


async def test_resolve_ticker_lowercase_code_is_upper_and_skips_search():
    naver = _naver_with([])
    assert await easy.resolve_ticker(naver, "0126z0") == "0126Z0"
    naver.search.assert_not_called()


async def test_resolve_ticker_single_non_exact_hit_is_chosen():
    naver = _naver_with([("0162Z0", "RISE 삼성전자SK하이닉스채권혼합50", None)])
    assert await easy.resolve_ticker(naver, "삼성") == "0162Z0"


async def test_resolve_ticker_exact_name_with_spaces():
    naver = _naver_with([
        ("0162Z0", "RISE 삼성전자SK하이닉스채권혼합50", Market.KOSPI),
        ("000660", "SK하이닉스", Market.KOSPI),
    ])
    assert await easy.resolve_ticker(naver, "SK 하이닉스") == "000660"


async def test_resolve_ticker_first_of_several_exact_matches():
    naver = _naver_with([
        ("111111", "같은이름", Market.KOSPI),
        ("222222", "같은 이름", Market.KOSDAQ),
    ])
    assert await easy.resolve_ticker(naver, "같은이름") == "111111"


async def test_resolve_ticker_no_hits_raises_with_empty_candidates():
    naver = _naver_with([])
    with pytest.raises(easy.StockNotFoundError) as exc:
        await easy.resolve_ticker(naver, "없는회사")
    assert exc.value.query == "없는회사"
    assert exc.value.candidates == []


async def test_resolve_ticker_ambiguous_lists_all_candidates():
    hits = [(f"00000{i}", f"후보{i}", Market.KOSPI) for i in range(7)]
    naver = _naver_with(hits)
    with pytest.raises(easy.StockNotFoundError) as exc:
        await easy.resolve_ticker(naver, "후보")
    assert exc.value.candidates == [f"후보{i}" for i in range(7)]
    assert "후보4" in str(exc.value) and "후보5" not in str(exc.value)


# ---------------------------------------------------------------- 동기 헬퍼 (목)


@pytest.fixture
def naver(monkeypatch):
    inst = NaverScraper()
    inst.search = AsyncMock(return_value=[])
    inst.fetch_batch = AsyncMock(
        side_effect=lambda codes: [InvestmentRatio(ticker=c) for c in codes]
    )
    inst.close = AsyncMock()
    monkeypatch.setattr(easy, "NaverScraper", lambda: inst)
    return inst


@pytest.fixture
def dart(monkeypatch):
    inst = DartScraper(api_key="test")
    inst.fetch_financials = AsyncMock(
        side_effect=lambda t, y, report_type=ReportType.ANNUAL: FinancialStatement(
            ticker=t, year=y, report_type=report_type
        )
    )
    inst.fetch_financials_batch = batch_from(inst)
    inst.fetch_dividends = AsyncMock(side_effect=lambda t, y: Dividend(ticker=t, year=y))
    inst.load_corp_codes = AsyncMock(return_value={"005930": "00126380"})
    inst.close = AsyncMock()
    keys: list[str] = []

    def factory(api_key: str) -> DartScraper:
        keys.append(api_key)
        return inst

    monkeypatch.setattr(easy, "DartScraper", factory)
    inst.keys = keys
    return inst


def test_get_ratios_empty_input(naver):
    assert easy.get_ratios([]) == []
    naver.search.assert_not_called()
    naver.close.assert_awaited_once()


def test_get_dividends_quota_propagates_and_closes(naver, dart):
    dart.fetch_dividends.side_effect = DartQuotaExceededError("020")
    with pytest.raises(DartQuotaExceededError):
        easy.get_dividends("005930", [2023, 2024], api_key="k")
    dart.close.assert_awaited_once()
    assert dart.fetch_dividends.await_count == 1  # 첫 해에서 멈춘다


def test_get_financials_quota_propagates_and_closes(naver, dart):
    dart.fetch_financials.side_effect = DartQuotaExceededError("020")
    with pytest.raises(DartQuotaExceededError):
        easy.get_financials("005930", 2023, api_key="k")
    dart.close.assert_awaited_once()


def test_quota_during_load_corp_codes_propagates_and_closes(naver, dart):
    # open_dart 는 잡아서 닫고 그대로 다시 던진다 (DartKeyError 로 바꾸지 않음)
    dart.load_corp_codes.side_effect = DartQuotaExceededError("020")
    with pytest.raises(DartQuotaExceededError):
        easy.get_financials("005930", 2023, api_key="k")
    dart.close.assert_awaited_once()
    dart.fetch_financials.assert_not_called()


def test_get_financials_strips_api_key(naver, dart):
    easy.get_financials("005930", 2023, api_key="  k  ")
    assert dart.keys == ["k"]


def test_get_financials_empty_years_still_checks_key(naver, dart):
    assert easy.get_financials("005930", [], api_key="k") == []
    dart.load_corp_codes.assert_awaited_once()
    dart.fetch_financials.assert_not_called()
    dart.close.assert_awaited_once()


def test_get_financials_accepts_generator_years(naver, dart):
    fs = easy.get_financials("005930", (y for y in (2022, 2021)), api_key="k")
    assert [f.year for f in fs] == [2022, 2021]


def test_get_dividends_unknown_name_never_opens_dart(naver, dart):
    with pytest.raises(easy.StockNotFoundError):
        easy.get_dividends("없는회사", 2023, api_key="k")
    naver.close.assert_awaited_once()
    assert dart.keys == []

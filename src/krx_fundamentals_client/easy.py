"""``await`` 없이 쓰는 동기 헬퍼 — 스크립트·Jupyter·Colab 에서 바로 부른다.

    from krx_fundamentals_client import get_ratios
    get_ratios(["삼성전자", "000660"])

호출마다 스크레이퍼를 열고 닫는다. 많은 종목을 반복해서 받거나 async 앱이라면
``NaverScraper``·``DartScraper`` 를 직접 쓴다.
"""

from __future__ import annotations

import asyncio
import re
import warnings
from collections.abc import Coroutine, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from krx_fundamentals_client.models.schemas import (
    Dividend,
    FinancialStatement,
    InvestmentRatio,
    ReportType,
)
from krx_fundamentals_client.scrapers.dart import DartScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper

T = TypeVar("T")

_TICKER = re.compile(r"^[0-9A-Z]{6}$")


class StockNotFoundError(LookupError):
    """종목명으로 종목 하나를 정하지 못했다 — 검색 결과가 없거나 여러 종목에 걸린다.

    ``query`` 는 입력한 문자열, ``candidates`` 는 검색에 걸린 종목명(없으면 빈 리스트).
    네이버 검색 요청이 실패해도 결과가 없는 것과 같이 이 예외가 난다.
    """

    def __init__(self, query: str, candidates: Sequence[str] = ()) -> None:
        self.query = query
        self.candidates = list(candidates)
        if self.candidates:
            hint = ", ".join(self.candidates[:5])
            msg = (
                f"'{query}' 이(가) 여러 종목에 걸립니다: {hint}"
                " — 정확한 종목명이나 6자리 코드를 쓰세요."
            )
        else:
            msg = f"'{query}' 에 맞는 종목을 찾지 못했습니다 — 종목명이나 6자리 코드를 확인하세요."
        super().__init__(msg)


class DartKeyError(ValueError):
    """DART API 키가 비었거나, DART 가 종목 목록(corpCode)을 주지 않았다(틀린 키·네트워크).

    그대로 두면 모든 조회가 "공시 없음"처럼 빈 결과가 되므로 먼저 확인해 알린다.
    """


async def open_dart(api_key: str) -> DartScraper:
    """키를 확인한 ``DartScraper`` 를 연다. 틀리면 :class:`DartKeyError` (닫고 나서)."""
    if not api_key or not api_key.strip():
        raise DartKeyError(
            "DART API 키가 비어 있습니다 — https://opendart.fss.or.kr 에서 무료로 받으세요."
        )
    dart = DartScraper(api_key=api_key.strip())
    try:
        if not await dart.load_corp_codes():
            raise DartKeyError(
                "DART 에서 종목 목록(corpCode)을 받지 못했습니다 — API 키가 맞는지"
                "(https://opendart.fss.or.kr), 네트워크가 되는지 확인하세요."
            )
    except BaseException:
        await dart.close()
        raise
    return dart


def is_ticker(query: str) -> bool:
    """6자리 종목코드(영문 포함, 예: ``0126Z0``)처럼 보이면 True. 대소문자는 가리지 않는다."""
    return bool(_TICKER.match(query.upper()))


def same_name(a: str, b: str) -> bool:
    """공백·대소문자를 무시하고 같은 종목명인지."""
    return a.replace(" ", "").lower() == b.replace(" ", "").lower()


async def resolve_ticker(naver: NaverScraper, query: str) -> str:
    """종목명 또는 코드를 6자리 코드 하나로. 정할 수 없으면 :class:`StockNotFoundError`.

    이름이 정확히 같은 종목이 있으면 그것, 검색 결과가 하나뿐이면 그것을 고른다.
    """
    if is_ticker(query):
        return query.upper()
    hits = await naver.search(query)
    exact = [code for code, name, _ in hits if same_name(name, query)]
    if exact:
        return exact[0]
    if len(hits) == 1:
        return hits[0][0]
    raise StockNotFoundError(query, [name for _, name, _ in hits])


def _run(coro: Coroutine[Any, Any, T]) -> T:
    """코루틴을 끝까지 돌려 결과를 돌려준다. 이미 도는 루프(Jupyter)가 있으면 별도 스레드에서."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _as_list(stocks: str | Sequence[str]) -> list[str]:
    return [stocks] if isinstance(stocks, str) else list(stocks)


def _as_years(years: int | Iterable[int]) -> list[int]:
    return [years] if isinstance(years, int) else list(years)


async def _ratios(queries: list[str]) -> tuple[list[InvestmentRatio], list[str]]:
    naver = NaverScraper()
    try:
        tickers: list[str] = []
        for q in queries:
            code = await resolve_ticker(naver, q)
            if code not in tickers:
                tickers.append(code)
        ratios = await naver.fetch_batch(tickers)
    finally:
        await naver.close()
    got = {r.ticker for r in ratios}
    return ratios, [t for t in tickers if t not in got]


def get_ratios(stocks: str | Sequence[str]) -> list[InvestmentRatio]:
    """종목명 또는 6자리 코드로 네이버 투자지표를 받는다.

    현재가·시가총액·PER·PBR·EPS·BPS·배당수익률·52주 고저 등. ROE·부채비율은 ``None``.

    API 키가 필요 없다. 입력 순서를 지키고 중복은 한 번만. 종목을 정하지 못하면
    :class:`StockNotFoundError`, 지표를 받지 못한 종목은 빼고 ``UserWarning`` 으로 알린다.
    """
    ratios, missing = _run(_ratios(_as_list(stocks)))
    for code in missing:
        warnings.warn(f"{code}: 네이버에서 투자지표를 받지 못했습니다.", UserWarning, stacklevel=2)
    return ratios


async def _dart_by_year(stock: str, years: list[int], api_key: str, fetch) -> list:
    if not api_key or not api_key.strip():
        await open_dart(api_key)  # 네트워크 전에 DartKeyError
    naver = NaverScraper()
    try:
        ticker = await resolve_ticker(naver, stock)
    finally:
        await naver.close()
    dart = await open_dart(api_key)
    try:
        found = [await fetch(dart, ticker, y) for y in years]
    finally:
        await dart.close()
    return [x for x in found if x is not None]


def get_financials(
    stock: str,
    years: int | Iterable[int],
    *,
    api_key: str,
    report_type: ReportType = ReportType.ANNUAL,
) -> list[FinancialStatement]:
    """DART 재무제표(연결 우선, 없으면 개별)를 연도별로 받는다. 공시가 없는 해는 빠진다.

    ``api_key`` 는 https://opendart.fss.or.kr 에서 무료로 받는다. 키가 비었거나 틀리면
    :class:`DartKeyError`, 일한도를 다 쓰면 ``DartQuotaExceededError``.
    """
    return _run(
        _dart_by_year(
            stock, _as_years(years), api_key,
            lambda d, t, y: d.fetch_financials(t, y, report_type=report_type),
        )
    )


def get_dividends(stock: str, years: int | Iterable[int], *, api_key: str) -> list[Dividend]:
    """DART 배당(주당배당금·배당성향 등)을 연도별로 받는다. 공시가 없는 해는 빠진다."""
    return _run(
        _dart_by_year(stock, _as_years(years), api_key, lambda d, t, y: d.fetch_dividends(t, y))
    )

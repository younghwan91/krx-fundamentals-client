"""``await`` 없이 쓰는 동기 헬퍼 — 스크립트·Jupyter·Colab 에서 바로 부른다.

    from krx_fundamentals_client import get_ratios
    get_ratios(["삼성전자", "000660"])

호출마다 스크레이퍼를 열고 닫는다. 많은 종목을 반복해서 받거나 async 앱이라면
``NaverScraper``·``DartScraper`` 를 직접 쓴다.
"""

from __future__ import annotations

import asyncio
import operator
import warnings
from collections.abc import Awaitable, Callable, Coroutine, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from krx_fundamentals_client.models.schemas import (
    Dividend,
    FinancialStatement,
    InvestmentRatio,
    ReportType,
)
from krx_fundamentals_client.scrapers.dart import (
    NO_FILING_STATUS,
    QUOTA_EXHAUSTED_STATUS,
    TICKER_PATTERN,
    DartQuotaExceededError,
    DartScraper,
)
from krx_fundamentals_client.scrapers.naver import NaverScraper

T = TypeVar("T")

#: DART 조회가 실패한 사업연도와 그 status. ``(2023, "transport")`` 꼴.
YearFailure = tuple[int, str]



class StockNotFoundError(LookupError):
    """종목명으로 종목 하나를 정하지 못했다 — 검색 결과가 없거나 여러 종목에 걸린다.

    네이버 검색 요청이 실패해도 결과가 없는 것과 같이 이 예외가 난다.

    Attributes:
        query: 입력한 문자열.
        candidates: 검색에 걸린 종목명. 없으면 빈 리스트.
    """

    def __init__(self, query: str, candidates: Sequence[str] = ()) -> None:
        """입력과 후보로 사용자에게 보일 메시지를 만든다.

        Args:
            query: 입력한 종목명 또는 코드.
            candidates: 검색에 걸린 종목명. 메시지에는 앞 5개만 보인다.
        """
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


def _clean_key(api_key: str) -> str:
    """앞뒤 공백을 지운 DART 키를 돌려준다. 네트워크 요청 전에 빈 키를 거른다.

    Raises:
        DartKeyError: 키가 비었을 때.
    """
    if not api_key or not api_key.strip():
        raise DartKeyError(
            "DART API 키가 비어 있습니다 — https://opendart.fss.or.kr 에서 무료로 받으세요."
        )
    return api_key.strip()


async def open_dart(api_key: str) -> DartScraper:
    """키를 확인한 ``DartScraper`` 를 연다.

    corpCode 목록을 미리 받아 키가 맞는지 본다. 실패하면 스크레이퍼를 닫고 나서 올린다.

    Args:
        api_key: DART OpenAPI 인증키. 앞뒤 공백은 지운다.

    Returns:
        corpCode 목록을 받아 둔 ``DartScraper``. 다 쓰면 호출자가 ``close()`` 한다.

    Raises:
        DartKeyError: 키가 비었거나 corpCode 목록을 받지 못했을 때.
        DartQuotaExceededError: corpCode 를 받다가 일한도 소진 응답을 받았을 때.
    """
    dart = DartScraper(api_key=_clean_key(api_key))
    try:
        if not await dart.load_corp_codes():
            raise DartKeyError(
                f"DART 에서 종목 목록(corpCode)을 받지 못했습니다(status={dart._corp_map_failure})"
                " — 010·011 이면 API 키(https://opendart.fss.or.kr), transport 면 네트워크를"
                " 확인하세요."
            )
    except BaseException:
        await dart.close()
        raise
    return dart


def is_ticker(query: str) -> bool:
    """숫자로 시작하는 6자리 종목코드(영문 포함, 예: ``0126Z0``)처럼 보이는지 본다.

    Args:
        query: 검사할 문자열. 대소문자는 가리지 않는다.

    Returns:
        종목코드 꼴이면 True.
    """
    return TICKER_PATTERN.fullmatch(query.upper()) is not None


def same_name(a: str, b: str) -> bool:
    """공백·대소문자를 무시하고 같은 종목명인지 본다.

    Args:
        a: 비교할 종목명.
        b: 비교할 다른 종목명.

    Returns:
        공백을 지우고 소문자로 바꾼 두 이름이 같으면 True.
    """
    return a.replace(" ", "").lower() == b.replace(" ", "").lower()


async def resolve_ticker(naver: NaverScraper, query: str) -> str:
    """종목명 또는 코드를 6자리 코드 하나로 정한다.

    코드 꼴이면 대문자로 바꿔 그대로 쓴다. 아니면 네이버에서 검색해 이름이 정확히
    같은 종목이 있으면 그것, 검색 결과가 하나뿐이면 그것을 고른다.

    Args:
        naver: 검색에 쓸 열린 ``NaverScraper``.
        query: 종목명 또는 6자리 종목코드.

    Returns:
        6자리 종목코드.

    Raises:
        StockNotFoundError: 검색 결과가 없거나 여러 종목에 걸려 하나로 정할 수 없을 때.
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


async def resolve_unique(
    queries: Iterable[str], lookup: Callable[[str], Awaitable[str | None]]
) -> dict[str, str]:
    """입력들을 종목코드로 정한다. 같은 입력은 한 번만 찾고 같은 코드는 한 번만 남긴다.

    보유 내역처럼 같은 종목명이 여러 번 나와도 검색 요청은 이름마다 한 번이다.
    찾지 못한 입력(``lookup`` 이 None)은 기억하지 않아, 다시 나오면 다시 찾는다.

    Args:
        queries: 종목명 또는 6자리 코드들.
        lookup: 입력 하나를 종목코드로 정하는 함수. 정하지 못하면 None 을 돌려주거나
            예외를 올린다(예외는 그대로 전파된다).

    Returns:
        ``{종목코드: 그 코드로 처음 정해진 입력}``. 코드가 처음 나온 순서를 따른다.
    """
    resolved: set[str] = set()
    first_query: dict[str, str] = {}
    for q in queries:
        if q not in resolved and (code := await lookup(q)) is not None:
            resolved.add(q)
            first_query.setdefault(code, q)
    return first_query


def _run(coro: Coroutine[Any, Any, T]) -> T:
    """코루틴을 끝까지 돌려 결과를 돌려준다.

    이미 도는 이벤트 루프(Jupyter)가 있으면 별도 스레드의 새 루프에서 돌린다.

    Args:
        coro: 돌릴 코루틴.

    Returns:
        코루틴의 결과.

    Raises:
        Exception: 코루틴이 올린 예외를 그대로 다시 올린다.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _as_list(stocks: str | Sequence[str]) -> list[str]:
    """문자열 하나 또는 문자열 목록을 리스트로 맞춘다.

    Args:
        stocks: 종목 하나 또는 여러 개.

    Returns:
        종목 리스트.

    Raises:
        TypeError: 문자열이 아닌 종목이 있을 때. 숫자 ``5930`` 은 앞자리 0 이 사라져
            어느 코드인지 알 수 없으므로 바꾸지 않는다.
    """
    single = isinstance(stocks, str) or not isinstance(stocks, Iterable)
    items: list[Any] = [stocks] if single else list(stocks)
    for item in items:
        if not isinstance(item, str):
            raise TypeError(f"종목은 문자열로 주세요(예: '005930'): {item!r}")
    return items


def _as_years(years: int | Iterable[int]) -> list[int]:
    """연도 하나 또는 연도 목록을 리스트로 맞춘다.

    Args:
        years: 연도 하나 또는 여러 개.

    Returns:
        연도 리스트.

    Raises:
        TypeError: 문자열이거나 정수가 아닌 연도가 있을 때. 문자열 ``"2022"`` 를 글자마다
            나눠 2년·0년을 조회하지 않게 한다.
    """
    if isinstance(years, str):
        raise TypeError(f"years 는 정수로 주세요(예: 2022): {years!r}")
    items = years if isinstance(years, Iterable) else [years]
    try:
        return [operator.index(y) for y in items]  # numpy 정수도 받는다
    except TypeError:
        raise TypeError(f"years 는 정수로 주세요(예: 2022): {years!r}") from None


async def _resolve_all(naver: NaverScraper, queries: Sequence[str]) -> list[str]:
    """종목들을 코드로 정한다. 같은 코드는 한 번만 남긴다.

    Args:
        naver: 검색에 쓸 열린 ``NaverScraper``.
        queries: 종목명 또는 6자리 코드 목록.

    Returns:
        종목코드 목록. 입력 순서를 따른다.

    Raises:
        StockNotFoundError: 어느 하나라도 종목을 정하지 못했을 때.
    """
    return list(await resolve_unique(queries, lambda q: resolve_ticker(naver, q)))


async def _ratios(queries: list[str]) -> tuple[list[InvestmentRatio], list[str]]:
    """종목들을 코드로 정하고 네이버 투자지표를 받는다.

    Args:
        queries: 종목명 또는 6자리 코드 목록. 같은 코드는 한 번만 받는다.

    Returns:
        ``(받은 투자지표, 지표를 받지 못한 종목코드)``. 둘 다 입력 순서를 따른다.

    Raises:
        StockNotFoundError: 어느 하나라도 종목을 정하지 못했을 때.
    """
    naver = NaverScraper()
    try:
        tickers = await _resolve_all(naver, queries)
        ratios = await naver.fetch_batch(tickers)
    finally:
        await naver.close()
    got = {r.ticker for r in ratios}
    return ratios, [t for t in tickers if t not in got]


def get_ratios(stocks: str | Sequence[str]) -> list[InvestmentRatio]:
    """종목명 또는 6자리 코드로 네이버 투자지표를 받는다.

    현재가·시가총액·PER·PBR·EPS·BPS·배당수익률·52주 고저 등. ROE·부채비율은 ``None``.
    API 키가 필요 없다. 입력 순서를 지키고 중복은 한 번만 받는다. 지표를 받지 못한
    종목은 빼고 ``UserWarning`` 으로 알린다.

    Args:
        stocks: 종목명 또는 6자리 코드. 하나 또는 여러 개.

    Returns:
        받은 종목의 투자지표 목록.

    Raises:
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
    """
    ratios, missing = _run(_ratios(_as_list(stocks)))
    for code in missing:
        warnings.warn(f"{code}: 네이버에서 투자지표를 받지 못했습니다.", UserWarning, stacklevel=2)
    return ratios


async def _open_for(stocks: Sequence[str], api_key: str) -> tuple[list[str], DartScraper]:
    """키를 확인하고 종목들을 코드로 정한 뒤 DART 를 연다.

    키가 비었으면 네트워크 요청 전에 :class:`DartKeyError` 를 올린다.

    Args:
        stocks: 종목명 또는 6자리 코드 목록.
        api_key: DART OpenAPI 인증키.

    Returns:
        ``(종목코드 목록, corpCode 를 받아 둔 DartScraper)``. 다 쓰면 호출자가 닫는다.

    Raises:
        DartKeyError: 키가 비었거나 틀렸을 때.
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
        DartQuotaExceededError: corpCode 를 받다가 일한도를 다 썼을 때.
    """
    _clean_key(api_key)
    naver = NaverScraper()
    try:
        tickers = await _resolve_all(naver, stocks)
    finally:
        await naver.close()
    return tickers, await open_dart(api_key)


def _failure_sink(
    year: int, failures: list[YearFailure] | None
) -> Callable[[str, str], None]:
    """실패한 요청의 status 를 ``failures`` 에 더하는 ``on_status`` 콜백을 만든다.

    공시 없음(013)은 실패가 아니고, 한도 소진(020)은 예외로 따로 올라가므로 뺀다.
    """

    def sink(status: str, context: str) -> None:
        if failures is None or status in (NO_FILING_STATUS, QUOTA_EXHAUSTED_STATUS):
            return
        if (year, status) not in failures:
            failures.append((year, status))

    return sink


def describe_failures(failures: Iterable[YearFailure]) -> str:
    """요청이 실패한 연도를 "공시 없음"과 구별되는 한 문장으로 쓴다.

    Args:
        failures: ``(연도, status)`` 목록.

    Returns:
        실패한 연도와 status 를 담은 문장.
    """
    detail = ", ".join(f"{year}({status})" for year, status in failures)
    return f"DART 요청이 실패해 빠진 결과가 있습니다(공시 없음이 아닙니다): {detail}"


def _warn_failures(stocks: Sequence[str], failures: Sequence[YearFailure]) -> None:
    """실패한 연도가 있으면 공개 헬퍼를 부른 줄에 ``UserWarning`` 을 낸다.

    종목을 앞에 적는다 — 문구가 같으면 파이썬이 반복문의 두 번째 경고부터 숨긴다.
    """
    if failures:
        message = f"{', '.join(stocks)}: {describe_failures(failures)}"
        warnings.warn(message, UserWarning, stacklevel=3)


async def fetch_financials_by_year(
    dart: DartScraper,
    tickers: list[str],
    years: Sequence[int],
    report_type: ReportType = ReportType.ANNUAL,
    failures: list[YearFailure] | None = None,
) -> list[FinancialStatement]:
    """여러 종목의 재무제표를 연도마다 배치 호출(``fnlttMultiAcnt``) 한 번으로 받는다.

    종목×연도마다 부르는 것보다 DART 호출이 종목 수만큼 준다(100종목까지 한 번).
    연결 우선 규칙은 단건 :meth:`DartScraper.fetch_financials` 와 같다.

    Args:
        dart: corpCode 를 받아 둔 열린 ``DartScraper``.
        tickers: 6자리 종목코드 목록.
        years: 사업연도 목록.
        report_type: 보고서 종류. 기본은 사업보고서.
        failures: 주면 요청이 실패한 연도를 ``(연도, status)`` 로 여기에 더한다.
            공시 없음(013)은 실패가 아니다.

    Returns:
        종목 순서대로, 한 종목 안에서는 ``years`` 순서대로 늘어놓은 재무제표.
        공시가 없는 (종목, 연도)는 빠진다.

    Raises:
        DartQuotaExceededError: 일한도를 다 썼을 때. 그 전에 받은 재무제표는 같은
            순서로 ``partial`` 에 담긴다.
    """
    by_year: dict[int, dict[str, FinancialStatement | None]] = {}

    def ordered() -> list[FinancialStatement]:
        return [
            fs
            for t in tickers
            for y in years
            if (fs := by_year.get(y, {}).get(t)) is not None
        ]

    for year in years:
        if year in by_year:
            continue
        try:
            by_year[year] = await dart.fetch_financials_batch(
                tickers, year, report_type=report_type, on_status=_failure_sink(year, failures)
            )
        except DartQuotaExceededError as e:
            if isinstance(e.partial, dict):
                by_year[year] = e.partial  # 그해 앞 청크에서 받은 종목
            e.partial = ordered()  # 한도 전에 받은 것은 버리지 않는다
            raise
    return ordered()


async def _financials(
    stocks: list[str],
    years: list[int],
    api_key: str,
    report_type: ReportType,
    failures: list[YearFailure],
) -> list[FinancialStatement]:
    """종목들을 코드로 정하고 연도마다 배치로 재무제표를 받는다.

    Args:
        stocks: 종목명 또는 6자리 코드 목록.
        years: 사업연도 목록.
        api_key: DART OpenAPI 인증키.
        report_type: 보고서 종류.
        failures: 요청이 실패한 연도를 더할 목록. 도중에 예외가 나도 호출자에게 남는다.

    Returns:
        :func:`fetch_financials_by_year` 의 결과.

    Raises:
        DartKeyError: 키가 비었거나 틀렸을 때.
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
        DartQuotaExceededError: DART 일한도를 다 썼을 때.
    """
    if not stocks:
        _clean_key(api_key)
        return []  # corpCode 목록을 받을 까닭이 없다
    tickers, dart = await _open_for(stocks, api_key)
    try:
        return await fetch_financials_by_year(dart, tickers, years, report_type, failures)
    finally:
        await dart.close()


async def _dart_by_year(
    stock: str,
    years: list[int],
    api_key: str,
    fetch: Callable[[DartScraper, str, int, Callable[[str, str], None]], Awaitable[T | None]],
    failures: list[YearFailure],
) -> list[T]:
    """종목 하나를 코드로 정하고 연도마다 DART 조회를 돌린다.

    Args:
        stock: 종목명 또는 6자리 코드.
        years: 조회할 사업연도 목록.
        api_key: DART OpenAPI 인증키.
        fetch: ``(dart, 종목코드, 연도, on_status)`` 로 그해 결과(없으면 ``None``)를 내는 함수.
        failures: 요청이 실패한 연도를 더할 목록. 도중에 예외가 나도 호출자에게 남는다.

    Returns:
        ``None`` 을 뺀 연도별 결과. ``years`` 순서를 따른다.

    Raises:
        DartKeyError: 키가 비었거나 틀렸을 때.
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
        DartQuotaExceededError: DART 일한도를 다 썼을 때. 그 전에 받은 해는 ``partial`` 에 담긴다.
    """
    (ticker,), dart = await _open_for([stock], api_key)
    found: list[T] = []
    try:
        for y in years:
            item = await fetch(dart, ticker, y, _failure_sink(y, failures))
            if item is not None:
                found.append(item)
    except DartQuotaExceededError as e:
        e.partial = found  # 한도 전에 받은 해는 버리지 않는다
        raise
    finally:
        await dart.close()
    return found


def get_financials(
    stock: str | Sequence[str],
    years: int | Iterable[int],
    *,
    api_key: str,
    report_type: ReportType = ReportType.ANNUAL,
) -> list[FinancialStatement]:
    """DART 재무제표(연결 우선, 없으면 개별)를 연도별로 받는다. 공시가 없는 해는 빠진다.

    여러 종목은 한 번에 넘긴다 — 종목 목록(corpCode)을 한 번만 받고, 연도마다 배치
    호출 한 번으로 모든 종목을 받는다. 반복문으로 한 종목씩 부르면 그때마다 목록을
    새로 받고 호출 수도 종목 수만큼 는다.

    Args:
        stock: 종목명 또는 6자리 코드. 하나 또는 여러 개.
        years: 사업연도 하나 또는 여러 개.
        api_key: DART OpenAPI 인증키. https://opendart.fss.or.kr 에서 무료로 받는다.
        report_type: 보고서 종류. 기본은 사업보고서.

    Returns:
        재무제표 목록. 종목 입력 순서대로, 한 종목 안에서는 연도 순서대로 놓인다.
        공시가 없는 해는 빠진다. 종목은 각 항목의 ``ticker`` 로 구분한다. 요청이 실패해
        빠진 해는 ``UserWarning`` 으로 알린다.

    Raises:
        DartKeyError: 키가 비었거나 틀렸을 때.
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
        DartQuotaExceededError: DART 일한도를 다 썼을 때. 그 전에 받은 것은 ``e.partial``.
        ValueError: ``report_type`` 이 ``ReportType`` 값이 아닐 때.
    """
    report_type = ReportType(report_type)
    stocks = _as_list(stock)
    failures: list[YearFailure] = []
    try:
        return _run(_financials(stocks, _as_years(years), api_key, report_type, failures))
    finally:
        _warn_failures(stocks, failures)


def get_dividends(stock: str, years: int | Iterable[int], *, api_key: str) -> list[Dividend]:
    """DART 배당(주당배당금·배당성향 등)을 연도별로 받는다. 공시가 없는 해는 빠진다.

    Args:
        stock: 종목명 또는 6자리 코드.
        years: 사업연도 하나 또는 여러 개.
        api_key: DART OpenAPI 인증키.

    Returns:
        연도별 배당. 공시가 없는 해는 빠진다. 요청이 실패해 빠진 해는 ``UserWarning``
        으로 알린다.

    Raises:
        DartKeyError: 키가 비었거나 틀렸을 때.
        StockNotFoundError: 종목을 하나로 정하지 못했을 때.
        DartQuotaExceededError: DART 일한도를 다 썼을 때. 그 전에 받은 해는 ``e.partial``.
    """
    if not isinstance(stock, str):
        raise TypeError(f"종목 하나를 문자열로 주세요(예: '005930'): {stock!r}")
    failures: list[YearFailure] = []
    try:
        return _run(
            _dart_by_year(
                stock,
                _as_years(years),
                api_key,
                lambda dart, ticker, year, on_status: dart.fetch_dividends(
                    ticker, year, on_status=on_status
                ),
                failures,
            )
        )
    finally:
        _warn_failures([stock], failures)

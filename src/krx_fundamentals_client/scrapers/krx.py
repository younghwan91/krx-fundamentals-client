"""KRX 정보데이터시스템(data.krx.co.kr) CSV 스크래퍼.

OTP 를 받아 CSV 를 내려받는 2단계 방식으로 투자지표·시가총액·상장주식수·업종별 시세를
모은다. 이 경로는 2026-08·2026-12 실측 기준 막혀 있어 ``KrxBlockedError`` 를 낸다
(docs/krx-blocked.md). 종목별 투자지표는 ``NaverScraper`` 로 받는다.
"""

from __future__ import annotations

import csv
import io
import logging
import warnings
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, NamedTuple, TypeVar

import httpx

from krx_fundamentals_client.config import (
    KRX_BASE_URL,
    KRX_DOWNLOAD_URL,
    KRX_HTTP,
    KRX_OTP_URL,
    KRX_REFERER,
)
from krx_fundamentals_client.models.schemas import (
    InvestmentRatio,
    Market,
    SectorOverview,
)
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.base import parse_float as _parse_float
from krx_fundamentals_client.scrapers.base import parse_int as _parse_int

logger = logging.getLogger(__name__)

T = TypeVar("T")

# 값의 출처는 config 다. 이 이름들은 예전 import 경로를 위해 남긴 별칭이다.
OTP_URL = KRX_OTP_URL
DOWNLOAD_URL = KRX_DOWNLOAD_URL
REFERER = KRX_REFERER
_BLOCKED_HINT = (
    "KRX 정보데이터시스템이 자동 수집을 막아 데이터를 주지 않습니다({why}). "
    "종목별 PER·PBR·시가총액은 NaverScraper 를 쓰세요. "
    "https://github.com/younghwan91/krx-fundamentals-client/blob/main/docs/krx-blocked.md"
)


class KrxBlockedError(RuntimeError):
    """KRX 가 자동 수집을 막아 데이터를 주지 않는다.

    차단 모습이 바뀌어 왔다: 2026-08 에는 OTP 응답이 ``LOGOUT`` 이었고(예외 없이 빈 결과가 나와
    "종목 없음"과 구별되지 않았다), 2026-12 에는 OTP 는 나오지만 CSV 다운로드가 403 이다.
    종목별 투자지표는 ``NaverScraper`` 로 받는다. 추적 기록: docs/krx-blocked.md
    """


MARKET_CODE = {
    Market.KOSPI: "STK",
    Market.KOSDAQ: "KSQ",
}


def _recent_business_day() -> str:
    """가장 최근의 영업일로 보이는 날짜를 돌려준다.

    토·일이면 직전 금요일로 당긴다. 공휴일은 고려하지 않는다.

    Returns:
        ``YYYYMMDD`` 문자열.
    """
    today = datetime.now()
    weekday = today.weekday()
    if weekday == 5:  # Saturday
        today -= timedelta(days=1)
    elif weekday == 6:  # Sunday
        today -= timedelta(days=2)
    return today.strftime("%Y%m%d")


def _decode_csv(content: bytes) -> str:
    """KRX CSV 바이트를 문자열로 디코딩한다.

    utf-8-sig·utf-8·cp949·euc-kr 순서로 시도한다.

    Args:
        content: 내려받은 CSV 바이트.

    Returns:
        디코딩한 문자열. 모두 실패하면 utf-8 로 읽고 깨진 글자는 대체 문자로 바꾼다.
    """
    for encoding in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return content.decode("utf-8", errors="replace")


class _CsvTable(NamedTuple):
    """헤더와 데이터 행으로 나눈 CSV. 튜플처럼 ``headers, rows = table`` 로 풀어 쓴다.

    Attributes:
        headers: 첫 행(컬럼 이름).
        rows: 나머지 데이터 행.
    """

    headers: list[str]
    rows: list[list[str]]


def _parse_csv_rows(text: str) -> _CsvTable:
    """CSV 문자열을 헤더와 데이터 행으로 나눈다.

    Args:
        text: CSV 문자열.

    Returns:
        ``_CsvTable(headers, rows)``. 헤더 외에 데이터 행이 없으면 ``([], [])``.
    """
    reader = csv.reader(io.StringIO(text.strip()))
    rows = list(reader)
    if len(rows) < 2:
        return _CsvTable([], [])
    return _CsvTable(rows[0], rows[1:])


def _float_cell(row: list[str], col: dict[str, int], name: str) -> float | None:
    """있을 수도 없을 수도 있는 컬럼의 값을 float 으로 읽는다.

    Args:
        row: 데이터 행.
        col: 컬럼 이름 → 위치.
        name: 읽을 컬럼 이름.

    Returns:
        읽은 값. 컬럼이 없거나 값이 숫자가 아니면 None.

    Raises:
        IndexError: 컬럼은 있는데 행이 그 위치보다 짧을 때. 호출부가 그 행을 건너뛴다.
    """
    return _parse_float(row[col[name]]) if name in col else None


def _won_to_eok(cell: str) -> float | None:
    """원 단위 칸을 억원으로 읽는다.

    Args:
        cell: KRX CSV 의 금액 칸(원).

    Returns:
        억원 단위 값. 숫자가 아니면 None.
    """
    won = _parse_float(cell)
    return None if won is None else won / 1_0000_0000


class KrxScraper(BaseScraper):
    """KRX 정보데이터시스템 전종목 통계 CSV 스크래퍼.

    공개 ``fetch_*`` 메서드는 모두 OTP 2단계 다운로드를 거치며, 지금은 차단되어
    ``KrxBlockedError`` 를 낸다.

    Attributes:
        source: 로그 접두어 ``"krx"``.
        base_url: KRX 정보데이터시스템 기본 URL(``config.KRX_BASE_URL``).
        min_delay: 요청 전 무작위 지연의 하한(1.0초, ``config.KRX_HTTP``).
        max_delay: 요청 전 무작위 지연의 상한(3.0초, ``config.KRX_HTTP``).
        timeout: httpx 클라이언트 타임아웃(30초, ``config.KRX_HTTP``).
    """

    source = "krx"
    base_url = KRX_BASE_URL
    min_delay = KRX_HTTP.min_delay
    max_delay = KRX_HTTP.max_delay
    timeout = KRX_HTTP.timeout
    max_retries = KRX_HTTP.max_retries

    # ------------------------------------------------------------------ #
    #  OTP two-step download
    # ------------------------------------------------------------------ #

    async def _post(self, url: str, data: dict[str, Any], *, what: str) -> httpx.Response:
        """KRX 에 Referer 를 붙여 POST 하고, 401·403 은 차단 예외로 바꾼다.

        Args:
            url: 요청 URL.
            data: 폼 파라미터.
            what: 차단 메시지에 적을 단계 이름(``"OTP 발급"`` 등).

        Returns:
            성공한 응답.

        Raises:
            KrxBlockedError: 응답이 401·403 일 때.
            httpx.HTTPStatusError: 401·403 이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        try:
            return await self.fetch_post(url, data=data, headers={"Referer": REFERER})
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if status in (401, 403):
                raise KrxBlockedError(_BLOCKED_HINT.format(why=f"{what} {status}")) from e
            raise

    async def _get_otp(self, params: dict[str, Any]) -> str:
        """1단계: KRX 에서 일회용 OTP 토큰을 받는다.

        Args:
            params: OTP 발급 폼 파라미터(``url``·``mktId``·``trdDd`` 등).

        Returns:
            OTP 토큰 문자열.

        Raises:
            KrxBlockedError: OTP 발급이 401·403 이거나 응답이 ``LOGOUT`` 일 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 401·403 이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        resp = await self._post(OTP_URL, params, what="OTP 발급")
        otp = resp.text.strip()
        if otp == "LOGOUT":
            raise KrxBlockedError(_BLOCKED_HINT.format(why="OTP 응답 LOGOUT"))
        if not otp or len(otp) > 500:
            raise ValueError(f"Unexpected OTP response (len={len(otp)})")
        return otp

    async def _download_csv(self, otp: str) -> str:
        """2단계: OTP 를 내고 CSV 데이터를 받는다.

        Args:
            otp: ``_get_otp`` 가 받은 토큰.

        Returns:
            디코딩한 CSV 문자열.

        Raises:
            KrxBlockedError: CSV 다운로드가 401·403 일 때.
            httpx.HTTPStatusError: 401·403 이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        resp = await self._post(DOWNLOAD_URL, {"code": otp}, what="CSV 다운로드")
        return _decode_csv(resp.content)

    async def _fetch_stat_csv(
        self, url_code: str, extra_params: dict[str, Any],
    ) -> _CsvTable:
        """MDCSTAT 통계 CSV를 OTP 2단계로 내려받아 헤더와 행으로 나눈다.

        Args:
            url_code: 통계 화면 코드(``"dbms/MDC/STAT/standard/MDCSTAT03501"`` 등).
            extra_params: 공통 파라미터에 더할 화면별 파라미터.

        Returns:
            ``_CsvTable(headers, rows)``. 데이터 행이 없으면 ``([], [])``.

        Raises:
            KrxBlockedError: KRX 가 OTP 발급이나 CSV 다운로드를 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        params = {
            "locale": "ko_KR",
            "csvxls_isNo": "false",
            "name": "fileDown",
            "url": url_code,
            **extra_params,
        }
        otp = await self._get_otp(params)
        text = await self._download_csv(otp)
        return _parse_csv_rows(text)

    async def _fetch_quote_column(
        self,
        market: Market,
        trd_dd: str | None,
        what: str,
        columns: tuple[str, ...],
        parse: Callable[[str], T | None],
        *,
        need_ticker: bool = False,
    ) -> dict[str, T]:
        """전종목 시세(MDCSTAT01501) CSV 를 받아 종목코드별로 한 컬럼의 값을 읽는다.

        시가총액과 상장주식수가 이 CSV 에 함께 온다.

        Args:
            market: ``Market.KOSPI`` 또는 ``Market.KOSDAQ``.
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.
            what: 로그에 적을 이름(``"market-cap"``·``"listed-shares"``).
            columns: 읽을 컬럼 이름 후보. 헤더에 있는 첫 이름을 쓰고, 경고에는 첫 후보를 적는다.
            parse: 칸 문자열을 값으로 바꾸는 함수. None 을 돌려주면 그 행을 뺀다.
            need_ticker: True 면 ``종목코드`` 컬럼이 없을 때도 "컬럼 없음" 경고를 낸다.
                False 면 경고 없이 행마다 건너뛴다(시가총액의 기존 동작).

        Returns:
            ``{종목코드: 값}``. 지원하지 않는 시장이거나 데이터·컬럼이 없으면 빈 dict.
            형식이 깨졌거나 값이 없는 행은 건너뛴다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때. 그 밖의 예외도
                :meth:`_fetch_stat_csv` 와 같다.
        """
        date = trd_dd or _recent_business_day()
        mkt_id = MARKET_CODE.get(market)
        if mkt_id is None:
            logger.warning("[krx] Unsupported market for %s: %s", what, market)
            return {}

        headers, rows = await self._fetch_stat_csv(
            "dbms/MDC/STAT/standard/MDCSTAT01501",
            {"mktId": mkt_id, "trdDd": date, "share": "1", "money": "1"},
        )
        if not rows:
            logger.warning("[krx] No %s data for %s on %s", what, market, date)
            return {}

        col = {name: idx for idx, name in enumerate(headers)}
        column = next((c for c in columns if c in col), None)
        if column is None or (need_ticker and "종목코드" not in col):
            logger.warning("[krx] %s column not found in headers: %s", columns[0], headers)
            return {}

        mapping: dict[str, T] = {}
        for row in rows:
            try:
                ticker = row[col["종목코드"]].strip()
                value = parse(row[col[column]])
                if value is not None:
                    mapping[ticker] = value
            except (KeyError, IndexError):
                continue

        logger.info(
            "[krx] Fetched %s for %d tickers in %s (%s)", what, len(mapping), market.value, date,
        )
        return mapping

    # ------------------------------------------------------------------ #
    #  PER / PBR / 배당수익률
    # ------------------------------------------------------------------ #

    async def fetch_investment_ratios(
        self, market: Market, trd_dd: str | None = None,
    ) -> list[InvestmentRatio]:
        """PER/PBR/배당수익률 전종목 데이터를 수집한다(MDCSTAT03501).

        Args:
            market: ``Market.KOSPI`` 또는 ``Market.KOSDAQ``.
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.

        Returns:
            종목별 ``InvestmentRatio`` 목록. 지원하지 않는 시장이거나 데이터가
            없으면 빈 리스트. 형식이 깨진 행은 건너뛴다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        date = trd_dd or _recent_business_day()
        mkt_id = MARKET_CODE.get(market)
        if mkt_id is None:
            logger.warning("[krx] Unsupported market for ratios: %s", market)
            return []

        headers, rows = await self._fetch_stat_csv(
            "dbms/MDC/STAT/standard/MDCSTAT03501",
            {"mktId": mkt_id, "trdDd": date, "share": "1", "money": "1"},
        )
        if not rows:
            logger.warning("[krx] No ratio data for %s on %s", market, date)
            return []

        col = {name: idx for idx, name in enumerate(headers)}
        results: list[InvestmentRatio] = []

        for row in rows:
            try:
                ticker = row[col["종목코드"]].strip()
                name = row[col["종목명"]].strip()
                results.append(
                    InvestmentRatio(
                        ticker=ticker,
                        name=name,
                        market=market,
                        price=_float_cell(row, col, "종가"),
                        eps=_float_cell(row, col, "EPS"),
                        per=_float_cell(row, col, "PER"),
                        bps=_float_cell(row, col, "BPS"),
                        pbr=_float_cell(row, col, "PBR"),
                        dividend_yield=_float_cell(row, col, "배당수익률"),
                    ),
                )
            except (KeyError, IndexError) as e:
                logger.debug("[krx] Skipping malformed ratio row: %s", e)

        logger.info(
            "[krx] Fetched %d investment ratios for %s (%s)",
            len(results), market.value, date,
        )
        return results

    # ------------------------------------------------------------------ #
    #  시가총액
    # ------------------------------------------------------------------ #

    async def fetch_market_cap(
        self, market: Market, trd_dd: str | None = None,
    ) -> dict[str, float]:
        """전종목 시세(MDCSTAT01501)에서 ticker → 시가총액(억원) 매핑을 만든다.

        Args:
            market: ``Market.KOSPI`` 또는 ``Market.KOSDAQ``.
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.

        Returns:
            ``{종목코드: 시가총액(억원)}``. 지원하지 않는 시장이거나 데이터·시가총액
            컬럼이 없으면 빈 dict. 형식이 깨졌거나 값이 없는 행은 건너뛴다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        return await self._fetch_quote_column(
            market, trd_dd, "market-cap", ("시가총액", "시가총액(원)"), _won_to_eok,
        )

    # ------------------------------------------------------------------ #
    #  상장주식수 (Listed Shares)
    # ------------------------------------------------------------------ #

    async def fetch_listed_shares(
        self, market: Market, trd_dd: str | None = None,
    ) -> dict[str, int]:
        """전종목 시세에서 ticker → 상장주식수 매핑을 만든다.

        시가총액과 동일한 MDCSTAT01501(전종목 시세) CSV에 상장주식수가 함께 담겨
        있다. ``trd_dd``를 넘기면 과거 임의 거래일의 스냅샷도 받을 수 있으므로,
        point-in-time(생존편향 없는) 유니버스와 '시가총액 대비 수급 비율' 피처의
        분모를 구성할 수 있다 — **소스가 살아 있다면.**

        ⛔ **이 경로는 막혀 있다(2026-08·2026-12 실측)** — :class:`KrxBlockedError` 를 낸다.
        예전에는 막힌 것이 빈 dict 로 나와 "상장주식수가 없는 날" 과 구별되지 않았다
        (docs/krx-blocked.md).

        예전 docstring 은 "인증 없이 전 종목을 한 번에 받을 수 있다" 고 적고
        있었다 — 이 메서드를 새로 쓰는 사람이 가장 먼저 읽고 가장 크게 속는
        문장이라 남겨두지 않는다.

        Args:
            market: ``Market.KOSPI`` 또는 ``Market.KOSDAQ``.
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.

        Returns:
            ``{종목코드: 상장주식수}``. 지원하지 않는 시장이거나 데이터가 없거나
            ``상장주식수``·``종목코드`` 컬럼이 없으면 빈 dict. 형식이 깨졌거나
            값이 없는 행은 건너뛴다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때(현재 상태).
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        return await self._fetch_quote_column(
            market, trd_dd, "listed-shares", ("상장주식수",), _parse_int, need_ticker=True,
        )

    # ------------------------------------------------------------------ #
    #  업종별 시세 (Sector Overview)
    # ------------------------------------------------------------------ #

    async def fetch_sectors(
        self, trd_dd: str | None = None,
    ) -> list[SectorOverview]:
        """KSE 업종별 시세를 수집한다(MDCSTAT03901).

        Args:
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.

        Returns:
            업종별 ``SectorOverview`` 목록. 데이터가 없으면 빈 리스트.
            업종명이 없거나 형식이 깨진 행은 건너뛴다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        date = trd_dd or _recent_business_day()

        headers, rows = await self._fetch_stat_csv(
            "dbms/MDC/STAT/standard/MDCSTAT03901",
            {"indTpCd": "1", "trdDd": date},
        )
        if not rows:
            logger.warning("[krx] No sector data for %s", date)
            return []

        col = {name: idx for idx, name in enumerate(headers)}
        results: list[SectorOverview] = []

        for row in rows:
            try:
                if "업종명" not in col:
                    continue
                sector_name = row[col["업종명"]].strip()
                if not sector_name:
                    continue
                results.append(
                    SectorOverview(
                        sector=sector_name,
                        total_market_cap=_float_cell(row, col, "시가총액"),
                    ),
                )
            except (KeyError, IndexError) as e:
                logger.debug("[krx] Skipping malformed sector row: %s", e)

        logger.info("[krx] Fetched %d sectors (%s)", len(results), date)
        return results

    # ------------------------------------------------------------------ #
    #  Merge market-cap into ratios
    # ------------------------------------------------------------------ #

    async def _enrich_ratios(
        self, ratios: list[InvestmentRatio], market: Market, trd_dd: str | None = None,
    ) -> list[InvestmentRatio]:
        """투자지표 목록에 시가총액(억원)을 채워 넣는다.

        Args:
            ratios: 채울 ``InvestmentRatio`` 목록. 제자리에서 바뀐다.
            market: 시가총액을 받을 시장.
            trd_dd: 기준일 ``YYYYMMDD``. None 이면 최근 영업일.

        Returns:
            같은 ``ratios`` 목록. 시가총액이 없는 종목은 그대로 둔다.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        cap_map = await self.fetch_market_cap(market, trd_dd=trd_dd)
        for r in ratios:
            if r.ticker in cap_map:
                r.market_cap = cap_map[r.ticker]
        return ratios

    # ------------------------------------------------------------------ #
    #  Main entry point
    # ------------------------------------------------------------------ #

    async def scrape(self) -> dict[str, Any]:
        """KOSPI·KOSDAQ 의 PER/PBR/시가총액과 업종별 시세를 모은다.

        Deprecated:
            레포와 소비자 어디에서도 쓰지 않는다. 다음 릴리스에서 지운다.

        Returns:
            ``{"ratios": list[InvestmentRatio], "sectors": list[SectorOverview]}``.

        Raises:
            KrxBlockedError: KRX 가 자동 수집을 막았을 때.
            ValueError: OTP 응답이 비었거나 500자를 넘을 때.
            httpx.HTTPStatusError: 차단이 아닌 HTTP 오류가 재시도로도 풀리지 않을 때.
            httpx.RequestError: 연결·전송 오류가 재시도로도 풀리지 않을 때.
        """
        warnings.warn(
            "KrxScraper.scrape is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        trd_dd = _recent_business_day()
        all_ratios: list[InvestmentRatio] = []

        for market in (Market.KOSPI, Market.KOSDAQ):
            ratios = await self.fetch_investment_ratios(market, trd_dd=trd_dd)
            ratios = await self._enrich_ratios(ratios, market, trd_dd=trd_dd)
            all_ratios.extend(ratios)

        sectors = await self.fetch_sectors(trd_dd=trd_dd)

        logger.info(
            "[krx] Scrape complete: %d ratios, %d sectors",
            len(all_ratios), len(sectors),
        )
        return {"ratios": all_ratios, "sectors": sectors}

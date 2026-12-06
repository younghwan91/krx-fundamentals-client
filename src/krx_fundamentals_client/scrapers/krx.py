from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timedelta

import httpx

from krx_fundamentals_client.models.schemas import (
    InvestmentRatio,
    Market,
    SectorOverview,
)
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.base import parse_float as _parse_float
from krx_fundamentals_client.scrapers.base import parse_int as _parse_int

logger = logging.getLogger(__name__)

OTP_URL = "http://data.krx.co.kr/comm/fileDn/GenerateOTP/generate.cmd"
DOWNLOAD_URL = "http://data.krx.co.kr/comm/fileDn/download_csv/download.cmd"
REFERER = "http://data.krx.co.kr/contents/MDC/MDI/mdiLoader"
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
    """Return the most recent likely business day as YYYYMMDD."""
    today = datetime.now()
    weekday = today.weekday()
    if weekday == 5:  # Saturday
        today -= timedelta(days=1)
    elif weekday == 6:  # Sunday
        today -= timedelta(days=2)
    return today.strftime("%Y%m%d")


def _decode_csv(content: bytes) -> str:
    """Decode KRX CSV content, trying UTF-8 with BOM first, then cp949."""
    for encoding in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return content.decode("utf-8", errors="replace")


def _parse_csv_rows(text: str) -> tuple[list[str], list[list[str]]]:
    """Parse CSV text into (headers, rows). Returns empty lists on failure."""
    reader = csv.reader(io.StringIO(text.strip()))
    rows = list(reader)
    if len(rows) < 2:
        return [], []
    return rows[0], rows[1:]


class KrxScraper(BaseScraper):
    source = "krx"
    base_url = "http://data.krx.co.kr"
    min_delay = 1.0
    max_delay = 3.0
    timeout = 30.0

    # ------------------------------------------------------------------ #
    #  OTP two-step download
    # ------------------------------------------------------------------ #

    async def _get_otp(self, params: dict) -> str:
        """Step 1: request a one-time password token from KRX."""
        try:
            resp = await self.fetch_post(
                OTP_URL,
                data=params,
                headers={"Referer": REFERER},
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                raise KrxBlockedError(
                    _BLOCKED_HINT.format(why=f"OTP 발급 {e.response.status_code}")
                ) from e
            raise
        otp = resp.text.strip()
        if otp == "LOGOUT":
            raise KrxBlockedError(_BLOCKED_HINT.format(why="OTP 응답 LOGOUT"))
        if not otp or len(otp) > 500:
            raise ValueError(f"Unexpected OTP response (len={len(otp)})")
        return otp

    async def _download_csv(self, otp: str) -> str:
        """Step 2: exchange the OTP for CSV data."""
        try:
            resp = await self.fetch_post(
                DOWNLOAD_URL,
                data={"code": otp},
                headers={"Referer": REFERER},
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                raise KrxBlockedError(
                    _BLOCKED_HINT.format(why=f"CSV 다운로드 {e.response.status_code}")
                ) from e
            raise
        return _decode_csv(resp.content)

    async def _fetch_stat_csv(
        self, url_code: str, extra_params: dict,
    ) -> tuple[list[str], list[list[str]]]:
        """MDCSTAT 통계 CSV를 OTP 2단계로 내려받아 (headers, rows)로 반환."""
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

    # ------------------------------------------------------------------ #
    #  PER / PBR / 배당수익률
    # ------------------------------------------------------------------ #

    async def fetch_investment_ratios(
        self, market: Market, trd_dd: str | None = None,
    ) -> list[InvestmentRatio]:
        """PER/PBR/배당수익률 전종목 데이터를 수집한다."""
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
                        price=_parse_float(row[col["종가"]]) if "종가" in col else None,
                        eps=_parse_float(row[col["EPS"]]) if "EPS" in col else None,
                        per=_parse_float(row[col["PER"]]) if "PER" in col else None,
                        bps=_parse_float(row[col["BPS"]]) if "BPS" in col else None,
                        pbr=_parse_float(row[col["PBR"]]) if "PBR" in col else None,
                        dividend_yield=(
                            _parse_float(row[col["배당수익률"]])
                            if "배당수익률" in col
                            else None
                        ),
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
        """전종목 시세에서 ticker → 시가총액(억원) 매핑을 반환한다."""
        date = trd_dd or _recent_business_day()
        mkt_id = MARKET_CODE.get(market)
        if mkt_id is None:
            logger.warning("[krx] Unsupported market for market-cap: %s", market)
            return {}

        headers, rows = await self._fetch_stat_csv(
            "dbms/MDC/STAT/standard/MDCSTAT01501",
            {"mktId": mkt_id, "trdDd": date, "share": "1", "money": "1"},
        )
        if not rows:
            logger.warning("[krx] No market-cap data for %s on %s", market, date)
            return {}

        col = {name: idx for idx, name in enumerate(headers)}
        cap_col = next(
            (c for c in ("시가총액", "시가총액(원)") if c in col),
            None,
        )
        if cap_col is None:
            logger.warning("[krx] 시가총액 column not found in headers: %s", headers)
            return {}

        mapping: dict[str, float] = {}
        for row in rows:
            try:
                ticker = row[col["종목코드"]].strip()
                raw = _parse_float(row[col[cap_col]])
                if raw is not None:
                    # KRX reports in 원; convert to 억원
                    mapping[ticker] = raw / 1_0000_0000
            except (KeyError, IndexError):
                continue

        logger.info(
            "[krx] Fetched market-cap for %d tickers in %s (%s)",
            len(mapping), market.value, date,
        )
        return mapping

    # ------------------------------------------------------------------ #
    #  상장주식수 (Listed Shares)
    # ------------------------------------------------------------------ #

    async def fetch_listed_shares(
        self, market: Market, trd_dd: str | None = None,
    ) -> dict[str, int]:
        """전종목 시세에서 ticker → 상장주식수 매핑을 반환한다.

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
        """
        date = trd_dd or _recent_business_day()
        mkt_id = MARKET_CODE.get(market)
        if mkt_id is None:
            logger.warning("[krx] Unsupported market for listed-shares: %s", market)
            return {}

        headers, rows = await self._fetch_stat_csv(
            "dbms/MDC/STAT/standard/MDCSTAT01501",
            {"mktId": mkt_id, "trdDd": date, "share": "1", "money": "1"},
        )
        if not rows:
            logger.warning("[krx] No listed-shares data for %s on %s", market, date)
            return {}

        col = {name: idx for idx, name in enumerate(headers)}
        if "상장주식수" not in col or "종목코드" not in col:
            logger.warning("[krx] 상장주식수 column not found in headers: %s", headers)
            return {}

        mapping: dict[str, int] = {}
        for row in rows:
            try:
                ticker = row[col["종목코드"]].strip()
                shares = _parse_int(row[col["상장주식수"]])
                if shares is not None:
                    mapping[ticker] = shares
            except (KeyError, IndexError):
                continue

        logger.info(
            "[krx] Fetched listed-shares for %d tickers in %s (%s)",
            len(mapping), market.value, date,
        )
        return mapping

    # ------------------------------------------------------------------ #
    #  업종별 시세 (Sector Overview)
    # ------------------------------------------------------------------ #

    async def fetch_sectors(
        self, trd_dd: str | None = None,
    ) -> list[SectorOverview]:
        """KSE 업종별 시세를 수집한다."""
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
                        total_market_cap=(
                            _parse_float(row[col["시가총액"]])
                            if "시가총액" in col
                            else None
                        ),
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
        """Attach market_cap values to ratio entries."""
        cap_map = await self.fetch_market_cap(market, trd_dd=trd_dd)
        for r in ratios:
            if r.ticker in cap_map:
                r.market_cap = cap_map[r.ticker]
        return ratios

    # ------------------------------------------------------------------ #
    #  Main entry point
    # ------------------------------------------------------------------ #

    async def scrape(self) -> dict:
        """Collect PER/PBR/시가총액 for KOSPI+KOSDAQ and sector data."""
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

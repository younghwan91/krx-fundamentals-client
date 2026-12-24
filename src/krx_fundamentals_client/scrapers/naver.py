"""네이버 증권 모바일 JSON API 스크래퍼: 투자지표·종목 검색·애널리스트 컨센서스.

응답 파싱은 모듈 함수(``parse_*``)로 분리해 네트워크 없이 테스트할 수 있다.
"""

from __future__ import annotations

import asyncio
import logging
import re
import warnings
from typing import Any

from krx_fundamentals_client.config import NAVER_BASE_URL, NAVER_HTTP, NAVER_SEARCH_URL
from krx_fundamentals_client.models.schemas import (
    ConsensusSnapshot,
    EpsEstimate,
    InvestmentRatio,
    Market,
    SearchHit,
)
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.base import parse_float as _parse_float
from krx_fundamentals_client.scrapers.base import parse_int as _parse_int

logger = logging.getLogger(__name__)


def _detect_market(market_name: str | None) -> Market | None:
    """네이버의 시장 표기(거래소명·typeCode)를 ``Market`` 으로 바꾼다.

    Args:
        market_name: ``"KOSPI"``·``"코스닥 KOSDAQ"`` 같은 시장 표기.

    Returns:
        KOSPI·KOSDAQ·KONEX 를 포함하면 해당 ``Market``, 비었거나 모르면 None.
    """
    if not market_name:
        return None
    name = market_name.upper()
    if "KOSPI" in name:
        return Market.KOSPI
    if "KOSDAQ" in name:
        return Market.KOSDAQ
    if "KONEX" in name:
        return Market.KONEX
    return None


def parse_consensus(payload: dict[str, Any]) -> ConsensusSnapshot:
    """``.../integration`` 응답에서 목표주가·투자의견 컨센서스를 뽑는다.

    Args:
        payload: ``/stock/{ticker}/integration`` 응답 JSON.

    Returns:
        ``ConsensusSnapshot(목표주가 평균, 투자의견 평균, 기준일)``. 튜플처럼 풀어 쓸 수
        있다. ``consensusInfo`` 가 없거나 커버리지가 없는 종목은 전부 None. 값 하나만
        없으면 그 자리만 None.
    """
    info = payload.get("consensusInfo") or {}
    target_mean = _parse_float(info.get("priceTargetMean"))
    recomm_mean = _parse_float(info.get("recommMean"))
    base_date = info.get("createDate") or None
    return ConsensusSnapshot(target_mean, recomm_mean, base_date)


def parse_estimate(payload: dict[str, Any]) -> EpsEstimate:
    """``.../finance/annual`` 응답에서 추정 EPS(fwd)와 최근 실적 EPS(prev)를 뽑는다.

    ``trTitleList``(각 항목 ``{"isConsensus", "title", "key"}``, ``key``는
    ``"202612"``처럼 연월 문자열) 중 ``isConsensus == "Y"``인 첫 컬럼의 ``key``를
    추정연도 컬럼으로, 그 바로 이전 연도(``key`` 앞 4자리 -1)를 최근 실적연도
    컬럼으로 본다. ``rowList``에서 ``title == "EPS"``인 행의
    ``columns[key]["value"]``를 각각 fwd_eps/prev_eps로 뽑는다.

    Args:
        payload: ``/stock/{ticker}/finance/annual`` 응답 JSON.

    Returns:
        ``EpsEstimate(fwd_eps, prev_eps, 추정연도)``. 튜플처럼 풀어 쓸 수 있다. 추정
        컬럼이 없거나 ``key`` 의 연도를 못 읽으면 ``(None, None, None)``, EPS 행이
        없으면 ``(None, None, 추정연도)``. EPS 값 하나만 없으면 그 자리만 None.
    """
    info = payload.get("financeInfo") or {}
    tr_titles: list[dict[str, Any]] = info.get("trTitleList") or []

    est_key: str | None = None
    for title in tr_titles:
        if title.get("isConsensus") == "Y":
            est_key = title.get("key")
            break

    if est_key is None:
        return EpsEstimate(None, None, None)

    try:
        est_year = int(str(est_key)[:4])
    except (ValueError, TypeError):
        return EpsEstimate(None, None, None)

    prev_key = f"{est_year - 1}{str(est_key)[4:]}"

    for row in info.get("rowList") or []:
        if row.get("title") != "EPS":
            continue
        columns: dict[str, Any] = row.get("columns") or {}
        fwd_eps = _parse_float((columns.get(est_key) or {}).get("value"))
        prev_eps = _parse_float((columns.get(prev_key) or {}).get("value"))
        return EpsEstimate(fwd_eps, prev_eps, est_year)

    return EpsEstimate(None, None, est_year)


_LEADING_NUMBER = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?|^[-+]?\.\d+")
_KRW_EOK = re.compile(r"(?:([\d,]+)\s*조)?\s*(?:([\d,]+)\s*억)?")


def parse_unit_number(value: object) -> float | None:
    """단위가 붙은 표시 문자열에서 앞의 숫자만 뽑는다.

    "9.73배"·"22,292원"·"0.77%" 같은 값을 받는다. 쉼표 처리는 ``parse_float`` 에 맡긴다.

    Args:
        value: 네이버 표시 문자열.

    Returns:
        앞의 숫자를 float 으로. None 이거나 숫자로 시작하지 않으면(``-``·빈 값) None.
    """
    if value is None:
        return None
    m = _LEADING_NUMBER.match(str(value).strip())
    return _parse_float(m.group(0)) if m else None


def parse_krw_eok(value: object) -> float | None:
    """"1,268조 6,425억"·"651억" 같은 금액 표시를 억원 단위 float 으로 바꾼다.

    Args:
        value: 조·억 단위 금액 표시 문자열.

    Returns:
        억원 단위 금액(1조 = 10,000억). None 이거나 조·억이 없으면 None.
    """
    if value is None:
        return None
    m = _KRW_EOK.fullmatch(str(value).strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    jo = _parse_float(m.group(1)) or 0.0
    eok = _parse_float(m.group(2)) or 0.0
    return jo * 10_000 + eok


def parse_total_infos(payload: dict[str, Any]) -> dict[str, Any]:
    """``.../integration`` 의 ``totalInfos`` 를 ``InvestmentRatio`` 필드 dict 로 바꾼다.

    항목은 ``{"code": "per", "key": "PER", "value": "9.73배"}`` 꼴. 같은 ``code`` 가
    여러 번 나오면 처음 것을 쓴다. 52주 고저는 수정주가 기준(``...Adjusted``)이
    있으면 그것을 쓴다.

    Args:
        payload: ``/stock/{ticker}/integration`` 응답 JSON.

    Returns:
        ``market_cap``·``per``·``pbr``·``eps``·``bps``·``dividend_yield``·``volume``·
        ``high_52w``·``low_52w``·``foreign_ratio`` 키를 가진 dict. 없거나 못 읽은
        값은 None.
    """
    info: dict[str, object] = {}
    for item in payload.get("totalInfos") or []:
        code = item.get("code")
        if code and code not in info:
            info[code] = item.get("value")

    def _first(*codes: str) -> object:
        """주어진 코드 순서대로 보고 처음 있는 값을 돌려준다.

        Args:
            *codes: 우선순위 순서의 ``totalInfos`` 코드.

        Returns:
            처음으로 None 이 아닌 값. 하나도 없으면 None.
        """
        return next((info[c] for c in codes if info.get(c) is not None), None)

    return {
        "market_cap": parse_krw_eok(info.get("marketValue")),
        "per": parse_unit_number(info.get("per")),
        "pbr": parse_unit_number(info.get("pbr")),
        "eps": parse_unit_number(info.get("eps")),
        "bps": parse_unit_number(info.get("bps")),
        "dividend_yield": parse_unit_number(info.get("dividendYieldRatio")),
        "volume": _parse_int(info.get("accumulatedTradingVolume")),
        "high_52w": parse_unit_number(_first("highPriceOf52WeeksAdjusted", "highPriceOf52Weeks")),
        "low_52w": parse_unit_number(_first("lowPriceOf52WeeksAdjusted", "lowPriceOf52Weeks")),
        "foreign_ratio": parse_unit_number(info.get("foreignRate")),
    }


class NaverScraper(BaseScraper):
    """네이버 금융 모바일 JSON API 기반 투자지표 수집 스크래퍼.

    Attributes:
        source: 로그 접두어 ``"naver"``.
        base_url: 네이버 증권 모바일 API 기본 URL(``config.NAVER_BASE_URL``).
        min_delay: 요청 전 무작위 지연의 하한(0.3초, ``config.NAVER_HTTP``).
        max_delay: 요청 전 무작위 지연의 상한(1.0초, ``config.NAVER_HTTP``).
    """

    source = "naver"
    base_url = NAVER_BASE_URL
    min_delay = NAVER_HTTP.min_delay
    max_delay = NAVER_HTTP.max_delay
    timeout = NAVER_HTTP.timeout
    max_retries = NAVER_HTTP.max_retries

    async def fetch_stock_info(self, ticker: str) -> InvestmentRatio | None:
        """단일 종목의 투자지표를 모바일 JSON API 두 번으로 모은다.

        ``/basic`` 은 종목명·시장·현재가만 준다(2026-10 실측). PER·PBR·EPS·BPS·
        배당수익률·시총·거래량·52주 고저·외인소진율은 ``/integration`` 의
        ``totalInfos`` (``code``/``value`` 항목, 값은 "9.73배"·"1,268조 6,425억" 같은
        표시 문자열)에서 읽는다.

        Args:
            ticker: 6자리 종목코드.

        Returns:
            모은 ``InvestmentRatio``. 두 요청 중 하나라도 실패하거나 응답을
            모델로 만들지 못하면 None(경고 로그만 남긴다).
        """
        try:
            basic = (await self.fetch(f"{self.base_url}/stock/{ticker}/basic")).json()
            integration = (
                await self.fetch(f"{self.base_url}/stock/{ticker}/integration")
            ).json()
        except Exception:
            logger.warning("[%s] Failed to fetch ticker %s", self.source, ticker)
            return None

        try:
            return InvestmentRatio(
                ticker=ticker,
                name=basic.get("stockName") or integration.get("stockName") or "",
                market=_detect_market(basic.get("stockExchangeName")),
                price=_parse_float(basic.get("closePrice")),
                **parse_total_infos(integration),
            )
        except Exception:
            logger.warning(
                "[%s] Failed to parse response for ticker %s",
                self.source,
                ticker,
                exc_info=True,
            )
            return None

    async def search(self, query: str) -> list[SearchHit]:
        """종목명(또는 일부)으로 국내 종목을 찾는다.

        네이버 증권 자동완성(``ac.stock.naver.com``)을 쓴다. 해외 종목은 뺀다.

        Args:
            query: 찾을 종목명 또는 그 일부.

        Returns:
            ``SearchHit(종목코드, 종목명, 시장)`` 목록. 각 항목은 튜플처럼 풀어 쓸 수
            있다. 시장을 모르면 None. 요청이 실패하면 빈 리스트.
        """
        try:
            resp = await self.fetch(NAVER_SEARCH_URL, params={"q": query, "target": "stock"})
            items = resp.json().get("items") or []
        except Exception:
            logger.warning("[%s] Failed to search %r", self.source, query)
            return []
        return [
            SearchHit(it["code"], it.get("name") or "", _detect_market(it.get("typeCode")))
            for it in items
            if it.get("code") and it.get("nationCode", "KOR") == "KOR"
        ]

    async def fetch_batch(
        self, tickers: list[str], concurrency: int = 1
    ) -> list[InvestmentRatio]:
        """여러 종목의 투자지표를 모은다. 기본은 한 종목씩 순서대로.

        ``concurrency`` 를 올리면 그만큼의 종목을 함께 진행한다. 이 배치가 보내는 요청의
        시작 간격은 ``min_delay`` 이상으로 유지되므로 겹치는 것은 응답 대기뿐이고, 초당
        요청 수가 ``1 / min_delay`` 를 넘지 않는다. 100종목마다 진행 상황을 로그로 남긴다.

        Args:
            tickers: 종목코드 목록.
            concurrency: 동시에 진행할 종목 수. 1 이상.

        Returns:
            수집에 성공한 종목의 ``InvestmentRatio`` 목록. 입력 순서를 따르고, 실패한
            종목은 빠진다.

        Raises:
            ValueError: ``concurrency`` 가 1 미만일 때.
            TypeError: ``tickers`` 가 목록이 아니라 문자열 하나일 때.
        """
        if isinstance(tickers, str):
            raise TypeError(f"종목코드 목록을 주세요(예: ['005930']): {tickers!r}")
        if concurrency < 1:
            raise ValueError(f"concurrency must be >= 1, got {concurrency}")
        total = len(tickers)
        gate = asyncio.Semaphore(concurrency)
        done = 0
        collected = 0

        async def one(ticker: str) -> InvestmentRatio | None:
            nonlocal done, collected
            async with gate:
                ratio = await self.fetch_stock_info(ticker)
            done += 1
            collected += ratio is not None
            if done % 100 == 0:
                logger.info(
                    "[%s] Progress: %d / %d tickers fetched (%d collected)",
                    self.source, done, total, collected,
                )
            return ratio

        with self._paced():  # gather 가 띄우는 태스크는 이 줄을 물려받는다
            fetched = await asyncio.gather(*(one(t) for t in tickers))
        results = [r for r in fetched if r is not None]
        logger.info(
            "[%s] Batch complete: %d / %d tickers collected",
            self.source,
            len(results),
            total,
        )
        return results

    async def scrape(self) -> dict[str, Any]:
        """메인 수집 메서드. 단독 호출 시 빈 결과를 반환한다.

        tickers 를 넘기려면 ``scrape_tickers`` 를 쓴다.

        Deprecated:
            레포와 소비자 어디에서도 쓰지 않는다. 다음 릴리스에서 지운다.

        Returns:
            항상 ``{"ratios": []}``.
        """
        warnings.warn(
            "NaverScraper.scrape is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        return {"ratios": []}

    async def scrape_tickers(self, tickers: list[str]) -> dict[str, Any]:
        """주어진 ticker 목록에 대해 투자지표를 수집한다.

        Args:
            tickers: 종목코드 목록.

        Returns:
            ``{"ratios": [...]}``. 값은 성공한 종목의 ``InvestmentRatio.model_dump()``
            목록.
        """
        ratios = await self.fetch_batch(tickers)
        return {"ratios": [r.model_dump() for r in ratios]}


class NaverConsensusScraper(BaseScraper):
    """네이버 금융 모바일 JSON API 기반 애널리스트 컨센서스 수집 스크래퍼.

    유니버스 선정·배치 호출·DB 적재는 호출부(오케스트레이터) 책임이고, 이
    스크래퍼는 종목 하나에 대한 fetch/parse만 담당한다.

    Attributes:
        source: 로그 접두어 ``"naver_consensus"``.
        base_url: 네이버 증권 모바일 API 기본 URL(``config.NAVER_BASE_URL``).
        min_delay: 요청 전 무작위 지연의 하한(0.3초, ``config.NAVER_HTTP``).
        max_delay: 요청 전 무작위 지연의 상한(1.0초, ``config.NAVER_HTTP``).
    """

    source = "naver_consensus"
    base_url = NAVER_BASE_URL
    min_delay = NAVER_HTTP.min_delay
    max_delay = NAVER_HTTP.max_delay
    timeout = NAVER_HTTP.timeout
    max_retries = NAVER_HTTP.max_retries

    async def fetch_consensus(self, ticker: str) -> ConsensusSnapshot:
        """목표주가 평균·투자의견 평균·컨센서스 기준일을 가져온다.

        Args:
            ticker: 6자리 종목코드.

        Returns:
            ``ConsensusSnapshot(목표주가 평균, 투자의견 평균, 기준일)``. 튜플처럼 풀어 쓸 수
            있다. 커버리지가 없거나 요청이 실패하면 ``(None, None, None)``.
        """
        url = f"{self.base_url}/stock/{ticker}/integration"
        try:
            resp = await self.fetch(url)
            return parse_consensus(resp.json())
        except Exception:
            logger.warning(
                "[%s] Failed to fetch consensus for %s", self.source, ticker,
                exc_info=True,
            )
            return ConsensusSnapshot(None, None, None)

    async def fetch_estimate(self, ticker: str) -> EpsEstimate:
        """추정 EPS(fwd)·최근 실적 EPS(prev)·추정연도를 가져온다.

        Args:
            ticker: 6자리 종목코드.

        Returns:
            ``EpsEstimate(fwd_eps, prev_eps, 추정연도)``. 튜플처럼 풀어 쓸 수 있다.
            추정 컨센서스가 없거나 요청이 실패하면 ``(None, None, None)``. EPS 행만
            없으면 ``(None, None, 추정연도)``.
        """
        url = f"{self.base_url}/stock/{ticker}/finance/annual"
        try:
            resp = await self.fetch(url)
            return parse_estimate(resp.json())
        except Exception:
            logger.warning(
                "[%s] Failed to fetch estimate for %s", self.source, ticker,
                exc_info=True,
            )
            return EpsEstimate(None, None, None)

    async def scrape(self) -> dict[str, Any]:
        """단독 호출 시 빈 결과를 반환한다.

        ``fetch_consensus``·``fetch_estimate`` 를 직접 쓴다.

        Deprecated:
            레포와 소비자 어디에서도 쓰지 않는다. 다음 릴리스에서 지운다.

        Returns:
            항상 ``{"consensus": []}``.
        """
        warnings.warn(
            "NaverConsensusScraper.scrape is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        return {"consensus": []}

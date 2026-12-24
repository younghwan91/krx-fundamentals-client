"""DartScraper 가짜를 만드는 테스트 도우미."""

from __future__ import annotations

import io
import zipfile
from typing import Any
from unittest.mock import AsyncMock

import httpx

from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper


def batch_from(inst: Any) -> AsyncMock:
    """``inst.fetch_financials`` (종목 단건 가짜)로 ``fetch_financials_batch`` 가짜를 만든다.

    부를 때마다 ``inst.fetch_financials`` 를 새로 찾으므로 테스트가 나중에 단건 가짜를
    바꿔도 따라간다. 단건이 한도 예외를 내면 실제 배치처럼 앞 종목을 ``partial`` 에 담는다.
    """

    async def batch(
        tickers: list[str],
        year: int,
        report_type: ReportType = ReportType.ANNUAL,
        on_status: Any = None,
    ) -> dict[str, FinancialStatement | None]:
        out: dict[str, FinancialStatement | None] = dict.fromkeys(tickers)
        for t in tickers:
            try:
                out[t] = await inst.fetch_financials(t, year, report_type=report_type)
            except DartQuotaExceededError as e:
                e.partial = out
                raise
        return out

    return AsyncMock(side_effect=batch)


def json_response(payload: dict[str, Any]) -> httpx.Response:
    """DART 가 준 것처럼 보이는 HTTP 200 JSON 응답."""
    request = httpx.Request("GET", "https://opendart.fss.or.kr/api/x")
    return httpx.Response(200, json=payload, request=request)


def scraper_with(*responses: Any, corp_map: dict[str, str] | None = None) -> DartScraper:
    """``fetch`` 가 ``responses`` 를 차례로 돌려주는(예외면 올리는) ``DartScraper``."""
    scraper = DartScraper(api_key="k")
    scraper._corp_map = dict(corp_map or {})
    scraper.fetch = AsyncMock(side_effect=list(responses))  # type: ignore[method-assign]
    return scraper


def corp_zip(mapping: dict[str, str]) -> bytes:
    """``{종목코드: 고유번호}`` 를 담은 corpCode.xml ZIP 바이트."""
    items = "".join(
        f"<list><corp_code>{corp}</corp_code><stock_code>{code}</stock_code></list>"
        for code, corp in mapping.items()
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", f"<result>{items}</result>")
    return buf.getvalue()

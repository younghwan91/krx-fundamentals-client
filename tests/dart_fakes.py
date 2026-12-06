"""DartScraper 가짜를 만드는 테스트 도우미."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError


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

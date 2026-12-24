"""처음 쓰는 사람이 흔히 하는 실수가 빈 결과로 묻히지 않는지 본다."""

from __future__ import annotations

import asyncio
import logging
from datetime import date

import httpx
import pytest

from krx_fundamentals_client import cli, easy
from krx_fundamentals_client.models.schemas import InvestmentRatio
from krx_fundamentals_client.scrapers.dart import DartScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper
from krx_fundamentals_client.screening import rank_stocks
from tests.dart_fakes import json_response, scraper_with


@pytest.mark.parametrize("metric", ["PER", "dividend"])
def test_rank_rejects_an_unknown_metric(metric):
    with pytest.raises(ValueError, match=metric):
        rank_stocks([InvestmentRatio(ticker="a", per=1.0)], metric)


def test_scraper_works_in_a_second_asyncio_run(monkeypatch):
    served: list[asyncio.AbstractEventLoop] = []

    class LoopBound(httpx.AsyncBaseTransport):
        """실제 연결처럼 처음 쓴 루프에 묶인다."""

        loop: asyncio.AbstractEventLoop | None = None

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            running = asyncio.get_running_loop()
            self.loop = self.loop or running
            if self.loop is not running:
                raise RuntimeError("Event loop is closed")
            served.append(running)
            return httpx.Response(200)

        async def aclose(self) -> None:
            if self.loop is not None and self.loop.is_closed():
                raise RuntimeError("Event loop is closed")

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=LoopBound(), **kw))
    naver = NaverScraper()
    naver.min_delay = naver.max_delay = 0.0
    asyncio.run(naver.fetch("https://example.com"))
    asyncio.run(naver.fetch("https://example.com"))
    asyncio.run(naver.close())  # 이미 끝난 루프의 연결을 닫다가 죽지 않는다
    assert len(served) == 2


async def test_batch_methods_reject_a_bare_string():
    with pytest.raises(TypeError, match="005930"):
        await DartScraper(api_key="k").fetch_financials_batch("005930", 2024)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="005930"):
        await NaverScraper().fetch_batch("005930")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "ticker, warned", [("삼성전자", True), (5930, True), ("069500", False), ("0126Z0", False)]
)
async def test_dart_warns_when_the_ticker_is_not_a_code(caplog, ticker, warned):
    scraper = scraper_with(corp_map={"005930": "A"})
    with caplog.at_level(logging.WARNING):
        assert await scraper.fetch_financials(ticker, 2024) is None
    assert ("6자리" in caplog.text) is warned


@pytest.mark.parametrize("status, hint", [("010", "키"), ("800", "800")])
def test_key_error_names_the_dart_status(monkeypatch, status, hint):
    dart = scraper_with(json_response({"status": status}))
    monkeypatch.setattr(easy, "DartScraper", lambda api_key: dart)
    with pytest.raises(easy.DartKeyError, match=status) as exc:
        asyncio.run(easy.open_dart("k"))
    assert hint in str(exc.value)


def test_bad_report_type_fails_before_any_request(monkeypatch):
    monkeypatch.setattr(easy, "_open_for", lambda *a: pytest.fail("요청이 나갔다"))
    with pytest.raises(ValueError, match="연간"):
        easy.get_financials("005930", 2024, api_key="k", report_type="연간")  # type: ignore[arg-type]


@pytest.mark.parametrize("today, noted", [(date(2027, 1, 5), True), (date(2027, 4, 1), False)])
def test_note_when_last_years_report_is_not_filed_yet(today, noted):
    note = cli.unfiled_note(today, {2024, 2025})
    assert (note is not None and "2026" in note and "3월" in note) is noted
    assert cli.unfiled_note(today, {2025, 2026}) is None

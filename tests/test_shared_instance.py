"""한 스크레이퍼를 여러 태스크가 함께 쓸 때 요청을 낭비하거나 연결을 흘리지 않는지 본다."""

from __future__ import annotations

import asyncio
import contextlib
import io
import time
import zipfile
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from krx_fundamentals_client.scrapers import dart as dart_module
from krx_fundamentals_client.scrapers.base import _Pacer
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper
from tests.dart_fakes import json_response, scraper_with


def _corp_zip() -> httpx.Response:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        row = "<list><corp_code>A</corp_code><stock_code>005930</stock_code></list>"
        zf.writestr("CORPCODE.xml", f"<result>{row}</result>")
    return httpx.Response(200, content=buf.getvalue())


def _slow(response: httpx.Response) -> AsyncMock:
    async def fetch(*args: Any, **kwargs: Any) -> httpx.Response:
        await asyncio.sleep(0)  # 다른 태스크가 끼어들 틈
        return response

    return AsyncMock(side_effect=fetch)


async def test_unmapped_and_repeated_tickers_do_not_cost_calls(monkeypatch):
    monkeypatch.setattr(dart_module, "MULTI_BATCH_SIZE", 2)
    scraper = scraper_with(
        *[json_response({"status": "013"})] * 9,
        corp_map={"000001": "A", "000002": "B", "000003": "C"},
    )
    tickers = ["000001", "ETF001", "000002", "ETF002", "000001", "000003", "ETF003"]
    result = await scraper.fetch_financials_batch(tickers, 2024)
    sent = [c.kwargs["params"]["corp_code"] for c in scraper.fetch.await_args_list]
    assert sent == ["A,B", "C"]
    assert result == dict.fromkeys(tickers)


async def test_concurrent_load_corp_codes_downloads_once():
    scraper = DartScraper(api_key="k")
    scraper.fetch = _slow(_corp_zip())  # type: ignore[method-assign]
    await asyncio.gather(
        *(scraper.load_corp_codes() for _ in range(5)), scraper._get_corp_code("005930")
    )
    assert scraper.fetch.await_count == 1


async def test_spent_key_is_asked_once_by_concurrent_lookups():
    scraper = DartScraper(api_key="k")
    scraper.fetch = _slow(json_response({"status": "020"}))  # type: ignore[method-assign]
    errors = await asyncio.gather(
        *(scraper.fetch_financials("005930", y) for y in range(2015, 2025)),
        return_exceptions=True,
    )
    assert all(isinstance(e, DartQuotaExceededError) for e in errors)
    assert scraper.fetch.await_count == 1


@pytest.mark.parametrize("status", ["010", "020"])
async def test_failed_key_does_not_block_another_key(status):
    scraper = scraper_with(json_response({"status": status}), _corp_zip())
    with contextlib.suppress(DartQuotaExceededError):
        await scraper._get_corp_code("005930")
    scraper.api_key = "next-key"
    assert await scraper._get_corp_code("005930") == "A"


async def test_retry_after_moves_requests_already_waiting():
    naver = NaverScraper()
    naver.min_delay = naver.max_delay = 0.01
    with naver._paced():
        pacer = naver._pacer()
        assert isinstance(pacer, _Pacer)
        waiting = asyncio.create_task(naver._throttle())
        await asyncio.sleep(0)  # 자리를 잡고 쉬기 시작한다
        started = time.monotonic()
        pacer.hold(0.1)
        await waiting
    assert time.monotonic() - started >= 0.1


async def test_close_does_not_drop_a_client_opened_meanwhile():
    naver = NaverScraper()
    first = await naver.get_client()
    opened: list[httpx.AsyncClient] = []
    real_aclose = first.aclose

    async def aclose() -> None:
        await real_aclose()
        opened.append(await naver.get_client())  # 닫는 사이 다른 태스크가 요청을 시작했다

    first.aclose = aclose  # type: ignore[method-assign]
    await naver.close()
    await naver.close()
    assert opened[0].is_closed

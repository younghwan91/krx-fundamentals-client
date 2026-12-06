"""동시 배치·요청 간격·Retry-After (#42)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from krx_fundamentals_client.models.schemas import InvestmentRatio
from krx_fundamentals_client.scrapers import base
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.naver import NaverScraper

_URL = "https://example.com/x"


class _Dummy(BaseScraper):
    source = "dummy"

    async def scrape(self) -> dict:
        return {}


@pytest.fixture
def sleeps(monkeypatch):
    waited: list[float] = []

    async def fake_sleep(delay):
        waited.append(delay)

    monkeypatch.setattr(base, "asyncio", SimpleNamespace(sleep=fake_sleep))
    return waited


# ------------------------------------------------------------ fetch_batch


def _tracking_naver(missing: frozenset[str] = frozenset()):
    """fetch_stock_info 를 목으로 — 동시에 진행 중인 수와 시작 순서를 센다."""
    naver = NaverScraper()
    state = {"now": 0, "peak": 0, "order": []}

    async def info(ticker: str) -> InvestmentRatio | None:
        state["order"].append(ticker)
        state["now"] += 1
        state["peak"] = max(state["peak"], state["now"])
        # 뒤 종목이 먼저 끝나게 해 결과 순서가 끝난 순서가 아님을 확인한다
        await asyncio.sleep(0.001 * (10 - int(ticker[-1])))
        state["now"] -= 1
        return None if ticker in missing else InvestmentRatio(ticker=ticker)

    naver.fetch_stock_info = info  # type: ignore[method-assign]
    return naver, state


TICKERS = [f"00000{i}" for i in range(8)]


async def test_fetch_batch_default_is_sequential_in_input_order():
    naver, state = _tracking_naver()
    got = await naver.fetch_batch(TICKERS)
    assert [r.ticker for r in got] == TICKERS
    assert state["order"] == TICKERS
    assert state["peak"] == 1


async def test_fetch_batch_concurrency_caps_in_flight_and_keeps_order():
    naver, state = _tracking_naver(missing=frozenset({"000003"}))
    got = await naver.fetch_batch(TICKERS, concurrency=4)
    assert [r.ticker for r in got] == [t for t in TICKERS if t != "000003"]
    assert state["peak"] == 4


async def test_fetch_batch_rejects_zero_concurrency():
    naver, _ = _tracking_naver()
    with pytest.raises(ValueError, match="concurrency"):
        await naver.fetch_batch(TICKERS, concurrency=0)


# ------------------------------------------------------------ throttle


async def test_gather_outside_batch_keeps_independent_delays(sleeps, monkeypatch):
    # quant-airflow 는 한 인스턴스를 Semaphore(8) 로 나눠 쓴다 — 각 요청이 따로 쉬어야 한다
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: 100.0))
    scraper = _Dummy()
    scraper.min_delay = scraper.max_delay = 0.5
    await asyncio.gather(scraper._throttle(), scraper._throttle(), scraper._throttle())
    assert sleeps == [0.5, 0.5, 0.5]


async def test_fetch_batch_spaces_request_starts(sleeps, monkeypatch):
    # fetch_batch 가 띄운 요청끼리는 출발 시각이 min_delay 이상 벌어진다(빈도가 늘지 않는다)
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: 100.0))
    naver = NaverScraper()
    naver.min_delay = naver.max_delay = 0.5

    async def info(ticker: str) -> InvestmentRatio:
        await naver._throttle()  # /basic
        await naver._throttle()  # /integration
        return InvestmentRatio(ticker=ticker)

    naver.fetch_stock_info = info  # type: ignore[method-assign]
    got = await naver.fetch_batch(TICKERS[:4], concurrency=4)
    assert [r.ticker for r in got] == TICKERS[:4]
    assert sorted(sleeps) == [0.5 * k for k in range(1, 9)]


async def test_retry_after_holds_the_whole_batch(sleeps, monkeypatch):
    # 429 + Retry-After 면 같은 배치의 다른 요청도 그 시간 뒤로 미룬다
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: 100.0))
    scraper = _scraper_with([_status(429, {"Retry-After": "3"}), _status(200)])
    with scraper._paced():
        await scraper.fetch(_URL)
        sleeps.clear()
        await scraper._throttle()
    assert sleeps == [3.0]


async def test_sequential_throttle_waits_delay_each_time(sleeps, monkeypatch):
    # 앞 요청이 끝난 뒤 부르면 지금처럼 매번 delay 만큼만 기다린다
    clock = iter([100.0, 200.0, 300.0])
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    scraper = _Dummy()
    scraper.min_delay = scraper.max_delay = 0.5
    for _ in range(3):
        await scraper._throttle()
    assert sleeps == [0.5, 0.5, 0.5]


# ------------------------------------------------------------ Retry-After


def _status(code: int, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(code, headers=headers, request=httpx.Request("GET", _URL))


def _scraper_with(responses: list[httpx.Response]) -> _Dummy:
    scraper = _Dummy()
    scraper.min_delay = scraper.max_delay = 0.0
    client = MagicMock()
    client.is_closed = False
    client.request = AsyncMock(side_effect=responses)
    scraper._client = client
    return scraper


@pytest.mark.parametrize(
    ("code", "header", "expected"),
    [
        (429, "3", 3.0),
        (503, "7", 7.0),
        (429, "999", base.MAX_RETRY_AFTER),
        (429, "0", 0.0),
    ],
)
async def test_retry_waits_for_retry_after_seconds(sleeps, code, header, expected):
    scraper = _scraper_with([_status(code, {"Retry-After": header}), _status(200)])
    await scraper.fetch(_URL)
    assert sleeps == [0.0, expected, 0.0]  # throttle → Retry-After → throttle


@pytest.mark.parametrize(
    ("code", "headers"),
    [
        (429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}),  # 날짜 형식
        (429, {"Retry-After": "-5"}),
        (429, {"Retry-After": "nan"}),
        (429, {}),
        (500, {"Retry-After": "3"}),  # 429·503 이 아니면 쓰지 않는다
    ],
)
async def test_retry_falls_back_to_backoff(sleeps, code, headers):
    scraper = _scraper_with([_status(code, headers), _status(200)])
    await scraper.fetch(_URL)
    assert 2.0 <= sleeps[1] < 3.0

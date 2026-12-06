"""DART corpCode 매핑 캐시와 실패 로그 — AUDIT_MASTER H1·H2 회귀 테스트."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from krx_fundamentals_client.scrapers import base
from krx_fundamentals_client.scrapers.dart import (
    CORP_MAP_RETRY_AFTER,
    CORP_MAP_TTL,
    DartScraper,
)

SECRET = "SECRET-KEY-123"


def _loader(scraper: DartScraper, mapping: dict[str, str]) -> AsyncMock:
    """성공한 load_corp_codes 처럼 매핑과 받은 시각을 채우는 목."""

    async def load() -> dict[str, str]:
        await asyncio.sleep(0)  # 동시 호출이 서로 끼어들 틈을 준다
        scraper._corp_map = dict(mapping)
        scraper._corp_map_loaded_at = datetime.now()
        return scraper._corp_map

    return AsyncMock(side_effect=load)


async def test_failed_corp_map_load_is_not_repeated_per_ticker():
    scraper = DartScraper(api_key="k")
    scraper.load_corp_codes = AsyncMock(return_value={})  # 틀린 키·네트워크 실패
    assert await scraper._get_corp_code("005930") is None
    assert await scraper._get_corp_code("000660") is None
    assert scraper.load_corp_codes.await_count == 1


async def test_failed_corp_map_load_is_retried_after_cooldown():
    scraper = DartScraper(api_key="k")
    scraper.load_corp_codes = _loader(scraper, {"005930": "00126380"})
    scraper._corp_map_attempted_at = datetime.now() - CORP_MAP_RETRY_AFTER - timedelta(seconds=1)
    assert await scraper._get_corp_code("005930") == "00126380"
    assert scraper.load_corp_codes.await_count == 1


async def test_stale_corp_map_is_reloaded_after_ttl():
    scraper = DartScraper(api_key="k")
    scraper._corp_map = {"005930": "OLD"}
    scraper._corp_map_loaded_at = datetime.now() - CORP_MAP_TTL - timedelta(minutes=1)
    scraper.load_corp_codes = _loader(scraper, {"005930": "NEW"})
    assert await scraper._get_corp_code("005930") == "NEW"


async def test_fresh_corp_map_is_not_reloaded():
    scraper = DartScraper(api_key="k")
    scraper._corp_map = {"005930": "00126380"}
    scraper._corp_map_loaded_at = datetime.now()
    scraper.load_corp_codes = AsyncMock()
    assert await scraper._get_corp_code("005930") == "00126380"
    scraper.load_corp_codes.assert_not_called()


async def test_injected_corp_map_without_timestamp_is_used_as_is():
    scraper = DartScraper(api_key="k")
    scraper._corp_map = {"005930": "00126380"}
    scraper.load_corp_codes = AsyncMock()
    assert await scraper._get_corp_code("005930") == "00126380"
    scraper.load_corp_codes.assert_not_called()


async def test_concurrent_lookups_download_once():
    scraper = DartScraper(api_key="k")
    scraper.load_corp_codes = _loader(scraper, {"005930": "A", "000660": "B"})
    codes = await asyncio.gather(
        *(scraper._get_corp_code(t) for t in ["005930", "000660", "005930", "999999"])
    )
    assert codes == ["A", "B", "A", None]
    assert scraper.load_corp_codes.await_count == 1


@pytest.mark.parametrize("status_code", [500, 403])
async def test_fetch_failure_logs_do_not_contain_api_key(
    httpx_mock, caplog, monkeypatch, status_code
):
    monkeypatch.setattr(base, "asyncio", SimpleNamespace(sleep=AsyncMock()))
    scraper = DartScraper(api_key=SECRET)
    scraper.min_delay = scraper.max_delay = 0.0
    scraper._corp_map = {"005930": "00126380"}
    httpx_mock.add_response(status_code=status_code, is_reusable=True)

    with caplog.at_level(logging.DEBUG, logger="krx_fundamentals_client"):
        assert await scraper.fetch_dividends("005930", 2024) is None
    await scraper.close()

    ours = [r for r in caplog.records if r.name.startswith("krx_fundamentals_client")]
    assert any(f"HTTP {status_code}" in r.getMessage() for r in ours)
    for record in ours:
        assert SECRET not in record.getMessage()
        assert record.exc_info is None  # 트레이스백에도 URL(키)이 담긴다

"""DART API 키가 예외 문구·트레이스백·httpx 로그로 새지 않는지 확인한다."""

from __future__ import annotations

import logging
import traceback

import httpx
import pytest

from krx_fundamentals_client.cli import CliSettings
from krx_fundamentals_client.scrapers.base import mask_api_key
from krx_fundamentals_client.scrapers.dart import DartScraper

SECRET = "SECRET-KEY-123"


def _dart() -> DartScraper:
    dart = DartScraper(api_key=SECRET)
    dart.min_delay = dart.max_delay = 0.0
    dart.max_retries = 1
    return dart


@pytest.mark.parametrize("status_code", [404, 500])
async def test_fetch_error_does_not_carry_the_key(httpx_mock, status_code):
    httpx_mock.add_response(status_code=status_code)
    async with _dart() as dart:
        with pytest.raises(httpx.HTTPStatusError) as exc:
            await dart.fetch(
                f"{dart.base_url}/list.json", params={"crtfc_key": SECRET, "page_no": "1"}
            )
    error = exc.value
    assert SECRET not in "".join(traceback.format_exception(error))
    assert "list.json?crtfc_key=***&page_no=1" in str(error)  # 어느 요청인지는 남는다
    assert error.response.status_code == status_code
    assert error.__context__ is None and error.__cause__ is None


async def test_httpx_info_log_masks_the_key(httpx_mock, caplog):
    httpx_mock.add_response(json={"status": "013"})
    with caplog.at_level(logging.INFO, logger="httpx"):
        async with _dart() as dart:
            dart._corp_map = {"005930": "00126380"}
            await dart.fetch_dividends("005930", 2024)
    assert "crtfc_key=***" in caplog.text
    assert "corp_code=00126380" in caplog.text
    assert SECRET not in caplog.text


def test_mask_leaves_other_text_alone():
    assert mask_api_key("GET /a?x=1") == "GET /a?x=1"
    assert mask_api_key("'/a?crtfc_key=k-1'") == "'/a?crtfc_key=***'"


def test_cli_settings_repr_hides_the_key():
    assert SECRET not in repr(CliSettings(dart_api_key=SECRET))

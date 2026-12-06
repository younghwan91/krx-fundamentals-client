"""DART corpCode ZIP 파싱 — 스트리밍 파싱·이벤트 루프 밖 실행(#39)."""

from __future__ import annotations

import io
import threading
import zipfile

import pytest

from krx_fundamentals_client.scrapers import dart as dart_module
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper

CORP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<result>
  <list>
    <corp_code>00126380</corp_code>
    <corp_name>삼성전자</corp_name>
    <stock_code>005930</stock_code>
    <modify_date>20240101</modify_date>
  </list>
  <list>
    <corp_code> 00164779 </corp_code>
    <corp_name>SK하이닉스</corp_name>
    <stock_code> 000660 </stock_code>
  </list>
  <list>
    <corp_code>00999999</corp_code>
    <corp_name>비상장사</corp_name>
    <stock_code> </stock_code>
  </list>
  <list>
    <corp_code></corp_code>
    <stock_code>123456</stock_code>
  </list>
</result>
"""

EXPECTED = {"005930": "00126380", "000660": "00164779"}


def _zip(xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _scraper() -> DartScraper:
    scraper = DartScraper(api_key="k")
    scraper.min_delay = scraper.max_delay = 0.0
    return scraper


def test_parse_corp_zip_strips_and_skips_unlisted():
    assert dart_module._parse_corp_zip(_zip(CORP_XML)) == EXPECTED


def test_parse_corp_zip_rejects_non_zip():
    with pytest.raises(zipfile.BadZipFile):
        dart_module._parse_corp_zip(b"<html>not a zip</html>")


async def test_load_corp_codes_parses_off_the_event_loop(httpx_mock, monkeypatch):
    # 수십 MB XML 을 파싱하는 동안 이벤트 루프가 멈추지 않게 스레드에서 돈다
    seen: list[threading.Thread] = []
    real = dart_module._parse_corp_zip

    def spy(content: bytes) -> dict[str, str]:
        seen.append(threading.current_thread())
        return real(content)

    monkeypatch.setattr(dart_module, "_parse_corp_zip", spy)
    httpx_mock.add_response(content=_zip(CORP_XML))
    scraper = _scraper()
    assert await scraper.load_corp_codes() == EXPECTED
    await scraper.close()
    assert seen and seen[0] is not threading.main_thread()


async def test_load_corp_codes_keeps_cache_on_broken_xml(httpx_mock):
    httpx_mock.add_response(content=_zip("<result><list><corp_code>1"))
    scraper = _scraper()
    scraper._corp_map = {"005930": "00126380"}
    assert await scraper.load_corp_codes() == {"005930": "00126380"}
    assert scraper._corp_map_loaded_at is None  # 실패는 받은 시각을 바꾸지 않는다
    await scraper.close()


async def test_load_corp_codes_keeps_cache_on_non_zip_body(httpx_mock):
    httpx_mock.add_response(content=b"<html>maintenance</html>")
    scraper = _scraper()
    scraper._corp_map = {"005930": "00126380"}
    assert await scraper.load_corp_codes() == {"005930": "00126380"}
    await scraper.close()


async def test_load_corp_codes_quota_payload_raises(httpx_mock):
    httpx_mock.add_response(json={"status": "020", "message": "한도 초과"})
    scraper = _scraper()
    with pytest.raises(DartQuotaExceededError):
        await scraper.load_corp_codes()
    await scraper.close()

"""실패한 DART 요청이 "공시 없음"으로 보이지 않는지, 받은 결과를 잃지 않는지 확인한다."""

from __future__ import annotations

import asyncio
import io
import sys
import warnings
import zipfile
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from krx_fundamentals_client import cli, easy
from krx_fundamentals_client.scrapers import dart as dart_module
from krx_fundamentals_client.scrapers.dart import (
    CORP_MAP_TTL,
    TRANSPORT_FAILURE_STATUS,
    DartQuotaExceededError,
    DartScraper,
)

_REQUEST = httpx.Request("GET", "https://opendart.fss.or.kr/api/x")


def _json(payload: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json=payload, request=_REQUEST)


def _xml_error(status: str) -> httpx.Response:
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<result><status>{status}</status><message>오류</message></result>"
    )
    return httpx.Response(200, content=body.encode(), request=_REQUEST)


def _corp_zip() -> httpx.Response:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "CORPCODE.xml",
            "<result><list><corp_code>00126380</corp_code>"
            "<stock_code>005930</stock_code></list></result>",
        )
    return httpx.Response(200, content=buf.getvalue(), request=_REQUEST)


def _rows(corp_code: str = "00126380") -> dict[str, Any]:
    row = {
        "corp_code": corp_code, "fs_div": "CFS",
        "account_nm": "매출액", "thstrm_amount": "100,000,000",
    }
    return {"status": "000", "list": [row]}


def _scraper(*responses: Any, corp_map: dict[str, str] | None = None) -> DartScraper:
    scraper = DartScraper(api_key="k")
    scraper._corp_map = dict(corp_map or {})
    scraper.fetch = AsyncMock(side_effect=list(responses))  # type: ignore[method-assign]
    return scraper


KNOWN = {"005930": "00126380"}


async def test_corp_code_quota_in_xml_raises():
    with pytest.raises(DartQuotaExceededError):
        await _scraper(_xml_error("020")).load_corp_codes()


async def test_corp_code_xml_error_reaches_on_status():
    scraper = _scraper(_xml_error("010"))
    seen: list[str] = []
    for method in (scraper.fetch_financials, scraper.fetch_shares_outstanding):
        assert await method("005930", 2024, on_status=lambda s, c: seen.append(s)) is None
    await scraper.fetch_financials_batch(["005930"], 2024, on_status=lambda s, c: seen.append(s))
    assert seen == ["010", "010", "010"]  # 재시도 간격 안의 조회도 까닭을 안다
    assert scraper.fetch.await_count == 1


async def test_unknown_ticker_with_a_loaded_map_is_not_a_failure():
    scraper = _scraper(_corp_zip())
    seen: list[str] = []
    result = await scraper.fetch_financials("999999", 2024, on_status=lambda s, c: seen.append(s))
    assert (result, seen) == (None, [])


async def test_cancelled_corp_code_download_is_retried_at_once():
    scraper = DartScraper(api_key="k")

    async def hang(*args: Any, **kwargs: Any) -> httpx.Response:
        await asyncio.sleep(30)
        raise AssertionError("취소돼야 한다")

    scraper.fetch = hang  # type: ignore[method-assign]
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(scraper._get_corp_code("005930"), 0.01)
    scraper.fetch = AsyncMock(return_value=_corp_zip())  # type: ignore[method-assign]
    assert await scraper._get_corp_code("005930") == "00126380"


async def test_quota_while_refreshing_the_map_keeps_earlier_chunks(monkeypatch):
    monkeypatch.setattr(dart_module, "MULTI_BATCH_SIZE", 1)
    scraper = _scraper(corp_map={"005930": "A", "000660": "B"})

    async def fetch(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("corpCode.xml"):
            return _xml_error("020")
        scraper._corp_map_loaded_at = datetime.now() - CORP_MAP_TTL - timedelta(minutes=1)
        return _json(_rows("A"))

    scraper.fetch = fetch  # type: ignore[method-assign]
    with pytest.raises(DartQuotaExceededError) as exc:
        await scraper.fetch_financials_batch(["005930", "000660"], 2024)
    assert exc.value.partial["005930"].revenue == 100_000_000


@pytest.mark.parametrize("status", ["800", "900", "010"])
async def test_shares_outstanding_does_not_fall_back_on_error_status(status):
    q3 = {"status": "000", "list": [{"se": "보통주", "istc_totqy": "10"}]}
    scraper = _scraper(_json({"status": status}), _json(q3), corp_map=KNOWN)
    assert await scraper.fetch_shares_outstanding("005930", 2024) is None
    assert scraper.fetch.await_count == 1


@pytest.mark.parametrize(
    "method",
    ["fetch_financials", "fetch_shares_outstanding", "fetch_dividends", "fetch_shareholders",
     "fetch_executives"],
)
async def test_null_list_does_not_raise(method):
    scraper = _scraper(*[_json({"status": "000", "list": None})] * 4, corp_map=KNOWN)
    await getattr(scraper, method)("005930", 2024)


async def test_null_company_fields_become_empty():
    payload = {"status": "000", "corp_name": "삼성전자", "corp_cls": "Y", "hm_url": None,
               "ceo_nm": None, "acc_mt": None}
    company = await _scraper(_json(payload), corp_map=KNOWN).fetch_company("005930")
    assert company is not None
    assert (company.name, company.website, company.ceo) == ("삼성전자", "", "")


def _open(monkeypatch: pytest.MonkeyPatch, *responses: Any) -> None:
    scraper = _scraper(_corp_zip(), *responses)
    monkeypatch.setattr(easy, "DartScraper", lambda api_key: scraper)


def test_get_financials_warns_about_failed_years(monkeypatch):
    _open(monkeypatch, _json(_rows()), httpx.ConnectError("down"))
    with pytest.warns(UserWarning, match=rf"2023\({TRANSPORT_FAILURE_STATUS}\)"):
        found = easy.get_financials("005930", [2022, 2023], api_key="k")
    assert [fs.year for fs in found] == [2022]


def test_get_dividends_warns_about_failed_years(monkeypatch):
    _open(monkeypatch, _json({"status": "800"}))
    with pytest.warns(UserWarning, match=r"2023\(800\)"):
        assert easy.get_dividends("005930", 2023, api_key="k") == []


def test_each_stock_gets_its_own_warning(monkeypatch):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("default")
        for stock in ("005930", "000660"):
            scraper = _scraper(_json({"status": "800"}), corp_map={"005930": "A", "000660": "B"})
            scraper._corp_map_loaded_at = datetime.now()
            monkeypatch.setattr(easy, "DartScraper", lambda api_key, s=scraper: s)
            assert easy.get_dividends(stock, 2023, api_key="k") == []
    assert [str(w.message).split(":")[0] for w in caught] == ["005930", "000660"]


def test_failed_years_are_reported_even_when_quota_runs_out_later(monkeypatch):
    quota = _json({"status": "020"})
    for call in (easy.get_financials, easy.get_dividends):
        _open(monkeypatch, httpx.ConnectError("down"), quota)
        with pytest.warns(UserWarning, match=r"2021\(transport\)$"):
            with pytest.raises(DartQuotaExceededError):
                call("005930", [2021, 2022], api_key="k")


@pytest.mark.parametrize("payload", [{"message": "x"}, {"status": ""}, {"status": None}])
async def test_missing_status_is_reported_as_invalid_json(payload):
    scraper = _scraper(_json(payload), corp_map=KNOWN)
    seen: list[str] = []
    await scraper.fetch_financials_batch(["005930"], 2024, on_status=lambda s, c: seen.append(s))
    assert seen == [dart_module.INVALID_JSON_STATUS]


def test_missing_filing_does_not_warn(monkeypatch):
    _open(monkeypatch, _json({"status": "013"}), _json({"status": "013"}))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert easy.get_financials("005930", 2023, api_key="k") == []


@pytest.mark.parametrize("first", [_rows(), {"status": "800"}])
def test_cli_reports_failed_years_and_exits_1(monkeypatch, first):
    monkeypatch.setenv("DART_API_KEY", "k")
    _open(monkeypatch, _json(first), _json({"status": "800"}))
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    assert cli.main(["005930", "--financials", "2"]) == 1
    assert "(800)" in err.getvalue()
    assert "찾지 못했습니다" not in err.getvalue()
    assert ("매출액" in out.getvalue()) is (first["status"] == "000")


@pytest.mark.parametrize("years", ["2022", ["2022"], None, 2022.5])
def test_years_must_be_integers(years):
    with pytest.raises(TypeError, match="years"):
        easy.get_financials("005930", years, api_key="k")


@pytest.mark.parametrize("stocks", [5930, [5930], ["005930", None]])
def test_stocks_must_be_strings(stocks):
    with pytest.raises(TypeError, match="문자열"):
        easy.get_ratios(stocks)

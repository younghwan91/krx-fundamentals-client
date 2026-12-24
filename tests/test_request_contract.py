"""DART·네이버에 보내는 요청(엔드포인트·보고서 코드)과 소비자가 기대는 분기를 고정한다.

``fetch`` 를 목으로 바꾼 테스트는 어떤 요청에도 같은 답을 주므로, 잘못된 주소나
보고서 코드로 불러도 통과한다. 여기서는 보낸 요청 자체를 본다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
import pytest

from krx_fundamentals_client import easy
from krx_fundamentals_client.models.schemas import ReportType
from krx_fundamentals_client.scrapers.dart import (
    TRANSPORT_FAILURE_STATUS,
    DartQuotaExceededError,
    DartScraper,
)
from krx_fundamentals_client.scrapers.naver import NaverConsensusScraper
from tests.dart_fakes import json_response, scraper_with

KNOWN = {"005930": "00126380"}
NO_FILING = {"status": "013"}


def _sent(scraper: DartScraper) -> list[tuple[str, str]]:
    """보낸 요청의 ``(엔드포인트, 보고서 코드)`` 목록."""
    calls = scraper.fetch.await_args_list  # type: ignore[attr-defined]
    return [(c.args[0].rsplit("/", 1)[1], c.kwargs["params"]["reprt_code"]) for c in calls]


@pytest.mark.parametrize(
    ("report_type", "code"),
    [(ReportType.ANNUAL, "11011"), (ReportType.HALF, "11012"),
     (ReportType.Q1, "11013"), (ReportType.Q3, "11014")],
)
async def test_financials_request_the_named_report(report_type, code):
    scraper = scraper_with(*[json_response(NO_FILING)] * 2, corp_map=KNOWN)
    await scraper.fetch_financials("005930", 2024, report_type)
    await scraper.fetch_financials_batch(["005930"], 2024, report_type)
    assert _sent(scraper) == [("fnlttSinglAcnt.json", code), ("fnlttMultiAcnt.json", code)]


async def test_shares_try_annual_q3_half_q1_in_order():
    scraper = scraper_with(*[json_response(NO_FILING)] * 4, corp_map=KNOWN)
    assert await scraper.fetch_shares_outstanding("005930", 2024) is None
    assert _sent(scraper) == [
        ("stockTotqySttus.json", code) for code in ("11011", "11014", "11012", "11013")
    ]


@pytest.mark.parametrize(
    ("method", "endpoint"),
    [("fetch_shareholders", "hyslrSttus.json"), ("fetch_executives", "exctvSttus.json"),
     ("fetch_dividends", "alotMatter.json")],
)
async def test_annual_report_endpoints(method, endpoint):
    scraper = scraper_with(json_response(NO_FILING), corp_map=KNOWN)
    await getattr(scraper, method)("005930", 2024)
    assert _sent(scraper) == [(endpoint, "11011")]


def _shares(label: str, count: str) -> httpx.Response:
    row = {"se": label, "istc_totqy": count, "rcept_no": "20241114000001"}
    return json_response({"status": "000", "list": [row]})


async def test_shares_with_an_unreadable_label_fall_back_to_the_next_report():
    scraper = scraper_with(_shares("보퉁주", "1"), _shares("보통주", "10"), corp_map=KNOWN)
    shares = await scraper.fetch_shares_outstanding("005930", 2024)
    assert shares is not None
    assert (shares.shares_outstanding, shares.report_type) == (10, ReportType.Q3)


async def test_failed_corp_code_download_is_reported_as_transport():
    scraper = scraper_with(httpx.ConnectError("down"))
    seen: list[str] = []
    await scraper.fetch_financials_batch(["005930"], 2024, on_status=lambda s, c: seen.append(s))
    assert seen == [TRANSPORT_FAILURE_STATUS]


async def test_account_name_variants_and_prior_operating_income():
    rows: list[dict[str, Any]] = [
        {"fs_div": "CFS", "account_nm": "수익(매출액)", "thstrm_amount": "900"},
        {"fs_div": "CFS", "account_nm": "영업이익(손실)", "thstrm_amount": "150",
         "frmtrm_amount": "100"},
    ]
    scraper = scraper_with(json_response({"status": "000", "list": rows}), corp_map=KNOWN)
    fs = await scraper.fetch_financials("005930", 2024)
    assert fs is not None
    assert fs.revenue == 900
    assert (fs.operating_income, fs.operating_income_prior, fs.operating_income_yoy) == (
        150, 100, 50,
    )


def test_get_dividends_quota_keeps_earlier_years(monkeypatch):
    scraper = scraper_with(
        json_response({"status": "000", "list": []}), json_response({"status": "020"}),
        corp_map=KNOWN,
    )
    scraper._corp_map_loaded_at = datetime.now()
    monkeypatch.setattr(easy, "DartScraper", lambda api_key: scraper)
    with pytest.raises(DartQuotaExceededError) as exc:
        easy.get_dividends("005930", [2022, 2023], api_key="k")
    assert [d.year for d in exc.value.partial] == [2022]


async def test_consensus_and_estimate_urls(httpx_mock):
    base = "https://m.stock.naver.com/api/stock/005930"
    httpx_mock.add_response(
        url=f"{base}/integration",
        json={"consensusInfo": {
            "priceTargetMean": "95,000", "recommMean": "4.00", "createDate": "2026-12-01"}},
    )
    httpx_mock.add_response(
        url=f"{base}/finance/annual",
        json={"financeInfo": {
            "trTitleList": [{"isConsensus": "Y", "key": "202612"}],
            "rowList": [{"title": "EPS", "columns": {
                "202612": {"value": "5,000"}, "202512": {"value": "3,000"}}}],
        }},
    )
    async with NaverConsensusScraper() as naver:
        naver.min_delay = naver.max_delay = 0.0
        assert await naver.fetch_consensus("005930") == (95_000, 4.0, "2026-12-01")
        assert await naver.fetch_estimate("005930") == (5_000, 3_000, 2026)

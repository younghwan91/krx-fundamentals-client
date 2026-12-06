"""DART 실패 구분·한도 소진 시 부분 결과·최대주주 합계 행 — 이슈 #35·#36·#38."""

from __future__ import annotations

import io
import sys
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from krx_fundamentals_client import cli, easy
from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType
from krx_fundamentals_client.scrapers import dart as dart_module
from krx_fundamentals_client.scrapers.dart import (
    INVALID_JSON_STATUS,
    TRANSPORT_FAILURE_STATUS,
    DartQuotaExceededError,
    DartScraper,
)
from tests.dart_fakes import batch_from

SECRET = "SECRET-KEY-123"
_URL = "https://opendart.fss.or.kr/api/x.json"


def _json(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = payload
    return resp


def _html() -> httpx.Response:
    return httpx.Response(
        200, text="<html>점검 중</html>", request=httpx.Request("GET", _URL)
    )


def _rows(corp_code: str) -> dict:
    return {
        "status": "000",
        "list": [
            {
                "corp_code": corp_code, "fs_div": "CFS",
                "account_nm": "당기순이익", "thstrm_amount": "1,000",
            },
        ],
    }


def _scraper(corp_map: dict[str, str]) -> DartScraper:
    scraper = DartScraper(api_key=SECRET)
    scraper._corp_map = dict(corp_map)
    return scraper


# ---------------------------------------------------------------- #35 실패 구분


async def test_html_body_is_reported_as_invalid_json():
    scraper = _scraper({"005930": "00126380"})
    scraper.fetch = AsyncMock(return_value=_html())
    seen: list[tuple[str, str]] = []

    result = await scraper.fetch_financials(
        "005930", 2024, on_status=lambda s, c: seen.append((s, c))
    )

    assert result is None
    assert [s for s, _ in seen] == [INVALID_JSON_STATUS]


async def test_transport_failure_is_reported_without_key(caplog):
    scraper = _scraper({"005930": "00126380"})
    scraper.fetch = AsyncMock(side_effect=httpx.ConnectError(f"down ?crtfc_key={SECRET}"))
    seen: list[str] = []

    with caplog.at_level("WARNING", logger="krx_fundamentals_client"):
        result = await scraper.fetch_financials(
            "005930", 2024, on_status=lambda s, c: seen.append(s)
        )

    assert result is None
    assert seen == [TRANSPORT_FAILURE_STATUS]
    assert "ConnectError" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize(
    "method",
    ["fetch_company", "fetch_dividends", "fetch_shareholders", "fetch_executives"],
)
async def test_html_body_does_not_raise(method):
    scraper = _scraper({"005930": "00126380"})
    scraper.fetch = AsyncMock(return_value=_html())
    args = ("005930",) if method == "fetch_company" else ("005930", 2024)

    result = await getattr(scraper, method)(*args)

    assert result in (None, [])


async def test_batch_keeps_other_chunks_when_one_chunk_is_html(monkeypatch):
    monkeypatch.setattr(dart_module, "MULTI_BATCH_SIZE", 1)
    scraper = _scraper({"005930": "A", "000660": "B", "035420": "C"})
    scraper.fetch = AsyncMock(side_effect=[_json(_rows("A")), _html(), _json(_rows("C"))])
    seen: list[str] = []

    result = await scraper.fetch_financials_batch(
        ["005930", "000660", "035420"], 2024, on_status=lambda s, c: seen.append(s)
    )

    assert result["005930"] is not None and result["035420"] is not None
    assert result["000660"] is None
    assert seen == [INVALID_JSON_STATUS]


async def test_shares_outstanding_stops_on_transport_failure():
    scraper = _scraper({"005930": "00126380"})
    scraper.fetch = AsyncMock(side_effect=httpx.ReadTimeout("slow"))
    seen: list[str] = []

    result = await scraper.fetch_shares_outstanding(
        "005930", 2024, on_status=lambda s, c: seen.append(s)
    )

    assert result is None
    assert scraper.fetch.await_count == 1  # 3분기·반기 보고서로 넘어가지 않는다
    assert seen == [TRANSPORT_FAILURE_STATUS]


async def test_shares_outstanding_still_falls_back_on_no_filing():
    scraper = _scraper({"005930": "00126380"})
    no_filing = _json({"status": "013", "message": "조회된 데이타가 없습니다."})
    scraper.fetch = AsyncMock(return_value=no_filing)

    assert await scraper.fetch_shares_outstanding("005930", 2024) is None
    assert scraper.fetch.await_count == 4  # 사업→3분기→반기→1분기


# ---------------------------------------------------------------- #36 부분 결과


async def test_batch_quota_keeps_earlier_chunks_in_partial(monkeypatch):
    monkeypatch.setattr(dart_module, "MULTI_BATCH_SIZE", 1)
    scraper = _scraper({"005930": "A", "000660": "B"})
    quota = _json({"status": "020", "message": "요청 제한을 초과하였습니다."})
    scraper.fetch = AsyncMock(side_effect=[_json(_rows("A")), quota])

    with pytest.raises(DartQuotaExceededError) as exc:
        await scraper.fetch_financials_batch(["005930", "000660"], 2024)

    partial = exc.value.partial
    assert isinstance(partial["005930"], FinancialStatement)
    assert partial["000660"] is None


def test_get_financials_quota_keeps_earlier_years(monkeypatch):
    inst = DartScraper(api_key="k")
    inst.load_corp_codes = AsyncMock(return_value={"005930": "00126380"})
    inst.close = AsyncMock()

    async def fetch(ticker, year, report_type=ReportType.ANNUAL):
        if year == 2024:
            raise DartQuotaExceededError("020")
        return FinancialStatement(ticker=ticker, year=year, report_type=report_type)

    inst.fetch_financials = AsyncMock(side_effect=fetch)
    inst.fetch_financials_batch = batch_from(inst)
    monkeypatch.setattr(easy, "DartScraper", lambda api_key: inst)

    with pytest.raises(DartQuotaExceededError) as exc:
        easy.get_financials("005930", [2022, 2023, 2024], api_key="k")

    assert [fs.year for fs in exc.value.partial] == [2022, 2023]
    inst.close.assert_awaited_once()


def test_cli_financials_prints_fetched_stocks_before_quota(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k")
    inst = DartScraper(api_key="k")
    inst.load_corp_codes = AsyncMock(return_value={"005930": "00126380"})
    inst.close = AsyncMock()

    async def fetch(ticker, year, report_type=ReportType.ANNUAL):
        if ticker == "000660":
            raise DartQuotaExceededError("020")
        return FinancialStatement(ticker=ticker, year=year, report_type=report_type, revenue=1e12)

    inst.fetch_financials = AsyncMock(side_effect=fetch)
    inst.fetch_financials_batch = batch_from(inst)
    monkeypatch.setattr(easy, "DartScraper", lambda api_key: inst)
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)

    code = cli.main(["005930", "000660", "--financials", "1"])

    assert code == 1
    assert "005930" in out.getvalue()
    assert "000660" not in out.getvalue()
    assert "한도" in err.getvalue()


# ---------------------------------------------------------------- #38 합계 행


async def test_shareholders_skip_total_rows():
    scraper = _scraper({"005930": "00126380"})
    rows = [("삼성생명보험", "100", "8.5"), ("삼성물산", "50", "5.0"),
            ("계", "150", "13.5"), (" 합 계 ", "150", "13.5")]
    payload = {
        "status": "000",
        "list": [
            {"nm": nm, "trmend_posesn_stock_co": co, "trmend_posesn_stock_qota_rt": rt}
            for nm, co, rt in rows
        ],
    }
    scraper.fetch = AsyncMock(return_value=_json(payload))

    holders = await scraper.fetch_shareholders("005930", 2024)

    assert [h.name for h in holders] == ["삼성생명보험", "삼성물산"]
    assert sum(h.ownership_pct for h in holders) == pytest.approx(13.5)

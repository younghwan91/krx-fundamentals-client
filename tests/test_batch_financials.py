"""재무제표를 연도당 배치 한 번으로 받는다 — CLI ``--financials``·``get_financials`` (#40).

DART 는 httpx_mock 으로 흉내 낸다. 요청 수를 세어 종목×연도가 아니라 연도마다
``fnlttMultiAcnt`` 한 번, corpCode 는 호출당 한 번만 받는지 본다.
"""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from krx_fundamentals_client import cli, easy
from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType
from krx_fundamentals_client.scrapers import base
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper

CORPS = {"005930": "00126380", "000660": "00164779", "005380": "00164742"}


def _corp_zip() -> bytes:
    items = "".join(
        f"<list><corp_code>{corp}</corp_code><stock_code>{code}</stock_code></list>"
        for code, corp in CORPS.items()
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", f"<result>{items}</result>")
    return buf.getvalue()


def _rows(corp: str, year: int) -> list[dict[str, str]]:
    revenue = int(corp[-3:]) * 1_000 + year  # 종목·연도마다 다른 값
    return [
        # 같은 계정이 연결(CFS)·개별(OFS) 두 벌로 온다 — 연결이 이겨야 한다
        {"corp_code": corp, "fs_div": "OFS", "account_nm": "매출액", "thstrm_amount": "1"},
        {"corp_code": corp, "fs_div": "CFS", "account_nm": "매출액",
         "thstrm_amount": f"{revenue:,}", "frmtrm_amount": "1,000"},
        {"corp_code": corp, "fs_div": "CFS", "account_nm": "부채총계", "thstrm_amount": "50"},
        {"corp_code": corp, "fs_div": "CFS", "account_nm": "자본총계", "thstrm_amount": "200"},
    ]


class _FakeDart:
    """DART 엔드포인트별 응답을 만들고 요청을 센다."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.rsplit("/", 1)[-1]
        self.paths.append(path)
        if path == "corpCode.xml":
            return httpx.Response(200, content=_corp_zip())
        year = int(request.url.params["bsns_year"])
        corps = request.url.params["corp_code"].split(",")
        rows = [row for corp in corps for row in _rows(corp, year)]
        return httpx.Response(200, json={"status": "000", "message": "정상", "list": rows})

    def count(self, path: str) -> int:
        return self.paths.count(path)


@pytest.fixture
def dart_api(httpx_mock, monkeypatch):
    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(base, "asyncio", SimpleNamespace(sleep=no_sleep))
    fake = _FakeDart()
    dart_url = re.compile(r"https://opendart\.fss\.or\.kr/.*")
    httpx_mock.add_callback(fake, url=dart_url, is_reusable=True)
    return fake


def test_cli_financials_uses_one_batch_per_year(dart_api, monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k")
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert cli.main(["005930", "000660", "005380", "--financials", "2", "--json"]) == 0

    assert dart_api.count("fnlttMultiAcnt.json") == 2  # 3종목 × 2년이어도 연도당 1회
    assert dart_api.count("fnlttSinglAcnt.json") == 0
    assert dart_api.count("corpCode.xml") == 1
    this = date.today().year
    rows = json.loads(out.getvalue())
    assert [(r["ticker"], r["year"]) for r in rows] == [
        ("005930", this - 2), ("005930", this - 1),
        ("000660", this - 2), ("000660", this - 1),
        ("005380", this - 2), ("005380", this - 1),
    ]
    assert rows[0]["revenue"] == 380 * 1_000 + this - 2  # 연결(CFS) 값


def test_cli_financials_table_lists_each_stock(dart_api, monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k")
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert cli.main(["005930", "000660", "--financials", "1"]) == 0

    text = out.getvalue()
    assert text.index("005930") < text.index("000660")
    assert "부채비율" in text and "25.00%" in text


def test_get_financials_accepts_many_stocks_with_one_corp_download(dart_api):
    fs = easy.get_financials(["005930", "000660"], 2023, api_key="k")
    assert [(f.ticker, f.year) for f in fs] == [("005930", 2023), ("000660", 2023)]
    assert dart_api.count("corpCode.xml") == 1
    assert dart_api.count("fnlttMultiAcnt.json") == 1


def test_get_financials_single_string_still_works(dart_api):
    fs = easy.get_financials("005930", [2022, 2023], api_key="k")
    assert [(f.ticker, f.year) for f in fs] == [("005930", 2022), ("005930", 2023)]


async def test_batch_matches_single_consolidated_first(dart_api):
    # 배치 경로도 단건과 같은 규칙(연결 우선·전년동기·YoY)으로 채운다
    dart = DartScraper(api_key="k")
    single = await dart.fetch_financials("005930", 2023)
    batch = await dart.fetch_financials_batch(["005930"], 2023)
    await dart.close()
    assert single is not None and batch["005930"] is not None
    skip = {"collected_at"}
    assert batch["005930"].model_dump(exclude=skip) == single.model_dump(exclude=skip)
    assert single.revenue == 380 * 1_000 + 2023 and single.revenue_prior == 1_000


async def test_by_year_quota_keeps_earlier_years_and_chunk_partial():
    # 2023 은 다 받고, 2024 는 앞 청크(005930)만 받은 뒤 한도 — 받은 것은 종목·연도 순으로 남는다
    async def batch(tickers, year, report_type=ReportType.ANNUAL, on_status=None):
        got = {t: FinancialStatement(ticker=t, year=year, report_type=report_type) for t in tickers}
        if year == 2024:
            e = DartQuotaExceededError("020")
            e.partial = {**dict.fromkeys(tickers), "005930": got["005930"]}
            raise e
        return got

    dart = SimpleNamespace(fetch_financials_batch=batch)
    with pytest.raises(DartQuotaExceededError) as exc:
        await easy.fetch_financials_by_year(dart, ["005930", "000660"], [2023, 2024, 2025])
    assert [(f.ticker, f.year) for f in exc.value.partial] == [
        ("005930", 2023), ("005930", 2024), ("000660", 2023),
    ]

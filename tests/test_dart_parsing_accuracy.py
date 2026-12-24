"""DART 응답 행을 모델로 옮길 때 다른 뜻의 값이 섞이지 않는지 확인한다."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from krx_fundamentals_client.cli import render_financials
from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType
from krx_fundamentals_client.scrapers.dart import DartScraper


def _row(fs_div: str, account: str, amount: str, prior: str = "", **extra: str) -> dict[str, str]:
    return {
        "corp_code": "00126380", "fs_div": fs_div, "account_nm": account,
        "thstrm_amount": amount, "frmtrm_amount": prior, **extra,
    }


def _scraper(rows: list[dict[str, Any]]) -> DartScraper:
    scraper = DartScraper(api_key="test_key")
    scraper._corp_map = {"005930": "00126380"}
    resp = MagicMock()
    resp.json.return_value = {"status": "000", "list": rows}
    scraper.fetch = AsyncMock(return_value=resp)  # type: ignore[method-assign]
    return scraper


@pytest.fixture(params=["single", "batch"])
def fetch_statement(request):
    """단건·배치 두 경로가 같은 결과를 내는지 함께 본다."""

    async def fetch(rows: list[dict[str, Any]], report_type: ReportType = ReportType.ANNUAL):
        scraper = _scraper(rows)
        if request.param == "single":
            return await scraper.fetch_financials("005930", 2024, report_type)
        return (await scraper.fetch_financials_batch(["005930"], 2024, report_type))["005930"]

    return fetch


async def test_currency_comes_from_the_rows(fetch_statement):
    fs = await fetch_statement([_row("CFS", "매출액", "4,551,000,000", currency="USD")])
    assert (fs.revenue, fs.currency) == (4_551_000_000, "USD")


@pytest.mark.parametrize("extra", [{}, {"currency": ""}, {"currency": "KRW"}])
async def test_currency_defaults_to_krw(fetch_statement, extra):
    fs = await fetch_statement([_row("CFS", "매출액", "100", **extra)])
    assert fs.currency == "KRW"


@pytest.mark.parametrize("reverse", [False, True])
async def test_separate_figures_never_fill_a_consolidated_statement(fetch_statement, reverse):
    rows = [
        _row("CFS", "영업이익", "500"),
        _row("CFS", "당기순이익(손실)", "300"),
        _row("OFS", "매출액", "50", currency="USD"),
        _row("OFS", "영업이익", "30"),
    ]
    fs = await fetch_statement(rows[::-1] if reverse else rows)
    assert (fs.revenue, fs.operating_income, fs.net_income) == (None, 500, 300)
    assert fs.currency == "KRW"  # 고르지 않은 별도 행의 통화를 따르지 않는다


async def test_separate_statement_is_used_when_consolidated_has_no_figures(fetch_statement):
    fs = await fetch_statement([
        _row("CFS", "매출액", "-"), _row("OFS", "매출액", "50", "40"), _row("OFS", "영업이익", "5"),
    ])
    assert (fs.revenue, fs.revenue_prior, fs.operating_income) == (50, 40, 5)


@pytest.mark.parametrize("account", ["분기순이익(손실)", "반기순이익(손실)"])
async def test_interim_net_income_with_loss_suffix(fetch_statement, account):
    fs = await fetch_statement(
        [_row("CFS", account, "300", "200"), _row("OFS", "분기순이익", "50", "40")], ReportType.Q1,
    )
    assert (fs.net_income, fs.net_income_prior) == (300, 200)


async def test_first_row_with_a_value_wins_for_one_field(fetch_statement):
    fs = await fetch_statement([
        _row("CFS", "매출액", "1,000", "800"), _row("CFS", "영업수익", "10", "9"),
        _row("CFS", "당기순이익", "-"), _row("CFS", "당기순이익(손실)", "7", "5"),
    ])
    assert (fs.revenue, fs.revenue_prior, fs.revenue_yoy) == (1000, 800, 25)
    assert (fs.net_income, fs.net_income_prior) == (7, 5)


def test_cli_does_not_print_foreign_currency_as_won():
    fs = FinancialStatement(
        ticker="241560", year=2024, report_type=ReportType.ANNUAL,
        revenue=4_551_000_000, currency="USD",
    )
    out = render_financials("두산밥캣", [fs], ascii_only=True)
    assert "4,551,000,000 USD" in out
    assert "억" not in out


async def test_shareholder_rows_keep_the_stock_kind():
    holders = await _scraper([
        {"nm": "갑", "stock_knd": "보통주", "trmend_posesn_stock_co": "1,000",
         "trmend_posesn_stock_qota_rt": "20.00"},
        {"nm": "갑", "stock_knd": "우선주", "trmend_posesn_stock_co": "50",
         "trmend_posesn_stock_qota_rt": "5.00"},
        {"nm": "을", "stock_knd": None},
    ]).fetch_shareholders("005930", 2024)
    assert [(h.name, h.stock_kind, h.shares) for h in holders] == [
        ("갑", "보통주", 1000), ("갑", "우선주", 50), ("을", "", 0),
    ]


async def test_executive_role_and_tenure_use_documented_keys():
    executives = await _scraper([
        {"nm": "김대표", "chrg_job": "경영총괄", "hffc_pd": "3년", "ofcps": "사장",
         "rgist_exctv_at": "사내이사", "tenure_end_on": "2027년 03월 20일"},
        {"nm": "이상무", "chrg_job": None, "birth_ym": None, "rgist_exctv_at": "미등기"},
    ]).fetch_executives("005930", 2024)
    assert [(e.role, e.tenure, e.is_registered) for e in executives] == [
        ("경영총괄", "3년", True), ("", "", False),
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("등기임원", True), ("사외이사", True), ("기타비상무이사", True), ("감사", True),
     ("미등기임원", False), ("미등기", False), ("비등기임원", False), ("-", False), ("", False),
     (None, False)],
)
async def test_registered_executive_labels(raw, expected):
    executives = await _scraper([{"nm": "김", "rgist_exctv_at": raw}]).fetch_executives(
        "005930", 2024)
    assert executives[0].is_registered is expected


@pytest.mark.parametrize("total", ["합 계", "합\n계", "합\u3000계", "합\xa0계"])
async def test_total_row_is_dropped_whatever_the_spacing(total):
    holders = await _scraper([
        {"nm": "갑", "trmend_posesn_stock_qota_rt": "10.0"},
        {"nm": total, "trmend_posesn_stock_qota_rt": "10.0"},
    ]).fetch_shareholders("005930", 2024)
    assert [h.name for h in holders] == ["갑"]


async def test_dividend_label_with_a_newline():
    rows = [{"se": "주당\n현금배당금(원)", "stock_knd": "보통주", "thstrm": "1,444"}]
    dividend = await _scraper(rows).fetch_dividends("005930", 2024)
    assert dividend is not None
    assert dividend.dividend_per_share == 1444

"""cli.py 순수 헬퍼 경계 사례 — 금액 포맷, 표시 폭, 52주 막대, 정렬, 인코딩."""

from __future__ import annotations

import argparse
import sys
from types import SimpleNamespace

import pytest

from krx_fundamentals_client import cli
from krx_fundamentals_client.models.schemas import FinancialStatement, InvestmentRatio, ReportType


def _ratio(**kw) -> InvestmentRatio:
    return InvestmentRatio(**{"ticker": "005930", **kw})


def _fs(**kw) -> FinancialStatement:
    return FinancialStatement(ticker="005930", year=2025, report_type=ReportType.ANNUAL, **kw)


# ---------------------------------------------------------------- _krw_eok / _won


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.0, "0억"),
        (0.4, "0억"),
        (5, "5억"),
        (9_999.4, "9,999억"),
        (9_999.6, "1조"),  # 반올림 뒤 정확히 1조 — "1조 0억" 이 아니다
        (10_000.0, "1조"),
        (10_001.0, "1조 1억"),
        (123_456_789.0, "12,345조 6,789억"),
        (-10_000.0, "-1조"),
    ],
)
def test_krw_eok_edges(value, expected):
    assert cli._krw_eok(value) == expected


@pytest.mark.xfail(
    strict=False, reason="AUDIT: tiny negatives round to 0 but keep the sign ('-0억')"
)
@pytest.mark.parametrize("value", [-0.4, -0.0001])
def test_krw_eok_small_negative_has_no_sign(value):
    assert cli._krw_eok(value) == "0억"


@pytest.mark.xfail(strict=False, reason="AUDIT: _won(-3천만원) prints '-0억'")
def test_won_small_loss_has_no_sign():
    assert cli._won(-3e7) == "0억"


def test_won_edges():
    assert cli._won(None) == "-"
    assert cli._won(0.0) == "0억"
    assert cli._won(3e8) == "3억"
    assert cli._won(1e12) == "1조"


# ---------------------------------------------------------------- _num


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((None,), "-"),
        ((None, "배"), "-"),
        ((None, "원", 0), "-"),
        ((1234.567,), "1,234.57"),
        ((0.0, "배"), "0.00배"),
        ((5, "배"), "5.00배"),
        ((-1234.5, "%"), "-1,234.50%"),
        ((1234.6, "원", 0), "1,235원"),
        ((1_000_000.0, "", 0), "1,000,000"),
        ((0.123456, "", 4), "0.1235"),
    ],
)
def test_num_formats(args, expected):
    assert cli._num(*args) == expected


# ---------------------------------------------------------------- display_width / _pad


@pytest.mark.parametrize(
    ("text", "width"),
    [
        ("", 0),
        ("A삼B", 4),
        ("PER 삼성", 8),
        ("ＡＢ", 4),  # 전각 영문(F)도 두 칸
        ("005930", 6),
    ],
)
def test_display_width_mixed(text, width):
    assert cli.display_width(text) == width


def test_pad_left_right_and_overflow():
    assert cli._pad("삼성", 6, right=True) == "  삼성"
    assert cli._pad("삼성", 6, right=False) == "삼성  "
    assert cli._pad("삼성전자", 4, right=True) == "삼성전자"  # 넘쳐도 자르지 않는다


# ---------------------------------------------------------------- range_bar


def _bar_ratio(price, low=100.0, high=200.0) -> InvestmentRatio:
    return _ratio(price=price, low_52w=low, high_52w=high)


def test_range_bar_below_low_clamps_to_zero():
    assert cli.range_bar(_bar_ratio(50.0)) == "░" * 10 + "   0%"
    assert cli.range_bar(_bar_ratio(50.0), ascii_only=True) == "-" * 10 + "   0%"


def test_range_bar_at_low_is_zero():
    assert cli.range_bar(_bar_ratio(100.0)) == "░" * 10 + "   0%"


def test_range_bar_above_high_clamps_to_full():
    assert cli.range_bar(_bar_ratio(300.0)) == "█" * 10 + " 100%"
    assert cli.range_bar(_bar_ratio(200.0), ascii_only=True) == "#" * 10 + " 100%"


def test_range_bar_thirty_percent():
    assert cli.range_bar(_bar_ratio(130.0)) == "███░░░░░░░  30%"


@pytest.mark.parametrize(
    ("price", "low", "high"),
    [
        (100.0, 100.0, 100.0),  # 최저 == 최고
        (150.0, 200.0, 100.0),  # 최고 < 최저
        (None, 100.0, 200.0),
        (150.0, None, 200.0),
        (150.0, 100.0, None),
    ],
)
def test_range_bar_degenerate_is_dash(price, low, high):
    assert cli.range_bar(_bar_ratio(price, low, high)) == "-"
    assert cli.range_bar(_bar_ratio(price, low, high), ascii_only=True) == "-"


# ---------------------------------------------------------------- render_*


def test_render_table_without_name_or_values_uses_ticker_and_dashes():
    lines = cli.render_table([_ratio()]).splitlines()
    assert lines[0].split() == ["005930"]  # 이름이 없으면 코드를 머리글로
    assert lines[1].split() == ["005930"]
    assert set(lines[2]) == {"─"}
    body = lines[3:]
    assert len(body) == len(cli.ROWS) + 1  # + "52주 위치"
    assert all(line.endswith("-") for line in body)


def test_render_financials_empty_statements():
    out = cli.render_financials("삼성전자 (005930)", [], ascii_only=False).splitlines()
    assert out[0] == "삼성전자 (005930)"
    assert out[1] == "연도  매출액  영업이익  순이익  부채비율"
    assert out[2] == "─" * 40  # 머리글 표시 폭: 4+6+8+6+8 + 구분 2칸×4
    assert len(out) == 3


def test_render_financials_ascii_rule():
    out = cli.render_financials("t", [], ascii_only=True).splitlines()
    assert out[2] == "-" * 40


# ---------------------------------------------------------------- sort_ratios


def test_sort_ratios_all_missing_keeps_input_order():
    ratios = [_ratio(ticker="B"), _ratio(ticker="A"), _ratio(ticker="C")]
    for key in cli.SORT_KEYS:
        assert [r.ticker for r in cli.sort_ratios(ratios, key)] == ["B", "A", "C"]


def test_sort_ratios_empty():
    assert cli.sort_ratios([], "per") == []


def test_sort_ratios_unknown_key_raises():
    with pytest.raises(KeyError):
        cli.sort_ratios([_ratio()], "roe")


def test_sort_ratios_ties_are_stable():
    ratios = [_ratio(ticker=t, market_cap=1.0) for t in ("X", "Y", "Z")]
    assert [r.ticker for r in cli.sort_ratios(ratios, "cap")] == ["X", "Y", "Z"]


def test_sort_ratios_pbr_ascending_cap_descending():
    a = _ratio(ticker="A", pbr=2.0, market_cap=10.0)
    b = _ratio(ticker="B", pbr=0.5, market_cap=30.0)
    c = _ratio(ticker="C", pbr=None, market_cap=None)
    assert [r.ticker for r in cli.sort_ratios([a, b, c], "pbr")] == ["B", "A", "C"]
    assert [r.ticker for r in cli.sort_ratios([c, a, b], "cap")] == ["B", "A", "C"]


def test_sort_ratios_does_not_mutate_input():
    ratios = [_ratio(ticker="A", per=9.0), _ratio(ticker="B", per=1.0)]
    cli.sort_ratios(ratios, "per")
    assert [r.ticker for r in ratios] == ["A", "B"]


# ---------------------------------------------------------------- debt_ratio


@pytest.mark.parametrize(
    ("liabilities", "equity"),
    [
        (100.0, 0.0),
        (100.0, -50.0),
        (100.0, None),
        (None, 100.0),
        (None, None),
    ],
)
def test_debt_ratio_undefined(liabilities, equity):
    fs = _fs(total_liabilities=liabilities, total_equity=equity)
    assert cli.debt_ratio(fs) is None


def test_debt_ratio_values():
    assert cli.debt_ratio(_fs(total_liabilities=0.0, total_equity=100.0)) == 0.0
    assert cli.debt_ratio(_fs(total_liabilities=50.0, total_equity=200.0)) == 25.0
    assert cli.debt_ratio(_fs(total_liabilities=300.0, total_equity=100.0)) == 300.0


# ---------------------------------------------------------------- stdout_needs_ascii


@pytest.mark.parametrize(
    ("encoding", "needs_ascii"),
    [
        ("utf-8", False),
        ("UTF-8", False),
        ("utf-16", False),
        ("ascii", True),
        ("cp949", True),
        ("latin-1", True),
        (None, True),  # 인코딩을 모르면 ASCII 로 본다
        ("", True),
        ("no-such-codec", True),  # LookupError 도 ASCII 로
    ],
)
def test_stdout_needs_ascii(monkeypatch, encoding, needs_ascii):
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(encoding=encoding))
    assert cli.stdout_needs_ascii() is needs_ascii


# ---------------------------------------------------------------- _years_arg


@pytest.mark.parametrize(("text", "expected"), [("1", 1), ("10", 10), (" 3 ", 3)])
def test_years_arg_valid(text, expected):
    assert cli._years_arg(text) == expected


@pytest.mark.parametrize(
    ("text", "msg"),
    [
        ("0", "1~10"),
        ("-1", "1~10"),
        ("11", "1~10"),
        ("3.0", "정수가 아닙니다"),
        ("", "정수가 아닙니다"),
    ],
)
def test_years_arg_invalid(text, msg):
    with pytest.raises(argparse.ArgumentTypeError, match=msg):
        cli._years_arg(text)

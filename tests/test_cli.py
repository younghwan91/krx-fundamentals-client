"""CLI 비교표 렌더링과 종목명 해석 (네트워크 없음)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from krx_fundamentals_client import cli
from krx_fundamentals_client.models.schemas import InvestmentRatio, Market
from krx_fundamentals_client.scrapers.naver import NaverScraper
from tests.dart_fakes import batch_from


def _ratio(**kw) -> InvestmentRatio:
    base = dict(
        ticker="005930", name="삼성전자", market=Market.KOSPI, price=150.0,
        low_52w=100.0, high_52w=200.0, per=5.39, market_cap=10_026_368.0,
    )
    return InvestmentRatio(**{**base, **kw})


def test_display_width_counts_hangul_as_two():
    assert cli.display_width("PER") == 3
    assert cli.display_width("삼성전자") == 8


def test_krw_eok_formats_jo_and_eok():
    assert cli._krw_eok(10_026_368.0) == "1,002조 6,368억"
    assert cli._krw_eok(651.0) == "651억"
    assert cli._krw_eok(30_000.0) == "3조"
    assert cli._krw_eok(None) == "-"


def test_range_bar_position_and_missing():
    assert cli.range_bar(_ratio()) == "█████░░░░░  50%"
    assert cli.range_bar(_ratio(price=999.0)).endswith("100%")
    assert cli.range_bar(_ratio(high_52w=None)) == "-"
    assert cli.range_bar(_ratio(high_52w=100.0)) == "-"


def test_render_table_columns_line_up():
    table = cli.render_table([_ratio(), _ratio(ticker="000660", name="SK하이닉스", per=None)])
    lines = table.splitlines()
    assert "삼성전자" in lines[0] and "SK하이닉스" in lines[0]
    assert "005930" in lines[1] and "000660" in lines[1]
    per = next(line for line in lines if line.startswith("PER"))
    assert per.split()[1:] == ["5.39배", "-"]
    widths = {cli.display_width(line) for line in lines if line and not line.startswith("─")}
    assert len(widths) == 1  # 모든 행의 표시 폭이 같다 = 오른쪽 정렬이 맞다


async def test_resolve_ticker_passthrough_skips_search():
    naver = NaverScraper()
    naver.search = AsyncMock()
    assert await cli.resolve(naver, "005930") == "005930"
    naver.search.assert_not_called()


async def test_resolve_prefers_exact_name():
    naver = NaverScraper()
    naver.search = AsyncMock(return_value=[
        ("0162Z0", "RISE 삼성전자SK하이닉스채권혼합50", Market.KOSPI),
        ("005930", "삼성전자", Market.KOSPI),
    ])
    assert await cli.resolve(naver, "삼성전자") == "005930"
    naver.search.return_value = [("0162Z0", "RISE 삼성전자SK하이닉스채권혼합50", None)]
    assert await cli.resolve(naver, "삼성") == "0162Z0"
    naver.search.return_value = []
    assert await cli.resolve(naver, "없는종목") is None


async def test_resolve_exact_name_ignores_case():
    naver = NaverScraper()
    naver.search = AsyncMock(return_value=[
        ("0162Z0", "RISE 삼성전자SK하이닉스채권혼합50", Market.KOSPI),
        ("000660", "SK하이닉스", Market.KOSPI),
    ])
    assert await cli.resolve(naver, "sk하이닉스") == "000660"


async def test_naver_search_parses_and_drops_foreign():
    naver = NaverScraper()
    resp = MagicMock()
    resp.json.return_value = {"items": [
        {"code": "005930", "name": "삼성전자", "typeCode": "KOSPI", "nationCode": "KOR"},
        {"code": "AAPL", "name": "애플", "typeCode": "NASDAQ", "nationCode": "USA"},
    ]}
    naver.fetch = AsyncMock(return_value=resp)
    assert await naver.search("삼성") == [("005930", "삼성전자", Market.KOSPI)]
    naver.fetch.side_effect = RuntimeError("down")
    assert await naver.search("삼성") == []


@pytest.fixture
def fake_naver(monkeypatch):
    def install(ratios):
        inst = NaverScraper()
        inst.search = AsyncMock(return_value=[])
        inst.fetch_batch = AsyncMock(return_value=ratios)
        monkeypatch.setattr(cli, "NaverScraper", lambda: inst)
        return inst
    return install


def test_main_json_output(fake_naver, capsys):
    fake_naver([_ratio()])
    assert cli.main(["005930", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out[0]["ticker"] == "005930" and out[0]["per"] == 5.39


def test_main_fails_when_nothing_found(fake_naver, capsys):
    fake_naver([])
    assert cli.main(["없는종목"]) == 1
    assert "찾지 못했습니다" in capsys.readouterr().err


_SAMSUNG_HIT = [("005930", "삼성전자", Market.KOSPI)]


def test_main_repeated_name_shows_one_column(fake_naver, capsys):
    naver = fake_naver([_ratio()])
    naver.search.return_value = _SAMSUNG_HIT
    assert cli.main(["삼성전자", "005930", "삼성전자", "--json"]) == 0
    naver.fetch_batch.assert_awaited_once_with(["005930"])
    captured = capsys.readouterr()
    assert [r["ticker"] for r in json.loads(captured.out)] == ["005930"]
    assert captured.err == ""


def test_main_searches_a_repeated_name_once(fake_naver):
    naver = fake_naver([_ratio()])
    naver.search.return_value = _SAMSUNG_HIT
    assert cli.main(["삼성전자", "005930", "삼성전자", "삼성전자"]) == 0
    naver.search.assert_awaited_once_with("삼성전자")


def test_main_repeated_unknown_name_is_reported_and_searched_each_time(fake_naver, capsys):
    # 찾지 못한 이름은 기억하지 않는다 — 다시 나오면 다시 찾고 다시 알린다
    naver = fake_naver([])
    assert cli.main(["없는종목", "없는종목"]) == 1
    assert capsys.readouterr().err.count("'없는종목' 에 맞는 종목을 찾지 못했습니다.") == 2
    assert naver.search.await_count == 2


def test_readme_cli_command_matches_entry_points():
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    scripts = pyproject["project"]["scripts"]
    # uvx <패키지명> 이 바로 돌도록 패키지명과 같은 스크립트도 둔다
    assert scripts["krx-fundamentals-client"] == scripts["krx-fundamentals"] == (
        "krx_fundamentals_client.cli:main"
    )
    for name in ("README.md", "README.en.md"):
        text = (root / name).read_text(encoding="utf-8")
        assert "uvx krx-fundamentals-client 삼성전자" in text
        assert "pip install krx-fundamentals-client" in text
        assert "git+https://" not in text  # PyPI 에 올라간 뒤로는 git 설치를 안내하지 않는다


def test_sort_ratios_direction_and_missing_last():
    a = _ratio(ticker="A", per=9.0, dividend_yield=1.0)
    b = _ratio(ticker="B", per=None, dividend_yield=3.0)
    c = _ratio(ticker="C", per=4.0, dividend_yield=None)
    assert [r.ticker for r in cli.sort_ratios([a, b, c], "per")] == ["C", "A", "B"]
    assert [r.ticker for r in cli.sort_ratios([a, b, c], "dividend")] == ["B", "A", "C"]


def test_main_sort_flag(fake_naver, capsys):
    fake_naver([_ratio(ticker="000001", per=9.0), _ratio(ticker="000002", per=4.0)])
    assert cli.main(["000001", "000002", "--sort", "per", "--json"]) == 0
    assert [r["ticker"] for r in json.loads(capsys.readouterr().out)] == ["000002", "000001"]


def test_render_table_encodes_in_cp949():
    # Windows 한국어 콘솔·리다이렉트는 cp949 — 블록 문자(█░)는 인코딩되지 않는다
    table = cli.render_table([_ratio()], ascii_only=True)
    table.encode("cp949")
    assert "█" not in table and "░" not in table and "─" not in table
    assert "#####-----  50%" in table


def _cp949_stdout(monkeypatch):
    import io
    import sys

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp949"))
    return raw


def test_main_picks_ascii_for_cp949_stdout(fake_naver, monkeypatch):
    fake_naver([_ratio()])
    raw = _cp949_stdout(monkeypatch)
    import sys

    assert cli.main(["005930"]) == 0
    sys.stdout.flush()
    out = raw.getvalue().decode("cp949")
    assert "삼성전자" in out and "#####-----  50%" in out


def _cp1252_stream(monkeypatch, name):
    import io
    import sys

    raw = io.BytesIO()
    monkeypatch.setattr(sys, name, io.TextIOWrapper(raw, encoding="cp1252"))
    return raw


@pytest.mark.parametrize("flags", [[], ["--json"], ["--csv"]])
def test_main_switches_cp1252_stdout_to_utf8(fake_naver, monkeypatch, flags):
    # 영어 Windows 에서 리다이렉트·파이프하면 stdout 이 cp1252 — 한글을 못 써서 죽었다 (#41)
    import sys

    fake_naver([_ratio()])
    raw = _cp1252_stream(monkeypatch, "stdout")
    assert cli.main(["005930", *flags]) == 0
    sys.stdout.flush()
    assert "삼성전자" in raw.getvalue().decode("utf-8")


def test_main_switches_cp1252_stderr_to_utf8(fake_naver, monkeypatch):
    import sys

    fake_naver([])
    raw = _cp1252_stream(monkeypatch, "stderr")
    assert cli.main(["없는종목"]) == 1
    sys.stderr.flush()
    assert "찾지 못했습니다" in raw.getvalue().decode("utf-8")


def test_help_and_usage_errors_on_cp1252(monkeypatch):
    # argparse 의 --help(한글 설명)·사용법 오류도 UTF-8 로 나가야 한다
    import sys

    out = _cp1252_stream(monkeypatch, "stdout")
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    sys.stdout.flush()
    assert "종목명" in out.getvalue().decode("utf-8")

    err = _cp1252_stream(monkeypatch, "stderr")
    with pytest.raises(SystemExit):
        cli.main(["005930", "--financials", "99"])
    sys.stderr.flush()
    assert "1~10" in err.getvalue().decode("utf-8")


def test_main_keeps_utf8_stdout_bars_after_switch(fake_naver, monkeypatch):
    # cp1252 를 UTF-8 로 바꾼 뒤에는 막대 글자도 그대로 쓴다
    import sys

    fake_naver([_ratio()])
    raw = _cp1252_stream(monkeypatch, "stdout")
    assert cli.main(["005930"]) == 0
    sys.stdout.flush()
    assert "█████░░░░░  50%" in raw.getvalue().decode("utf-8")


def test_main_keeps_block_bars_on_utf8(fake_naver, capsys):
    fake_naver([_ratio()])
    assert cli.main(["005930"]) == 0
    assert "█████░░░░░  50%" in capsys.readouterr().out


# ---------------------------------------------------------------- --csv


def test_csv_output_header(fake_naver, capsys):
    fake_naver([_ratio(), _ratio(ticker="000660", name="SK하이닉스", per=None)])
    assert cli.main(["005930", "000660", "--csv"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ticker,name,market,")
    assert lines[0].split(",") == list(InvestmentRatio.model_fields)
    assert lines[1].startswith("005930,삼성전자,kospi,")
    assert len(lines) == 3


def test_csv_and_json_are_exclusive(fake_naver, capsys):
    fake_naver([_ratio()])
    with pytest.raises(SystemExit) as exc:
        cli.main(["005930", "--csv", "--json"])
    assert exc.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


# ---------------------------------------------------------------- --financials

from datetime import date  # noqa: E402

from krx_fundamentals_client.models.schemas import FinancialStatement, ReportType  # noqa: E402
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError  # noqa: E402


def test_krw_eok_negative():
    # 영업손실·순손실은 음수 — divmod 로 쪼개면 "-2조 7,655억" 처럼 틀린다
    assert cli._krw_eok(-12_345.0) == "-1조 2,345억"
    assert cli._krw_eok(-651.0) == "-651억"


def _fs(year: int, **kw) -> FinancialStatement:
    base = dict(
        ticker="005930", year=year, report_type=ReportType.ANNUAL,
        revenue=300e12, operating_income=-1.2345e12, net_income=30e12,
        total_liabilities=100e12, total_equity=400e12,
    )
    return FinancialStatement(**{**base, **kw})


@pytest.fixture
def fake_dart(monkeypatch):
    from krx_fundamentals_client.scrapers.dart import DartScraper

    inst = DartScraper(api_key="test")
    inst.calls = []

    async def fetch_financials(ticker, year, report_type=ReportType.ANNUAL):
        inst.calls.append((ticker, year))
        return None if year == date.today().year - 2 else _fs(year, ticker=ticker)

    inst.fetch_financials = fetch_financials
    inst.fetch_financials_batch = batch_from(inst)
    inst.load_corp_codes = AsyncMock(return_value={"005930": "00126380"})
    inst.close = AsyncMock()
    from krx_fundamentals_client import easy

    monkeypatch.setattr(easy, "DartScraper", lambda api_key: inst)  # cli 는 easy.open_dart 로 연다
    monkeypatch.setenv("DART_API_KEY", "test")
    return inst


def test_financials_without_key_exits_2(fake_naver, monkeypatch, capsys):
    fake_naver([])
    monkeypatch.delenv("DART_API_KEY", raising=False)
    assert cli.main(["005930", "--financials", "3"]) == 2
    assert "opendart.fss.or.kr" in capsys.readouterr().err


def test_financials_table(fake_naver, fake_dart, capsys):
    fake_naver([])
    assert cli.main(["005930", "--financials", "3"]) == 0
    this = date.today().year
    assert fake_dart.calls == [("005930", this - 3), ("005930", this - 2), ("005930", this - 1)]
    out = capsys.readouterr().out
    assert "부채비율" in out and "005930" in out
    assert str(this - 1) in out and str(this - 2) not in out  # 공시 없는 해는 빠진다
    assert "300조" in out and "-1조 2,345억" in out and "25.00%" in out
    fake_dart.close.assert_awaited_once()


def test_financials_json(fake_naver, fake_dart, capsys):
    fake_naver([])
    assert cli.main(["005930", "--financials", "1", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [(r["ticker"], r["year"]) for r in out] == [("005930", date.today().year - 1)]


def test_financials_csv(fake_naver, fake_dart, capsys):
    fake_naver([])
    assert cli.main(["005930", "--financials", "1", "--csv"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split(",") == list(FinancialStatement.model_fields)
    assert len(lines) == 2


def test_financials_quota_exceeded(fake_naver, fake_dart, capsys):
    fake_naver([])

    async def boom(ticker, year, report_type=ReportType.ANNUAL):
        raise DartQuotaExceededError("020")

    fake_dart.fetch_financials = boom
    assert cli.main(["005930", "--financials", "1"]) == 1
    assert "한도" in capsys.readouterr().err
    fake_dart.close.assert_awaited_once()


@pytest.mark.parametrize(("bad", "msg"), [("0", "1~10"), ("11", "1~10"), ("x", "정수가 아닙니다")])
def test_financials_years_range(fake_naver, capsys, bad, msg):
    fake_naver([])
    with pytest.raises(SystemExit) as exc:
        cli.main(["005930", "--financials", bad])
    assert exc.value.code == 2
    assert msg in capsys.readouterr().err


def test_financials_rejects_sort(fake_naver, fake_dart, capsys):
    fake_naver([])
    with pytest.raises(SystemExit) as exc:
        cli.main(["005930", "--financials", "1", "--sort", "per"])
    assert exc.value.code == 2
    assert "--sort" in capsys.readouterr().err


def test_financials_ambiguous_name_is_reported_not_guessed(fake_naver, fake_dart, capsys):
    naver = fake_naver([])
    naver.search.return_value = [
        ("005930", "삼성전자", Market.KOSPI),
        ("028260", "삼성물산", Market.KOSPI),
    ]
    assert cli.main(["삼성", "--financials", "2"]) == 1
    err = capsys.readouterr().err
    assert "삼성물산" in err  # 후보를 보여 준다
    assert fake_dart.calls == []  # 아무 종목이나 골라 DART 호출을 쓰지 않는다


def test_financials_repeated_name_prints_one_block_titled_by_first_query(
    fake_naver, fake_dart, capsys
):
    naver = fake_naver([])
    naver.search.return_value = _SAMSUNG_HIT
    assert cli.main(["삼성전자", "005930", "삼성전자", "--financials", "1"]) == 0
    captured = capsys.readouterr()
    assert captured.out.count("삼성전자 (005930)") == 1
    assert captured.err == ""
    assert fake_dart.calls == [("005930", date.today().year - 1)]


def test_financials_searches_a_repeated_name_once(fake_naver, fake_dart):
    naver = fake_naver([])
    naver.search.return_value = _SAMSUNG_HIT
    assert cli.main(["삼성전자", "삼성전자", "005930", "삼성전자", "--financials", "1"]) == 0
    naver.search.assert_awaited_once_with("삼성전자")


def test_financials_repeated_ambiguous_name_is_reported_and_searched_each_time(
    fake_naver, fake_dart, capsys
):
    naver = fake_naver([])
    naver.search.return_value = [
        ("005930", "삼성전자", Market.KOSPI),
        ("028260", "삼성물산", Market.KOSPI),
    ]
    assert cli.main(["삼성", "삼성", "--financials", "1"]) == 1
    assert capsys.readouterr().err.count("삼성물산") == 2
    assert naver.search.await_count == 2
    assert fake_dart.calls == []


def test_financials_bad_key_says_so(fake_naver, fake_dart, capsys):
    fake_naver([])
    fake_dart.load_corp_codes.return_value = {}
    assert cli.main(["005930", "--financials", "2"]) == 1
    assert "opendart" in capsys.readouterr().err
    assert fake_dart.calls == []
    fake_dart.close.assert_awaited_once()

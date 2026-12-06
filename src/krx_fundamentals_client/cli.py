"""터미널에서 종목 몇 개의 투자지표를 나란히 본다 — API 키 없이 네이버만 쓴다.

    uvx krx-fundamentals-client 삼성전자 SK하이닉스 005380
    krx-fundamentals 삼성전자 --json
    krx-fundamentals 삼성전자 --csv > ratios.csv
    DART_API_KEY=... krx-fundamentals 삼성전자 --financials 5   # DART 재무제표 최근 5개년
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
import unicodedata
from collections.abc import Callable, Sequence
from datetime import date

from pydantic import BaseModel

from krx_fundamentals_client.easy import (
    DartKeyError,
    StockNotFoundError,
    is_ticker,
    open_dart,
    resolve_ticker,
    same_name,
)
from krx_fundamentals_client.models.schemas import FinancialStatement, InvestmentRatio
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError
from krx_fundamentals_client.scrapers.naver import NaverScraper

_BAR_WIDTH = 10
# 기본 막대·구분선 글자와, 이를 못 쓰는 출력(Windows cp949 콘솔·리다이렉트)용 ASCII 대체
_BLOCKS = ("█", "░", "─")
_ASCII = ("#", "-", "-")


def display_width(text: str) -> int:
    """한글처럼 두 칸을 차지하는 글자를 2로 센 터미널 표시 폭."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int, right: bool) -> str:
    gap = " " * max(width - display_width(text), 0)
    return gap + text if right else text + gap


def _num(value: float | None, suffix: str = "", decimal: int = 2) -> str:
    return "-" if value is None else f"{value:,.{decimal}f}{suffix}"


def _krw_eok(value: float | None) -> str:
    """억원 단위 값을 "1,268조 6,425억" 꼴로. 음수(영업손실 등)는 앞에 "-"."""
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    jo, eok = divmod(abs(round(value)), 10_000)
    if jo and eok:
        return f"{sign}{jo:,}조 {eok:,}억"
    return f"{sign}{jo:,}조" if jo else f"{sign}{eok:,}억"


def range_bar(r: InvestmentRatio, ascii_only: bool = False) -> str:
    """52주 최저~최고 사이에서 현재가가 어디쯤인지 막대와 %로."""
    if r.price is None or r.low_52w is None or r.high_52w is None or r.high_52w <= r.low_52w:
        return "-"
    pos = min(max((r.price - r.low_52w) / (r.high_52w - r.low_52w), 0.0), 1.0)
    filled = round(pos * _BAR_WIDTH)
    full, empty, _ = _ASCII if ascii_only else _BLOCKS
    return full * filled + empty * (_BAR_WIDTH - filled) + f" {pos * 100:3.0f}%"


ROWS: list[tuple[str, Callable[[InvestmentRatio], str]]] = [
    ("시장", lambda r: r.market.value.upper() if r.market else "-"),
    ("현재가", lambda r: _num(r.price, "원", 0)),
    ("시가총액", lambda r: _krw_eok(r.market_cap)),
    ("PER", lambda r: _num(r.per, "배")),
    ("PBR", lambda r: _num(r.pbr, "배")),
    ("EPS", lambda r: _num(r.eps, "원", 0)),
    ("BPS", lambda r: _num(r.bps, "원", 0)),
    ("배당수익률", lambda r: _num(r.dividend_yield, "%")),
    ("외국인소진율", lambda r: _num(r.foreign_ratio, "%")),
]  # 마지막 "52주 위치" 행은 출력 인코딩에 따라 막대 글자가 달라 render_table 이 붙인다


def render_table(ratios: Sequence[InvestmentRatio], ascii_only: bool = False) -> str:
    """종목을 열로, 지표를 행으로 둔 비교표 문자열. ``ascii_only`` 면 막대·구분선을 ASCII 로."""
    header = [""] + [r.name or r.ticker for r in ratios]
    sub = [""] + [r.ticker for r in ratios]
    body = [[label] + [fmt(r) for r in ratios] for label, fmt in ROWS]
    body.append(["52주 위치"] + [range_bar(r, ascii_only) for r in ratios])
    grid = [header, sub, *body]
    widths = [max(display_width(row[c]) for row in grid) for c in range(len(header))]

    def line(row: list[str]) -> str:
        cells = [_pad(row[0], widths[0], right=False)]
        cells += [_pad(v, w, right=True) for v, w in zip(row[1:], widths[1:])]
        return "  ".join(cells).rstrip()

    rule = (_ASCII if ascii_only else _BLOCKS)[2] * (sum(widths) + 2 * (len(widths) - 1))
    return "\n".join([line(header), line(sub), rule, *(line(row) for row in body)])


# --sort 값 → (InvestmentRatio 필드, 내림차순 여부). 싼 것(PER·PBR)은 오름차순, 큰 것은 내림차순.
SORT_KEYS: dict[str, tuple[str, bool]] = {
    "per": ("per", False),
    "pbr": ("pbr", False),
    "dividend": ("dividend_yield", True),
    "cap": ("market_cap", True),
}


def sort_ratios(ratios: Sequence[InvestmentRatio], key: str) -> list[InvestmentRatio]:
    """지정 지표로 정렬한다. 값이 없는 종목은 버리지 않고 맨 뒤에 둔다."""
    attr, desc = SORT_KEYS[key]
    known = [r for r in ratios if getattr(r, attr) is not None]
    known.sort(key=lambda r: getattr(r, attr), reverse=desc)
    return known + [r for r in ratios if getattr(r, attr) is None]


async def resolve(naver: NaverScraper, query: str) -> str | None:
    """6자리 종목코드는 그대로, 아니면 종목명을 검색해 이름이 정확히 같은 것(없으면 첫 결과).

    표에 종목명이 함께 나오니 CLI 는 첫 결과로 너그럽게 고른다. 라이브러리의
    :func:`~krx_fundamentals_client.easy.resolve_ticker` 는 애매하면 예외를 낸다.
    """
    if is_ticker(query):
        return query.upper()
    hits = await naver.search(query)
    if not hits:
        return None
    exact = [code for code, name, _ in hits if same_name(name, query)]
    return exact[0] if exact else hits[0][0]


def stdout_needs_ascii() -> bool:
    """지금 stdout 인코딩이 막대·구분선 글자를 못 쓰면 True (예: Windows cp949 로 리다이렉트)."""
    try:
        "".join(_BLOCKS).encode(sys.stdout.encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return True
    return False


def print_models(models: Sequence[BaseModel], model: type[BaseModel], fmt: str) -> None:
    """``fmt`` 가 json 이면 JSON 배열, csv 면 모델 필드를 헤더로 한 CSV 를 stdout 에."""
    rows = [m.model_dump(mode="json") for m in models]
    if fmt == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    writer = csv.DictWriter(sys.stdout, fieldnames=list(model.model_fields), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


async def run(
    queries: Sequence[str], fmt: str = "table", sort: str | None = None, ascii_only: bool = False
) -> int:
    naver = NaverScraper()
    naver.min_delay, naver.max_delay = 0.1, 0.3  # 몇 종목뿐이라 짧게
    try:
        tickers: list[str] = []
        for q in queries:
            code = await resolve(naver, q)
            if code is None:
                print(f"'{q}' 에 맞는 종목을 찾지 못했습니다.", file=sys.stderr)
            elif code not in tickers:
                tickers.append(code)
        ratios = await naver.fetch_batch(tickers) if tickers else []
    finally:
        await naver.close()

    missing = set(tickers) - {r.ticker for r in ratios}
    for code in sorted(missing):
        print(f"{code}: 네이버에서 투자지표를 받지 못했습니다.", file=sys.stderr)
    if not ratios:
        return 1
    if sort:
        ratios = sort_ratios(ratios, sort)
    if fmt == "table":
        print(render_table(ratios, ascii_only))
        print("\n출처: 네이버 증권 · 투자 판단의 근거가 아닌 참고용 수치입니다.")
    else:
        print_models(ratios, InvestmentRatio, fmt)
    return 0


def _won(value: float | None) -> str:
    """원 단위 값을 조·억으로."""
    return "-" if value is None else _krw_eok(value / 1e8)


def debt_ratio(fs: FinancialStatement) -> float | None:
    """부채비율(%) = 부채총계 / 자본총계 × 100. 자본이 0 이하이거나 값이 없으면 None."""
    if fs.total_liabilities is None or not fs.total_equity or fs.total_equity <= 0:
        return None
    return fs.total_liabilities / fs.total_equity * 100


FIN_COLUMNS: list[tuple[str, Callable[[FinancialStatement], str]]] = [
    ("연도", lambda f: str(f.year)),
    ("매출액", lambda f: _won(f.revenue)),
    ("영업이익", lambda f: _won(f.operating_income)),
    ("순이익", lambda f: _won(f.net_income)),
    ("부채비율", lambda f: _num(debt_ratio(f), "%")),
]


def render_financials(
    title: str, statements: Sequence[FinancialStatement], ascii_only: bool
) -> str:
    """한 종목의 연도별 재무 요약표. 행 = 연도."""
    grid = [[label for label, _ in FIN_COLUMNS]]
    grid += [[fmt(fs) for _, fmt in FIN_COLUMNS] for fs in statements]
    widths = [max(display_width(row[c]) for row in grid) for c in range(len(FIN_COLUMNS))]
    lines = ["  ".join(_pad(v, w, right=i > 0) for i, (v, w) in enumerate(zip(row, widths)))
             for row in grid]
    rule = (_ASCII if ascii_only else _BLOCKS)[2] * display_width(lines[0])
    return "\n".join([title, lines[0], rule, *lines[1:]])


async def run_financials(
    queries: Sequence[str], years: int, api_key: str, fmt: str = "table", ascii_only: bool = False
) -> int:
    """DART 사업보고서(연결 우선)에서 최근 ``years`` 개 사업연도 재무 요약을 종목마다.

    표보다 DART 호출이 비싸므로 종목명은 엄격히 정한다(애매하면 후보를 보이고 건너뛴다).
    """
    this_year = date.today().year
    span = range(this_year - years, this_year)  # 올해 사업보고서는 내년 3월에 나온다
    naver = NaverScraper()
    try:
        targets: list[tuple[str, str]] = []
        for q in queries:
            try:
                code = await resolve_ticker(naver, q)
            except StockNotFoundError as e:
                print(e, file=sys.stderr)
                continue
            if code not in [c for _, c in targets]:
                targets.append((q, code))
    finally:
        await naver.close()
    if not targets:
        return 1

    try:
        dart = await open_dart(api_key)
    except DartKeyError as e:
        print(e, file=sys.stderr)
        return 1
    except DartQuotaExceededError:
        print("DART API 일일 호출 한도를 다 썼습니다. 내일 다시 시도하세요.", file=sys.stderr)
        return 1
    found: list[tuple[str, str, list[FinancialStatement]]] = []
    try:
        for q, code in targets:
            statements = [await dart.fetch_financials(code, y) for y in span]
            found.append((q, code, [fs for fs in statements if fs is not None]))
    except DartQuotaExceededError:
        print("DART API 일일 호출 한도를 다 썼습니다. 내일 다시 시도하세요.", file=sys.stderr)
        return 1
    finally:
        await dart.close()

    for q, code, statements in found:
        if not statements:
            missing = f"{code}: {span[0]}~{span[-1]} 사업보고서 재무제표를 찾지 못했습니다."
            print(missing, file=sys.stderr)
    found = [f for f in found if f[2]]
    if not found:
        return 1
    if fmt != "table":
        print_models([fs for _, _, sts in found for fs in sts], FinancialStatement, fmt)
        return 0
    blocks = []
    for q, code, statements in found:
        title = code if q.upper() == code else f"{q} ({code})"
        blocks.append(render_financials(title, statements, ascii_only))
    print("\n\n".join(blocks))
    print(
        "\n출처: DART 사업보고서(연결 우선, 없으면 개별)"
        " · 투자 판단의 근거가 아닌 참고용 수치입니다."
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="krx-fundamentals",
        description=(
            "국내 종목 투자지표(PER·PBR·EPS·배당수익률·52주 위치)를 나란히 봅니다. "
            "API 키가 필요 없습니다."
        ),
        epilog="예: krx-fundamentals 삼성전자 SK하이닉스 005380",
    )
    parser.add_argument("stocks", nargs="+", metavar="종목", help="종목명 또는 6자리 종목코드")
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true", help="표 대신 JSON 으로")
    out.add_argument("--csv", action="store_true", help="표 대신 CSV 로 (예: --csv > out.csv)")
    parser.add_argument(
        "--sort",
        choices=sorted(SORT_KEYS),
        help="열 순서: per·pbr 은 낮은 순, dividend(배당수익률)·cap(시가총액)은 높은 순",
    )
    parser.add_argument(
        "--financials",
        type=_years_arg,
        metavar="N",
        help="투자지표 대신 DART 재무제표 최근 N개 사업연도(1~10). 환경변수 DART_API_KEY 필요",
    )
    args = parser.parse_args(argv)
    fmt = "json" if args.json else "csv" if args.csv else "table"
    ascii_only = stdout_needs_ascii()
    if args.financials is None:
        return asyncio.run(run(args.stocks, fmt, args.sort, ascii_only=ascii_only))
    if args.sort:
        parser.error("--sort 는 --financials 와 함께 쓸 수 없습니다")
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        print(
            "--financials 에는 DART API 키가 필요합니다.\n"
            "https://opendart.fss.or.kr 에서 무료로 받아 환경변수 DART_API_KEY 에 넣으세요"
            " (예: export DART_API_KEY=...).",
            file=sys.stderr,
        )
        return 2
    return asyncio.run(run_financials(args.stocks, args.financials, api_key, fmt, ascii_only))


def _years_arg(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"정수가 아닙니다: {text!r}") from None
    if not 1 <= n <= 10:
        raise argparse.ArgumentTypeError("1~10 사이로 주세요 (DART 일일 호출 한도)")
    return n


if __name__ == "__main__":
    sys.exit(main())

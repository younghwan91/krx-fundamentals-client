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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import NamedTuple, TextIO

from pydantic import BaseModel

from krx_fundamentals_client.easy import (
    DartKeyError,
    StockNotFoundError,
    YearFailure,
    describe_failures,
    fetch_financials_by_year,
    is_ticker,
    open_dart,
    resolve_ticker,
    resolve_unique,
    same_name,
)
from krx_fundamentals_client.models.schemas import FinancialStatement, InvestmentRatio
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError
from krx_fundamentals_client.scrapers.naver import NaverScraper

#: 52주 위치 막대의 칸 수.
_BAR_WIDTH = 10
# 기본 막대·구분선 글자와, 이를 못 쓰는 출력(Windows cp949 콘솔·리다이렉트)용 ASCII 대체
_BLOCKS = ("█", "░", "─")
_ASCII = ("#", "-", "-")

#: ``--financials N`` 의 허용 범위. 종목마다 연도 수만큼 DART 를 부르므로
#: 일일 호출 한도를 생각해 위를 막는다.
MIN_FINANCIAL_YEARS = 1
MAX_FINANCIAL_YEARS = 10

#: ``--financials`` 가 DART 키를 읽는 환경변수 이름. 라이브러리가 아니라 CLI 만 읽는다.
DART_API_KEY_ENV = "DART_API_KEY"
_QUOTA_MESSAGE = "DART API 일일 호출 한도를 다 썼습니다. 내일 다시 시도하세요."


@dataclass(frozen=True)
class CliSettings:
    """CLI 가 환경변수에서 읽는 설정.

    환경변수는 CLI 만 읽는다. 라이브러리(``easy``·``scrapers``)는 읽지 않는다.

    Attributes:
        dart_api_key: ``DART_API_KEY`` 값(앞뒤 공백 제거). 없으면 빈 문자열.
    """

    dart_api_key: str = field(repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> CliSettings:
        """환경변수에서 설정을 읽는다.

        Args:
            environ: 읽을 환경변수 매핑. None 이면 ``os.environ`` (테스트는 dict 를 넘긴다).

        Returns:
            읽은 설정. 변수가 없으면 해당 값은 빈 문자열.
        """
        env: Mapping[str, str] = os.environ if environ is None else environ
        return cls(dart_api_key=env.get(DART_API_KEY_ENV, "").strip())


def display_width(text: str) -> int:
    """한글처럼 두 칸을 차지하는 글자를 2로 센 터미널 표시 폭을 잰다.

    Args:
        text: 잴 문자열.

    Returns:
        East Asian Width 가 W·F 인 글자를 2, 나머지를 1로 더한 폭.
    """
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int, right: bool) -> str:
    """표시 폭 기준으로 공백을 채워 칸을 맞춘다.

    Args:
        text: 채울 문자열.
        width: 맞출 표시 폭. ``text`` 가 더 넓으면 그대로 둔다.
        right: True 면 오른쪽 정렬(앞에 공백), False 면 왼쪽 정렬(뒤에 공백).

    Returns:
        공백을 채운 문자열.
    """
    gap = " " * max(width - display_width(text), 0)
    return gap + text if right else text + gap


def _num(value: float | None, suffix: str = "", decimal: int = 2) -> str:
    """숫자를 천 단위 쉼표와 소수 자릿수를 맞춰 쓴다.

    Args:
        value: 쓸 값. ``None`` 이면 ``"-"``.
        suffix: 뒤에 붙일 단위 (예: ``"배"``·``"%"``).
        decimal: 소수 자릿수.

    Returns:
        ``"1,234.56배"`` 꼴 문자열, 값이 없으면 ``"-"``.
    """
    return "-" if value is None else f"{value:,.{decimal}f}{suffix}"


def _krw_eok(value: float | None) -> str:
    """억원 단위 값을 "1,268조 6,425억" 꼴로 쓴다. 음수(영업손실 등)는 앞에 "-".

    Args:
        value: 억원 단위 값. 억 아래는 반올림한다.

    Returns:
        조·억 문자열. 값이 없으면 ``"-"``.
    """
    if value is None:
        return "-"
    rounded = round(value)  # 부호는 반올림 뒤에 정한다 — -0.4억이 "-0억" 이 되지 않게
    sign = "-" if rounded < 0 else ""
    jo, eok = divmod(abs(rounded), 10_000)
    if jo and eok:
        return f"{sign}{jo:,}조 {eok:,}억"
    return f"{sign}{jo:,}조" if jo else f"{sign}{eok:,}억"


def range_bar(r: InvestmentRatio, ascii_only: bool = False) -> str:
    """52주 최저~최고 사이에서 현재가가 어디쯤인지 막대와 %로 보인다.

    Args:
        r: 현재가·52주 최고·최저를 담은 투자지표.
        ascii_only: True 면 막대를 ASCII(``#``·``-``)로 그린다.

    Returns:
        ``"███░░░░░░░  30%"`` 꼴 문자열. 값이 빠졌거나 최고가 최저보다 크지 않으면
        ``"-"``.
    """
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
    """종목을 열로, 지표를 행으로 둔 비교표 문자열을 만든다.

    Args:
        ratios: 열로 놓을 종목의 투자지표. 이 순서대로 열이 된다.
        ascii_only: True 면 막대·구분선을 ASCII 로 그린다.

    Returns:
        머리글(종목명·종목코드), 구분선, 지표 행을 줄바꿈으로 이은 표.
    """
    header = [""] + [r.name or r.ticker for r in ratios]
    sub = [""] + [r.ticker for r in ratios]
    body = [[label] + [fmt(r) for r in ratios] for label, fmt in ROWS]
    body.append(["52주 위치"] + [range_bar(r, ascii_only) for r in ratios])
    grid = [header, sub, *body]
    widths = [max(display_width(row[c]) for row in grid) for c in range(len(header))]

    def line(row: list[str]) -> str:
        """한 행을 열 폭에 맞춰 잇는다. 첫 칸은 왼쪽, 나머지는 오른쪽 정렬.

        Args:
            row: 칸 문자열 목록. 길이는 ``widths`` 와 같다.

        Returns:
            두 칸 공백으로 이은 행. 끝 공백은 지운다.
        """
        cells = [_pad(row[0], widths[0], right=False)]
        cells += [_pad(v, w, right=True) for v, w in zip(row[1:], widths[1:])]
        return "  ".join(cells).rstrip()

    rule = (_ASCII if ascii_only else _BLOCKS)[2] * (sum(widths) + 2 * (len(widths) - 1))
    return "\n".join([line(header), line(sub), rule, *(line(row) for row in body)])


class SortKey(NamedTuple):
    """``--sort`` 값 하나가 정하는 정렬 방법. 튜플 ``(attr, descending)`` 과 같다.

    Attributes:
        attr: 정렬에 쓸 ``InvestmentRatio`` 필드 이름.
        descending: True 면 큰 값부터(내림차순), False 면 작은 값부터.
    """

    attr: str
    descending: bool


# --sort 값 → 정렬 방법. 싼 것(PER·PBR)은 오름차순, 큰 것은 내림차순.
SORT_KEYS: dict[str, SortKey] = {
    "per": SortKey("per", descending=False),
    "pbr": SortKey("pbr", descending=False),
    "dividend": SortKey("dividend_yield", descending=True),
    "cap": SortKey("market_cap", descending=True),
}


def sort_ratios(ratios: Sequence[InvestmentRatio], key: str) -> list[InvestmentRatio]:
    """지정 지표로 정렬한다. 값이 없는 종목은 버리지 않고 맨 뒤에 둔다.

    Args:
        ratios: 정렬할 투자지표.
        key: :data:`SORT_KEYS` 의 키 (``per``·``pbr``·``dividend``·``cap``).

    Returns:
        정렬한 새 리스트. 값이 없는 종목은 입력 순서대로 뒤에 붙는다.
    """
    sort_key = SORT_KEYS[key]
    attr = sort_key.attr
    known = [r for r in ratios if getattr(r, attr) is not None]
    known.sort(key=lambda r: getattr(r, attr), reverse=sort_key.descending)
    return known + [r for r in ratios if getattr(r, attr) is None]


async def resolve(naver: NaverScraper, query: str) -> str | None:
    """입력을 종목코드 하나로 정한다.

    6자리 종목코드는 대문자로 바꿔 그대로, 아니면 종목명을 검색해 이름이 정확히 같은
    것(없으면 첫 결과)을 고른다. 표에 종목명이 함께 나오니 CLI 는 첫 결과로 너그럽게
    고른다. 라이브러리의 :func:`~krx_fundamentals_client.easy.resolve_ticker` 는
    애매하면 예외를 낸다.

    Args:
        naver: 검색에 쓸 열린 ``NaverScraper``.
        query: 종목명 또는 6자리 종목코드.

    Returns:
        종목코드. 검색 결과가 없으면 ``None``.
    """
    if is_ticker(query):
        return query.upper()
    hits = await naver.search(query)
    if not hits:
        return None
    exact = [code for code, name, _ in hits if same_name(name, query)]
    return exact[0] if exact else hits[0][0]


def _can_encode(stream: TextIO, text: str) -> bool:
    """스트림 인코딩으로 ``text`` 를 쓸 수 있는지 본다.

    Args:
        stream: 검사할 텍스트 스트림.
        text: 써 볼 문자열.

    Returns:
        인코딩되면 True. 인코딩을 모르면 ASCII 로 본다.
    """
    try:
        text.encode(getattr(stream, "encoding", None) or "ascii")
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def ensure_korean_streams() -> None:
    """한글을 못 쓰는 stdout·stderr 를 UTF-8 로 다시 설정한다.

    영어 Windows 에서 리다이렉트·파이프하면 인코딩이 cp1252 라 한글 종목명·안내에서
    ``UnicodeEncodeError`` 로 끝난다. 한글을 쓸 수 있는 인코딩(UTF-8·cp949)은 그대로 둔다.
    ``reconfigure`` 가 없는 스트림(테스트용 ``StringIO`` 등)은 건드리지 않는다.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and not _can_encode(stream, "가"):
            stream.flush()
            reconfigure(encoding="utf-8")


def stdout_needs_ascii() -> bool:
    """지금 stdout 인코딩이 막대·구분선 글자를 쓸 수 있는지 본다.

    Returns:
        못 쓰면 True (예: Windows cp949 로 리다이렉트). 인코딩을 모르면 ASCII 로 본다.
    """
    return not _can_encode(sys.stdout, "".join(_BLOCKS))


def print_models(models: Sequence[BaseModel], model: type[BaseModel], fmt: str) -> None:
    """모델 목록을 JSON 배열 또는 CSV 로 stdout 에 쓴다.

    Args:
        models: 쓸 모델 목록.
        model: 모델 클래스. CSV 헤더를 이 클래스의 필드로 정한다. 목록이 비어도
            헤더는 쓴다.
        fmt: ``"json"`` 이면 JSON 배열, 그 밖(``"csv"``)이면 CSV.
    """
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
    """종목들의 네이버 투자지표를 받아 표·JSON·CSV 로 stdout 에 쓴다.

    찾지 못한 종목과 지표를 받지 못한 종목은 stderr 에 알리고 나머지만 보인다.

    Args:
        queries: 종목명 또는 6자리 코드 목록. 같은 코드는 한 번만 받는다.
        fmt: ``"table"``·``"json"``·``"csv"`` 중 하나.
        sort: :data:`SORT_KEYS` 의 키. ``None`` 이면 입력 순서.
        ascii_only: True 면 표의 막대·구분선을 ASCII 로 그린다.

    Returns:
        종료 코드. 하나라도 보였으면 0, 아무 지표도 받지 못했으면 1.
    """
    naver = NaverScraper()
    naver.min_delay, naver.max_delay = 0.1, 0.3  # 몇 종목뿐이라 짧게

    async def lookup(q: str) -> str | None:
        code = await resolve(naver, q)
        if code is None:
            print(f"'{q}' 에 맞는 종목을 찾지 못했습니다.", file=sys.stderr)
        return code

    try:
        tickers = list(await resolve_unique(queries, lookup))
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
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        print(f"\n출처: 네이버 증권({now} 조회) · 투자 판단의 근거가 아닌 참고용 수치입니다.")
    else:
        print_models(ratios, InvestmentRatio, fmt)
    return 0


def _won(value: float | None) -> str:
    """원 단위 값을 조·억으로 쓴다.

    Args:
        value: 원 단위 값.

    Returns:
        ``"1,268조 6,425억"`` 꼴 문자열. 값이 없으면 ``"-"``.
    """
    return "-" if value is None else _krw_eok(value / 1e8)


def _amount(value: float | None, currency: str) -> str:
    """재무제표 금액을 통화에 맞게 쓴다.

    Args:
        value: ``currency`` 통화의 금액.
        currency: ``FinancialStatement.currency``.

    Returns:
        원화면 :func:`_won` 꼴, 외화면 ``"4,551,000,000 USD"`` 꼴. 값이 없으면 ``"-"``.
    """
    if value is None or currency == "KRW":
        return _won(value)
    return f"{value:,.0f} {currency}"


def debt_ratio(fs: FinancialStatement) -> float | None:
    """부채비율(%) = 부채총계 / 자본총계 × 100 을 계산한다.

    Args:
        fs: 부채총계·자본총계를 담은 재무제표.

    Returns:
        부채비율(%). 자본이 0 이하이거나 값이 없으면 None.
    """
    if fs.total_liabilities is None or not fs.total_equity or fs.total_equity <= 0:
        return None
    return fs.total_liabilities / fs.total_equity * 100


FIN_COLUMNS: list[tuple[str, Callable[[FinancialStatement], str]]] = [
    ("연도", lambda f: str(f.year)),
    ("매출액", lambda f: _amount(f.revenue, f.currency)),
    ("영업이익", lambda f: _amount(f.operating_income, f.currency)),
    ("순이익", lambda f: _amount(f.net_income, f.currency)),
    ("부채비율", lambda f: _num(debt_ratio(f), "%")),
]


def render_financials(
    title: str, statements: Sequence[FinancialStatement], ascii_only: bool
) -> str:
    """한 종목의 연도별 재무 요약표를 만든다. 행 = 연도.

    Args:
        title: 표 위에 놓을 제목 (종목명·코드).
        statements: 행으로 놓을 재무제표. 이 순서대로 행이 된다.
        ascii_only: True 면 구분선을 ASCII 로 그린다.

    Returns:
        제목, 머리글, 구분선, 연도 행을 줄바꿈으로 이은 표.
    """
    grid = [[label for label, _ in FIN_COLUMNS]]
    grid += [[fmt(fs) for _, fmt in FIN_COLUMNS] for fs in statements]
    widths = [max(display_width(row[c]) for row in grid) for c in range(len(FIN_COLUMNS))]
    lines = ["  ".join(_pad(v, w, right=i > 0) for i, (v, w) in enumerate(zip(row, widths)))
             for row in grid]
    rule = (_ASCII if ascii_only else _BLOCKS)[2] * display_width(lines[0])
    return "\n".join([title, lines[0], rule, *lines[1:]])


def unfiled_note(today: date, years: set[int]) -> str | None:
    """작년 재무제표가 없는 까닭이 제출 전이기 때문일 수 있으면 그 안내를 돌려준다.

    Args:
        today: 오늘 날짜. 12월 결산법인의 사업보고서 기한이 3월 말이라 1~3월에만 안내한다.
        years: 모든 종목에서 받은 사업연도.

    Returns:
        안내 문장. 작년 것을 받았거나 4월 이후면 None.
    """
    last = today.year - 1
    if today.month > 3 or last in years:
        return None
    return f"{last}년 사업보고서는 보통 {today.year}년 3월 말까지 나옵니다. 아직 없을 수 있습니다."


async def run_financials(
    queries: Sequence[str], years: int, api_key: str, fmt: str = "table", ascii_only: bool = False
) -> int:
    """종목마다 최근 ``years`` 개 사업연도 재무 요약을 stdout 에 쓴다.

    DART 사업보고서(연결 우선, 없으면 개별)를 쓴다. 표보다 DART 호출이 비싸므로
    종목명은 엄격히 정한다(애매하면 후보를 보이고 건너뛴다).
    사업연도는 작년부터 거슬러 센다. 올해 사업보고서는 내년 3월에 나오기 때문이다.
    키 오류·일한도 소진·찾지 못한 종목은 stderr 에 알린다.

    Args:
        queries: 종목명 또는 6자리 코드 목록. 같은 코드는 한 번만 받는다.
        years: 받을 사업연도 개수.
        api_key: DART OpenAPI 인증키.
        fmt: ``"table"``·``"json"``·``"csv"`` 중 하나.
        ascii_only: True 면 표의 구분선을 ASCII 로 그린다.

    Returns:
        종료 코드. 받을 것을 다 받았으면 0. 키 오류·일한도 소진·실패한 요청이 있거나 보일 것이
        없으면 1(받은 만큼은 출력한다).
    """
    today = date.today()
    this_year = today.year
    span = range(this_year - years, this_year)  # 올해 사업보고서는 내년 3월에 나온다
    naver = NaverScraper()

    async def lookup(q: str) -> str | None:
        try:
            return await resolve_ticker(naver, q)
        except StockNotFoundError as e:
            print(e, file=sys.stderr)
            return None

    try:
        targets = [(q, code) for code, q in (await resolve_unique(queries, lookup)).items()]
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
        print(_QUOTA_MESSAGE, file=sys.stderr)
        return 1
    quota_hit = False
    failures: list[YearFailure] = []
    try:
        # 연도마다 배치 한 번 — 종목×연도로 부르면 DART 호출이 종목 수만큼 는다
        statements = await fetch_financials_by_year(
            dart, [c for _, c in targets], list(span), failures=failures
        )
    except DartQuotaExceededError as e:
        quota_hit = True  # 그 전에 받은 것은 아래에서 그대로 출력한다
        statements = e.partial if isinstance(e.partial, list) else []
    finally:
        await dart.close()

    found = [(q, code, [fs for fs in statements if fs.ticker == code]) for q, code in targets]
    if failures:
        print(describe_failures(failures), file=sys.stderr)
    if not quota_hit and not failures:  # 못 받은 종목을 "공시 없음"으로 알리지 않는다
        for q, code, sts in found:
            if not sts:
                missing = f"{code}: {span[0]}~{span[-1]} 사업보고서 재무제표를 찾지 못했습니다."
                print(missing, file=sys.stderr)
        if note := unfiled_note(today, {fs.year for fs in statements}):
            print(note, file=sys.stderr)
    found = [f for f in found if f[2]]
    if found:
        if fmt != "table":
            print_models([fs for _, _, sts in found for fs in sts], FinancialStatement, fmt)
        else:
            blocks = []
            for q, code, statements in found:
                title = code if q.upper() == code else f"{q} ({code})"
                blocks.append(render_financials(title, statements, ascii_only))
            print("\n\n".join(blocks))
            print(
                "\n출처: DART 사업보고서(연결 우선, 없으면 개별)"
                " · 투자 판단의 근거가 아닌 참고용 수치입니다."
            )
    if quota_hit:
        print(_QUOTA_MESSAGE, file=sys.stderr)
        return 1
    return 0 if found and not failures else 1


def main(argv: Sequence[str] | None = None) -> int:
    """``krx-fundamentals`` 명령의 진입점. 인자를 읽어 투자지표 또는 재무제표를 보인다.

    Args:
        argv: 명령행 인자 (프로그램 이름 제외). ``None`` 이면 ``sys.argv[1:]``.

    Returns:
        종료 코드. 성공 0, 보일 것이 없거나 DART 오류면 1, ``--financials`` 에
        키가 없으면 2.

    Raises:
        SystemExit: 인자가 잘못됐거나 ``--help`` 를 줬을 때 (argparse 가 올린다).
    """
    ensure_korean_streams()  # argparse 의 --help·사용법 오류(한글)보다 먼저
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
    out.add_argument("--json", action="store_true", help="표 대신 JSON 으로 (market_cap 은 억원)")
    out.add_argument(
        "--csv",
        action="store_true",
        help="표 대신 CSV 로 (예: --csv > out.csv, market_cap 은 억원)",
    )
    parser.add_argument(
        "--sort",
        choices=sorted(SORT_KEYS),
        help="열 순서: per·pbr 은 낮은 순, dividend(배당수익률)·cap(시가총액)은 높은 순",
    )
    parser.add_argument(
        "--financials",
        type=_years_arg,
        metavar="N",
        help=(
            "투자지표 대신 DART 재무제표 최근 N개 사업연도"
            f"({MIN_FINANCIAL_YEARS}~{MAX_FINANCIAL_YEARS}). 환경변수 {DART_API_KEY_ENV} 필요"
        ),
    )
    args = parser.parse_args(argv)
    fmt = "json" if args.json else "csv" if args.csv else "table"
    ascii_only = stdout_needs_ascii()
    if args.financials is None:
        return asyncio.run(run(args.stocks, fmt, args.sort, ascii_only=ascii_only))
    if args.sort:
        parser.error("--sort 는 --financials 와 함께 쓸 수 없습니다")
    api_key = CliSettings.from_env().dart_api_key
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
    """``--financials`` 값을 ``MIN_FINANCIAL_YEARS``~``MAX_FINANCIAL_YEARS`` 사이 정수로 읽는다.

    Args:
        text: 명령행에 준 문자열.

    Returns:
        사업연도 개수.

    Raises:
        argparse.ArgumentTypeError: 정수가 아니거나 1~10 밖일 때 (DART 일일 호출 한도).
    """
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"정수가 아닙니다: {text!r}") from None
    if not MIN_FINANCIAL_YEARS <= n <= MAX_FINANCIAL_YEARS:
        raise argparse.ArgumentTypeError(
            f"{MIN_FINANCIAL_YEARS}~{MAX_FINANCIAL_YEARS} 사이로 주세요 (DART 일일 호출 한도)"
        )
    return n


if __name__ == "__main__":
    sys.exit(main())

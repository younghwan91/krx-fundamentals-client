"""예제 스크립트 공용 콘솔 출력 헬퍼."""

from __future__ import annotations

import os
import sys
from datetime import date

from krx_fundamentals_client import DartKeyError, DartQuotaExceededError, DartScraper
from krx_fundamentals_client.easy import open_dart


def print_header(title: str, width: int = 72) -> None:
    print(f"\n{'=' * width}")
    print(f"  {title}")
    print(f"{'=' * width}")


def print_table(headers: list[str], rows: list[list[str]], widths: list[int]) -> None:
    header_line = " | ".join(h.center(w) for h, w in zip(headers, widths))
    separator = "-+-".join("-" * w for w in widths)
    print(f"  {header_line}")
    print(f"  {separator}")
    for row in rows:
        line = " | ".join(
            str(v).rjust(w) if i > 0 else str(v).ljust(w)
            for i, (v, w) in enumerate(zip(row, widths))
        )
        print(f"  {line}")


def fmt(value: float | None, suffix: str = "", decimal: int = 2) -> str:
    if value is None:
        return "-"
    return f"{value:,.{decimal}f}{suffix}"


def require_dart_api_key() -> str:
    api_key = os.environ.get("DART_API_KEY", "")
    if not api_key:
        print("❌ DART_API_KEY 환경변수를 설정하세요 (https://opendart.fss.or.kr)")
        sys.exit(1)
    return api_key


async def open_dart_or_exit(api_key: str) -> DartScraper:
    """키가 틀렸거나 한도가 끝났으면 "데이터 없음"을 늘어놓지 않고 까닭을 말하고 끝낸다."""
    try:
        return await open_dart(api_key)
    except (DartKeyError, DartQuotaExceededError) as e:
        print(f"❌ {e}")
        sys.exit(1)


def latest_filed_year() -> int:
    """사업보고서가 나와 있는 가장 최근 사업연도. 12월 결산법인은 다음 해 3월 말까지 낸다."""
    today = date.today()
    return today.year - (1 if today.month > 3 else 2)

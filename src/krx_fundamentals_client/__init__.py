"""krx-fundamentals-client — 국내 기업 펀더멘탈 Python 클라이언트 라이브러리.

DART·네이버(KRX 는 현재 차단)에서 재무제표·투자지표·배당·발행주식수·컨센서스를 받아
Pydantic 모델로 돌려준다. 상태·저장은 호출자 몫이다.

    from krx_fundamentals_client import get_ratios, get_financials
    get_ratios(["삼성전자", "000660"])
    get_financials("삼성전자", [2023, 2024], api_key="...")

동기 헬퍼(``get_ratios``·``get_financials``·``get_dividends``)는 호출마다 스크레이퍼를
열고 닫는다. async 앱이나 대량 수집은 ``NaverScraper``·``DartScraper`` 를 직접 쓴다.
"""

from krx_fundamentals_client.config import HttpConfig
from krx_fundamentals_client.easy import (
    DartKeyError,
    StockNotFoundError,
    get_dividends,
    get_financials,
    get_ratios,
)
from krx_fundamentals_client.frame import to_dataframe
from krx_fundamentals_client.models.schemas import (
    Company,
    ConsensusSnapshot,
    Dividend,
    EpsEstimate,
    Executive,
    FinancialStatement,
    InvestmentRatio,
    Market,
    RankingMetric,
    ReportType,
    SearchHit,
    SectorOverview,
    Shareholder,
    SharesOutstanding,
)
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.dart import DartQuotaExceededError, DartScraper
from krx_fundamentals_client.scrapers.krx import KrxBlockedError, KrxScraper
from krx_fundamentals_client.scrapers.naver import NaverConsensusScraper, NaverScraper
from krx_fundamentals_client.screening import rank_stocks, screen_stocks

__all__ = [
    "BaseScraper",
    "Company",
    "ConsensusSnapshot",
    "DartKeyError",
    "DartQuotaExceededError",
    "DartScraper",
    "Dividend",
    "EpsEstimate",
    "Executive",
    "FinancialStatement",
    "HttpConfig",
    "InvestmentRatio",
    "KrxBlockedError",
    "KrxScraper",
    "Market",
    "NaverConsensusScraper",
    "NaverScraper",
    "RankingMetric",
    "ReportType",
    "SearchHit",
    "SectorOverview",
    "Shareholder",
    "SharesOutstanding",
    "StockNotFoundError",
    "get_dividends",
    "get_financials",
    "get_ratios",
    "rank_stocks",
    "screen_stocks",
    "to_dataframe",
]

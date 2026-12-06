"""스크레이퍼가 돌려주는 Pydantic 모델과 열거형.

필드 이름·타입·기본값은 공개 API 다. 하위 소비자가 그대로 쓰므로 바꾸지 않는다.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Market(StrEnum):
    """상장 시장.

    Attributes:
        KOSPI: 유가증권시장.
        KOSDAQ: 코스닥.
        KONEX: 코넥스.
    """

    KOSPI = "kospi"
    KOSDAQ = "kosdaq"
    KONEX = "konex"


class ReportType(StrEnum):
    """DART 정기보고서 종류. 값 옆 숫자는 DART ``reprt_code`` 다.

    Attributes:
        ANNUAL: 사업보고서 (11011).
        HALF: 반기보고서 (11012).
        Q1: 1분기보고서 (11013).
        Q3: 3분기보고서 (11014).
    """

    ANNUAL = "annual"  # 사업보고서 11011
    HALF = "half"  # 반기보고서 11012
    Q1 = "q1"  # 1분기보고서 11013
    Q3 = "q3"  # 3분기보고서 11014


class RankingMetric(StrEnum):
    """:func:`~krx_fundamentals_client.screening.rank_stocks` 의 정렬 기준.

    Attributes:
        MARKET_CAP: 시가총액.
        PER: 주가수익비율.
        PBR: 주가순자산비율.
        ROE: 자기자본이익률.
        DIVIDEND_YIELD: 배당수익률.
        REVENUE: 매출액. ``InvestmentRatio`` 에 없어 시가총액으로 대신 정렬한다.
        NET_INCOME: 당기순이익. ``InvestmentRatio`` 에 없어 시가총액으로 대신 정렬한다.
    """

    MARKET_CAP = "market_cap"
    PER = "per"
    PBR = "pbr"
    ROE = "roe"
    DIVIDEND_YIELD = "dividend_yield"
    REVENUE = "revenue"
    NET_INCOME = "net_income"


# --- 기업 정보 ---


class Company(BaseModel):
    """기업 개황. ``DartScraper`` 가 DART ``company.json`` 으로 채운다.

    Attributes:
        ticker: 종목코드 (6자리).
        corp_code: DART 고유번호 (8자리).
        name: 회사명.
        name_en: 영문 회사명.
        market: 상장 시장. 알 수 없으면 ``None``.
        sector: 섹터명. 현재 어느 스크레이퍼도 채우지 않는다.
        industry: 업종 (DART 업종코드 ``induty_code``).
        ceo: 대표자명.
        address: 주소.
        phone: 전화번호. 현재 어느 스크레이퍼도 채우지 않는다.
        website: 홈페이지 주소.
        ir_url: IR 페이지 주소.
        established_date: 설립일 (YYYYMMDD).
        listing_date: 상장일. 현재 어느 스크레이퍼도 채우지 않는다.
        fiscal_month: 결산월 (1~12, 기본 12).
        updated_at: 모델을 만든 시각.
    """

    ticker: str = Field(description="종목코드 (6자리)")
    corp_code: str = Field(default="", description="DART 고유번호 (8자리)")
    name: str
    name_en: str = ""
    market: Market | None = None
    sector: str = ""
    industry: str = ""
    ceo: str = ""
    address: str = ""
    phone: str = ""
    website: str = ""
    ir_url: str = ""
    established_date: str = ""
    listing_date: str = ""
    fiscal_month: int = 12
    updated_at: datetime = Field(default_factory=datetime.now)


# --- 재무제표 ---


class FinancialStatement(BaseModel):
    """DART 단일회사 주요계정으로 만든 재무제표 요약 (연결 우선, 없으면 개별).

    금액 필드는 모두 원 단위다.

    Attributes:
        ticker: 종목코드 (6자리).
        year: 사업연도.
        report_type: 보고서 종류.
        currency: 통화 (기본 ``"KRW"``).
        revenue: 매출액.
        operating_income: 영업이익.
        net_income: 당기순이익.
        total_assets: 자산총계.
        total_liabilities: 부채총계.
        total_equity: 자본총계.
        revenue_prior: 매출액 전년동기 (절대값).
        operating_income_prior: 영업이익 전년동기 (절대값).
        net_income_prior: 당기순이익 전년동기 (절대값).
        revenue_yoy: 매출 전년비 (%).
        operating_income_yoy: 영업이익 전년비 (%).
        net_income_yoy: 순이익 전년비 (%).
        collected_at: 모델을 만든 시각.
    """

    ticker: str
    year: int
    report_type: ReportType
    currency: str = "KRW"

    revenue: float | None = None  # 매출액
    operating_income: float | None = None  # 영업이익
    net_income: float | None = None  # 당기순이익
    total_assets: float | None = None  # 자산총계
    total_liabilities: float | None = None  # 부채총계
    total_equity: float | None = None  # 자본총계

    revenue_prior: float | None = None  # 매출액 전년동기 (절대값)
    operating_income_prior: float | None = None  # 영업이익 전년동기 (절대값)
    net_income_prior: float | None = None  # 당기순이익 전년동기 (절대값)

    revenue_yoy: float | None = None  # 매출 전년비 (%)
    operating_income_yoy: float | None = None  # 영업이익 전년비 (%)
    net_income_yoy: float | None = None  # 순이익 전년비 (%)

    collected_at: datetime = Field(default_factory=datetime.now)


# --- 상장주식수 ---


class SharesOutstanding(BaseModel):
    """DART 주식총수 현황(``stockTotqySttus``)에서 얻은 보통주 발행주식총수.

    Attributes:
        ticker: 종목코드 (6자리).
        year: 사업연도.
        shares_outstanding: 발행주식총수 (보통주, ``istc_totqy``, 주).
        report_type: 실제로 값을 얻어낸 보고서 (사업→3분기→반기→1분기 폴백).
        stlm_dt: 기준일 (해당 수치가 가리키는 시점, YYYYMMDD).
        knowledge_date: 공시 접수일 (그 값을 알게 된 시점, ``rcept_no`` 앞 8자리
            YYYYMMDD).
        collected_at: 모델을 만든 시각.
    """

    ticker: str
    year: int
    shares_outstanding: int = 0  # 발행주식총수(보통주, istc_totqy)
    report_type: ReportType | None = None  # 실제로 값을 얻어낸 보고서 (사업→3분기→반기→1분기 폴백)
    stlm_dt: str = ""  # 기준일 (해당 수치가 가리키는 시점, YYYYMMDD)
    knowledge_date: str = ""  # 공시 접수일 (그 값을 알게 된 시점, rcept_no 앞 8자리 YYYYMMDD)
    collected_at: datetime = Field(default_factory=datetime.now)


# --- 투자지표 ---


class InvestmentRatio(BaseModel):
    """한 종목의 투자지표와 시세.

    ``NaverScraper`` 가 채운다. ``KrxScraper`` 도 같은 모델을 쓰지만
    KRX 경로는 현재 막혀 있다.

    Attributes:
        ticker: 종목코드 (6자리).
        name: 종목명.
        market: 상장 시장. 알 수 없으면 ``None``.
        market_cap: 시가총액 (억원).
        per: 주가수익비율 (배).
        pbr: 주가순자산비율 (배).
        psr: 주가매출비율 (배). 현재 어느 스크레이퍼도 채우지 않는다.
        pcr: 주가현금흐름비율 (배). 현재 어느 스크레이퍼도 채우지 않는다.
        eps: 주당순이익 (원).
        bps: 주당순자산 (원).
        roe: 자기자본이익률 (%). 현재 어느 스크레이퍼도 채우지 않는다.
        roa: 총자산이익률 (%). 현재 어느 스크레이퍼도 채우지 않는다.
        debt_ratio: 부채비율 (%). 현재 어느 스크레이퍼도 채우지 않는다.
        operating_margin: 영업이익률 (%). 현재 어느 스크레이퍼도 채우지 않는다.
        net_margin: 순이익률 (%). 현재 어느 스크레이퍼도 채우지 않는다.
        dividend_yield: 배당수익률 (%).
        price: 현재가 (원).
        volume: 거래량 (주).
        high_52w: 52주 최고 (원).
        low_52w: 52주 최저 (원).
        foreign_ratio: 외국인비율 (%).
        updated_at: 모델을 만든 시각.
    """

    ticker: str
    name: str = ""
    market: Market | None = None

    market_cap: float | None = None  # 시가총액 (억원)
    per: float | None = None
    pbr: float | None = None
    psr: float | None = None
    pcr: float | None = None
    eps: float | None = None  # 주당순이익
    bps: float | None = None  # 주당순자산
    roe: float | None = None  # 자기자본이익률 (%)
    roa: float | None = None  # 총자산이익률 (%)
    debt_ratio: float | None = None  # 부채비율 (%)
    operating_margin: float | None = None  # 영업이익률 (%)
    net_margin: float | None = None  # 순이익률 (%)
    dividend_yield: float | None = None  # 배당수익률 (%)

    price: float | None = None  # 현재가
    volume: int | None = None  # 거래량
    high_52w: float | None = None  # 52주 최고
    low_52w: float | None = None  # 52주 최저
    foreign_ratio: float | None = None  # 외국인비율 (%)

    updated_at: datetime = Field(default_factory=datetime.now)


# --- 배당 ---


class Dividend(BaseModel):
    """DART 배당에 관한 사항(``alotMatter``)에서 얻은 한 사업연도의 배당.

    Attributes:
        ticker: 종목코드 (6자리).
        year: 사업연도.
        dividend_per_share: 주당 배당금 (원).
        dividend_yield: 배당수익률 (%).
        payout_ratio: 배당성향 (%). 연결 우선, 없으면 별도.
        total_dividends: 배당금 총액 (백만원).
        ex_dividend_date: 배당락일. 현재 어느 스크레이퍼도 채우지 않는다.
        payment_date: 배당 지급일. 현재 어느 스크레이퍼도 채우지 않는다.
        stlm_dt: 결산기준일 (YYYY-MM-DD, DART ``alotMatter``).
        collected_at: 모델을 만든 시각.
    """

    ticker: str
    year: int
    dividend_per_share: float | None = None  # 주당 배당금 (원)
    dividend_yield: float | None = None  # 배당수익률 (%)
    payout_ratio: float | None = None  # 배당성향 (%)
    total_dividends: float | None = None  # 배당금 총액 (백만원)
    ex_dividend_date: str = ""
    payment_date: str = ""
    stlm_dt: str = ""  # 결산기준일 (YYYY-MM-DD, DART alotMatter)
    collected_at: datetime = Field(default_factory=datetime.now)


# --- 대주주 ---


class Shareholder(BaseModel):
    """DART 최대주주 현황의 주주 한 명.

    Attributes:
        ticker: 종목코드 (6자리).
        name: 주주명.
        shares: 보유 주식수 (기말).
        ownership_pct: 지분율 (%).
        change_shares: 증감 주식수. 현재 어느 스크레이퍼도 채우지 않는다.
        report_date: 기준 사업연도 (YYYY).
        collected_at: 모델을 만든 시각.
    """

    ticker: str
    name: str  # 주주명
    shares: int = 0  # 보유 주식수
    ownership_pct: float = 0.0  # 지분율 (%)
    change_shares: int = 0  # 증감
    report_date: str = ""
    collected_at: datetime = Field(default_factory=datetime.now)


# --- 임원 ---


class Executive(BaseModel):
    """DART 임원 현황의 임원 한 명.

    Attributes:
        ticker: 종목코드 (6자리).
        name: 임원명.
        birth_year: 출생년월 (DART ``birth_ym`` 그대로).
        gender: 성별.
        position: 직위.
        role: 담당업무.
        tenure: 재임기간 (DART ``term_end_on`` 그대로).
        is_registered: 등기임원 여부.
        collected_at: 모델을 만든 시각.
    """

    ticker: str
    name: str
    birth_year: str = ""
    gender: str = ""
    position: str = ""  # 직위
    role: str = ""  # 담당업무
    tenure: str = ""  # 재임기간
    is_registered: bool = False  # 등기임원 여부
    collected_at: datetime = Field(default_factory=datetime.now)


# --- 섹터 ---


class SectorOverview(BaseModel):
    """섹터 한 개의 요약. ``KrxScraper`` 가 채운다(KRX 경로는 현재 차단).

    Attributes:
        sector: 섹터명.
        company_count: 소속 종목 수. 현재 어느 스크레이퍼도 채우지 않는다.
        total_market_cap: 섹터 시가총액 (KRX 원자료 단위 그대로).
        avg_per: 평균 PER (배). 현재 어느 스크레이퍼도 채우지 않는다.
        avg_pbr: 평균 PBR (배). 현재 어느 스크레이퍼도 채우지 않는다.
        avg_dividend_yield: 평균 배당수익률 (%). 현재 어느 스크레이퍼도 채우지 않는다.
    """

    sector: str
    company_count: int = 0
    total_market_cap: float | None = None
    avg_per: float | None = None
    avg_pbr: float | None = None
    avg_dividend_yield: float | None = None

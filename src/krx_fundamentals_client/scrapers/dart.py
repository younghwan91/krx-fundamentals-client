"""DART(전자공시) OpenAPI 스크레이퍼.

DART OpenAPI 로 기업개황·재무제표·발행주식수·배당·최대주주·임원 정보를 받아
Pydantic 모델로 돌려준다. 종목코드(ticker)는 corpCode.xml 매핑으로 DART
고유번호(corp_code)로 바꿔 호출한다.

HTTP 오류와 000 이 아닌 응답 status 는 경고 로그를 남기고 빈 값(``None``·``[]``)으로
돌려준다. 단 일한도 소진(status 020)은 :class:`DartQuotaExceededError` 로 올려
"데이터 없음"과 구분한다.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import warnings
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import httpx

from krx_fundamentals_client.config import DART_BASE_URL, DART_HTTP, DART_LIMITS, HttpConfig
from krx_fundamentals_client.models.schemas import (
    Company,
    Dividend,
    Executive,
    FinancialStatement,
    Market,
    ReportType,
    Shareholder,
    SharesOutstanding,
)
from krx_fundamentals_client.scrapers.base import (
    BaseScraper,
    describe_http_error,
    parse_float,
    parse_int,
)

logger = logging.getLogger(__name__)

#: DART 응답 status. 일한도 소진 시 이 값이 온다.
QUOTA_EXHAUSTED_STATUS = "020"
#: ``hyslrSttus`` 가 목록 끝에 붙이는 합계 행의 이름(공백 제거 후).
_SHAREHOLDER_TOTAL_NAMES = frozenset({"계", "합계", "총계"})
#: 해당 조건의 공시가 없다는 DART status. 실패가 아니라 정상적인 "없음"이다.
NO_FILING_STATUS = "013"
#: ``on_status`` 로 알리는 이 라이브러리 고유 status — 재시도 뒤에도 요청이 실패했다.
#: DART 숫자 코드와 겹치지 않게 영문으로 둔다.
TRANSPORT_FAILURE_STATUS = "transport"
#: ``on_status`` 로 알리는 이 라이브러리 고유 status — 응답 본문이 JSON 객체가 아니다
#: (점검·방화벽 HTML 등).
INVALID_JSON_STATUS = "invalid_json"

#: corpCode 매핑을 다시 받는 주기. 값의 출처는 ``config.DART_LIMITS`` 다.
CORP_MAP_TTL: timedelta = DART_LIMITS.corp_map_ttl
#: corpCode 다운로드가 실패한 뒤 다시 시도하기까지의 간격.
#: 종목마다 수 MB ZIP 을 다시 받지 않게 한다. 값의 출처는 ``config.DART_LIMITS`` 다.
CORP_MAP_RETRY_AFTER: timedelta = DART_LIMITS.corp_map_retry_after


#: 국내 단축코드: 숫자로 시작하는 6자리(ETF 등은 영문 대문자 포함, 예: 0126Z0).
TICKER_PATTERN = re.compile(r"\d[0-9A-Z]{5}")


class DartQuotaExceededError(Exception):
    """DART API 키가 일한도(status 020)를 소진했을 때 올리는 예외.

    호출부(예: 여러 키를 순환하는 상위 오케스트레이터)가 "해당 조건에
    데이터가 없었다"(그 외 실패 status, 조용히 빈 값 반환)와 "한도 초과로
    못 가져왔다"를 구분할 수 있도록 별도 예외로 알린다 — 둘 다 빈 값으로
    뭉개면 재무제표 수집 파이프라인에 조용한 결측이 생긴다.

    Attributes:
        partial: 한도가 떨어지기 전까지 받은 결과. ``fetch_financials_batch`` 는
            ``{종목코드: FinancialStatement | None}``, 동기 헬퍼(``get_financials``·
            ``get_dividends``)는 받은 연도의 모델 리스트. 받은 것이 없거나 단건
            메서드에서 났으면 None.
    """

    partial: Any = None


REPORT_CODE: dict[ReportType, str] = {
    ReportType.ANNUAL: "11011",
    ReportType.HALF: "11012",
    ReportType.Q1: "11013",
    ReportType.Q3: "11014",
}

CORP_CLS_TO_MARKET: dict[str, Market] = {
    "Y": Market.KOSPI,
    "K": Market.KOSDAQ,
    "N": Market.KONEX,
}

# 재무제표 계정명 → 필드명 매핑
ACCOUNT_MAP: dict[str, str] = {
    "매출액": "revenue",
    "수익(매출액)": "revenue",
    "영업수익": "revenue",
    "영업이익": "operating_income",
    "영업이익(손실)": "operating_income",
    "당기순이익": "net_income",
    "당기순이익(손실)": "net_income",
    "분기순이익": "net_income",
    "분기순이익(손실)": "net_income",
    "반기순이익": "net_income",
    "반기순이익(손실)": "net_income",
    "자산총계": "total_assets",
    "부채총계": "total_liabilities",
    "자본총계": "total_equity",
}

#: stockTotqySttus 조회 시 시도할 보고서 순서 — 사업보고서가 제일 완전하지만
#: 상장폐지 직전 사업연도엔 없는 경우가 많아 분기·반기까지 순서대로 폴백한다.
SHARES_REPORT_FALLBACK: tuple[ReportType, ...] = (
    ReportType.ANNUAL, ReportType.Q3, ReportType.HALF, ReportType.Q1,
)

#: fnlttMultiAcnt 1회 호출당 종목 상한 — 초과 시 status=021
#: ("조회 가능한 회사 개수 초과")를 돌려준다. 값의 출처는 ``config.DART_LIMITS`` 다.
MULTI_BATCH_SIZE: int = DART_LIMITS.multi_batch_size


#: 전년동기 절대값(frmtrm_amount)과 YoY(%)를 함께 채우는 손익계산서 항목.
#: 자산총계 등 대차대조표 항목은 "전기" 의미가 달라 대상에서 제외한다.
YOY_FIELDS: tuple[str, ...] = ("revenue", "operating_income", "net_income")


def _report_params(corp_code: str, year: int, report_type: ReportType) -> dict[str, str]:
    """정기보고서 엔드포인트가 공통으로 받는 쿼리 파라미터를 만든다.

    Args:
        corp_code: DART 고유번호.
        year: 사업연도.
        report_type: 보고서 종류. :data:`REPORT_CODE` 로 ``reprt_code`` 를 정한다.

    Returns:
        ``corp_code``·``bsns_year``·``reprt_code`` 를 담은 딕셔너리(``crtfc_key`` 제외).
    """
    return {"corp_code": corp_code, "bsns_year": str(year), "reprt_code": REPORT_CODE[report_type]}


def _calc_yoy(current: float | None, prior: float | None) -> float | None:
    """전년동기 대비 증감률(%)을 계산한다.

    Args:
        current: 당기 값.
        prior: 전년동기 값.

    Returns:
        ``(current - prior) / |prior| * 100``. 둘 중 하나가 없거나 전년동기가
        0 이면 None.
    """
    if current is None or prior is None or prior == 0:
        return None
    return (current - prior) / abs(prior) * 100


def _account_field(row: dict[str, Any]) -> str | None:
    """행의 계정명을 :data:`ACCOUNT_MAP` 의 필드명으로 바꾼다. 매핑에 없으면 None."""
    return ACCOUNT_MAP.get((row.get("account_nm") or "").strip())


def _select_statement_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """한 종목분 행에서 연결(CFS)·개별(OFS) 중 한 벌만 고른다.

    계정마다 따로 고르면 연결에 없는 계정이 개별 값으로 채워져, 연결 영업이익과
    개별 매출이 한 재무제표에 섞인다. 그래서 한 벌을 통째로 고른다.

    Args:
        rows: 한 종목의 응답 행 목록.

    Returns:
        :data:`ACCOUNT_MAP` 에 있는 계정의 행. 연결 행에 값이 하나라도 있으면 연결만,
        없으면 개별만 담는다.
    """
    mapped = [row for row in rows if _account_field(row)]
    consolidated = [row for row in mapped if row.get("fs_div") != "OFS"]
    if any(parse_float(row.get("thstrm_amount")) is not None for row in consolidated):
        return consolidated
    return [row for row in mapped if row.get("fs_div") == "OFS"]


def _parse_financial_rows(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    """:func:`_select_statement_rows` 가 고른 행을 필드별 값으로 바꾼다.

    한 필드로 가는 계정이 둘 이상이면(``매출액`` 과 ``영업수익``) 값이 있는 첫 행을
    쓴다. :data:`YOY_FIELDS` 에 해당하는 항목은 같은 행의 ``frmtrm_amount``(전년동기)도
    함께 뽑아 ``{field}_prior`` 로 담고, 이를 바탕으로 ``{field}_yoy``(%)도 계산해 넣는다.

    Args:
        rows: 연결·개별 중 한 벌의 행 목록.

    Returns:
        필드명 → 당기 값(``thstrm_amount``) 딕셔너리. ``{field}_prior``·``{field}_yoy``
        키도 담는다. ``_yoy`` 키는 늘 있고, 계산할 수 없으면 값이 None 이다.
    """
    values: dict[str, float | None] = {}
    for row in rows:
        field = _account_field(row)
        if not field:
            continue
        amount = parse_float(row.get("thstrm_amount"))
        if field in values and (values[field] is not None or amount is None):
            continue
        values[field] = amount
        if field in YOY_FIELDS:
            values[f"{field}_prior"] = parse_float(row.get("frmtrm_amount"))
    for field in YOY_FIELDS:
        values[f"{field}_yoy"] = _calc_yoy(values.get(field), values.get(f"{field}_prior"))
    return values


def _build_financial_statement(
    ticker: str, year: int, report_type: ReportType, rows: list[dict[str, Any]],
) -> FinancialStatement:
    """한 종목분 응답 행을 :class:`FinancialStatement`로 조립한다.

    Args:
        ticker: 종목코드(6자리).
        year: 사업연도.
        report_type: 보고서 종류.
        rows: fnlttSinglAcnt/fnlttMultiAcnt 응답의 한 종목분 ``list`` 행.

    Returns:
        조립한 재무제표. 찾지 못한 계정은 None 이고, 통화는 쓴 행의 ``currency``
        (없으면 ``"KRW"``)다.
    """
    selected = _select_statement_rows(rows)
    values = _parse_financial_rows(selected)
    currencies = ((row.get("currency") or "").strip().upper() for row in selected)
    return FinancialStatement(
        ticker=ticker,
        year=year,
        report_type=report_type,
        currency=next((c for c in currencies if c), "KRW"),
        revenue=values.get("revenue"),
        operating_income=values.get("operating_income"),
        net_income=values.get("net_income"),
        total_assets=values.get("total_assets"),
        total_liabilities=values.get("total_liabilities"),
        total_equity=values.get("total_equity"),
        revenue_prior=values.get("revenue_prior"),
        operating_income_prior=values.get("operating_income_prior"),
        net_income_prior=values.get("net_income_prior"),
        revenue_yoy=values.get("revenue_yoy"),
        operating_income_yoy=values.get("operating_income_yoy"),
        net_income_yoy=values.get("net_income_yoy"),
    )


def _squash(text: str | None) -> str:
    """공백류를 모두 지운다. DART 라벨에는 줄바꿈·전각 공백이 섞여 온다."""
    return "".join((text or "").split())


def _dividend_row_value(items: list[dict[str, Any]], se_contains: str) -> float | None:
    """alotMatter 행 중 ``se`` 가 ``se_contains`` 를 품은 행의 당기(``thstrm``) 값.

    주식종류(``stock_knd``)가 갈리는 항목(주당 현금배당금·현금배당수익률)은
    보통주 행을 우선하고, 없으면 값이 있는 첫 행을 쓴다.

    Args:
        items: alotMatter 응답의 ``list`` 행 목록.
        se_contains: 공백을 지운 ``se`` 에서 찾을 항목명 조각.

    Returns:
        당기 값. 보통주 행이 있으면 그 행의 값(파싱 실패 시 None 일 수 있다),
        없으면 값이 있는 첫 행의 값. 맞는 행이 없거나 모두 비었으면 None.
    """
    matched = [it for it in items if se_contains in _squash(it.get("se"))]
    for it in matched:
        if "보통주" in (it.get("stock_knd") or ""):
            return parse_float(it.get("thstrm"))
    for it in matched:
        v = parse_float(it.get("thstrm"))
        if v is not None:
            return v
    return None


def _parse_dividend_rows(items: list[dict[str, Any]]) -> dict[str, Any]:
    """DART ``alotMatter.json`` 행 목록을 ``Dividend`` 필드로 바꾼다.

    ``se`` 는 '주당 현금배당금(원)'·'현금배당수익률(%)'·'(연결)현금배당성향(%)'·
    '현금배당금총액(백만원)' 처럼 온다. '주당액면가액(원)'·'주당 주식배당(주)' 와
    섞이지 않도록 항목명을 정확히 고른다. 배당성향은 연결을 우선, 없으면 별도.

    Args:
        items: alotMatter 응답의 ``list`` 행 목록.

    Returns:
        ``dividend_per_share``·``dividend_yield``·``payout_ratio``·
        ``total_dividends``(각각 못 찾으면 None)와 ``stlm_dt``(값이 있는 첫 행의
        결산기준일, 없으면 빈 문자열)를 담은 딕셔너리.
    """
    payout = _dividend_row_value(items, "(연결)현금배당성향")
    if payout is None:
        payout = _dividend_row_value(items, "현금배당성향")
    stlm_dt = next((it.get("stlm_dt") or "" for it in items if it.get("stlm_dt")), "")
    return {
        "dividend_per_share": _dividend_row_value(items, "주당현금배당금"),
        "dividend_yield": _dividend_row_value(items, "현금배당수익률"),
        "payout_ratio": payout,
        "total_dividends": _dividend_row_value(items, "현금배당금총액"),
        "stlm_dt": stlm_dt,
    }


def _is_registered_executive(label: str | None) -> bool:
    """exctvSttus ``rgist_exctv_at`` 이 등기임원을 뜻하는지 본다.

    회사에 따라 ``등기임원`` 대신 ``사내이사``·``사외이사``·``감사`` 처럼 직책을 적는다.
    모두 등기해야 하는 자리라 ``미등기``·``비등기`` 와 빈 값·``-`` 만 아니라고 본다.
    """
    text = _squash(label)
    return text not in ("", "-") and not text.startswith(("미등기", "비등기"))


#: stockTotqySttus ``se`` 가 이 말을 담으면(공백 제거 뒤) 보통주 후보가 아니다 — 먼저 본다.
#: ``합계`` 는 우선주가 섞여 시가총액 분모로 못 쓰고,
#: ``의결권없`` 은 ``의결권 없는 주식(우선주)`` 꼴이다.
_SHARES_LABEL_EXCLUDE = ("합계", "비고", "우선", "종류", "기타", "의결권없")
#: 공백을 지운 ``se`` 가 이 말을 담으면 보통주 행이다. 실측 라벨(2026-11-02 표본, 회사가 쓴 그대로):
#: ``보통주`` · ``보통주식`` · ``의결권이 있는\n주식(보통주)`` · ``의결권 있는 주식\n(보통주)`` ·
#: ``의결권 있는 보통주`` · ``의결권있는 주식`` · ``의결권이 있는 주식``(토 ``이`` 는 지우고 본다).
_SHARES_LABEL_COMMON = ("보통주", "의결권있는주식")


class _SharesRow(NamedTuple):
    """``_parse_shares_outstanding`` 이 고른 보통주 행. 튜플처럼 풀어 쓸 수 있다.

    Attributes:
        shares: 발행주식총수(``istc_totqy``). 0 보다 크다.
        stlm_dt: 기준일(``stlm_dt``, 앞뒤 공백 제거).
        rcept_no: 공시 접수번호(``rcept_no``, 앞뒤 공백 제거). 앞 8자리가 접수일이다.
    """

    shares: int
    stlm_dt: str
    rcept_no: str


def _parse_shares_outstanding(
    rows: list[dict[str, Any]], context: str = "",
) -> _SharesRow | None:
    """stockTotqySttus 응답의 ``list``에서 보통주 발행주식총수 행을 찾는다.

    ``se``(구분) 표기가 회사마다 다르다 — ``se == "보통주"`` 만 받던 때는
    나머지 표기가 전부 "자료 없음"이 됐다(009150 2021
    ``의결권이 있는\\n주식(보통주)``, 034730 ``의결권있는 주식``).
    공백과 ``의결권이`` 의 토 ``이`` 를 지우고 :data:`_SHARES_LABEL_EXCLUDE` 를
    먼저 빼고 :data:`_SHARES_LABEL_COMMON` 을 찾는다.

    **추측하지 않는다.** 후보가 둘 이상이거나 어느 쪽도 아닌 라벨이 있으면 값을
    버리고 경고한다 — 틀린 값보다 없는 값이 낫다. 호출부
    (``fetch_shares_outstanding``)는 다음 보고서로 넘어간다.

    ``se == "합계"``는 우선주가 섞여 있어 시가총액 분모로 못 쓴다. 쓰는 값은
    ``istc_totqy``(발행주식총수)다. 유통주식수(``distb_stock_co``)는 자기주식을
    뺀 값이라 시총을 과소계상하므로 쓰지 않는다.

    Args:
        rows: stockTotqySttus 응답의 ``list`` 행 목록.
        context: 경고 로그에 붙일 호출 맥락. 비면 ``"shares_outstanding"`` 을 쓴다.

    Returns:
        ``_SharesRow(istc_totqy, stlm_dt, rcept_no)``(문자열은 앞뒤 공백 제거).
        보통주 행이 없거나, 후보가 둘 이상이거나, 모르는 라벨이 있거나,
        ``istc_totqy`` 가 0 이하·파싱 불가면 None.
    """
    candidates: list[dict[str, Any]] = []
    unknown: list[str] = []
    for row in rows:
        label = _squash(row.get("se")).replace("의결권이", "의결권")
        if any(word in label for word in _SHARES_LABEL_EXCLUDE):
            continue
        if any(word in label for word in _SHARES_LABEL_COMMON):
            candidates.append(row)
        else:
            unknown.append(label)
    if unknown or len(candidates) >= 2:
        logger.warning(
            "[dart] %s 라벨을 가릴 수 없어 값을 버린다 — 후보 %s, 모르는 라벨 %s",
            context or "shares_outstanding", [c.get("se") for c in candidates], unknown,
        )
        return None
    if not candidates:
        return None
    row = candidates[0]
    istc_totqy = parse_int(row.get("istc_totqy"), default=0)
    if istc_totqy <= 0:
        return None
    return _SharesRow(
        shares=istc_totqy,
        stlm_dt=(row.get("stlm_dt") or "").strip(),
        rcept_no=(row.get("rcept_no") or "").strip(),
    )


def _error_payload(resp: httpx.Response) -> dict[str, Any]:
    """corpCode.xml 이 ZIP 대신 준 오류 본문(JSON 또는 XML)에서 status·message 를 읽는다.

    Args:
        resp: ZIP 으로 열리지 않은 응답.

    Returns:
        ``status``·``message`` 를 담은 딕셔너리. 둘 다 아닌 본문(점검 HTML 등)이면 빈 딕셔너리.
    """
    try:
        data = resp.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        return data
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError:
        return {}
    status = (root.findtext("status") or "").strip()
    return {"status": status, "message": (root.findtext("message") or "").strip()} if status else {}


def _parse_corp_zip(content: bytes) -> dict[str, str]:
    """corpCode.xml ZIP 을 읽어 ``{종목코드: 고유번호}`` 매핑을 만든다.

    XML 이 수십 MB 라 트리 전체를 만들지 않고 ``<list>`` 원소를 하나씩 읽고 버린다.
    CPU 를 오래 쓰므로 :meth:`DartScraper.load_corp_codes` 가 스레드에서 부른다.

    Args:
        content: DART 가 준 ZIP 바이트.

    Returns:
        종목코드 → DART 고유번호. 종목코드나 고유번호가 빈(비상장) 회사는 빠지고,
        앞뒤 공백은 지운다.

    Raises:
        zipfile.BadZipFile: ZIP 이 아닐 때(오류 시 DART 는 JSON 을 준다).
        xml.etree.ElementTree.ParseError: XML 이 깨졌을 때.
    """
    mapping: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(content)) as zf, zf.open(zf.namelist()[0]) as fh:
        root: ET.Element | None = None
        for event, el in ET.iterparse(fh, events=("start", "end")):
            if root is None:
                root = el  # 첫 start 가 <result>
            if event != "end" or el.tag != "list":
                continue
            stock_code = (el.findtext("stock_code") or "").strip()
            corp_code = (el.findtext("corp_code") or "").strip()
            if stock_code and corp_code:
                mapping[stock_code] = corp_code
            root.clear()  # 읽은 <list> 를 루트에서 떼어 빈 원소도 쌓이지 않게
    return mapping


class DartScraper(BaseScraper):
    """DART OpenAPI 클라이언트.

    종목코드를 DART 고유번호(corp_code)로 바꾸는 매핑을 처음 필요할 때 받아
    인스턴스에 캐시하고(:data:`CORP_MAP_TTL` 마다 갱신), 각 ``fetch_*`` 메서드가
    엔드포인트 하나씩을 Pydantic 모델로 돌려준다. 실패는 경고 로그와 빈 값으로,
    일한도 소진만 :class:`DartQuotaExceededError` 로 알린다.

    Attributes:
        source: 스크레이퍼 식별자(``"dart"``).
        base_url: DART OpenAPI 기본 URL(``config.DART_BASE_URL``).
        min_delay: 요청 사이 최소 대기(초, ``config.DART_HTTP``).
        max_delay: 요청 사이 최대 대기(초, ``config.DART_HTTP``).
        api_key: DART API 인증키. 비어 있으면 모든 조회가 빈 값을 돌려준다.
    """

    source: str = "dart"
    base_url: str = DART_BASE_URL
    min_delay: float = DART_HTTP.min_delay
    max_delay: float = DART_HTTP.max_delay
    timeout: float = DART_HTTP.timeout
    max_retries: int = DART_HTTP.max_retries

    def __init__(self, api_key: str, *, http: HttpConfig | None = None) -> None:
        """스크레이퍼를 만든다. 네트워크 호출은 하지 않는다.

        Args:
            api_key: DART API 인증키(``crtfc_key``). 라이브러리는 환경변수를 읽지
                않으므로 호출자가 넘긴다.
            http: 이 인스턴스에만 쓸 속도·타임아웃·재시도 설정. None 이면 클래스
                기본값(``config.DART_HTTP``)을 쓴다.
        """
        super().__init__(http=http)
        self.api_key = api_key
        self._corp_map: dict[str, str] = {}
        self._corp_map_loaded_at: datetime | None = None
        self._corp_map_attempted_at: datetime | None = None
        #: 그 시도에 쓴 키. 호출자가 키를 바꾸면 재시도 간격을 기다리지 않는다.
        self._corp_map_attempted_key: str = api_key
        #: 마지막 corpCode 다운로드가 실패한 까닭(``on_status`` 와 같은 status). 성공하면 None.
        self._corp_map_failure: str | None = None
        self._corp_map_lock = asyncio.Lock()
        self._corp_download_lock = asyncio.Lock()
        #: 매핑을 받다 한도가 떨어진 ``(키, 시각)``. 기다리던 조회가 다시 묻지 않게 한다.
        self._corp_map_quota: tuple[str, datetime] | None = None

    # ------------------------------------------------------------------
    # API key check
    # ------------------------------------------------------------------

    def _check_api_key(self) -> bool:
        """API 키가 설정됐는지 확인한다. 없으면 경고 로그를 남긴다.

        Returns:
            키가 비어 있지 않으면 True, 아니면 False.
        """
        if not self.api_key:
            logger.warning("[dart] DART API key is not configured")
            return False
        return True

    # ------------------------------------------------------------------
    # DART 응답 검증
    # ------------------------------------------------------------------

    @staticmethod
    def _check_response(
        data: dict[str, Any],
        context: str = "",
        on_status: Callable[[str, str], None] | None = None,
    ) -> bool:
        """DART API 응답의 status를 확인한다.

        일한도 소진(020)은 False 대신 DartQuotaExceededError 를 던진다 —
        호출부가 여러 키를 순환할 때 "그냥 데이터 없음"과 구분해야 한다.

        ``on_status``가 주어지면 000이 아닌 모든 status에 대해
        ``on_status(status, context)``를 호출한다 — "013(공시 없음, 정상)"과
        "010/800/900(진짜 실패)"을 구분해야 하는 호출부가, 반환 타입을 바꾸지
        않고도 status를 직접 받아볼 수 있게 한다. 콜백은 020 예외보다 먼저 불린다.

        Args:
            data: DART JSON 응답 본문.
            context: 로그·예외 메시지에 붙일 호출 맥락(예: ``"company(005930)"``).
            on_status: 000이 아닌 status 를 받을 콜백 ``(status, context)``.

        Returns:
            정상(000)이면 True. 그 밖의 status 는 경고 로그를 남기고 False. status 가
            없거나 비었으면 :data:`INVALID_JSON_STATUS` 로 본다.

        Raises:
            DartQuotaExceededError: status 가 020(일한도 소진)일 때.
        """
        status = data.get("status") or INVALID_JSON_STATUS  # status 없는 JSON 은 DART 응답이 아니다
        if status == "000":
            return True
        if on_status is not None:
            on_status(status, context)
        if status == QUOTA_EXHAUSTED_STATUS:
            suffix = f", {context}" if context else ""
            raise DartQuotaExceededError(f"DART API key exhausted daily quota (status=020{suffix})")
        msg = data.get("message", "unknown error")
        logger.warning("[dart] %s — status=%s, message=%s", context, status, msg)
        return False

    # ------------------------------------------------------------------
    # 1. Corp Code Mapping (고유번호 매핑)
    # ------------------------------------------------------------------

    async def load_corp_codes(self) -> dict[str, str]:
        """corpCode.xml ZIP을 다운로드하여 {stock_code: corp_code} 매핑을 반환한다.

        캐시가 있고 :data:`CORP_MAP_TTL` 이 지나지 않았으면 다시 받지 않는다.
        받는 데 성공하면 캐시와 받은 시각을 갱신한다. 동시에 불러도 성공하면 한 번만 받는다.

        Returns:
            종목코드 → DART 고유번호 매핑. API 키가 없으면 빈 딕셔너리. 다운로드나
            파싱이 실패하면 기존 캐시(없으면 빈 딕셔너리)를 그대로 돌려준다.

        Raises:
            DartQuotaExceededError: ZIP 대신 온 오류 응답(JSON·XML)의 status 가 020일 때.
        """
        if not self._check_api_key():
            return {}

        async with self._corp_download_lock:
            return await self._download_corp_codes()

    async def _download_corp_codes(self) -> dict[str, str]:
        """:meth:`load_corp_codes` 의 본체. ``_corp_download_lock`` 을 쥐고 부른다."""
        # 캐시가 유효하면 재사용
        if (
            self._corp_map
            and self._corp_map_loaded_at
            and datetime.now() - self._corp_map_loaded_at < CORP_MAP_TTL
        ):
            return self._corp_map

        url = f"{self.base_url}/corpCode.xml"
        try:
            resp = await self.fetch(url, params={"crtfc_key": self.api_key})
        except Exception as e:
            logger.warning("[dart] Failed to download corp code ZIP: %s", describe_http_error(e))
            self._corp_map_failure = TRANSPORT_FAILURE_STATUS
            return self._corp_map

        try:
            # 파싱은 수십 MB XML 을 도는 CPU 작업 — 이벤트 루프를 막지 않게 스레드에서
            mapping = await asyncio.to_thread(_parse_corp_zip, resp.content)
        except zipfile.BadZipFile:
            # 틀린 키·일한도 소진 등 오류 시 ZIP 대신 status 가 든 JSON 이나 XML 이 온다.
            data = _error_payload(resp)
            self._corp_map_failure = data.get("status") or INVALID_JSON_STATUS
            self._check_response(data, "corp_codes")
            logger.error("[dart] corp code download returned non-ZIP payload: %s", data)
            return self._corp_map
        except Exception:
            logger.exception("[dart] Failed to parse corp code XML")
            self._corp_map_failure = INVALID_JSON_STATUS
            return self._corp_map

        self._corp_map = mapping
        self._corp_map_failure = None
        self._corp_map_loaded_at = datetime.now()
        logger.info("[dart] Loaded %d corp code mappings", len(mapping))
        return self._corp_map

    def get_corp_map(self) -> dict[str, str]:
        """현재 캐시된 corp_code 매핑을 반환한다. 네트워크 호출은 하지 않는다.

        Deprecated:
            이 레포와 유일한 소비자 어디에서도 쓰지 않는다. 다음 릴리스에서
            제거한다. 매핑이 필요하면 :meth:`load_corp_codes` 의 반환값을 쓴다.

        Returns:
            종목코드 → DART 고유번호 매핑. 아직 받지 않았으면 빈 딕셔너리.
        """
        warnings.warn(
            "DartScraper.get_corp_map is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        return self._corp_map

    def _corp_map_due(self, now: datetime) -> bool:
        """corp_code 매핑을 (다시) 받아야 하는지 판단한다.

        비었거나 ``CORP_MAP_TTL`` 이 지났을 때 받는다. 호출자가 직접 채운 매핑
        (``_corp_map`` 만 있고 받은 시각이 없음)은 그대로 쓴다. 실패한 직후
        ``CORP_MAP_RETRY_AFTER`` 동안은 같은 키로 다시 받지 않는다.

        Args:
            now: 판단 기준 시각.

        Returns:
            매핑을 (다시) 받아야 하면 True.
        """
        if self._corp_map and (
            self._corp_map_loaded_at is None or now - self._corp_map_loaded_at < CORP_MAP_TTL
        ):
            return False
        attempted = self._corp_map_attempted_at
        if self._corp_map_attempted_key != self.api_key:
            return True
        return attempted is None or now - attempted >= CORP_MAP_RETRY_AFTER

    async def _get_corp_code(self, ticker: str) -> str | None:
        """티커에 대응하는 DART 고유번호를 반환한다.

        매핑은 처음 한 번 받고 하루마다 갱신한다. 동시에 불려도 한 번만 받는다.

        Args:
            ticker: 종목코드(6자리).

        Returns:
            DART 고유번호(8자리). 매핑에 없거나 매핑을 받지 못했으면 None.

        Raises:
            DartQuotaExceededError: 매핑을 받다가 일한도 소진 응답을 받았을 때.
        """
        async with self._corp_map_lock:
            now = datetime.now()
            if self._corp_map_due(now):
                self._raise_if_quota_spent(now)
                try:
                    await self.load_corp_codes()
                except DartQuotaExceededError:
                    self._corp_map_quota = (self.api_key, now)
                    raise
                # 끝난 시도만 적는다 — 취소나 한도 예외 뒤에 5분 동안 "없음"만 돌려주지 않게
                self._corp_map_attempted_at = now
                self._corp_map_attempted_key = self.api_key
        code = self._corp_map.get(ticker)
        if not code:
            # 코드 꼴인데 없는 것(ETF 등)은 흔하다. 종목명·숫자를 넘긴 실수만 눈에 띄게 알린다
            if isinstance(ticker, str) and TICKER_PATTERN.fullmatch(ticker):
                logger.debug("[dart] No corp_code found for ticker=%s", ticker)
            else:
                logger.warning("[dart] 6자리 종목코드 문자열이 필요합니다: %r", ticker)
        return code

    def _raise_if_quota_spent(self, now: datetime) -> None:
        """방금 같은 키로 매핑을 받다 한도가 떨어졌으면 다시 묻지 않고 같은 예외를 올린다.

        Args:
            now: 판단 기준 시각. ``CORP_MAP_RETRY_AFTER`` 가 지났으면 다시 받게 둔다.

        Raises:
            DartQuotaExceededError: 같은 키의 한도 소진을 이미 확인했을 때.
        """
        if self._corp_map_quota is None:
            return
        key, spent_at = self._corp_map_quota
        if key == self.api_key and now - spent_at < CORP_MAP_RETRY_AFTER:
            raise DartQuotaExceededError(
                f"DART API key exhausted daily quota (status={QUOTA_EXHAUSTED_STATUS}, corp_codes)"
            )

    def _report_corp_map_failure(
        self, context: str, on_status: Callable[[str, str], None] | None
    ) -> None:
        """매핑을 못 받아 종목을 찾지 못했으면 그 까닭을 알린다.

        알리지 않으면 재시도 간격 동안의 모든 조회가 "공시 없음"과 구별되지 않는다.
        매핑이 있는데 종목만 없는 경우는 실패가 아니라 부르지 않는다.
        """
        if not self._corp_map and self._corp_map_failure:
            detail = "corpCode 매핑이 없음"
            self._report_failure(self._corp_map_failure, context, detail, on_status)

    async def _require_corp_code(
        self,
        ticker: str,
        context: str = "",
        on_status: Callable[[str, str], None] | None = None,
    ) -> str | None:
        """API 키가 설정돼 있고 corp_code를 찾을 수 있을 때만 그 값을 반환한다.

        둘 중 하나라도 아니면 ``None`` — 호출부는 각자의 빈 반환값으로
        조기 반환하면 된다.

        Args:
            ticker: 종목코드(6자리).
            context: 로그와 ``on_status`` 에 넘길 호출 설명.
            on_status: 매핑을 받지 못했을 때 그 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            DART 고유번호. API 키가 없거나 매핑에 없으면 None.

        Raises:
            DartQuotaExceededError: 매핑을 받다가 일한도 소진 응답을 받았을 때.
        """
        if not self._check_api_key():
            return None
        code = await self._get_corp_code(ticker)
        if not code:
            self._report_corp_map_failure(context, on_status)
        return code

    # ------------------------------------------------------------------
    # 2. Company Info (기업개황)
    # ------------------------------------------------------------------

    async def _get_json(
        self,
        endpoint: str,
        params: dict[str, str],
        context: str,
        on_status: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any] | None:
        """DART 엔드포인트를 불러 JSON 객체를 돌려준다. 실패를 "공시 없음"과 섞지 않는다.

        재시도 뒤에도 요청이 실패하면 :data:`TRANSPORT_FAILURE_STATUS`, 본문이 JSON
        객체가 아니면 :data:`INVALID_JSON_STATUS` 를 ``on_status`` 로 알리고 경고 로그를
        남긴다. 로그에는 URL(API 키)을 넣지 않는다.

        Args:
            endpoint: ``base_url`` 뒤에 붙일 경로 (예: ``"company.json"``).
            params: ``crtfc_key`` 를 뺀 쿼리 파라미터.
            context: 로그와 ``on_status`` 에 넘길 호출 설명.
            on_status: 실패 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            응답 JSON 객체. 요청이 실패하거나 본문이 JSON 객체가 아니면 None.
            DART status 검사는 하지 않는다(:meth:`_check_response` 의 몫).
        """
        try:
            resp = await self.fetch(
                f"{self.base_url}/{endpoint}", params={"crtfc_key": self.api_key, **params}
            )
        except Exception as e:
            self._report_failure(
                TRANSPORT_FAILURE_STATUS, context, describe_http_error(e), on_status
            )
            return None
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self._report_failure(
                INVALID_JSON_STATUS, context, f"HTTP {resp.status_code}", on_status
            )
            return None
        return data

    @staticmethod
    def _report_failure(
        status: str,
        context: str,
        detail: str,
        on_status: Callable[[str, str], None] | None,
    ) -> None:
        """요청 실패를 경고 로그와 ``on_status`` 콜백으로 알린다.

        Args:
            status: :data:`TRANSPORT_FAILURE_STATUS`·:data:`INVALID_JSON_STATUS`, 또는
                corpCode 다운로드가 받은 DART status.
            context: 호출 설명.
            detail: URL 이 없는 오류 요약 (예: ``"HTTP 500"``).
            on_status: 있으면 ``(status, context)`` 로 부른다.
        """
        logger.warning("[dart] %s — %s: %s", context, status, detail)
        if on_status is not None:
            on_status(status, context)

    async def _fetch_report(
        self,
        endpoint: str,
        context: str,
        ticker: str,
        year: int,
        report_type: ReportType = ReportType.ANNUAL,
        on_status: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any] | None:
        """한 종목의 정기보고서 엔드포인트를 불러 정상(status 000) 응답만 돌려준다.

        종목코드를 고유번호로 바꾸고, 요청하고, status 를 확인하는 세 단계를 묶는다.
        요청 실패와 000이 아닌 status 를 구분해야 하는 호출부는 쓰지 않는다.

        Args:
            endpoint: ``base_url`` 뒤에 붙일 경로 (예: ``"alotMatter.json"``).
            context: 로그와 ``on_status`` 에 넘길 호출 설명.
            ticker: 종목코드(6자리).
            year: 사업연도.
            report_type: 보고서 종류. 기본은 사업보고서.
            on_status: 000이 아닌 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            응답 JSON 객체. API 키가 없거나, corp_code 를 못 찾거나, 요청이 실패하거나,
            status 가 000이 아니면 None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        corp_code = await self._require_corp_code(ticker, context, on_status)
        if not corp_code:
            return None
        params = _report_params(corp_code, year, report_type)
        data = await self._get_json(endpoint, params, context, on_status)
        if data is None or not self._check_response(data, context, on_status=on_status):
            return None
        return data

    async def fetch_company(self, ticker: str) -> Company | None:
        """``company.json`` 으로 기업개황을 가져온다.

        결산월(``acc_mt``)이 숫자가 아니면 12월로 둔다. 시장 구분은
        :data:`CORP_CLS_TO_MARKET` 에 없으면(기타법인 등) None 이다.

        Args:
            ticker: 종목코드(6자리).

        Returns:
            기업개황. API 키가 없거나, corp_code 를 못 찾거나, HTTP 요청이
            실패하거나, 응답 status 가 000이 아니면 None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        context = f"company({ticker})"
        corp_code = await self._require_corp_code(ticker, context)
        if not corp_code:
            return None

        data = await self._get_json("company.json", {"corp_code": corp_code}, context)
        if data is None or not self._check_response(data, context):
            return None

        corp_cls = data.get("corp_cls", "")
        acc_mt = data.get("acc_mt", "12")
        try:
            fiscal_month = int(acc_mt)
        except (ValueError, TypeError):
            fiscal_month = 12

        return Company(
            ticker=ticker,
            corp_code=corp_code,
            name=data.get("corp_name") or "",
            name_en=data.get("corp_name_eng") or "",
            market=CORP_CLS_TO_MARKET.get(corp_cls),
            industry=data.get("induty_code") or "",
            ceo=data.get("ceo_nm") or "",
            address=data.get("adres") or "",
            website=data.get("hm_url") or "",
            ir_url=data.get("ir_url") or "",
            established_date=data.get("est_dt") or "",
            fiscal_month=fiscal_month,
        )

    # ------------------------------------------------------------------
    # 3. Financial Statements (재무제표)
    # ------------------------------------------------------------------

    async def fetch_financials(
        self,
        ticker: str,
        year: int,
        report_type: ReportType = ReportType.ANNUAL,
        on_status: Callable[[str, str], None] | None = None,
    ) -> FinancialStatement | None:
        """``fnlttSinglAcnt`` 로 한 종목의 주요 재무제표 계정을 가져온다.

        연결(CFS)을 개별(OFS)보다 우선하고, 손익 항목은 전년동기 값과 YoY(%)도
        채운다(:func:`_parse_financial_rows`).

        Args:
            ticker: 종목코드(6자리).
            year: 사업연도.
            report_type: 보고서 종류. 기본은 사업보고서.
            on_status: 000이 아닌 응답 status 를 ``(status, context)`` 로 받을 콜백.
                013(공시 없음)과 진짜 실패를 구분할 때 쓴다.

        Returns:
            재무제표. 응답에 매핑된 계정이 없으면 값이 모두 None 인 객체.
            API 키가 없거나, corp_code 를 못 찾거나, HTTP 요청이 실패하거나,
            응답 status 가 000이 아니면(공시 없음 포함) None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        context = f"financials({ticker},{year},{report_type})"
        data = await self._fetch_report(
            "fnlttSinglAcnt.json", context, ticker, year, report_type, on_status
        )
        if data is None:
            return None

        return _build_financial_statement(ticker, year, report_type, (data.get("list") or []))

    async def fetch_financials_batch(
        self,
        tickers: list[str],
        year: int,
        report_type: ReportType = ReportType.ANNUAL,
        on_status: Callable[[str, str], None] | None = None,
    ) -> dict[str, FinancialStatement | None]:
        """여러 종목의 재무제표를 ``fnlttMultiAcnt`` 배치 호출로 한 번에 가져온다.

        DART 문서상 호출당 최대 :data:`MULTI_BATCH_SIZE` 종목까지 comma-join 해
        보낼 수 있다 — 종목별로 ``fnlttSinglAcnt``를 반복 호출하는 대신, 전체
        상장 종목을 이 배치로 훑으면 호출 수가 크게 준다 (예: 2,600여 종목 ×
        분기 4개 ≈ 10,400회 → 배치 27개 × 4 ≈ 108회). ``tickers``가
        ``MULTI_BATCH_SIZE``를 넘으면 내부에서 자동으로 나눠 호출한다. 중복과 corp_code 가
        없는 종목은 나누기 전에 빼므로 호출 수를 늘리지 않는다.

        결과에 없는 종목(해당 분기 공시가 없거나 corp_code를 못 찾은 경우)은
        ``None``으로 채워 넣는다 — 호출자가 KeyError 없이 순회할 수 있다.

        ``on_status``가 주어지면 청크(최대 :data:`MULTI_BATCH_SIZE`종목)별 호출의
        DART status가 000이 아닐 때마다 호출된다 — "013(공시 없음)"과 실제 실패
        status를 호출부가 직접 구분할 수 있게 한다.

        Args:
            tickers: 종목코드 목록. 길이 제한은 없다.
            year: 사업연도.
            report_type: 보고서 종류. 기본은 사업보고서.
            on_status: 청크별 000이 아닌 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            ``tickers`` 의 모든 종목을 키로 갖는 딕셔너리. 값은 재무제표이고,
            API 키가 없거나, corp_code 를 못 찾거나, 공시가 없거나, 그 청크의
            요청·응답이 실패한 종목은 None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
                앞선 청크까지 받은 결과는 예외의 ``partial`` 에 담긴다.
            TypeError: ``tickers`` 가 목록이 아니라 문자열 하나일 때.
        """
        if isinstance(tickers, str):
            raise TypeError(f"종목코드 목록을 주세요(예: ['005930']): {tickers!r}")
        result: dict[str, FinancialStatement | None] = dict.fromkeys(tickers, None)
        if not self._check_api_key():
            return result

        reprt_code = REPORT_CODE[report_type]
        context = f"financials_batch({year},{report_type})"

        try:
            # 나누기 전에 바꾼다 — 매핑에 없는 종목(ETF 등)과 중복이 호출 자리를 쓰지 않게
            mapped: list[tuple[str, str]] = []
            for ticker in result:
                corp_code = await self._get_corp_code(ticker)
                if corp_code:
                    mapped.append((corp_code, ticker))
            if not mapped:
                self._report_corp_map_failure(context, on_status)

            for i in range(0, len(mapped), MULTI_BATCH_SIZE):
                corp_to_ticker = dict(mapped[i : i + MULTI_BATCH_SIZE])
                params = {
                    "corp_code": ",".join(corp_to_ticker),
                    "bsns_year": str(year),
                    "reprt_code": reprt_code,
                }
                data = await self._get_json("fnlttMultiAcnt.json", params, context, on_status)
                if data is None or not self._check_response(data, context, on_status=on_status):
                    continue  # 이 청크만 건너뛰고 앞뒤 청크 결과는 남긴다

                by_corp: dict[str, list[dict[str, Any]]] = {}
                for item in data.get("list") or []:
                    by_corp.setdefault(item.get("corp_code", ""), []).append(item)

                for corp_code, ticker in corp_to_ticker.items():
                    rows = by_corp.get(corp_code)
                    if not rows:
                        continue
                    result[ticker] = _build_financial_statement(ticker, year, report_type, rows)
        except DartQuotaExceededError as e:
            e.partial = result  # 앞 청크에서 받은 결과는 버리지 않는다
            raise

        return result

    async def fetch_shares_outstanding(
        self,
        ticker: str,
        year: int,
        on_status: Callable[[str, str], None] | None = None,
    ) -> SharesOutstanding | None:
        """``stockTotqySttus``로 발행주식총수(보통주)를 가져온다.

        사업보고서(11011) → 3분기(11014) → 반기(11012) → 1분기(11013) 순으로
        시도해 처음 값이 잡히는 보고서에서 멈춘다 — 사업보고서가 가장
        완전하지만, 상장폐지 직전 사업연도엔 없는 경우가 많아 분기·반기까지
        훑어야 커버리지가 오른다.

        시가총액 분모로 쓸 값이라 보통주 행만 보고 우선주가 섞인 ``"합계"``는
        건너뛴다(라벨 판정은 :func:`_parse_shares_outstanding`). 반환하는 ``stlm_dt``(기준일)와
        ``knowledge_date``(``rcept_no`` 앞 8자리, 공시 접수일)는 서로 다른
        시점이다 — 그 수치가 가리키는 날과 그걸 알게 된 날을 구분해야 하는
        point-in-time 용도로 둘 다 남긴다.

        Args:
            ticker: 종목코드(6자리).
            year: 사업연도.
            on_status: 보고서별 000이 아닌 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            처음 값이 잡힌 보고서의 발행주식수. API 키가 없거나, corp_code 를 못
            찾거나, 네 보고서 모두 공시가 없거나(013) 보통주 행 판정에 실패하면 None.
            요청이 실패하거나 013 이 아닌 오류 status 면 다른 보고서로 넘어가지 않고
            바로 None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        corp_code = await self._require_corp_code(
            ticker, f"shares_outstanding({ticker},{year})", on_status
        )
        if not corp_code:
            return None

        for report_type in SHARES_REPORT_FALLBACK:
            context = f"shares_outstanding({ticker},{year},{report_type})"
            params = _report_params(corp_code, year, report_type)
            data = await self._get_json("stockTotqySttus.json", params, context, on_status)
            if data is None:
                # 요청 실패를 "이 보고서엔 없음"으로 보고 다음 보고서로 넘어가면
                # 다른 기간의 값을 정답처럼 돌려준다 — 여기서 멈춘다.
                return None
            if not self._check_response(data, context, on_status=on_status):
                if data.get("status") == NO_FILING_STATUS:
                    continue
                return None  # 점검(800)·오류(900) 등도 "이 보고서엔 없음"이 아니다

            parsed = _parse_shares_outstanding((data.get("list") or []), context)
            if parsed is None:
                continue

            shares, stlm_dt, rcept_no = parsed
            return SharesOutstanding(
                ticker=ticker,
                year=year,
                shares_outstanding=shares,
                report_type=report_type,
                stlm_dt=stlm_dt,
                knowledge_date=rcept_no[:8],
            )

        return None

    # ------------------------------------------------------------------
    # 4. Dividends (배당)
    # ------------------------------------------------------------------

    async def fetch_dividends(
        self,
        ticker: str,
        year: int,
        on_status: Callable[[str, str], None] | None = None,
    ) -> Dividend | None:
        """``alotMatter.json`` 으로 사업보고서의 배당 사항을 가져온다.

        Args:
            ticker: 종목코드(6자리).
            year: 사업연도. 사업보고서(11011)만 조회한다.
            on_status: 000이 아닌 status 를 ``(status, context)`` 로 받을 콜백.

        Returns:
            배당 정보. 응답 행에 해당 항목이 없으면 그 필드는 None 이다.
            API 키가 없거나, corp_code 를 못 찾거나, HTTP 요청이 실패하거나,
            응답 status 가 000이 아니면 None.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        # 배당에 관한 사항: alotMatter.json (alotDvdnd.json 은 존재하지 않는 URL — status 101)
        context = f"dividends({ticker},{year})"
        data = await self._fetch_report(
            "alotMatter.json", context, ticker, year, on_status=on_status
        )
        if data is None:
            return None

        items: list[dict[str, Any]] = (data.get("list") or [])
        parsed = _parse_dividend_rows(items)
        return Dividend(ticker=ticker, year=year, **parsed)

    # ------------------------------------------------------------------
    # 5. Major Shareholders (최대주주)
    # ------------------------------------------------------------------

    async def fetch_shareholders(self, ticker: str, year: int) -> list[Shareholder]:
        """``hyslrSttus.json`` 으로 사업보고서의 최대주주·특수관계인 현황을 가져온다.

        이름이 빈 행은 건너뛴다. 보유주식수·지분율을 읽지 못하면 0 으로 둔다.
        DART 는 주식 종류마다 행을 따로 주므로 한 사람이 여러 번 나올 수 있다.
        지분율을 더하기 전에 ``stock_kind`` 로 거른다.

        Args:
            ticker: 종목코드(6자리).
            year: 사업연도. 사업보고서(11011)만 조회하고 ``report_date`` 에
                연도를 넣는다.

        Returns:
            주주 목록. API 키가 없거나, corp_code 를 못 찾거나, HTTP 요청이
            실패하거나, 응답 status 가 000이 아니면 빈 리스트.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        context = f"shareholders({ticker},{year})"
        data = await self._fetch_report("hyslrSttus.json", context, ticker, year)
        if data is None:
            return []

        results: list[Shareholder] = []
        for item in data.get("list") or []:
            name = (item.get("nm") or "").strip()
            if not name or _squash(name) in _SHAREHOLDER_TOTAL_NAMES:
                continue  # 합계 행을 주주로 넣으면 지분율을 두 번 센다
            results.append(
                Shareholder(
                    ticker=ticker,
                    name=name,
                    stock_kind=(item.get("stock_knd") or "").strip(),
                    shares=parse_int(item.get("trmend_posesn_stock_co"), default=0),
                    ownership_pct=parse_float(item.get("trmend_posesn_stock_qota_rt")) or 0.0,
                    report_date=f"{year}",
                )
            )
        return results

    # ------------------------------------------------------------------
    # 6. Executives (임원)
    # ------------------------------------------------------------------

    async def fetch_executives(self, ticker: str, year: int) -> list[Executive]:
        """``exctvSttus.json`` 으로 사업보고서의 임원 현황을 가져온다.

        이름이 빈 행은 건너뛴다. 등기 여부는 ``rgist_exctv_at`` 으로 정한다
        (:func:`_is_registered_executive`).

        Args:
            ticker: 종목코드(6자리).
            year: 사업연도. 사업보고서(11011)만 조회한다.

        Returns:
            임원 목록. API 키가 없거나, corp_code 를 못 찾거나, HTTP 요청이
            실패하거나, 응답 status 가 000이 아니면 빈 리스트.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
        """
        context = f"executives({ticker},{year})"
        data = await self._fetch_report("exctvSttus.json", context, ticker, year)
        if data is None:
            return []

        results: list[Executive] = []
        for item in data.get("list") or []:
            name = (item.get("nm") or "").strip()
            if not name:
                continue
            results.append(
                Executive(
                    ticker=ticker,
                    name=name,
                    birth_year=item.get("birth_ym") or "",
                    gender=item.get("sexdstn") or "",
                    position=item.get("ofcps") or "",
                    role=item.get("chrg_job") or "",
                    tenure=item.get("hffc_pd") or "",
                    is_registered=_is_registered_executive(item.get("rgist_exctv_at")),
                )
            )
        return results

    # ------------------------------------------------------------------
    # Main scrape
    # ------------------------------------------------------------------

    async def scrape(self) -> dict[str, list[Any]]:
        """corp_code 매핑의 모든 종목에 대해 DART 데이터를 수집하여 dict로 반환한다.

        종목마다 기업개황·직전 사업연도 연간 재무제표·배당·최대주주·임원을
        차례로 호출한다(약 4천 종목 × 5회).

        Deprecated:
            서버 시절의 일괄 수집기다. 이 레포와 유일한 소비자 어디에서도 쓰지 않으며
            다음 릴리스에서 제거한다. 필요한 ``fetch_*`` 메서드를 직접 호출한다.

        Returns:
            ``companies``·``financials``·``dividends``·``shareholders``·
            ``executives`` 키에 각 모델 리스트를 담은 딕셔너리. API 키가 없거나
            매핑을 받지 못하면 모든 값이 빈 리스트.

        Raises:
            DartQuotaExceededError: 일한도 소진(status 020) 응답을 받았을 때.
                그때까지 모은 결과는 버려진다.
        """
        warnings.warn(
            "DartScraper.scrape is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        empty: dict[str, list[Any]] = {
            "companies": [], "financials": [], "dividends": [],
            "shareholders": [], "executives": [],
        }
        if not self._check_api_key():
            return empty

        await self.load_corp_codes()
        if not self._corp_map:
            logger.warning("[dart] No corp code mappings loaded, aborting scrape")
            return empty

        current_year = datetime.now().year
        tickers = list(self._corp_map.keys())
        logger.info("[dart] Starting scrape for %d tickers", len(tickers))

        companies: list[Company] = []
        financials: list[FinancialStatement] = []
        dividends: list[Dividend] = []
        shareholders: list[Shareholder] = []
        executives: list[Executive] = []

        for ticker in tickers:
            # 기업개황
            company = await self.fetch_company(ticker)
            if company:
                companies.append(company)

            # 재무제표 (직전 사업연도, 연간)
            fs = await self.fetch_financials(ticker, current_year - 1, ReportType.ANNUAL)
            if fs:
                financials.append(fs)

            # 배당
            div = await self.fetch_dividends(ticker, current_year - 1)
            if div:
                dividends.append(div)

            # 최대주주
            sh = await self.fetch_shareholders(ticker, current_year - 1)
            shareholders.extend(sh)

            # 임원
            ex = await self.fetch_executives(ticker, current_year - 1)
            executives.extend(ex)

        logger.info(
            "[dart] Scrape complete — companies=%d, financials=%d, dividends=%d, "
            "shareholders=%d, executives=%d",
            len(companies), len(financials), len(dividends),
            len(shareholders), len(executives),
        )

        return {
            "companies": companies,
            "financials": financials,
            "dividends": dividends,
            "shareholders": shareholders,
            "executives": executives,
        }

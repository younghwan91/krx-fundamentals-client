"""KrxScraper 의 CSV 파싱·경고 로그·차단 예외를 고정한다.

KRX 경로는 지금 막혀 있어 실 응답으로는 확인할 수 없다. OTP·CSV 단계를 대역으로 바꿔
파싱 결과와 로그, 요청 모양이 바뀌지 않는지 본다.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from krx_fundamentals_client import KrxBlockedError
from krx_fundamentals_client.models.schemas import Market
from krx_fundamentals_client.scrapers import krx as krx_module
from krx_fundamentals_client.scrapers.krx import KrxScraper

_KRX_LOGGER = "krx_fundamentals_client.scrapers.krx"
_QUOTES = "dbms/MDC/STAT/standard/MDCSTAT01501"
_KRX_CALLS = {
    "ratios": (lambda s, m, d=None: s.fetch_investment_ratios(m, d), [], "ratio",
               "dbms/MDC/STAT/standard/MDCSTAT03501"),
    "market-cap": (lambda s, m, d=None: s.fetch_market_cap(m, d), {}, "market-cap", _QUOTES),
    "listed-shares": (lambda s, m, d=None: s.fetch_listed_shares(m, d), {}, "listed-shares",
                      _QUOTES),
}
_RATIO_CSV = (
    '"종목코드","종목명","종가","EPS","PER","BPS","PBR","배당수익률"\n'
    '" 005930 ","삼성전자 ","70,000","5,000","14.00","50,000","1.40","2.06"\n'
    '"000660","SK하이닉스","150000","-","-","80000","1.88",""\n'
    '"123456","짧은행"\n'
)
_QUOTE_ROWS = (
    '"005930","417,000,000,000,000","5,969,782,550"\n'
    '"000660","-","-"\n'
    '"123456"\n'
)
_SECTOR_CSV = (
    '"업종명","종가","시가총액"\n'
    '" 음식료품 ","4000","30,000,000"\n'
    '"  ","1","5"\n'
    '"섬유의복","1","-"\n'
    '"짧은행"\n'
)


@pytest.fixture
def krx_env(monkeypatch, caplog):
    """CSV 를 주는 스크레이퍼, 영업일 호출 기록, (레벨, 메시지) 로그를 묶는다."""
    caplog.set_level(logging.DEBUG, logger=_KRX_LOGGER)
    day = Mock(return_value="20261218")
    monkeypatch.setattr(krx_module, "_recent_business_day", day)

    def make(csv_text: str = "") -> KrxScraper:
        scraper = KrxScraper()
        scraper._get_otp = AsyncMock(return_value="otp-token")
        scraper._download_csv = AsyncMock(return_value=csv_text)
        return scraper

    def logs() -> list[tuple[str, str]]:
        return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == _KRX_LOGGER]

    return make, day, logs


@pytest.mark.parametrize("name", _KRX_CALLS)
@pytest.mark.parametrize("trd_dd, day_calls", [(None, 1), ("", 1), ("20260703", 0)])
async def test_krx_unsupported_market_warns_and_sends_nothing(krx_env, name, trd_dd, day_calls):
    make, day, logs = krx_env
    call, empty, _, _ = _KRX_CALLS[name]
    scraper = make()

    assert await call(scraper, Market.KONEX, trd_dd) == empty
    # 라벨은 "ratios"(복수) — "No ratio data" 와 다르다
    assert logs() == [("WARNING", f"[krx] Unsupported market for {name}: konex")]
    scraper._get_otp.assert_not_awaited()
    assert day.call_count == day_calls  # 날짜 기본값은 시장 검사보다 먼저 계산된다


@pytest.mark.parametrize("name", _KRX_CALLS)
@pytest.mark.parametrize("market, mkt_id", [(Market.KOSPI, "STK"), (Market.KOSDAQ, "KSQ")])
async def test_krx_no_rows_warns_after_one_request(krx_env, name, market, mkt_id):
    make, day, logs = krx_env
    call, empty, label, url_code = _KRX_CALLS[name]
    scraper = make('"종목코드","종목명"\n')  # 헤더뿐

    assert await call(scraper, market) == empty
    assert logs() == [("WARNING", f"[krx] No {label} data for {market.value} on 20261218")]
    scraper._get_otp.assert_awaited_once_with({
        "locale": "ko_KR", "csvxls_isNo": "false", "name": "fileDown", "url": url_code,
        "mktId": mkt_id, "trdDd": "20261218", "share": "1", "money": "1",
    })
    scraper._download_csv.assert_awaited_once_with("otp-token")
    assert day.call_count == 1


async def test_krx_fetch_investment_ratios_parses(krx_env):
    make, _, logs = krx_env
    ratios = await make(_RATIO_CSV).fetch_investment_ratios(Market.KOSDAQ, "20260703")

    assert [r.model_dump(include={"ticker", "name", "market", "price", "eps", "per", "bps", "pbr",
                                  "dividend_yield", "market_cap"}) for r in ratios] == [
        {"ticker": "005930", "name": "삼성전자", "market": Market.KOSDAQ, "price": 70000.0,
         "eps": 5000.0, "per": 14.0, "bps": 50000.0, "pbr": 1.4, "dividend_yield": 2.06,
         "market_cap": None},
        {"ticker": "000660", "name": "SK하이닉스", "market": Market.KOSDAQ, "price": 150000.0,
         "eps": None, "per": None, "bps": 80000.0, "pbr": 1.88, "dividend_yield": None,
         "market_cap": None},
    ]
    assert logs() == [
        ("DEBUG", "[krx] Skipping malformed ratio row: list index out of range"),
        ("INFO", "[krx] Fetched 2 investment ratios for kosdaq (20260703)"),
    ]


@pytest.mark.parametrize(
    "header, expected_logs, count",
    [
        ('"종목코드","종목명"', [], 3),  # 선택 컬럼이 없으면 값이 None, 짧은 행도 통과
        ('"종목코드","종목명","PER"', [("DEBUG", "list index out of range")], 2),
        ('"종목명","종가"', [("DEBUG", "'종목코드'")] * 3, 0),
        ('"종목코드","종가"', [("DEBUG", "'종목명'")] * 3, 0),
    ],
    ids=["optional-missing", "short-row", "no-ticker", "no-name"],
)
async def test_krx_fetch_investment_ratios_missing_columns(krx_env, header, expected_logs, count):
    make, _, logs = krx_env
    rows = '"005930","삼성전자","14.0"\n"000660","SK하이닉스","-"\n"123456","짧은행"\n'
    ratios = await make(header + "\n" + rows).fetch_investment_ratios(Market.KOSPI)

    assert len(ratios) == count
    assert all(r.price is None and r.eps is None and r.dividend_yield is None for r in ratios)
    assert logs() == [
        *[(lv, f"[krx] Skipping malformed ratio row: {why}") for lv, why in expected_logs],
        ("INFO", f"[krx] Fetched {count} investment ratios for kospi (20261218)"),
    ]


@pytest.mark.parametrize("cap_header", ["시가총액", "시가총액(원)"])
async def test_krx_fetch_market_cap_converts_won_to_eok(krx_env, cap_header):
    make, _, logs = krx_env
    csv_text = f'"종목코드","{cap_header}","상장주식수"\n' + _QUOTE_ROWS

    assert await make(csv_text).fetch_market_cap(Market.KOSPI) == {"005930": 4_170_000.0}
    assert logs() == [("INFO", "[krx] Fetched market-cap for 1 tickers in kospi (20261218)")]


async def test_krx_fetch_market_cap_prefers_plain_column(krx_env):
    make, _, _ = krx_env
    csv_text = '"종목코드","시가총액(원)","시가총액"\n"005930","100000000","300000000"\n'
    assert await make(csv_text).fetch_market_cap(Market.KOSPI) == {"005930": 3.0}


async def test_krx_fetch_listed_shares_skips_bad_rows_and_logs(krx_env):
    make, _, logs = krx_env
    csv_text = '"종목코드","시가총액","상장주식수"\n' + _QUOTE_ROWS

    shares = await make(csv_text).fetch_listed_shares(Market.KOSPI)
    assert shares == {"005930": 5969782550}
    assert type(shares["005930"]) is int
    assert logs() == [("INFO", "[krx] Fetched listed-shares for 1 tickers in kospi (20261218)")]


@pytest.mark.parametrize(
    "name, columns, warned_column",
    [
        ("market-cap", ["종목코드", "종가", "상장주식수"], "시가총액"),
        # 종목코드가 없을 때 둘이 다르다: 시가총액은 행마다 건너뛰고 INFO 0, 상장주식수는 경고
        ("market-cap", ["종목명", "시가총액", "상장주식수"], None),
        ("listed-shares", ["종목명", "시가총액", "상장주식수"], "상장주식수"),
        ("listed-shares", ["종목코드", "시가총액", "종가"], "상장주식수"),
    ],
    ids=["cap-no-cap", "cap-no-ticker", "shares-no-ticker", "shares-no-shares"],
)
async def test_krx_quotes_missing_column(krx_env, name, columns, warned_column):
    make, _, logs = krx_env
    scraper = make(",".join(f'"{c}"' for c in columns) + "\n" + _QUOTE_ROWS)

    assert await _KRX_CALLS[name][0](scraper, Market.KOSPI) == {}
    if warned_column is None:
        assert logs() == [("INFO", "[krx] Fetched market-cap for 0 tickers in kospi (20261218)")]
    else:
        assert logs() == [
            ("WARNING", f"[krx] {warned_column} column not found in headers: {columns}"),
        ]


async def test_krx_fetch_sectors_parses(krx_env):
    make, day, logs = krx_env
    scraper = make(_SECTOR_CSV)
    sectors = await scraper.fetch_sectors()

    assert [(s.sector, s.total_market_cap) for s in sectors] == [
        ("음식료품", 30_000_000.0), ("섬유의복", None),
    ]
    assert logs() == [
        ("DEBUG", "[krx] Skipping malformed sector row: list index out of range"),
        ("INFO", "[krx] Fetched 2 sectors (20261218)"),
    ]
    scraper._get_otp.assert_awaited_once_with({
        "locale": "ko_KR", "csvxls_isNo": "false", "name": "fileDown",
        "url": "dbms/MDC/STAT/standard/MDCSTAT03901", "indTpCd": "1", "trdDd": "20261218",
    })
    assert day.call_count == 1


@pytest.mark.parametrize(
    "csv_text, expected, expected_logs",
    [
        ("", [], [("WARNING", "[krx] No sector data for 20260703")]),
        ('"종가","시가총액"\n"1","2"\n', [], [("INFO", "[krx] Fetched 0 sectors (20260703)")]),
        ('"업종명","종가"\n"건설업","1"\n', [("건설업", None)],
         [("INFO", "[krx] Fetched 1 sectors (20260703)")]),
        ('"종가","시가총액","업종명"\n"1","2","건설업"\n"1"\n', [("건설업", 2.0)],
         [("DEBUG", "[krx] Skipping malformed sector row: list index out of range"),
          ("INFO", "[krx] Fetched 1 sectors (20260703)")]),
    ],
    ids=["no-rows", "no-name-column", "no-cap-column", "short-row"],
)
async def test_krx_fetch_sectors_edge_cases(krx_env, csv_text, expected, expected_logs):
    make, day, logs = krx_env
    sectors = await make(csv_text).fetch_sectors("20260703")

    assert [(s.sector, s.total_market_cap) for s in sectors] == expected
    assert logs() == expected_logs
    assert day.call_count == 0


def _krx_failing_post(stage: str, exc_for):
    """``stage`` ("otp"/"download") 에서 ``exc_for(request)`` 를 던지는 fetch_post 대역."""

    async def post(url, **kwargs):
        req = httpx.Request("POST", url)
        if ("GenerateOTP" in url) == (stage == "otp"):
            raise exc_for(req)
        return httpx.Response(200, text="otp-token", request=req)

    return post


def _status_error(code: int):
    return lambda req: httpx.HTTPStatusError(
        f"{code}", request=req, response=httpx.Response(code, request=req),
    )


@pytest.mark.parametrize("stage, what", [("otp", "OTP 발급"), ("download", "CSV 다운로드")])
@pytest.mark.parametrize("code", [401, 403])
async def test_krx_blocked_message_names_stage_and_status(stage, what, code):
    scraper = KrxScraper()
    scraper.fetch_post = AsyncMock(side_effect=_krx_failing_post(stage, _status_error(code)))

    with pytest.raises(KrxBlockedError, match=rf"\({what} {code}\)") as excinfo:
        await scraper.fetch_market_cap(Market.KOSPI, "20260703")
    assert isinstance(excinfo.value.__cause__, httpx.HTTPStatusError)
    assert excinfo.value.__cause__.response.status_code == code


@pytest.mark.parametrize("stage", ["otp", "download"])
@pytest.mark.parametrize(
    "exc_for",
    [_status_error(404), _status_error(500), lambda req: httpx.ConnectError("x", request=req)],
    ids=["404", "500", "connect"],
)
async def test_krx_other_http_errors_pass_through_unchanged(stage, exc_for):
    scraper = KrxScraper()
    scraper.fetch_post = AsyncMock(side_effect=_krx_failing_post(stage, exc_for))

    with pytest.raises(httpx.HTTPError) as excinfo:
        await scraper.fetch_listed_shares(Market.KOSPI, "20260703")
    assert not isinstance(excinfo.value, KrxBlockedError)
    assert excinfo.value.__cause__ is None
    assert scraper.fetch_post.await_count == (1 if stage == "otp" else 2)


@pytest.mark.parametrize("otp, length", [("  \n", 0), ("x" * 501, 501)])
async def test_krx_unexpected_otp_raises_value_error(otp, length):
    scraper = KrxScraper()
    scraper.fetch_post = AsyncMock(
        return_value=httpx.Response(200, text=otp, request=httpx.Request("POST", "http://x")),
    )
    with pytest.raises(ValueError, match=rf"Unexpected OTP response \(len={length}\)"):
        await scraper.fetch_sectors("20260703")
    assert scraper.fetch_post.await_count == 1


async def test_krx_posts_form_with_referer():
    scraper = KrxScraper()
    scraper.fetch_post = AsyncMock(
        return_value=httpx.Response(
            200, content=b"otp-token\n", request=httpx.Request("POST", "http://x"),
        ),
    )
    await scraper.fetch_sectors("20260703")

    referer = {"Referer": krx_module.REFERER}
    otp_call, download_call = scraper.fetch_post.await_args_list
    assert otp_call.args == (krx_module.OTP_URL,)
    assert otp_call.kwargs["headers"] == referer and otp_call.kwargs["data"]["trdDd"] == "20260703"
    assert download_call.args == (krx_module.DOWNLOAD_URL,)
    assert download_call.kwargs == {"data": {"code": "otp-token"}, "headers": referer}


async def test_krx_scrape_computes_business_day_once(krx_env):
    make, day, logs = krx_env
    scraper = make()  # CSV 가 비어 모든 단계가 "데이터 없음" 경고만 남긴다

    with pytest.deprecated_call():
        assert await scraper.scrape() == {"ratios": [], "sectors": []}
    assert day.call_count == 1
    assert logs() == [
        ("WARNING", "[krx] No ratio data for kospi on 20261218"),
        ("WARNING", "[krx] No market-cap data for kospi on 20261218"),
        ("WARNING", "[krx] No ratio data for kosdaq on 20261218"),
        ("WARNING", "[krx] No market-cap data for kosdaq on 20261218"),
        ("WARNING", "[krx] No sector data for 20261218"),
        ("INFO", "[krx] Scrape complete: 0 ratios, 0 sectors"),
    ]

"""config.py·결과 NamedTuple·CLI 설정 — 새 타입이 기존 호출부를 깨지 않는지 본다.

HTTP 는 ``fetch`` 를 AsyncMock 으로 바꾸거나 클라이언트를 MagicMock 으로 바꿔 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import dataclasses
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

import krx_fundamentals_client as k
from krx_fundamentals_client import cli
from krx_fundamentals_client.config import (
    DART_BASE_URL,
    DART_HTTP,
    DART_LIMITS,
    DEFAULT_HTTP,
    KRX_BASE_URL,
    KRX_HTTP,
    NAVER_BASE_URL,
    NAVER_HTTP,
    DartLimits,
    HttpConfig,
)
from krx_fundamentals_client.models.schemas import (
    ConsensusSnapshot,
    EpsEstimate,
    InvestmentRatio,
    Market,
    SearchHit,
)
from krx_fundamentals_client.scrapers import dart, krx
from krx_fundamentals_client.scrapers.base import BaseScraper
from krx_fundamentals_client.scrapers.dart import DartScraper
from krx_fundamentals_client.scrapers.krx import KrxScraper
from krx_fundamentals_client.scrapers.naver import (
    NaverConsensusScraper,
    NaverScraper,
    parse_consensus,
    parse_estimate,
)

# ---------------------------------------------------------------- HttpConfig


def test_http_config_valid_and_defaults():
    cfg = HttpConfig(0.0, 0.0)
    assert (cfg.min_delay, cfg.max_delay, cfg.timeout, cfg.max_retries) == (0.0, 0.0, 15.0, 3)
    HttpConfig(0.1, 0.1, timeout=0.5, max_retries=1)  # 경계값은 통과


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_delay": -0.1, "max_delay": 1.0},
        {"min_delay": 2.0, "max_delay": 1.0},
        {"min_delay": 0.0, "max_delay": 1.0, "timeout": 0.0},
        {"min_delay": 0.0, "max_delay": 1.0, "timeout": -1.0},
        {"min_delay": 0.0, "max_delay": 1.0, "max_retries": 0},
    ],
)
def test_http_config_rejects_invalid(kwargs):
    with pytest.raises(ValueError):
        HttpConfig(**kwargs)


def test_http_config_is_frozen_and_slotted():
    cfg = HttpConfig(0.3, 1.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(cfg, "min_delay", 0.0)
    assert not hasattr(cfg, "__dict__")


def test_per_source_defaults_match_previous_class_attributes():
    assert DEFAULT_HTTP == HttpConfig(0.5, 2.0, timeout=15.0, max_retries=3)
    assert DART_HTTP == HttpConfig(0.3, 1.0, timeout=15.0, max_retries=3)
    assert NAVER_HTTP == HttpConfig(0.3, 1.0, timeout=15.0, max_retries=3)
    assert KRX_HTTP == HttpConfig(1.0, 3.0, timeout=30.0, max_retries=3)


@pytest.mark.parametrize(
    ("cls", "cfg", "url"),
    [
        (BaseScraper, DEFAULT_HTTP, ""),
        (DartScraper, DART_HTTP, "https://opendart.fss.or.kr/api"),
        (NaverScraper, NAVER_HTTP, "https://m.stock.naver.com/api"),
        (NaverConsensusScraper, NAVER_HTTP, "https://m.stock.naver.com/api"),
        (KrxScraper, KRX_HTTP, "http://data.krx.co.kr"),
    ],
)
def test_class_attributes_come_from_config(cls, cfg, url):
    assert (cls.min_delay, cls.max_delay, cls.timeout, cls.max_retries) == (
        cfg.min_delay, cfg.max_delay, cfg.timeout, cfg.max_retries,
    )
    assert cls.base_url == url


def test_base_urls_unchanged():
    assert DART_BASE_URL == "https://opendart.fss.or.kr/api"
    assert NAVER_BASE_URL == "https://m.stock.naver.com/api"
    assert KRX_BASE_URL == "http://data.krx.co.kr"
    assert krx.OTP_URL == "http://data.krx.co.kr/comm/fileDn/GenerateOTP/generate.cmd"
    assert krx.DOWNLOAD_URL == "http://data.krx.co.kr/comm/fileDn/download_csv/download.cmd"
    assert krx.REFERER == "http://data.krx.co.kr/contents/MDC/MDI/mdiLoader"


# ---------------------------------------------------------------- DartLimits


def test_dart_limits_defaults_and_module_aliases():
    assert DART_LIMITS == DartLimits()
    assert dart.CORP_MAP_TTL == timedelta(days=1)
    assert dart.CORP_MAP_RETRY_AFTER == timedelta(minutes=5)
    assert dart.MULTI_BATCH_SIZE == 100
    assert dart.REPORT_CODE  # 표는 그대로 dart.py 에 있다
    assert dart.QUOTA_EXHAUSTED_STATUS == "020"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"multi_batch_size": 0},
        {"corp_map_ttl": timedelta(0)},
        {"corp_map_retry_after": timedelta(seconds=-1)},
    ],
)
def test_dart_limits_rejects_invalid(kwargs):
    with pytest.raises(ValueError):
        DartLimits(**kwargs)


# ---------------------------------------------------------------- 스크레이퍼 http=


def test_dart_scraper_http_sets_instance_attributes_only():
    cfg = HttpConfig(0.0, 0.0, timeout=5.0, max_retries=1)
    scraper = DartScraper(api_key="k", http=cfg)
    assert scraper.api_key == "k"
    assert (scraper.min_delay, scraper.max_delay, scraper.timeout, scraper.max_retries) == (
        0.0, 0.0, 5.0, 1,
    )
    assert scraper.http_config == cfg
    # 클래스 기본값과 다른 인스턴스는 그대로
    assert DartScraper.min_delay == 0.3
    assert DartScraper.timeout == 15.0
    assert DartScraper(api_key="k").http_config == DART_HTTP


def test_scrapers_without_http_use_class_defaults():
    assert NaverScraper().http_config == NAVER_HTTP
    assert NaverConsensusScraper().http_config == NAVER_HTTP
    assert KrxScraper().http_config == KRX_HTTP
    assert KrxScraper().min_delay == 1.0


def test_naver_scrapers_accept_http():
    cfg = HttpConfig(0.0, 0.1, max_retries=2)
    assert NaverScraper(http=cfg).http_config == cfg
    assert NaverConsensusScraper(http=cfg).max_retries == 2
    assert KrxScraper(http=cfg).timeout == 15.0


def test_http_config_reflects_instance_overrides():
    naver = NaverScraper()
    naver.min_delay = 0.1
    assert naver.http_config.min_delay == 0.1
    assert NaverScraper.min_delay == 0.3


async def test_http_timeout_reaches_client():
    scraper = NaverScraper(http=HttpConfig(0.0, 0.0, timeout=5.0))
    client = await scraper.get_client()
    try:
        assert client.timeout == httpx.Timeout(5.0)
    finally:
        await scraper.close()


async def test_http_max_retries_limits_attempts():
    scraper = NaverScraper(http=HttpConfig(0.0, 0.0, max_retries=1))
    client = MagicMock()
    client.is_closed = False
    client.request = AsyncMock(side_effect=httpx.ConnectError("down"))
    scraper._client = client
    with pytest.raises(httpx.ConnectError):
        await scraper.fetch("https://example.invalid/x")
    assert client.request.await_count == 1


# ---------------------------------------------------------------- 결과 NamedTuple


async def test_search_returns_search_hits_that_behave_like_tuples():
    naver = NaverScraper()
    resp = MagicMock()
    resp.json.return_value = {"items": [
        {"code": "005930", "name": "삼성전자", "typeCode": "KOSPI", "nationCode": "KOR"},
        {"code": "000660", "name": "SK하이닉스", "typeCode": "", "nationCode": "KOR"},
    ]}
    naver.fetch = AsyncMock(return_value=resp)

    hits = await naver.search("삼")
    assert all(isinstance(h, SearchHit) and isinstance(h, tuple) for h in hits)
    code, name, market = hits[0]
    assert (code, name, market) == ("005930", "삼성전자", Market.KOSPI)
    assert hits[0] == ("005930", "삼성전자", Market.KOSPI)
    assert hits[0][0] == hits[0].code == "005930"
    assert hits[1].name == "SK하이닉스"
    assert hits[1].market is None


def test_parse_consensus_returns_snapshot():
    snap = parse_consensus({"consensusInfo": {
        "createDate": "2026-09-03", "recommMean": "4.05", "priceTargetMean": "487,045",
    }})
    assert isinstance(snap, ConsensusSnapshot) and isinstance(snap, tuple)
    assert snap == (487045.0, 4.05, "2026-09-03")
    assert snap.target_price_mean == 487045.0
    assert snap.recommendation_mean == 4.05
    assert snap.base_date == "2026-09-03"
    assert parse_consensus({}) == (None, None, None)


def test_parse_estimate_returns_eps_estimate():
    payload = {"financeInfo": {
        "trTitleList": [
            {"isConsensus": "N", "title": "2025.12.", "key": "202512"},
            {"isConsensus": "Y", "title": "2026.12.(E)", "key": "202612"},
        ],
        "rowList": [{"title": "EPS", "columns": {
            "202512": {"value": "4,950"}, "202612": {"value": "6,123"},
        }}],
    }}
    est = parse_estimate(payload)
    assert isinstance(est, EpsEstimate) and isinstance(est, tuple)
    fwd_eps, prev_eps, year = est
    assert (fwd_eps, prev_eps, year) == (6123.0, 4950.0, 2026)
    assert (est.fwd_eps, est.prev_eps, est.estimate_year) == (6123.0, 4950.0, 2026)
    assert parse_estimate({}) == (None, None, None)


async def test_fetch_consensus_and_estimate_failures_are_typed_none_tuples():
    scraper = NaverConsensusScraper()
    scraper.fetch = AsyncMock(side_effect=Exception("network error"))
    snap = await scraper.fetch_consensus("005930")
    est = await scraper.fetch_estimate("005930")
    assert isinstance(snap, ConsensusSnapshot) and snap == (None, None, None)
    assert isinstance(est, EpsEstimate) and est == (None, None, None)


def test_shares_row_behaves_like_tuple():
    row = {"se": "보통주", "istc_totqy": "1,234", "stlm_dt": " 2021-12-31 ",
           "rcept_no": "20220308000001"}
    parsed = dart._parse_shares_outstanding([row])
    assert parsed == (1234, "2021-12-31", "20220308000001")
    assert (parsed.shares, parsed.stlm_dt, parsed.rcept_no) == (
        1234, "2021-12-31", "20220308000001",
    )


def test_csv_table_behaves_like_tuple():
    table = krx._parse_csv_rows('"종목코드","종목명"\n"005930","삼성전자"\n')
    headers, rows = table
    assert headers == table.headers == ["종목코드", "종목명"]
    assert rows == table.rows == [["005930", "삼성전자"]]
    assert krx._parse_csv_rows('"종목코드"') == ([], [])


def test_new_names_are_exported():
    for name in ("HttpConfig", "SearchHit", "ConsensusSnapshot", "EpsEstimate"):
        assert name in k.__all__
        assert hasattr(k, name)


# ---------------------------------------------------------------- CLI


def test_cli_settings_from_env_strips_and_defaults_to_empty():
    assert cli.CliSettings.from_env({"DART_API_KEY": "  k  "}).dart_api_key == "k"
    assert cli.CliSettings.from_env({}).dart_api_key == ""


def test_cli_settings_reads_os_environ_by_default(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", " from-env ")
    assert cli.CliSettings.from_env().dart_api_key == "from-env"
    monkeypatch.delenv("DART_API_KEY")
    assert cli.CliSettings.from_env().dart_api_key == ""


def test_cli_settings_is_frozen():
    settings = cli.CliSettings(dart_api_key="k")
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(settings, "dart_api_key", "x")


def test_years_arg_bounds_and_message_unchanged():
    assert cli._years_arg(str(cli.MIN_FINANCIAL_YEARS)) == 1
    assert cli._years_arg(str(cli.MAX_FINANCIAL_YEARS)) == 10
    with pytest.raises(argparse.ArgumentTypeError) as exc:
        cli._years_arg("11")
    assert str(exc.value) == "1~10 사이로 주세요 (DART 일일 호출 한도)"


def test_sort_keys_are_named_and_still_tuples():
    assert cli.SORT_KEYS["per"] == ("per", False)
    assert cli.SORT_KEYS["dividend"] == ("dividend_yield", True)
    assert isinstance(cli.SORT_KEYS["cap"], cli.SortKey)
    assert cli.SORT_KEYS["cap"].attr == "market_cap"
    assert cli.SORT_KEYS["cap"].descending is True


def test_sort_ratios_uses_sort_key_fields():
    ratios = [
        InvestmentRatio(ticker="A", market_cap=1.0, per=30.0),
        InvestmentRatio(ticker="B", market_cap=3.0, per=None),
        InvestmentRatio(ticker="C", market_cap=2.0, per=10.0),
    ]
    assert [r.ticker for r in cli.sort_ratios(ratios, "cap")] == ["B", "C", "A"]
    assert [r.ticker for r in cli.sort_ratios(ratios, "per")] == ["C", "A", "B"]

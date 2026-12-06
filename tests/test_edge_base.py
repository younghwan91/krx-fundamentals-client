"""scrapers/base.py 경계 사례 — parse_float·parse_int, _request 재시도, make_id.

재시도 테스트는 클라이언트를 MagicMock 으로 바꾸고 ``base.asyncio`` 를 가짜로 바꿔
실제 대기·네트워크 없이 돈다.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from krx_fundamentals_client.scrapers import base
from krx_fundamentals_client.scrapers.base import BaseScraper, parse_float, parse_int

_URL = "https://example.invalid/x"


# ---------------------------------------------------------------- parse_float


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("-", None),
        (" - ", None),
        ("N/A", None),
        (" N/A ", None),
        ("n/a", None),  # 대소문자가 다르면 float 변환 실패 → None
        ("abc", None),
        ("1.2.3", None),
        (" 1,234.5 ", 1234.5),
        ("1,2,3", 123.0),  # 쉼표는 자리와 상관없이 지운다
        ("-12.5", -12.5),
        ("+7", 7.0),
        ("1e3", 1000.0),
        ("0", 0.0),
        (3, 3.0),
        (2.5, 2.5),
        (0, 0.0),
        (-4, -4.0),
    ],
)
def test_parse_float(value, expected):
    result = parse_float(value)
    assert result == expected
    if expected is not None:
        assert isinstance(result, float)


# ---------------------------------------------------------------- parse_int


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1,234", 1234),
        (" 1,234.9 ", 1234),  # 반올림이 아니라 버림 (int())
        ("-1.5", -1),  # 0 쪽으로 버림
        (7.99, 7),
        (5, 5),
        ("0", 0),
    ],
)
def test_parse_int_truncates(value, expected):
    result = parse_int(value)
    assert result == expected
    assert isinstance(result, int)


@pytest.mark.parametrize("value", [None, "", "-", "N/A", "garbage"])
def test_parse_int_default(value):
    assert parse_int(value) is None
    assert parse_int(value, default=0) == 0
    assert parse_int(value, default=-1) == -1


@pytest.mark.parametrize("value", ["nan", "NaN", "inf", "-inf", "Infinity"])
def test_parse_float_rejects_non_finite(value):
    assert parse_float(value) is None


def test_parse_int_zero_is_not_replaced_by_default():
    assert parse_int("0", default=99) == 0


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_parse_int_non_finite_returns_default(value):
    # parse_float 가 "nan"·"inf" 를 float 로 받고, int() 가 예외를 낸다
    assert parse_int(value, default=0) == 0


# ---------------------------------------------------------------- make_id


_ignore_deprecation = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def test_make_id_warns_deprecated():
    with pytest.deprecated_call():
        BaseScraper.make_id("dart", "abc")


@_ignore_deprecation
def test_make_id_is_deterministic_md5_prefix():
    expected = "dart:" + hashlib.md5(b"abc").hexdigest()[:12]
    assert BaseScraper.make_id("dart", "abc") == expected
    assert BaseScraper.make_id("dart", "abc") == BaseScraper.make_id("dart", "abc")
    assert BaseScraper.make_id("dart", "abc") != BaseScraper.make_id("dart", "abd")
    assert BaseScraper.make_id("naver", "abc").startswith("naver:")
    assert len(BaseScraper.make_id("x", "")) == len("x:") + 12


@_ignore_deprecation
def test_make_id_handles_non_ascii_key():
    expected = "dart:" + hashlib.md5("삼성전자".encode()).hexdigest()[:12]
    assert BaseScraper.make_id("dart", "삼성전자") == expected


# ---------------------------------------------------------------- _request 재시도


class _Dummy(BaseScraper):
    source = "dummy"
    min_delay = 0.0
    max_delay = 0.0

    async def scrape(self) -> dict:
        return {}


@pytest.fixture
def sleeps(monkeypatch):
    """base 모듈이 보는 asyncio 를 가짜로 — 실제로 기다리지 않고 대기 시간만 모은다."""
    waited: list[float] = []

    async def fake_sleep(delay):
        waited.append(delay)

    monkeypatch.setattr(base, "asyncio", SimpleNamespace(sleep=fake_sleep))
    return waited


def _scraper_with(side_effect) -> tuple[_Dummy, MagicMock]:
    scraper = _Dummy()
    client = MagicMock()
    client.is_closed = False
    client.request = AsyncMock(side_effect=side_effect)
    scraper._client = client
    return scraper, client


def _ok() -> httpx.Response:
    return httpx.Response(200, text="ok", request=httpx.Request("GET", _URL))


def _status(code: int) -> httpx.Response:
    return httpx.Response(code, request=httpx.Request("GET", _URL))


async def test_request_succeeds_first_try(sleeps):
    ok = _ok()
    scraper, client = _scraper_with([ok])
    assert await scraper.fetch(_URL) is ok
    assert client.request.await_count == 1
    assert sleeps == [0.0]  # throttle 한 번 (min=max=0)


async def test_request_retries_after_request_error(sleeps):
    ok = _ok()
    scraper, client = _scraper_with([httpx.ConnectError("down"), ok])
    assert await scraper.fetch(_URL) is ok
    assert client.request.await_count == 2
    # throttle(0) → 재시도 대기(2**1 + random()) → throttle(0)
    assert len(sleeps) == 3
    assert sleeps[0] == 0.0 and sleeps[2] == 0.0
    assert 2.0 <= sleeps[1] < 3.0


async def test_request_retries_after_http_status_error(sleeps):
    ok = _ok()
    scraper, client = _scraper_with([_status(503), ok])
    assert await scraper.fetch(_URL) is ok
    assert client.request.await_count == 2


async def test_request_exhausting_retries_reraises_last_exception(sleeps):
    errors = [httpx.ConnectError("1"), httpx.ReadTimeout("2"), httpx.ConnectError("3")]
    scraper, client = _scraper_with(errors)
    with pytest.raises(httpx.ConnectError) as exc:
        await scraper.fetch(_URL)
    assert exc.value is errors[-1]
    assert client.request.await_count == scraper.max_retries == 3
    backoffs = sleeps[1::2]  # throttle 과 재시도 대기가 번갈아 온다
    assert len(sleeps) == 5  # 마지막 실패 뒤에는 기다리지 않는다
    assert [int(w) for w in backoffs] == [2, 4]


@pytest.mark.parametrize("code", [400, 401, 403, 404])
async def test_request_client_error_is_not_retried(sleeps, code):
    scraper, client = _scraper_with([_status(code), _ok()])
    with pytest.raises(httpx.HTTPStatusError) as exc:
        await scraper.fetch(_URL)
    assert exc.value.response.status_code == code
    assert client.request.await_count == 1
    assert sleeps == [0.0]  # throttle 만, 백오프 없음


@pytest.mark.parametrize("code", [408, 429])
async def test_request_timeout_and_rate_limit_are_retried(sleeps, code):
    ok = _ok()
    scraper, client = _scraper_with([_status(code), ok])
    assert await scraper.fetch(_URL) is ok
    assert client.request.await_count == 2


async def test_request_zero_max_retries_is_rejected(sleeps):
    scraper, client = _scraper_with([_ok()])
    scraper.max_retries = 0
    with pytest.raises(ValueError, match="max_retries"):
        await scraper.fetch(_URL)
    client.request.assert_not_called()


async def test_retry_log_does_not_contain_query_string(sleeps, caplog):
    secret = "SECRET-KEY-123"
    req = httpx.Request("GET", f"{_URL}?crtfc_key={secret}")
    failed = httpx.Response(503, request=req)
    scraper, _ = _scraper_with([failed, _ok()])
    with caplog.at_level("WARNING", logger="krx_fundamentals_client"):
        await scraper.fetch(_URL, params={"crtfc_key": secret})
    assert "HTTP 503" in caplog.text
    assert secret not in caplog.text


def test_describe_http_error():
    resp = _status(500)
    err = httpx.HTTPStatusError("boom ?crtfc_key=x", request=resp.request, response=resp)
    assert base.describe_http_error(err) == "HTTP 500"
    assert base.describe_http_error(httpx.ConnectError("?crtfc_key=x")) == "ConnectError"


async def test_request_exhausting_retries_on_status_raises_http_status_error(sleeps):
    scraper, client = _scraper_with([_status(500), _status(502), _status(503)])
    with pytest.raises(httpx.HTTPStatusError) as exc:
        await scraper.fetch(_URL)
    assert exc.value.response.status_code == 503
    assert client.request.await_count == 3


async def test_request_non_httpx_error_is_not_retried(sleeps):
    scraper, client = _scraper_with([ValueError("bad"), _ok()])
    with pytest.raises(ValueError, match="bad"):
        await scraper.fetch(_URL)
    assert client.request.await_count == 1


async def test_request_respects_custom_max_retries(sleeps):
    scraper, client = _scraper_with([httpx.ConnectError("1"), _ok()])
    scraper.max_retries = 1
    with pytest.raises(httpx.ConnectError):
        await scraper.fetch(_URL)
    assert client.request.await_count == 1


async def test_fetch_and_fetch_post_pass_method_and_kwargs(sleeps):
    scraper, client = _scraper_with([_ok(), _ok()])
    await scraper.fetch(_URL, params={"a": "1"})
    await scraper.fetch_post(_URL, data={"b": "2"})
    assert client.request.await_args_list[0].args == ("GET", _URL)
    assert client.request.await_args_list[0].kwargs == {"params": {"a": "1"}}
    assert client.request.await_args_list[1].args == ("POST", _URL)
    assert client.request.await_args_list[1].kwargs == {"data": {"b": "2"}}


# ---------------------------------------------------------------- 클라이언트 수명


async def test_get_client_reuses_and_close_resets():
    scraper = _Dummy()
    first = await scraper.get_client()
    assert await scraper.get_client() is first
    assert first.follow_redirects is True
    await scraper.close()
    assert scraper._client is None
    assert first.is_closed
    second = await scraper.get_client()
    assert second is not first
    await scraper.close()


async def test_close_without_client_is_noop():
    scraper = _Dummy()
    await scraper.close()
    assert scraper._client is None


async def test_async_with_closes_client():
    async with _Dummy() as scraper:
        client = await scraper.get_client()
        assert not client.is_closed
    assert client.is_closed
    assert scraper._client is None


async def test_async_with_closes_on_error():
    with pytest.raises(RuntimeError, match="boom"):
        async with _Dummy() as scraper:
            client = await scraper.get_client()
            raise RuntimeError("boom")
    assert client.is_closed

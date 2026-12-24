"""스크래퍼 공통 기반: HTTP 클라이언트·재시도·숫자 파싱 도우미.

모든 스크래퍼는 ``BaseScraper`` 를 상속해 요청 간 지연(throttle)과
일시 오류 재시도를 공유한다. 로그에는 URL 쿼리(DART API 키)를 남기지 않는다.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import random
import re
import time
import warnings
from abc import ABC, abstractmethod
from asyncio import AbstractEventLoop, get_running_loop
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Self, overload

import httpx

from krx_fundamentals_client.config import DEFAULT_HTTP, HttpConfig

logger = logging.getLogger(__name__)


def parse_float(value: object) -> float | None:
    """쉼표 포함 숫자 문자열(또는 float/int)을 float 으로 바꾼다.

    Args:
        value: 변환할 값. 문자열이면 쉼표를 지우고 읽는다.

    Returns:
        변환한 float. None·빈 값·``-``·``N/A`` 이거나 숫자가 아니면 None.
    """
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "-", "N/A"):
        return None
    try:
        number = float(text.replace(",", ""))
    except (ValueError, TypeError):
        return None
    # "nan"·"inf" 는 float() 가 받지만 숫자 값이 아니다 — int() 에서 터지고 표에 nan 이 찍힌다
    return number if math.isfinite(number) else None


@overload
def parse_int(value: object, default: int) -> int: ...


@overload
def parse_int(value: object, default: None = None) -> int | None: ...


def parse_int(value: object, default: int | None = None) -> int | None:
    """쉼표 포함 숫자 문자열(또는 float/int)을 int 로 바꾼다.

    Args:
        value: 변환할 값. ``parse_float`` 로 읽은 뒤 소수부를 버린다.
        default: 변환에 실패했을 때 돌려줄 값.

    Returns:
        변환한 int. 실패하면 ``default``.
    """
    parsed = parse_float(value)
    return default if parsed is None else int(parsed)


#: 다시 보내면 결과가 달라질 수 있는 4xx.
#: 나머지 4xx(401·403·404 등)는 재시도하지 않고 바로 올린다.
RETRYABLE_4XX = frozenset({408, 429})

#: ``Retry-After`` 를 따르는 상태코드와 그 대기 상한(초).
RETRY_AFTER_STATUSES = frozenset({429, 503})
MAX_RETRY_AFTER = 60.0


#: DART 가 쿼리로 받는 API 키. URL 이 찍히는 곳마다 값을 가린다.
_API_KEY_PARAM = re.compile(r"(crtfc_key=)[^&\s'\"]+")


def mask_api_key(text: str) -> str:
    """URL 이 섞인 글에서 DART API 키(``crtfc_key``) 값을 ``***`` 로 바꾼다."""
    return _API_KEY_PARAM.sub(r"\1***", text)


class _MaskApiKeyFilter(logging.Filter):
    """``httpx`` 로거가 INFO 로 찍는 요청 URL 에서 DART API 키를 가린다."""

    def filter(self, record: logging.LogRecord) -> bool:
        """URL 인자의 키만 가리고 기록은 늘 통과시킨다."""
        if isinstance(record.args, tuple):
            record.args = tuple(
                mask_api_key(str(arg)) if isinstance(arg, httpx.URL) else arg
                for arg in record.args
            )
        return True


logging.getLogger("httpx").addFilter(_MaskApiKeyFilter())


def _raise_for_status(resp: httpx.Response) -> None:
    """``resp.raise_for_status`` 와 같지만 예외 문구의 URL 에서 API 키를 가린다.

    Raises:
        httpx.HTTPStatusError: 4xx·5xx 응답일 때. 원래 예외는 키가 든 문구를 갖고
            있으므로 ``__cause__``·``__context__`` 로도 잇지 않는다.
    """
    try:
        resp.raise_for_status()
        return
    except httpx.HTTPStatusError as e:
        masked = httpx.HTTPStatusError(
            mask_api_key(str(e)), request=e.request, response=e.response
        )
    raise masked


def describe_http_error(exc: BaseException) -> str:
    """로그에 남길 오류 요약을 만든다. URL 은 넣지 않는다.

    DART 는 API 키를 쿼리(``crtfc_key``)로 보내므로 URL 이 로그에 남으면 키가 샌다.

    Args:
        exc: 요약할 예외.

    Returns:
        ``httpx.HTTPStatusError`` 면 ``"HTTP <상태코드>"``, 그 밖에는 예외 클래스 이름.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


def _retry_after(exc: httpx.HTTPError) -> float | None:
    """429·503 응답의 ``Retry-After`` (초 단위 숫자)를 읽는다.

    Args:
        exc: 요청 중 난 httpx 오류.

    Returns:
        기다릴 초(:data:`MAX_RETRY_AFTER` 를 넘으면 상한). 429·503 이 아니거나
        헤더가 없거나 날짜 형식·음수·숫자가 아니면 None — 그때는 지수 백오프를 쓴다.
    """
    if not isinstance(exc, httpx.HTTPStatusError):
        return None
    if exc.response.status_code not in RETRY_AFTER_STATUSES:
        return None
    try:
        seconds = float(exc.response.headers.get("Retry-After", ""))
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER)


class _Pacer:
    """한 배치 안에서 요청 출발 시각을 줄 세운다.

    ``await`` 없이 자리를 잡으므로 잠금이 필요 없다.

    Attributes:
        owner: 이 줄을 쓰는 스크레이퍼. 다른 인스턴스의 요청은 줄에 서지 않는다.
        next_at: 다음 요청이 나갈 수 있는 가장 이른 시각(``time.monotonic``).
        held_until: 서버가 기다리라고 한 시각. 이보다 이르게 잡은 자리는 무효다.
    """

    def __init__(self, owner: object) -> None:
        """빈 줄을 만든다.

        Args:
            owner: 이 줄을 쓰는 스크레이퍼.
        """
        self.owner = owner
        self.next_at = 0.0
        self.held_until = 0.0

    def reserve(self, delay: float) -> float:
        """앞 요청의 출발 시각 ``delay`` 초 뒤로 자리를 잡는다.

        Args:
            delay: 앞 요청과 벌릴 간격(초).

        Returns:
            지금부터 기다릴 초.
        """
        now = time.monotonic()
        start = max(now, self.next_at) + delay
        self.next_at = start
        return start - now

    def hold(self, seconds: float) -> None:
        """서버가 기다리라고 한 동안(``Retry-After``) 줄 전체를 미룬다.

        Args:
            seconds: 지금부터 미룰 초.
        """
        self.held_until = max(self.held_until, time.monotonic() + seconds)
        self.next_at = max(self.next_at, self.held_until)


#: 지금 도는 배치의 줄. :meth:`BaseScraper._paced` 안에서 띄운 태스크만 본다.
_PACER: ContextVar[_Pacer | None] = ContextVar("krx_fundamentals_pacer", default=None)


def _is_retryable(exc: httpx.HTTPError) -> bool:
    """다시 보내면 성공할 수 있는 오류인지 판정한다.

    Args:
        exc: 요청 중 난 httpx 오류.

    Returns:
        5xx·``RETRYABLE_4XX``·연결 오류면 True, 그 밖의 4xx 면 False.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return not (400 <= code < 500) or code in RETRYABLE_4XX
    return True


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
]


class BaseScraper(ABC):
    """비동기 HTTP 스크래퍼의 추상 기반 클래스.

    클라이언트를 지연 생성해 재사용하고, 요청마다 무작위 지연을 둔 뒤
    일시 오류는 지수 백오프로 다시 보낸다.

    속도·재시도 기본값은 클래스 속성이고, 그 값은 :mod:`krx_fundamentals_client.config`
    의 상수(``DEFAULT_HTTP`` 등)에서 온다. 인스턴스마다 바꾸려면 생성자에
    ``http=HttpConfig(...)`` 를 넘기거나 인스턴스 속성을 직접 바꾼다.

    인스턴스 하나는 한 번에 이벤트 루프 하나에서만 쓴다. httpx 클라이언트가 루프에
    묶이므로, ``asyncio.run`` 을 다시 부르면 연결을 새로 연다. 한 ``asyncio.run`` 안에서
    ``async with`` 로 열고 닫는 편이 낫다.

    Attributes:
        source: 로그 접두어로 쓰는 소스 이름. 하위 클래스가 정한다.
        base_url: API 기본 URL.
        min_delay: 요청 전 무작위 지연의 하한(초).
        max_delay: 요청 전 무작위 지연의 상한(초).
        timeout: httpx 클라이언트 타임아웃(초).
        max_retries: 요청당 최대 시도 횟수(첫 시도 포함). 1 이상이어야 한다.
    """

    source: str
    base_url: str = ""
    min_delay: float = DEFAULT_HTTP.min_delay
    max_delay: float = DEFAULT_HTTP.max_delay
    timeout: float = DEFAULT_HTTP.timeout
    max_retries: int = DEFAULT_HTTP.max_retries

    def __init__(self, *, http: HttpConfig | None = None) -> None:
        """클라이언트 없이 초기화한다. 클라이언트는 첫 요청 때 만든다.

        Args:
            http: 이 인스턴스에만 쓸 속도·타임아웃·재시도 설정. 주면 ``min_delay``·
                ``max_delay``·``timeout``·``max_retries`` 를 인스턴스 속성으로 덮어쓴다.
                None 이면 클래스 기본값을 그대로 쓴다.
        """
        self._client: httpx.AsyncClient | None = None
        self._client_loop: AbstractEventLoop | None = None
        if http is not None:
            self.min_delay = http.min_delay
            self.max_delay = http.max_delay
            self.timeout = http.timeout
            self.max_retries = http.max_retries

    @property
    def http_config(self) -> HttpConfig:
        """지금 이 인스턴스에 적용되는 속도·타임아웃·재시도 설정.

        인스턴스 속성을 직접 바꿨다면 바뀐 값이 들어간다. 읽기 전용이다.

        Returns:
            현재 ``min_delay``·``max_delay``·``timeout``·``max_retries`` 로 만든 ``HttpConfig``.

        Raises:
            ValueError: 인스턴스 속성을 범위 밖 값(예: ``max_retries = 0``)으로 바꿨을 때.
        """
        return HttpConfig(
            self.min_delay,
            self.max_delay,
            timeout=self.timeout,
            max_retries=self.max_retries,
        )

    async def get_client(self) -> httpx.AsyncClient:
        """공유 httpx 클라이언트를 돌려준다. 없거나 닫혔거나 다른 루프의 것이면 새로 만든다.

        Returns:
            무작위 User-Agent·리다이렉트 추적이 설정된 ``httpx.AsyncClient``.
        """
        loop = get_running_loop()
        # 끝난 루프에 묶인 연결을 쓰면 RuntimeError 가 나고, 조회 메서드는 그것을 None 으로 바꾼다
        moved = self._client_loop is not None and self._client_loop is not loop
        if self._client is None or self._client.is_closed or moved:
            self._client_loop = loop
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": random.choice(USER_AGENTS)},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        """열린 클라이언트를 닫고 비운다. 이미 닫혔으면 아무것도 하지 않는다."""
        # 먼저 떼어 낸다 — 닫는 동안 다른 태스크가 새로 연 클라이언트를 잃지 않게
        client, self._client = self._client, None
        loop, self._client_loop = self._client_loop, None
        if loop is not None and loop.is_closed():
            return  # 끝난 루프의 연결은 닫을 수 없다
        if client is not None and not client.is_closed:
            await client.aclose()

    def _pacer(self) -> _Pacer | None:
        """지금 이 인스턴스가 따라야 할 배치 줄을 돌려준다.

        Returns:
            :meth:`_paced` 안이면 그 줄, 아니면 None.
        """
        pacer = _PACER.get()
        return pacer if pacer is not None and pacer.owner is self else None

    @contextmanager
    def _paced(self) -> Iterator[None]:
        """이 블록 안에서 띄운 요청끼리는 출발 간격을 ``min_delay`` 이상으로 둔다.

        ``fetch_batch(concurrency=...)`` 가 쓴다. 블록 밖에서 호출자가 같은 인스턴스를
        ``asyncio.gather`` 로 나눠 쓰는 경우는 지금처럼 요청마다 따로 쉰다.

        Yields:
            None.
        """
        token = _PACER.set(_Pacer(self))
        try:
            yield
        finally:
            _PACER.reset(token)
    async def __aenter__(self) -> Self:
        """``async with`` 로 쓸 때 자신을 돌려준다. 클라이언트는 첫 요청 때 만든다.

        Returns:
            이 스크레이퍼.
        """
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """``async with`` 블록을 나갈 때(예외가 나도) :meth:`close` 를 부른다.

        Args:
            *exc_info: 블록에서 난 예외 정보. 쓰지 않고, 예외는 그대로 전파된다.
        """
        await self.close()

    async def _throttle(self) -> None:
        """요청 전에 ``min_delay``~``max_delay`` 초 사이 무작위로 기다린다.

        :meth:`_paced` 안이면 앞 요청의 출발 시각 뒤로 자리를 잡아, 동시에 돌아도
        요청 시작 간격이 ``min_delay`` 이상이다.
        """
        delay = random.uniform(self.min_delay, self.max_delay)
        pacer = self._pacer()
        if pacer is None:
            await asyncio.sleep(delay)
            return
        while True:
            wait = pacer.reserve(delay)
            start = pacer.next_at
            await asyncio.sleep(wait)
            if start >= pacer.held_until:
                return
            # 쉬는 동안 다른 요청이 Retry-After 를 받았다 — 그 시각 뒤로 자리를 다시 잡는다

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """요청을 보내고, 일시 오류(5xx·408·429·연결 실패)면 지수 백오프로 다시 보낸다.

        429·503 에 초 단위 ``Retry-After`` 가 오면 백오프 대신 그 시간(상한
        :data:`MAX_RETRY_AFTER`)을 기다린다.

        다른 4xx 는 다시 보내도 같으므로 바로 올리고, 마지막 시도 뒤에는 기다리지 않는다.
        로그에는 URL 의 쿼리(DART API 키)가 남지 않게 오류를 요약해 적는다.

        Args:
            method: HTTP 메서드(``"GET"``·``"POST"``).
            url: 요청 URL.
            **kwargs: ``httpx.AsyncClient.request`` 에 그대로 넘길 인자.

        Returns:
            ``raise_for_status`` 를 통과한 응답.

        Raises:
            ValueError: ``max_retries`` 가 1 미만일 때.
            httpx.HTTPStatusError: 재시도 대상이 아닌 4xx 이거나 끝내 실패할 때.
            httpx.RequestError: 마지막 시도까지 연결·전송 오류가 났을 때.
        """
        if self.max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {self.max_retries}")
        client = await self.get_client()
        for attempt in range(1, self.max_retries + 1):
            try:
                await self._throttle()
                resp = await client.request(method, url, **kwargs)
                _raise_for_status(resp)
                return resp
            except (httpx.HTTPStatusError, httpx.RequestError) as e:
                if attempt == self.max_retries or not _is_retryable(e):
                    raise
                retry_after = _retry_after(e)
                wait = 2**attempt + random.random() if retry_after is None else retry_after
                pacer = self._pacer()
                if retry_after is not None and pacer is not None:
                    pacer.hold(retry_after)  # 같은 배치의 다른 요청도 서버 대기를 따른다
                logger.warning(
                    "[%s] %s %s attempt %d failed: %s, retry in %.1fs",
                    self.source, method, url, attempt, describe_http_error(e), wait,
                )
                await asyncio.sleep(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    async def fetch(self, url: str, **kwargs: Any) -> httpx.Response:
        """GET 요청을 재시도 규칙대로 보낸다.

        Args:
            url: 요청 URL.
            **kwargs: ``httpx.AsyncClient.request`` 에 넘길 인자(``params`` 등).

        Returns:
            성공한 응답.

        Raises:
            ValueError: ``max_retries`` 가 1 미만일 때.
            httpx.HTTPStatusError: 재시도로도 HTTP 오류가 풀리지 않을 때. 문구의
                DART API 키는 ``***`` 로 가린다.
            httpx.RequestError: 재시도로도 연결·전송 오류가 풀리지 않을 때.
        """
        return await self._request("GET", url, **kwargs)

    async def fetch_post(self, url: str, **kwargs: Any) -> httpx.Response:
        """POST 요청을 재시도 규칙대로 보낸다.

        Args:
            url: 요청 URL.
            **kwargs: ``httpx.AsyncClient.request`` 에 넘길 인자(``data``·``headers`` 등).

        Returns:
            성공한 응답.

        Raises:
            ValueError: ``max_retries`` 가 1 미만일 때.
            httpx.HTTPStatusError: 재시도로도 HTTP 오류가 풀리지 않을 때. 문구의
                DART API 키는 ``***`` 로 가린다.
            httpx.RequestError: 재시도로도 연결·전송 오류가 풀리지 않을 때.
        """
        return await self._request("POST", url, **kwargs)

    @staticmethod
    def make_id(source: str, unique_key: str) -> str:
        """소스 이름과 고유 키로 결정적인 ID 를 만든다.

        Deprecated:
            레포와 소비자 어디에서도 쓰지 않는다. 다음 릴리스에서 지운다.

        Args:
            source: ID 접두어로 쓸 소스 이름.
            unique_key: 해시할 고유 키.

        Returns:
            ``"<source>:<unique_key 의 MD5 앞 12자리>"``.
        """
        warnings.warn(
            "BaseScraper.make_id is deprecated and will be removed in the next release",
            DeprecationWarning,
            stacklevel=2,
        )
        h = hashlib.md5(unique_key.encode()).hexdigest()[:12]
        return f"{source}:{h}"

    @abstractmethod
    async def scrape(self) -> dict[str, Any]:
        """각 스크래퍼가 구현할 메인 수집 메서드.

        Returns:
            수집 결과 dict. 키는 스크래퍼마다 다르다.
        """
        ...

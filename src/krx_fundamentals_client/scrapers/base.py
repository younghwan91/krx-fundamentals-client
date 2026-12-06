from __future__ import annotations

import asyncio
import hashlib
import logging
import random
from abc import ABC, abstractmethod

import httpx

logger = logging.getLogger(__name__)


def parse_float(value: object) -> float | None:
    """쉼표 포함 숫자 문자열(또는 float/int)을 float으로 변환. 빈 값/``-``/``N/A``는 None."""
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "-", "N/A"):
        return None
    try:
        return float(text.replace(",", ""))
    except (ValueError, TypeError):
        return None


def parse_int(value: object, default: int | None = None) -> int | None:
    """쉼표 포함 숫자 문자열(또는 float/int)을 int로 변환. 실패 시 ``default``."""
    parsed = parse_float(value)
    return default if parsed is None else int(parsed)


#: 다시 보내면 결과가 달라질 수 있는 4xx.
#: 나머지 4xx(401·403·404 등)는 재시도하지 않고 바로 올린다.
RETRYABLE_4XX = frozenset({408, 429})


def describe_http_error(exc: BaseException) -> str:
    """로그에 남길 오류 요약. URL 은 넣지 않는다.

    DART 는 API 키를 쿼리(``crtfc_key``)로 보내므로 URL 이 로그에 남으면 키가 샌다.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


def _is_retryable(exc: httpx.HTTPError) -> bool:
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
    source: str
    base_url: str = ""
    min_delay: float = 0.5
    max_delay: float = 2.0
    timeout: float = 15.0
    max_retries: int = 3

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": random.choice(USER_AGENTS)},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def _throttle(self) -> None:
        delay = random.uniform(self.min_delay, self.max_delay)
        await asyncio.sleep(delay)

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        """요청을 보내고, 일시 오류(5xx·408·429·연결 실패)면 지수 백오프로 다시 보낸다.

        다른 4xx 는 다시 보내도 같으므로 바로 올리고, 마지막 시도 뒤에는 기다리지 않는다.
        로그에는 URL 의 쿼리(DART API 키)가 남지 않게 오류를 요약해 적는다.
        """
        if self.max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {self.max_retries}")
        client = await self.get_client()
        for attempt in range(1, self.max_retries + 1):
            try:
                await self._throttle()
                resp = await client.request(method, url, **kwargs)
                resp.raise_for_status()
                return resp
            except (httpx.HTTPStatusError, httpx.RequestError) as e:
                if attempt == self.max_retries or not _is_retryable(e):
                    raise
                wait = 2**attempt + random.random()
                logger.warning(
                    "[%s] %s %s attempt %d failed: %s, retry in %.1fs",
                    self.source, method, url, attempt, describe_http_error(e), wait,
                )
                await asyncio.sleep(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    async def fetch(self, url: str, **kwargs) -> httpx.Response:
        return await self._request("GET", url, **kwargs)

    async def fetch_post(self, url: str, **kwargs) -> httpx.Response:
        return await self._request("POST", url, **kwargs)

    @staticmethod
    def make_id(source: str, unique_key: str) -> str:
        h = hashlib.md5(unique_key.encode()).hexdigest()[:12]
        return f"{source}:{h}"

    @abstractmethod
    async def scrape(self) -> dict:
        """각 스크래퍼가 구현할 메인 수집 메서드. 결과를 dict로 반환."""
        ...

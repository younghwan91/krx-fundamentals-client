"""스크레이퍼 설정: 요청 속도·타임아웃·재시도, 엔드포인트 URL, DART 한도.

예전에는 각 스크레이퍼의 클래스 속성과 모듈 상수로 흩어져 있던 값을 한곳에 모은다.
스크레이퍼의 클래스 속성(``min_delay`` 등)은 여기 상수에서 값을 가져오므로 기본값의
출처는 이 모듈 하나다.

라이브러리는 환경변수를 읽지 않는다. 값을 바꾸려면 코드에서 ``HttpConfig`` 를 넘긴다::

    DartScraper(api_key="...", http=HttpConfig(0.5, 1.5, timeout=20.0))

이 모듈은 패키지의 다른 모듈을 import 하지 않는다(순환 import 방지).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True, slots=True)
class HttpConfig:
    """스크레이퍼 하나의 HTTP 요청 속도·타임아웃·재시도 설정.

    스크레이퍼 생성자에 ``http=`` 로 넘기면 그 인스턴스에만 적용된다. 클래스 기본값은
    바뀌지 않는다. 만든 뒤에는 바꿀 수 없다(frozen).

    Attributes:
        min_delay: 요청 전 무작위 지연의 하한(초). 0 이상.
        max_delay: 요청 전 무작위 지연의 상한(초). ``min_delay`` 이상.
        timeout: httpx 클라이언트 타임아웃(초). 0 보다 커야 한다.
        max_retries: 요청당 최대 시도 횟수(첫 시도 포함). 1 이상.
    """

    min_delay: float
    max_delay: float
    timeout: float = 15.0
    max_retries: int = 3

    def __post_init__(self) -> None:
        """값의 범위를 검사한다.

        Raises:
            ValueError: ``min_delay < 0``, ``max_delay < min_delay``, ``timeout <= 0``,
                ``max_retries < 1`` 중 하나라도 맞을 때.
        """
        if self.min_delay < 0:
            raise ValueError(f"min_delay must be >= 0, got {self.min_delay}")
        if self.max_delay < self.min_delay:
            raise ValueError(
                f"max_delay must be >= min_delay, got {self.max_delay} < {self.min_delay}"
            )
        if self.timeout <= 0:
            raise ValueError(f"timeout must be > 0, got {self.timeout}")
        if self.max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {self.max_retries}")


#: ``BaseScraper`` 기본값. 소스별 값이 없는 하위 클래스가 쓴다.
DEFAULT_HTTP = HttpConfig(0.5, 2.0)
#: ``DartScraper`` 기본값.
DART_HTTP = HttpConfig(0.3, 1.0)
#: ``NaverScraper``·``NaverConsensusScraper`` 기본값.
NAVER_HTTP = HttpConfig(0.3, 1.0)
#: ``KrxScraper`` 기본값. CSV 가 커서 타임아웃이 길다.
KRX_HTTP = HttpConfig(1.0, 3.0, timeout=30.0)

#: DART OpenAPI 기본 URL.
DART_BASE_URL = "https://opendart.fss.or.kr/api"
#: 네이버 증권 모바일 JSON API 기본 URL.
NAVER_BASE_URL = "https://m.stock.naver.com/api"
#: 네이버 증권 종목 자동완성(검색) URL.
NAVER_SEARCH_URL = "https://ac.stock.naver.com/ac"
#: KRX 정보데이터시스템 기본 URL.
KRX_BASE_URL = "http://data.krx.co.kr"
#: KRX OTP 발급 URL(1단계).
KRX_OTP_URL = f"{KRX_BASE_URL}/comm/fileDn/GenerateOTP/generate.cmd"
#: KRX CSV 다운로드 URL(2단계).
KRX_DOWNLOAD_URL = f"{KRX_BASE_URL}/comm/fileDn/download_csv/download.cmd"
#: KRX 요청에 붙이는 ``Referer`` 헤더 값.
KRX_REFERER = f"{KRX_BASE_URL}/contents/MDC/MDI/mdiLoader"


@dataclass(frozen=True, slots=True)
class DartLimits:
    """``DartScraper`` 의 캐시 주기와 배치 크기.

    ``scrapers/dart.py`` 의 ``CORP_MAP_TTL``·``CORP_MAP_RETRY_AFTER``·``MULTI_BATCH_SIZE`` 는
    :data:`DART_LIMITS` 의 별칭이다.

    Attributes:
        corp_map_ttl: corpCode 매핑을 다시 받는 주기. 0 보다 길어야 한다.
        corp_map_retry_after: corpCode 다운로드가 실패한 뒤 다시 시도하기까지의 간격.
            종목마다 수 MB ZIP 을 다시 받지 않게 한다. 음수가 아니어야 한다.
        multi_batch_size: ``fnlttMultiAcnt`` 1회 호출당 종목 상한. 초과하면 DART 가
            status 021("조회 가능한 회사 개수 초과")을 돌려준다. 1 이상.
    """

    corp_map_ttl: timedelta = timedelta(days=1)
    corp_map_retry_after: timedelta = timedelta(minutes=5)
    multi_batch_size: int = 100

    def __post_init__(self) -> None:
        """값의 범위를 검사한다.

        Raises:
            ValueError: ``corp_map_ttl`` 이 0 이하, ``corp_map_retry_after`` 가 음수,
                ``multi_batch_size`` 가 1 미만일 때.
        """
        if self.corp_map_ttl <= timedelta(0):
            raise ValueError(f"corp_map_ttl must be positive, got {self.corp_map_ttl}")
        if self.corp_map_retry_after < timedelta(0):
            raise ValueError(
                f"corp_map_retry_after must not be negative, got {self.corp_map_retry_after}"
            )
        if self.multi_batch_size < 1:
            raise ValueError(f"multi_batch_size must be >= 1, got {self.multi_batch_size}")


#: ``DartScraper`` 가 쓰는 한도 값.
DART_LIMITS = DartLimits()

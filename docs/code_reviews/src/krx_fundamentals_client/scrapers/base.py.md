# 코드 리뷰·데이터 흐름 명세 — `scrapers/base.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/scrapers/base.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`, H1·H2·H3 수정 직후) |
| 줄 수 | 132 |
| 읽은 방법 | `git show 745e543:<path>` 로만 읽었다. 테스트·인터프리터는 실행하지 않았다 |

## 1. 개요

### 1.1 역할

모든 스크레이퍼(`DartScraper`·`NaverScraper`·`NaverConsensusScraper`·`KrxScraper`)가 상속하는 공통 HTTP 계층이다.
인스턴스마다 `httpx.AsyncClient` 하나를 지연 생성해 재사용하고(`get_client`), 요청마다 무작위 지연(`_throttle`)을 둔 뒤
요청을 보내고, 2xx 가 아니면 `raise_for_status` 로 예외를 만든 다음, 5xx·408·429·전송 오류만 지수 백오프로 다시 보낸다(`_request`).
재시도 경고 로그에는 URL 쿼리(DART `crtfc_key`)가 들어가지 않도록 오류를 `HTTP <code>` 나 예외 클래스 이름으로 요약한다
(`describe_http_error`, AUDIT H1). 숫자 표시 문자열 파서 `parse_float`·`parse_int` 도 여기 있어 세 스크레이퍼가 함께 쓴다.
상태는 `_client` 하나뿐이며 캐시·저장은 없다.

### 1.2 공개 표면

| 종류 | 이름 | 줄 | 공개 여부 | 설명 |
|---|---|---|---|---|
| 모듈 변수 | `logger` | `base.py:11` | 내부 | `logging.getLogger("krx_fundamentals_client.scrapers.base")` |
| 함수 | `parse_float(value)` | `base.py:14-24` | 모듈 공개(패키지 `__all__` 아님) | 쉼표 숫자 문자열 → `float \| None` |
| 함수 | `parse_int(value, default=None)` | `base.py:27-30` | 모듈 공개 | `parse_float` 뒤 `int()` 버림 |
| 상수 | `RETRYABLE_4XX` | `base.py:35` | 모듈 공개 | `frozenset({408, 429})` |
| 함수 | `describe_http_error(exc)` | `base.py:38-45` | 모듈 공개 | 로그용 오류 요약(URL 없음) |
| 함수 | `_is_retryable(exc)` | `base.py:48-52` | private | 재시도 판정 |
| 상수 | `USER_AGENTS` | `base.py:55-60` | 모듈 공개 | 브라우저 UA 문자열 4개 |
| 클래스 | `BaseScraper(ABC)` | `base.py:63-132` | 패키지 공개(`krx_fundamentals_client.BaseScraper`, `__init__.py:25`) | 추상 기반 클래스 |
| 클래스 속성 | `source: str` | `base.py:64` | 공개 | 기본값 없음(선언만) |
| 클래스 속성 | `base_url = ""` | `base.py:65` | 공개 | base 자체는 쓰지 않는다 |
| 클래스 속성 | `min_delay = 0.5`, `max_delay = 2.0` | `base.py:66-67` | 공개 | 쓰로틀 범위(초) |
| 클래스 속성 | `timeout = 15.0` | `base.py:68` | 공개 | `AsyncClient` 타임아웃(초, connect/read/write/pool 공통) |
| 클래스 속성 | `max_retries = 3` | `base.py:69` | 공개 | 총 시도 횟수(재시도 횟수가 아니다) |
| 메서드 | `__init__()` | `base.py:71-72` | 공개 | `_client = None` |
| 메서드 | `get_client()` | `base.py:74-81` | 공개(async) | 클라이언트 지연 생성·재사용 |
| 메서드 | `close()` | `base.py:83-86` | 공개(async) | 클라이언트 닫기 |
| 메서드 | `_throttle()` | `base.py:88-90` | private(async) | 무작위 대기 |
| 메서드 | `_request(method, url, **kwargs)` | `base.py:92-116` | private(async) | 재시도 루프 |
| 메서드 | `fetch(url, **kwargs)` | `base.py:118-119` | 공개(async) | GET |
| 메서드 | `fetch_post(url, **kwargs)` | `base.py:121-122` | 공개(async) | POST |
| 정적 메서드 | `make_id(source, unique_key)` | `base.py:124-127` | 공개 | `"{source}:{md5[:12]}"` |
| 추상 메서드 | `scrape()` | `base.py:129-132` | 공개(async) | 서버 시절 계약(L9) |

### 1.3 호출자와 피호출자

- **피호출자(외부)**: `httpx.AsyncClient`(생성·`request`·`aclose`·`is_closed`), `httpx.Response.raise_for_status`,
  `asyncio.sleep`, `random.uniform`·`random.random`·`random.choice`, `hashlib.md5`, `logging`.
- **상속자**: `scrapers/dart.py` `DartScraper`, `scrapers/naver.py` `NaverScraper`·`NaverConsensusScraper`, `scrapers/krx.py` `KrxScraper`.
- **함수 호출자**:
  - `parse_float`: `dart.py:118,120,158,160,691`, `naver.py:8`(별칭 `_parse_float`; `:35,36,76,77,95,105,106,169`), `krx.py:16`(별칭; `:172-180,228,330`).
  - `parse_int`: `dart.py:230,690`, `naver.py:9`(별칭 `_parse_int`; `:132`), `krx.py:17`(별칭; `:286`).
  - `describe_http_error`: `base.py:113`, `dart.py:313,405,465,529,589,638,673,720`.
  - `fetch`: 모든 DART·네이버 호출. `fetch_post`: `krx.py:89,110`.
  - `close`: `easy.py:75,134,160,165`, `cli.py:174,246,267`, `examples/*`, `scripts/make_hero.py`.
  - `make_id`: 레포 안에서는 테스트만(`tests/test_edge_base.py`, `tests/test_scrapers.py`) — AUDIT L10.
  - `scrape`: 레포 안 호출 없음 — AUDIT L9.
- **외부 소비자**: quant-airflow 의 `NaverConsensusScraper`·`DartScraper` 가 이 클래스를 상속하므로 `_request` 의 재시도·로그 동작이
  그대로 소비자 동작이 된다. 시그니처를 바꾸지 않아도 재시도 정책 변경은 소비자 지연 시간·실패 모양을 바꾼다.

## 2. 함수·메서드별 상세

### 2.1 `parse_float(value: object) -> float | None` — `base.py:14-24`

| 줄 | 동작 |
|---|---|
| 16-17 | `value is None` → `None` |
| 18 | `text = str(value).strip()` — 숫자형(`int`·`float`)도 문자열로 바꾼 뒤 처리한다 |
| 19-20 | `text` 가 `""`·`"-"`·`"N/A"` 중 하나면 `None` (대소문자 구분: `"n/a"` 는 이 검사를 지나 `float` 변환에서 실패해 `None`) |
| 21-22 | `float(text.replace(",", ""))` — 쉼표는 위치와 관계없이 모두 지운다(`"1,2,3"` → `123.0`) |
| 23-24 | `ValueError`·`TypeError` → `None` |

- 반환: 정상 `float`, 그 밖에는 `None`. 예외를 내지 않는다.
- 경계 사례:
  - `"nan"`·`"inf"`·`"-inf"`·`"Infinity"` 는 `float` 가 받아 **`nan`/`inf` 를 그대로 돌려준다**(AUDIT L7).
  - `"1_000"` → `1000.0` (Python `float()` 가 밑줄 구분자를 받는다). `"１２３"`(전각 숫자) → `123.0` (`float()` 가 유니코드 숫자를 받는다).
  - `"(1,234)"`(회계식 음수)·`"−5"`(U+2212 마이너스)·`"1 234"` → `None`.
  - `True` → `str(True) == "True"` → `None`. `False` 도 `None` (bool 이 int 지만 문자열화가 먼저다).
  - `TypeError` 는 `str()` 이후라 발생할 수 없다(잡는 의미 없음, 무해).
- 부수효과 없음.

### 2.2 `parse_int(value: object, default: int | None = None) -> int | None` — `base.py:27-30`

| 줄 | 동작 |
|---|---|
| 29 | `parsed = parse_float(value)` |
| 30 | `parsed is None` 이면 `default`, 아니면 `int(parsed)` (0 쪽으로 버림: `"1,234.9"` → `1234`, `"-1.5"` → `-1`) |

- 반환: `int` 또는 `default`(기본 `None`). `"0"` 은 `0` 이며 `default` 로 바뀌지 않는다(`is None` 비교).
- 예외: `parsed` 가 `nan` 이면 `ValueError`, `inf` 면 `OverflowError` — AUDIT L7, `tests/test_edge_base.py::test_parse_int_non_finite_returns_default` 가 `xfail` 로 고정.
- 정밀도: `float` 를 거치므로 2^53(약 9.0e15)을 넘는 정수는 반올림된다. 상장주식수(최대 수십억)·원 단위 시가총액(수백조 = 1e14 대)은 안전 범위다.

### 2.3 `RETRYABLE_4XX` — `base.py:33-35`

`frozenset({408, 429})`. 4xx 가운데 다시 보내면 결과가 달라질 수 있는 코드(Request Timeout, Too Many Requests)만 담는다.
나머지 4xx 는 `_is_retryable` 이 False 를 돌려 바로 올라간다(AUDIT H3 수정분).

### 2.4 `describe_http_error(exc: BaseException) -> str` — `base.py:38-45`

| 줄 | 동작 |
|---|---|
| 43-44 | `httpx.HTTPStatusError` → `f"HTTP {exc.response.status_code}"` |
| 45 | 그 밖 → `type(exc).__name__` (예: `"ConnectError"`, `"ReadTimeout"`, `"JSONDecodeError"`) |

- URL·메시지·트레이스백을 넣지 않는다. httpx 의 `HTTPStatusError` 메시지는 `"... for url 'https://...?crtfc_key=...'"` 꼴이라
  `str(exc)` 를 찍으면 키가 샌다 — 이 함수가 그것을 막는다(AUDIT H1).
- 예외를 내지 않는다. 클래스 이름만으로는 `ConnectError` 의 원인(DNS·거부·TLS)을 구분할 수 없다(의도된 정보 손실).

### 2.5 `_is_retryable(exc: httpx.HTTPError) -> bool` — `base.py:48-52`

| 줄 | 동작 |
|---|---|
| 49-51 | `HTTPStatusError` 면 `code = status_code`; `not (400 <= code < 500) or code in RETRYABLE_4XX` |
| 52 | 그 밖(모든 `httpx.RequestError`) → `True` |

판정표:

| 입력 | 결과 |
|---|---|
| 5xx (500-599) | True |
| 408, 429 | True |
| 그 밖 4xx (400·401·403·404·409·410·422 …) | False |
| 3xx (Location 없는 최종 3xx 가 `raise_for_status` 에 걸린 경우) | True — 발견 B-9 |
| 1xx·600 이상(비표준) | True |
| `ConnectError`·`ConnectTimeout`·`ReadTimeout`·`WriteTimeout`·`PoolTimeout`·`ReadError`·`RemoteProtocolError` | True |
| `TooManyRedirects`·`UnsupportedProtocol`·`LocalProtocolError`·`DecodingError`·`ProxyError` (모두 `RequestError` 하위) | True — 결정적 오류도 재시도한다, 발견 B-1 |

### 2.6 `USER_AGENTS` — `base.py:55-60`

Chrome 131(Windows), Safari(macOS 14.5), Chrome 131(Linux), Firefox 132(Windows) 네 줄. `get_client` 가 클라이언트를 만들 때
한 번 고른다(요청마다가 아니라 클라이언트 수명 동안 고정). macOS 줄은 실제 Safari UA 에 있는 `Version/x.y` 토큰이 없다(Nit, B-13).

### 2.7 `BaseScraper` 클래스 속성 — `base.py:63-69`

| 속성 | 기본값 | 덮어쓰는 하위 클래스 |
|---|---|---|
| `source` | 없음(선언만) | dart `"dart"`, naver `"naver"`, consensus `"naver_consensus"`, krx `"krx"` |
| `base_url` | `""` | dart·naver·consensus·krx 각자 |
| `min_delay`/`max_delay` | 0.5 / 2.0 | dart 0.3/1.0 (`dart.py:237-238`), naver 0.3/1.0, consensus 0.3/1.0, krx 1.0/3.0 |
| `timeout` | 15.0 | krx 30.0 |
| `max_retries` | 3 | 없음 |

인스턴스 속성으로 덮어쓸 수 있다(`cli.py:163` 이 네이버 지연을 0.1~0.3 으로, 테스트가 0/0 으로). `timeout` 은 `get_client` 가
클라이언트를 만들 때만 읽으므로, 클라이언트가 생긴 뒤 바꾸면 반영되지 않는다(다음 `close()` → `get_client()` 까지).

### 2.8 `__init__(self) -> None` — `base.py:71-72`

`self._client: httpx.AsyncClient | None = None`. 네트워크 없음. 하위 클래스(`DartScraper`)는 `super().__init__()` 를 불러야 한다.

### 2.9 `get_client(self) -> httpx.AsyncClient` — `base.py:74-81`

| 줄 | 동작 |
|---|---|
| 75 | `_client is None` 또는 `_client.is_closed` 면 새로 만든다 |
| 76-80 | `httpx.AsyncClient(timeout=self.timeout, headers={"User-Agent": random.choice(USER_AGENTS)}, follow_redirects=True)` |
| 81 | `_client` 반환 |

- `await` 지점이 없어 asyncio 안에서 원자적이다 — `gather` 로 동시에 불러도 클라이언트는 하나만 생긴다.
- 기본 헤더는 `User-Agent` 하나. 요청별 `headers=` 는 httpx 가 병합한다(KRX `Referer`).
- `follow_redirects=True`: 리다이렉트를 따라간다(기본 최대 20회, 넘으면 `TooManyRedirects`). 303 이면 POST 가 GET 으로 바뀐다(httpx 동작).
- 클라이언트는 처음 요청을 보낸 이벤트 루프의 연결 풀을 쓴다. `asyncio.run` 을 두 번 걸쳐 같은 인스턴스를 쓰면 풀의 연결이
  닫힌 루프에 묶여 실패한다(AUDIT L3, `easy` 는 호출마다 새 인스턴스라 해당 없음).
- 외부에서 `_client.aclose()` 로 닫힌 경우 `is_closed` 검사로 새로 만든다.

### 2.10 `close(self) -> None` — `base.py:83-86`

| 줄 | 동작 |
|---|---|
| 84 | `_client` 가 있고 닫히지 않았으면 |
| 85-86 | `await aclose()` 후 `_client = None` |

- `_client` 가 이미 닫힌 상태면 아무것도 안 하고 참조도 남는다(무해 — `get_client` 가 새로 만든다).
- `aclose()` 가 예외를 내면 `_client` 가 남는다(드묾).
- 여러 번 불러도 안전하다(`test_close_without_client_is_noop`).
- `async with` 를 지원하지 않는다(`__aenter__`/`__aexit__` 없음, AUDIT L2).

### 2.11 `_throttle(self) -> None` — `base.py:88-90`

`delay = random.uniform(min_delay, max_delay)` 만큼 `asyncio.sleep`. **모든 시도 앞에서** 무조건 잔다(첫 요청 포함).

- 마지막 요청 시각을 기억하지 않는다. "요청 간격을 최소 N초로 유지"가 아니라 "요청 앞에 N초를 더한다"이다.
  같은 인스턴스로 `asyncio.gather` 를 쓰면 모든 코루틴이 동시에 자고 동시에 보낸다 → 속도 제한이 없어진다(발견 B-3, AUDIT M9 의 전제).
- `min_delay > max_delay` 여도 `random.uniform` 은 두 값 사이를 돌려준다. 음수면 `asyncio.sleep` 이 바로 돌아온다.
- 단일 요청 지연: 네이버 0.3~1.0초, KRX 1~3초, 기본 0.5~2초가 RTT 위에 더해진다.

### 2.12 `_request(self, method: str, url: str, **kwargs) -> httpx.Response` — `base.py:92-116`

| 줄 | 동작 |
|---|---|
| 98-99 | `max_retries < 1` → `ValueError("max_retries must be >= 1, got N")`. 클라이언트 생성·네트워크 전에 검사(AUDIT L6 해소) |
| 100 | `client = await self.get_client()` — 루프 시작 전에 한 번만 잡는다 |
| 101 | `for attempt in range(1, max_retries + 1)` |
| 103 | `await self._throttle()` (try 안) |
| 104 | `resp = await client.request(method, url, **kwargs)` — `params`·`data`·`headers`·`json` 등이 그대로 넘어간다 |
| 105 | `resp.raise_for_status()` — 2xx 가 아니면 `HTTPStatusError` (3xx 포함) |
| 106 | 2xx 면 `resp` 반환 |
| 107 | `HTTPStatusError`·`RequestError` 만 잡는다. 그 밖(`InvalidURL`, `RuntimeError`(닫힌 클라이언트), conftest 의 `RuntimeError`, `ValueError`)은 그대로 나간다 |
| 108-109 | 마지막 시도이거나 재시도 불가면 bare `raise` — 원래 예외·트레이스백 유지 |
| 110 | `wait = 2**attempt + random.random()` — 1차 [2,3), 2차 [4,5), 3차 [8,9) … |
| 111-114 | `logger.warning("[%s] %s %s attempt %d failed: %s, retry in %.1fs", source, method, url, attempt, describe_http_error(e), wait)` |
| 115 | `await asyncio.sleep(wait)` |
| 116 | `raise AssertionError("unreachable")` — 루프가 반드시 return 또는 raise 로 끝나므로 도달 불가(`pragma: no cover`) |

- 반환: 2xx `httpx.Response`(본문을 이미 읽은 상태).
- 예외:
  - `ValueError` — `max_retries < 1`.
  - `httpx.HTTPStatusError` — 재시도 불가 4xx(1회 시도 후), 또는 재시도 가능 코드가 마지막 시도까지 계속된 경우(마지막 응답의 예외).
  - `httpx.RequestError` 하위 — 마지막 시도의 전송 오류.
  - 그 밖 예외 — 첫 발생 즉시(재시도 없음, `test_request_non_httpx_error_is_not_retried`).
  - `TypeError` — `max_retries` 가 `2.0` 같은 float 이면 `range()` 에서(Nit, B-12).
  - `AttributeError` — `source` 를 정의하지 않은 하위 클래스가 재시도 경로에 들어가면 112줄 로그 인자에서(Nit, B-8). 원래 오류는 `__context__` 로만 남는다.
- 로그: 재시도할 때마다 WARNING 1줄. `url` 은 위치 인자로 받은 문자열 그대로다 — 스크레이퍼들은 쿼리를 `params=` 로 넘기므로
  로그 URL 에 키가 없다(`dart.py:311,399-401,453-456 …` 모두 `params={"crtfc_key": ...}`). 마지막 실패·재시도 불가 실패는 로그 없이 올라간다.
- 지연 상한(`max_retries=3`): 쓰로틀 3회 + 백오프 [2,3)+[4,5) = 6~8초 + 요청 3회(각 최대 `timeout`). 네이버 5xx 연속이면
  약 6.9~11초 + 3×RTT, 타임아웃 연속이면 최대 약 3×15+11 ≈ 56초. KRX 는 3×30+(3~9)+(6~8) ≈ 99~107초.
- H3 이전과의 차이: 401·403·404 가 1회 시도·쓰로틀 1회 뒤 바로 올라간다(이전에는 3회 + 2·4·8초 대기, 약 17초).
  KRX 403 이 `KrxBlockedError` 가 되기까지 약 1~3초(쓰로틀) + RTT 로 줄었다.

### 2.13 `fetch(self, url: str, **kwargs) -> httpx.Response` — `base.py:118-119`

`_request("GET", url, **kwargs)`. 반환·예외는 2.12 와 같다.

### 2.14 `fetch_post(self, url: str, **kwargs) -> httpx.Response` — `base.py:121-122`

`_request("POST", url, **kwargs)`. POST 도 같은 규칙으로 재시도한다(멱등이 아닌 POST 를 `ReadTimeout` 뒤 다시 보낸다 — KRX OTP 발급은 재발급이라 무해).

### 2.15 `make_id(source: str, unique_key: str) -> str` — `base.py:124-127`

`hashlib.md5(unique_key.encode()).hexdigest()[:12]` 앞에 `f"{source}:"`. 결정적이며 48비트 접두라 충돌 확률은 낮지만 0 은 아니다.
`unique_key` 가 `str` 이 아니면 `.encode` 에서 `AttributeError`. FIPS 모드 OpenSSL 에서는 `hashlib.md5()` 가 `usedforsecurity=False` 없이
거부될 수 있다(추정, 환경 의존). 레포 안 사용처 없음(AUDIT L10).

### 2.16 `scrape(self) -> dict` (abstract) — `base.py:129-132`

본문 `...`. 하위 클래스가 구현하지 않으면 인스턴스를 만들 수 없다(`TypeError: Can't instantiate abstract class`). 서버 시절 계약이며
레포 안에서 부르는 곳이 없다(AUDIT L9). 하위 클래스마다 반환 모양이 다르다: naver `{"ratios": []}`, consensus `{"consensus": []}`,
krx `{"ratios": list[InvestmentRatio], "sectors": list[SectorOverview]}`(모델 객체), dart 는 dict(dart.py, 이 문서 범위 밖).

## 3. 데이터 흐름 명세 — 요청 수명주기

### 3.1 상태도

```mermaid
stateDiagram-v2
    [*] --> Validate : fetch / fetch_post
    Validate --> Fail_ValueError : max_retries < 1
    Validate --> GetClient : max_retries >= 1
    GetClient --> Throttle : _client 재사용 또는 새 AsyncClient(UA, timeout, follow_redirects)
    Throttle --> Send : sleep(uniform(min_delay, max_delay))
    Send --> RaiseForStatus : 응답 수신
    Send --> Classify : httpx.RequestError (Connect/Read/Timeout/TooManyRedirects ...)
    Send --> Fail_Other : 그 밖 예외 (InvalidURL, RuntimeError ...)
    RaiseForStatus --> Success : 2xx
    RaiseForStatus --> Classify : 1xx/3xx/4xx/5xx → HTTPStatusError
    Classify --> Fail_Raise : attempt == max_retries
    Classify --> Fail_Raise : 4xx 이고 408·429 아님
    Classify --> Backoff : 그 밖 (5xx, 408, 429, 3xx, RequestError)
    Backoff --> Throttle : WARNING 로그(source, method, url, attempt, "HTTP 503"/"ConnectError", wait) → sleep(2**attempt + random())
    Success --> [*] : httpx.Response
    Fail_Raise --> [*] : 원래 예외 재발생 (로그 없음)
    Fail_ValueError --> [*]
    Fail_Other --> [*]
```

### 3.2 시간선(`max_retries=3`, 5xx 가 계속되는 경우)

```
t0 ─ throttle U(min,max) ─ req#1 → 503 ─ WARN attempt 1 ─ sleep [2,3)
   ─ throttle U(min,max) ─ req#2 → 503 ─ WARN attempt 2 ─ sleep [4,5)
   ─ throttle U(min,max) ─ req#3 → 503 ─ raise HTTPStatusError(503)   ← 대기 없음 (H3)
```

### 3.3 요청 데이터 흐름

| 단계 | 입력 | 출력 | 비고 |
|---|---|---|---|
| 호출 | `method`, `url`, `**kwargs`(`params`/`data`/`headers`) | — | 쿼리는 `params` 로 받아 로그에 남지 않는다 |
| 헤더 | 클라이언트 기본 `User-Agent` + 요청별 `headers` | 병합 헤더 | 요청별이 우선 |
| 전송 | httpx | `Response` 또는 `RequestError` | `timeout` 초 |
| 판정 | `raise_for_status` | 2xx 통과 / `HTTPStatusError` | |
| 재시도 | `_is_retryable` | 재시도 / 재발생 | |
| 반환 | `Response` | 호출자가 `.json()`·`.text`·`.content` 로 파싱 | 파싱 오류는 base 밖에서 생긴다 |

`parse_float`·`parse_int` 는 HTTP 와 무관한 변환 단계로, 하위 스크레이퍼 파서가 응답 값 → 모델 필드 변환에 쓴다
(필드별 표는 `naver.py.md`·`krx.py.md`).

## 4. 오류 처리 매트릭스

| 실패 종류 ＼ 메서드 | `_request`/`fetch`/`fetch_post` | `get_client` | `close` | `parse_float` | `parse_int` |
|---|---|---|---|---|---|
| `max_retries < 1` | `ValueError`, 네트워크 없음 | — | — | — | — |
| 연결 실패·타임아웃(`RequestError`) | 최대 `max_retries` 회, 마지막 예외 재발생 | — | — | — | — |
| `TooManyRedirects`·`UnsupportedProtocol` | 재시도 후 재발생(결정적인데도) | — | — | — | — |
| HTTP 5xx | 재시도 후 마지막 `HTTPStatusError` | — | — | — | — |
| HTTP 408·429 | 재시도(`Retry-After` 무시) 후 재발생 | — | — | — | — |
| HTTP 400·401·403·404 등 | 즉시 `HTTPStatusError`, 대기 없음 | — | — | — | — |
| 최종 3xx(Location 없음) | 재시도 후 `HTTPStatusError` | — | — | — | — |
| `InvalidURL`·닫힌 클라이언트 `RuntimeError` | 즉시 전파 | — | — | — | — |
| 취소(`CancelledError`) | 즉시 전파(대기 중이든 요청 중이든) | — | — | — | — |
| `source` 미정의 하위 클래스 | 재시도 경로에서 `AttributeError` | — | — | — | — |
| `aclose()` 예외 | — | — | 전파, `_client` 남음 | — | — |
| 빈 값·`-`·`N/A`·비숫자 | — | — | — | `None` | `default` |
| `"nan"`·`"inf"` | — | — | — | `nan`/`inf` 반환 | `ValueError`/`OverflowError` |

## 5. 발견 사항

이 커밋에서 확인된 수정: H1(재시도 로그가 `describe_http_error` 만 찍음, `base.py:111-114`), H3(4xx 즉시 실패·마지막 대기 없음,
`base.py:48-52,108-109`), L6(`max_retries < 1` → `ValueError`, `base.py:98-99`). 아래는 남은 것과 새로 찾은 것이다.

| # | 심각도 | 위치 | 내용 | 근거(코드) | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| B-1 | Low | `base.py:48-52` | 모든 `RequestError` 를 재시도한다. `TooManyRedirects`·`UnsupportedProtocol`·`LocalProtocolError`·`DecodingError` 는 다시 보내도 같아 3회 시도와 6~8초 대기를 낭비한다 | `return True` (52) | 아래 diff 1 | H3 확장(신규) |
| B-2 | Low | `base.py:110-115` | 429·503 의 `Retry-After` 를 무시하고 호출 전체 마감 시간이 없다 | `wait = 2**attempt + random.random()` | AUDIT L5 diff 와 같음 | L5 |
| B-3 | Low | `base.py:88-90` | 쓰로틀이 "요청 앞 무작위 대기"라 같은 인스턴스를 동시에 쓰면 속도 제한이 사라진다. 단일 요청에도 지연이 붙는다 | `await asyncio.sleep(delay)` — 마지막 요청 시각 없음 | 아래 diff 2 (인스턴스 락 + 다음 허용 시각) | M9 전제(신규) |
| B-4 | Low | `base.py:21-22,30` | `parse_float("nan"/"inf")` 가 비유한 값을 돌려주고 `parse_int` 는 예외 | `return float(text.replace(",", ""))`, `int(parsed)` | `math.isfinite` 검사(AUDIT L7 diff) | L7 |
| B-5 | Low | `base.py:63-86` | `async with` 미지원 | `__aenter__`/`__aexit__` 없음 | AUDIT L2 diff | L2 |
| B-6 | Low | `base.py:74-81` | 한 인스턴스를 여러 이벤트 루프에서 쓰면 실패 | 루프와 무관하게 `_client` 재사용 | 문서화 또는 루프 바뀌면 재생성 | L3 |
| B-7 | Low | `base.py:108-109` | 재발생하는 `HTTPStatusError` 의 `str()` 에 전체 URL(쿼리의 `crtfc_key` 포함)이 들어 있다. base 자신의 로그는 안전하지만 `fetch()` 를 직접 쓰거나 예외를 로깅하는 호출자는 키를 남길 수 있다 | bare `raise` — httpx 메시지 `"... for url '...?crtfc_key=...'"` | README 보안 절에 한 줄 추가, 또는 공개 메서드에서 URL 없는 예외로 감싸기(호환성 영향 있어 문서화 우선) | H1 잔여(신규) |
| B-8 | Nit | `base.py:64,112` | `source` 에 기본값이 없어 정의를 잊은 하위 클래스는 재시도 경로에서 `AttributeError` 로 원래 오류를 가린다 | `source: str` (선언만) | `source: str = "base"` 또는 로그에서 `getattr(self, "source", type(self).__name__)` | 신규 |
| B-9 | Nit | `base.py:51,105` | 최종 3xx(Location 없음)·1xx·비표준 코드도 재시도한다 | `not (400 <= code < 500) or ...` | `return code >= 500 or code in RETRYABLE_4XX` | H3 확장(신규) |
| B-10 | Nit | `base.py:23` | `TypeError` 를 잡지만 `str()` 이후라 발생하지 않는다. `"1_000"`·전각 숫자를 숫자로 받는다 | `except (ValueError, TypeError)` | 문서화만 | 신규 |
| B-11 | Nit | `base.py:124-127` | `make_id` 를 레포에서 안 쓰고, FIPS 빌드에서 `md5()` 가 거부될 수 있다(추정) | `hashlib.md5(unique_key.encode())` | `hashlib.md5(..., usedforsecurity=False)`, L10 대로 예고 후 삭제 | L10 |
| B-12 | Nit | `base.py:98,101` | `max_retries` 가 float 이면 `range()` 에서 `TypeError` | `range(1, self.max_retries + 1)` | `int(self.max_retries)` 또는 타입 검사 | 신규 |
| B-13 | Nit | `base.py:55-60` | UA 가 고정 버전이라 낡는다. macOS 줄에 `Version/` 토큰이 없다 | 57줄 | 주기적 갱신 또는 라이브러리 고유 UA | 신규 |
| B-14 | Nit | `base.py:100` | 클라이언트를 루프 전에 한 번 잡아, 다른 코루틴이 재시도 사이에 `close()` 하면 다음 시도가 `RuntimeError` 로 끝난다 | `client = await self.get_client()` | 무시 가능(정상 사용 아님) | 신규 |
| B-15 | Nit | `base.py:129-132` | 추상 `scrape()` 가 서버 시절 계약으로 남아 하위 클래스에 무의미한 구현을 강요한다 | `@abstractmethod async def scrape` | L9 대로 DeprecationWarning 뒤 추상 해제 | L9 |

diff 1 (B-1·B-9):

```diff
--- a/src/krx_fundamentals_client/scrapers/base.py
+++ b/src/krx_fundamentals_client/scrapers/base.py
+#: 다시 보내도 같은 전송 오류.
+_DETERMINISTIC_REQUEST_ERRORS = (
+    httpx.TooManyRedirects, httpx.UnsupportedProtocol,
+    httpx.LocalProtocolError, httpx.DecodingError,
+)
+
 def _is_retryable(exc: httpx.HTTPError) -> bool:
     if isinstance(exc, httpx.HTTPStatusError):
         code = exc.response.status_code
-        return not (400 <= code < 500) or code in RETRYABLE_4XX
-    return True
+        return code >= 500 or code in RETRYABLE_4XX
+    return not isinstance(exc, _DETERMINISTIC_REQUEST_ERRORS)
```

diff 2 (B-3, 기본 동작 유지: 순차 사용 시 지연 분포는 그대로):

```diff
     def __init__(self) -> None:
         self._client: httpx.AsyncClient | None = None
+        self._throttle_lock = asyncio.Lock()
+        self._next_request_at = 0.0
@@
     async def _throttle(self) -> None:
-        delay = random.uniform(self.min_delay, self.max_delay)
-        await asyncio.sleep(delay)
+        async with self._throttle_lock:
+            loop = asyncio.get_running_loop()
+            await asyncio.sleep(max(0.0, self._next_request_at - loop.time()))
+            self._next_request_at = loop.time() + random.uniform(self.min_delay, self.max_delay)
```

(`DartScraper.__init__` 는 `super().__init__()` 를 부른다(`dart.py:241`). `tests/test_edge_base.py` 의 `sleeps` 픽스처가
`base.asyncio` 를 `SimpleNamespace(sleep=...)` 로 바꾸므로 diff 2 를 넣으면 픽스처에 `Lock`·`get_running_loop` 도 넣어야 한다.)

## 6. 테스트 커버리지

| 대상 | 덮는 테스트 | 덮이지 않는 경로 |
|---|---|---|
| `parse_float` | `tests/test_edge_base.py::test_parse_float`(20개 매개변수), 간접: `test_scrapers.py` 네이버·DART 파서 테스트 | `"nan"`/`"inf"` 반환값 자체, `"1_000"`, 전각 숫자, bool |
| `parse_int` | `test_parse_int_truncates`, `test_parse_int_default`, `test_parse_int_zero_is_not_replaced_by_default`, `test_parse_int_non_finite_returns_default`(xfail, L7) | 2^53 초과 정밀도 |
| `RETRYABLE_4XX`/`_is_retryable` | `test_request_client_error_is_not_retried[400,401,403,404]`, `test_request_timeout_and_rate_limit_are_retried[408,429]`, `test_request_retries_after_http_status_error`(503), `test_request_exhausting_retries_on_status_raises_http_status_error`(500/502/503) | 3xx, `TooManyRedirects` 등 결정적 `RequestError` |
| `describe_http_error` | `test_describe_http_error`, `test_retry_log_does_not_contain_query_string` | 비 httpx 예외 이름 |
| `USER_AGENTS` | 없음 | 헤더가 실제로 붙는지 |
| `get_client`/`close` | `test_get_client_reuses_and_close_resets`, `test_close_without_client_is_noop`, 간접 `test_scrapers.py::test_*_init`(`_client is None`) | `timeout`·UA 설정값, 외부에서 닫힌 클라이언트 재생성(`is_closed` 분기), `aclose` 예외 |
| `_throttle` | 간접: `sleeps` 픽스처(min=max=0 이라 `[0.0]` 만 확인) | 0 이 아닌 범위, 동시 사용 |
| `_request` | `test_request_succeeds_first_try`, `test_request_retries_after_request_error`, `test_request_retries_after_http_status_error`, `test_request_exhausting_retries_reraises_last_exception`(마지막 대기 없음 확인), `test_request_client_error_is_not_retried`, `test_request_timeout_and_rate_limit_are_retried`, `test_request_zero_max_retries_is_rejected`, `test_retry_log_does_not_contain_query_string`, `test_request_exhausting_retries_on_status_raises_http_status_error`, `test_request_non_httpx_error_is_not_retried`, `test_request_respects_custom_max_retries`; 간접 `test_scrapers.py::test_naver_fetch_stock_info_none_when_integration_fails`(pytest-httpx 500, `max_retries=1`) | `source` 미정의 하위 클래스, float `max_retries`, 재시도 중 `close()`, 로그 레벨·형식 전체 |
| `fetch`/`fetch_post` | `test_fetch_and_fetch_post_pass_method_and_kwargs`, 간접 다수 | — |
| `make_id` | `test_make_id_is_deterministic_md5_prefix`, `test_make_id_handles_non_ascii_key`, `test_scrapers.py::test_base_scraper_make_id_deterministic`, `test_base_scraper_make_id_unique` | 비문자열 키 |
| `scrape`(abstract) | 간접: `_Dummy` 가 구현해야 인스턴스화된다 | `BaseScraper()` 직접 생성 거부 |

공통 장치: `tests/conftest.py::_no_network` 가 `AsyncHTTPTransport.handle_async_request` 를 `RuntimeError` 로 바꿔 실제 네트워크를 막는다.
`RuntimeError` 는 `_request` 가 잡지 않으므로 목이 빠진 테스트는 재시도 없이 바로 실패한다.

# 설정을 타입 있는 객체로, 이름 없는 튜플을 명시적 스키마로

## 문제

요청 속도·타임아웃·재시도·엔드포인트 URL·DART 캐시 주기 같은 설정이 스크레이퍼 클래스 속성과 모듈 상수로
흩어져 있었다. 기본값이 무엇인지 보려면 파일 네 개를 열어야 했고, 인스턴스마다 값을 바꾸는 방법은 "생성 뒤
속성을 직접 덮어쓴다" 뿐이었다. 값의 범위(예: `max_retries >= 1`)는 요청 때가 되어서야 검사했다.

API 경계의 반환값 일부는 이름 없는 튜플이었다. `NaverConsensusScraper.fetch_consensus` 의
`tuple[float | None, float | None, str | None]` 는 순서를 docstring 으로만 알 수 있었고, 유일한 소비자
quant-airflow 는 이를 풀어서(`a, b, c = ...`) 쓴다. CLI 는 `os.environ` 을 `main()` 안에서 바로 읽었다.

## 흩어져 있던 것 (변경 전 HEAD 09ba962 기준)

| 무엇 | 어디 |
|---|---|
| 기본 지연·타임아웃·재시도 `0.5`/`2.0`/`15.0`/`3` | `scrapers/base.py:125-128` |
| DART 지연 `0.3`/`1.0`, 기본 URL | `scrapers/dart.py:322-324` |
| 네이버 지연 `0.3`/`1.0`, 기본 URL (두 클래스에 같은 값 중복) | `scrapers/naver.py:207-209`, `:362-364` |
| 네이버 검색 URL 리터럴 | `scrapers/naver.py:266` |
| KRX 지연 `1.0`/`3.0`, 타임아웃 `30.0`, 기본 URL | `scrapers/krx.py:122-125` |
| KRX OTP·다운로드·Referer URL | `scrapers/krx.py:30-32` |
| corpCode TTL 1일, 실패 뒤 재시도 5분 | `scrapers/dart.py:47`, `:50` |
| `fnlttMultiAcnt` 배치 상한 100 | `scrapers/dart.py:99` |
| CLI `DART_API_KEY` 직접 읽기 | `cli.py:470` |
| CLI `--financials` 범위 `1`~`10` | `cli.py:498` |
| 이름 없는 튜플 반환 | `naver.py:44`(`parse_consensus`), `:63`(`parse_estimate`), `:252`(`search`), `:368`·`:391`(`fetch_*`), `dart.py:254`(`_parse_shares_outstanding`), `krx.py:91`·`:195`(`_parse_csv_rows`·`_fetch_stat_csv`), `cli.py:167`(`SORT_KEYS` 값) |

## 결정

### 1. `config.py` 에 frozen dataclass 로 모은다

- `HttpConfig(min_delay, max_delay, timeout=15.0, max_retries=3)` — `@dataclass(frozen=True, slots=True)`.
  `__post_init__` 이 `min_delay < 0`, `max_delay < min_delay`, `timeout <= 0`, `max_retries < 1` 이면
  `ValueError` 를 낸다. 잘못된 값이 요청 때가 아니라 만들 때 드러난다.
- 소스별 기본값 `DEFAULT_HTTP`·`DART_HTTP`·`NAVER_HTTP`·`KRX_HTTP`, URL `DART_BASE_URL`·`NAVER_BASE_URL`·
  `NAVER_SEARCH_URL`·`KRX_BASE_URL`·`KRX_OTP_URL`·`KRX_DOWNLOAD_URL`·`KRX_REFERER`.
- `DartLimits(corp_map_ttl, corp_map_retry_after, multi_batch_size)` 와 `DART_LIMITS`.
- `config.py` 는 패키지의 다른 모듈을 import 하지 않는다. `scrapers.base` 가 `config` 를 import 하므로 반대
  방향이 생기면 순환이 된다.

**pydantic 이 아니라 dataclass 인 이유.** 설정은 외부 JSON 을 파싱하지 않는다. 호출자가 코드에서 만든다.
pydantic 의 형 변환(`"0.3"` → `0.3`)은 여기서 이득이 없고 오히려 오타를 삼킨다. frozen dataclass 는 표준
라이브러리만으로 불변·해시 가능·`==` 비교가 되고, `slots=True` 로 오타 속성(`cfg.max_dealy = ...`)도 막는다.
검사는 `__post_init__` 네 줄이면 된다.

### 2. 스크레이퍼는 클래스 속성을 그대로 두고 값만 config 에서 가져온다

`BaseScraper.min_delay = DEFAULT_HTTP.min_delay`, `DartScraper.min_delay = DART_HTTP.min_delay` 처럼
클래스 속성의 값 출처만 바꿨다. 이름·값·"클래스 속성" 이라는 성질은 그대로다. 테스트(`KrxScraper().min_delay == 1.0`)와
사용자 코드(`naver.min_delay = 0.1`, `scraper.max_retries = 1`)가 그대로 돈다.

`BaseScraper.__init__(self, *, http: HttpConfig | None = None)` 를 더했다. `http` 를 주면 네 값을 인스턴스
속성으로 덮어쓰고, 안 주면 아무것도 하지 않는다(클래스 속성 그대로). `DartScraper.__init__(api_key, *, http=None)`
는 그대로 넘긴다. 키워드 전용이라 기존 위치 인자 호출(`DartScraper(key)`)과 겹치지 않는다.

읽기 전용 `http_config` 프로퍼티는 지금 속성값으로 `HttpConfig` 를 새로 만들어 돌려준다. 속성을 직접 바꾼
인스턴스도 실제 적용값을 보여 준다. 저장된 config 를 따로 들고 있지 않으므로 두 값이 어긋날 일이 없다.

`base.py` 의 재시도 루프는 여전히 `self.max_retries` 를 요청 때 검사한다. 생성 뒤 속성을 `0` 으로 바꾸는
경로가 남아 있기 때문이다. `asyncio.sleep` 도 모듈 전역 `asyncio` 로 호출한다(`tests/test_edge_base.py` 가
`base.asyncio` 를 바꿔 끼운다).

### 3. 튜플 반환은 `NamedTuple` 로

| 반환 | 스키마 | 필드 |
|---|---|---|
| `NaverScraper.search` 원소 | `SearchHit` | `code`, `name`, `market` |
| `parse_consensus`·`fetch_consensus` | `ConsensusSnapshot` | `target_price_mean`, `recommendation_mean`, `base_date` |
| `parse_estimate`·`fetch_estimate` | `EpsEstimate` | `fwd_eps`, `prev_eps`, `estimate_year` |
| `dart._parse_shares_outstanding` (비공개) | `dart._SharesRow` | `shares`, `stlm_dt`, `rcept_no` |
| `krx._parse_csv_rows`·`_fetch_stat_csv` (비공개) | `krx._CsvTable` | `headers`, `rows` |
| `cli.SORT_KEYS` 값 | `cli.SortKey` | `attr`, `descending` |

필드 순서는 예전 튜플 순서와 같다. 공개 셋은 `models/schemas.py` 에 두고 `krx_fundamentals_client` 에서 export 한다.

**pydantic 모델이 아니라 NamedTuple 인 이유.** 호환이다. quant-airflow 는 `target, recomm, base = await
scraper.fetch_consensus(t)` 처럼 풀어 쓰고, 테스트는 `== (None, None, None)` 으로 비교한다. NamedTuple 은
`tuple` 의 하위 클래스라 풀기·인덱싱·튜플 비교·`isinstance(x, tuple)` 이 모두 예전과 같다. pydantic 모델로
바꾸면 이 셋이 전부 깨진다. 값은 이미 파싱이 끝난 것이라 검증 계층도 필요 없다.

호출부는 일부러 풀기 그대로 뒀다(`easy.resolve_ticker`, `cli.resolve`). 테스트가 `naver.search` 를 평범한
튜플을 돌려주는 목으로 바꿔 끼우기 때문에, 호출부가 `.code` 를 쓰면 그 목이 깨진다. 사용자 코드에도 같은
목이 있을 수 있다.

### 4. CLI 설정은 `CliSettings.from_env`

`cli.CliSettings`(frozen dataclass, `dart_api_key: str`)와 `from_env(environ=None)` 를 더했다. `environ` 을
안 주면 `os.environ` 을 읽고, 값의 앞뒤 공백을 지우고, 없으면 빈 문자열이다. `main()` 은 이것만 부른다.
테스트는 dict 를 넘겨 환경을 건드리지 않고 검사한다.

`--financials` 범위는 `MIN_FINANCIAL_YEARS = 1`·`MAX_FINANCIAL_YEARS = 10` 상수로 옮기고, 오류 메시지와
`--help` 문구를 상수로 조립한다. 조립 결과는 예전 문자열과 한 글자도 다르지 않다("1~10 사이로 주세요 (DART 일일 호출 한도)").

### 5. 라이브러리는 여전히 환경변수를 읽지 않는다

`config.py` 는 상수와 dataclass 뿐이고 `os.environ` 을 보지 않는다. 환경변수를 읽는 곳은 여전히 `cli.py`
하나다(그 밖에는 레포 전용 `examples/`·`scripts/`). 이유는 2026-09 전환 때와 같다. 라이브러리가 환경변수를 읽으면
호출자(quant-airflow 의 키 순환)가 모르는 사이 값이 바뀐다. 설정은 호출자가 코드로 넘긴다.

## 호환 보장

- 시그니처는 키워드 전용 선택 인자(`http=`)만 더했다. 이름·순서·기본값을 바꾼 인자는 없다.
- 클래스 속성 `source`·`base_url`·`min_delay`·`max_delay`·`timeout`·`max_retries` 는 모든 스크레이퍼에서
  같은 값의 클래스 속성이다. 네이버 두 클래스와 DART 는 예전에 상속받던 `timeout`·`max_retries` 를 이제
  명시적으로 갖지만 값은 같다.
- 모듈 상수 `CORP_MAP_TTL`·`CORP_MAP_RETRY_AFTER`·`MULTI_BATCH_SIZE`·`REPORT_CODE`·`QUOTA_EXHAUSTED_STATUS`
  (`scrapers/dart.py`), `RETRYABLE_4XX`(`scrapers/base.py`), `OTP_URL`·`DOWNLOAD_URL`·`REFERER`(`scrapers/krx.py`)
  는 같은 모듈에 같은 값으로 남는다. 앞의 셋과 KRX URL 셋은 config 를 가리키는 별칭이다. 사용처는 여전히
  모듈 전역 이름을 요청 때 읽으므로 이 이름을 monkeypatch 하는 코드도 그대로 동작한다.
- 튜플 반환은 `tuple` 의 하위 클래스라 풀기·인덱싱·비교가 같다. 사용자에게 보이는 메시지 문구는 바뀌지 않았다.
- 검증은 `tests/test_config.py` 가 한다. 소스별 기본값이 예전 클래스 속성값과 같은지, `http=` 가 인스턴스에만
  적용되는지, 새 스키마가 튜플처럼 동작하는지, `CliSettings`·`_years_arg` 문구·`SORT_KEYS` 를 본다.

호환상 남는 위험은 하나다. 반환값의 `type(x) is tuple` 검사나 `repr` 문자열 비교는 달라진다
(`ConsensusSnapshot(target_price_mean=..., ...)`). 알려진 사용처에는 없다.

## 일부러 그대로 둔 것

- **`REPORT_CODE`·`CORP_CLS_TO_MARKET`·`ACCOUNT_MAP`·`SHARES_REPORT_FALLBACK`·`YOY_FIELDS`(dart.py),
  `MARKET_CODE`(krx.py).** 설정이 아니라 DART·KRX 프로토콜의 표다. 호출자가 바꿀 이유가 없고, 바꾸면 파싱이 틀린다.
  쓰는 코드 옆에 두는 편이 읽기 쉽다.
- **`QUOTA_EXHAUSTED_STATUS`(`"020"`)·`RETRYABLE_4XX`(408·429)·`USER_AGENTS`.** 같은 이유로 프로토콜 규칙이다.
- **`cli.ROWS`·`FIN_COLUMNS`(라벨, 포맷 함수) 튜플.** 모듈 안에서만 쓰는 표 정의다. 이름 붙인 타입으로 바꿔도
  읽기가 나아지지 않는다.
- **`cli.run` 의 `naver.min_delay, naver.max_delay = 0.1, 0.3`.** `NaverScraper(http=...)` 로 바꾸면
  `tests/test_cli.py` 가 `cli.NaverScraper` 를 `lambda: inst` 로 바꿔 끼우는 지점이 인자를 받지 못해 깨진다.
  인스턴스 속성 덮어쓰기는 여전히 지원하는 경로라 그대로 둔다.
- **DART 사업보고서 코드 `"11011"` 리터럴(`fetch_dividends`·`fetch_shareholders`·`fetch_executives`).** 동작은
  `REPORT_CODE[ReportType.ANNUAL]` 과 같지만 이번 범위(설정·경계 타입)가 아니다.
- **`DartLimits` 를 인스턴스별로 넘기는 인자.** 사용처가 없다. 모듈 상수로만 둔다.

# ARCHITECTURE

DART OpenAPI·네이버 금융·KRX 정보데이터시스템에서 국내 기업 펀더멘탈을 받아 Pydantic 모델로 돌려주는
**클라이언트 라이브러리**의 구조 문서다. 스크레이퍼별 수집 단위, 랭킹·스크리닝, DART `corp_code` 호출 순서는
[docs/architecture.md](docs/architecture.md)에 있고 여기서 반복하지 않는다. KRX 차단 추적은
[docs/krx-blocked.md](docs/krx-blocked.md)에 있다.

## 1. 요약과 설계 원칙

한 줄 요약: 호출할 때마다 소스에 HTTP 요청을 보내 응답을 파싱하고, 그 결과를 모델로 즉시 돌려주는 상태 없는 라이브러리다.

- **서버가 아니다.** FastAPI·캐시·스케줄러를 걷어냈다(fec1bcb). DB·디스크 캐시·백그라운드 작업이 없다.
  인스턴스 메모리에 남는 것은 `httpx.AsyncClient` 하나와 `DartScraper` 의 `corp_code` 매핑뿐이다.
- **상태·저장은 호출자 몫이다.** 반복 조회 결과의 보관, 키 순환, 유니버스 선정은 호출자(예: quant-airflow)가 한다.
- **값을 지어내지 않는다.** 소스가 주지 않은 항목은 `None` 이다. 네이버는 ROE·부채비율을 주지 않으므로
  `InvestmentRatio.roe`·`debt_ratio` 는 늘 `None` 이다. 발행주식수 라벨이 애매하면 값을 버린다(`_parse_shares_outstanding`).
- **실패를 빈 결과와 구분한다.**

| 예외 | 정의 위치 | 언제 |
|---|---|---|
| `DartQuotaExceededError(Exception)` | `scrapers/dart.py` | DART status `020`(일한도 소진). `_check_response` 가 던진다 |
| `DartKeyError(ValueError)` | `easy.py` | 키가 비었거나 `corpCode.xml` 매핑을 못 받음. `open_dart` 가 던진다 |
| `StockNotFoundError(LookupError)` | `easy.py` | 종목명이 0개 또는 여러 종목에 걸림(`.query`, `.candidates`). `resolve_ticker` 가 던진다 |
| `KrxBlockedError(RuntimeError)` | `scrapers/krx.py` | OTP 응답 `LOGOUT`, 또는 OTP·CSV 단계 HTTP 401/403 |

예외가 아닌 실패(공시 없음 `013`, 그 밖의 non-`000` status, 재시도 뒤 네트워크 실패)는 `None`·`[]` 로 돌아간다.
DART status 를 직접 구분하려면 `fetch_financials`·`fetch_financials_batch`·`fetch_shares_outstanding`·`fetch_dividends` 에
`on_status(status, context)` 콜백을 넘긴다.

주의: `DartKeyError` 는 동기 헬퍼·CLI(`easy.open_dart`)에서만 난다. `DartScraper` 를 직접 쓰면 틀린 키는
`load_corp_codes()` 가 빈 dict 를 돌려주고 이후 모든 조회가 `None` 이다. 까닭은 경고 로그와 `on_status`(예: `010`)로 알린다.

## 2. 데이터 흐름

입력(종목명 또는 6자리 코드, 연도, DART 키) → 처리(이름 해석, `corp_code` 매핑, 쓰로틀·재시도 HTTP, 파싱) →
출력(Pydantic 모델 → `to_dataframe` 또는 CLI 표·CSV·JSON).

이름 해석은 두 가지다. `easy.resolve_ticker` 는 엄격하다(정확히 같은 이름 → 검색 결과 1건 → 아니면 `StockNotFoundError`).
`cli.resolve` 는 너그럽다(정확히 같은 이름, 없으면 첫 결과). 둘 다 `is_ticker`(`\d[0-9A-Z]{5}`, 첫 글자는 숫자)면 검색하지 않는다.

### CLI 투자지표 (`krx-fundamentals 삼성전자 000660 [--json|--csv] [--sort ...]`)

```text
cli.main ─ argparse ─ stdout_needs_ascii()
  └ asyncio.run(run)
      ├ NaverScraper()  (인스턴스 지연 0.1~0.3초로 덮어씀)
      ├ resolve(naver, q) ─ is_ticker | NaverScraper.search ─ same_name   (못 찾으면 stderr, 계속)
      ├ NaverScraper.fetch_batch(tickers) ─ fetch_stock_info ×N
      │     └ GET /stock/{t}/basic + /stock/{t}/integration ─ parse_total_infos ─ InvestmentRatio
      ├ sort_ratios(--sort)
      └ render_table (표 + 출처 줄)  |  print_models(InvestmentRatio, json|csv)
종료 코드: 지표가 하나라도 있으면 0, 없으면 1
```

### CLI 재무제표 (`krx-fundamentals 삼성전자 --financials N`)

```text
cli.main ─ _years_arg (MIN~MAX_FINANCIAL_YEARS, 1~10) ─ CliSettings.from_env().dart_api_key (없으면 안내 후 2, --sort 와 같이 쓰면 argparse 오류)
  └ asyncio.run(run_financials)
      ├ NaverScraper ─ easy.resolve_ticker (StockNotFoundError → stderr, 그 종목 건너뜀)
      ├ easy.open_dart(api_key) ─ DartScraper.load_corp_codes   (DartKeyError·DartQuotaExceededError → 1)
      ├ easy.fetch_financials_by_year(dart, codes, range(올해-N, 올해)) ─ 연도마다 fetch_financials_batch 한 번
      └ render_financials (연도·매출액·영업이익·순이익·부채비율) | print_models(FinancialStatement, json|csv)
```

종료 코드: 받을 것을 다 받았으면 0. 키 오류·일한도 소진·실패한 요청이 있거나 보일 것이 없으면 1(받은 만큼은 출력한다)

부채비율은 CLI 에서 `debt_ratio(fs)` = 부채총계 / 자본총계 × 100 으로 계산한다(자본 0 이하면 `None`).

### `easy.get_ratios(stocks)`

```text
get_ratios ─ _as_list ─ _run(_ratios(...))
  _run: 돌고 있는 루프가 없으면 asyncio.run, 있으면(Jupyter) ThreadPoolExecutor(1) 에서 asyncio.run
  _ratios ─ NaverScraper ─ resolve_ticker ×N (중복 제거) ─ fetch_batch ─ close
  → list[InvestmentRatio]; 지표를 못 받은 코드는 warnings.warn(UserWarning)
```

### `easy.get_financials(stock, years, api_key=...)` / `get_dividends`

```text
get_financials ─ _as_list, _as_years ─ _run(_financials(stocks, years, api_key, report_type, failures))
get_dividends  ─ _as_years           ─ _run(_dart_by_year(stock, years, api_key, fetch, failures))
  ├ _open_for: 키가 비면 네트워크 전에 DartKeyError ─ NaverScraper ─ resolve_ticker ─ close
  │            ─ open_dart(api_key) ─ DartScraper.load_corp_codes (빈 매핑 → DartKeyError)
  ├ get_financials: fetch_financials_by_year ─ 연도마다 fetch_financials_batch(tickers, y) 한 번
  │ get_dividends:  fetch_dividends(ticker, y) for y in years
  └ close; 공시가 없는 해는 빠지고, 요청이 실패한 해는 failures 에 모아 UserWarning
```

### 스크레이퍼 직접 호출 (async)

```text
호출자 ─ DartScraper(api_key) ─ fetch_company | fetch_financials | fetch_financials_batch
       │                        | fetch_shares_outstanding | fetch_dividends | fetch_shareholders | fetch_executives
       ├ NaverScraper() ─ fetch_stock_info | fetch_batch | search
       ├ NaverConsensusScraper() ─ fetch_consensus | fetch_estimate  (ConsensusSnapshot·EpsEstimate NamedTuple, 원소마다 None 가능)
       ├ KrxScraper() ─ fetch_investment_ratios | fetch_market_cap | fetch_listed_shares | fetch_sectors
       │                → KrxBlockedError
       └ 결과 list[InvestmentRatio] ─ screen_stocks / rank_stocks (순수 함수) ─ to_dataframe
호출자가 끝나면 await scraper.close()
```

## 3. 모듈 의존성과 호출 그래프

### import 관계 (패키지 안, 순환 없음)

```text
__init__ ──► config, easy, frame, screening, models.schemas, scrapers.{base,dart,krx,naver}
cli      ──► easy, models.schemas, scrapers.dart (DartQuotaExceededError), scrapers.naver
easy     ──► models.schemas, scrapers.dart, scrapers.naver
screening ─► models.schemas
frame    ──► pydantic  (pandas 는 to_dataframe 안에서만 import)
scrapers.dart | naver | krx ──► config, scrapers.base, models.schemas
scrapers.base ──► httpx, config
models.schemas ──► pydantic
config   ──► (표준 라이브러리만. 패키지 안 모듈을 import 하지 않는다)
```

`models/__init__.py`·`scrapers/__init__.py` 는 비어 있다. 외부 런타임 의존은 `httpx`·`pydantic` 이고, 표준 라이브러리
`zipfile`·`xml.etree`(corpCode)·`csv`(KRX)·`re`(네이버 표시 문자열)로 파싱한다.

### 공통 HTTP 경로 (`scrapers/base.py`)

```text
BaseScraper.fetch(url) | fetch_post(url) ─ _request(method)
  ├ get_client(): httpx.AsyncClient(timeout, User-Agent=USER_AGENTS 중 무작위, follow_redirects=True), 재사용
  └ for attempt in 1..max_retries:
        _throttle()  (random.uniform(min_delay, max_delay) 초 대기. fetch_batch 안이면 _Pacer 로 출발 간격을 맞춘다)
        client.request ─ _raise_for_status (예외 문구의 DART 키를 가린다)
        5xx·408·429·RequestError → 2**attempt + random() 초(429·503 에 Retry-After 가 오면 그 시간, 최대 60초)
                                    대기 후 재시도 (마지막 시도 뒤에는 기다리지 않는다)
    그 밖의 4xx 는 바로, 마지막 시도의 예외는 그대로 올린다. 로그에는 URL 대신 describe_http_error(e) 를 적는다
```

### DART 재무제표

```text
DartScraper.fetch_financials(ticker, year, report_type, on_status)
  ├ _require_corp_code ─ _check_api_key ─ _get_corp_code ─ (잠금 안에서, _corp_map_due 면) load_corp_codes
  ├ fetch(base_url/fnlttSinglAcnt.json, crtfc_key·corp_code·bsns_year·reprt_code=REPORT_CODE[...])
  ├ _check_response(data, context, on_status)   020 → DartQuotaExceededError, 그 밖 non-000 → None
  └ _build_financial_statement(list) → FinancialStatement (currency 는 고른 행의 통화)
      ├ _select_statement_rows  연결(CFS)에 값이 있으면 연결만, 없으면 개별(OFS)만
      └ _parse_financial_rows   ACCOUNT_MAP 으로 계정명 → 필드, frmtrm_amount → *_prior, _calc_yoy → *_yoy
fetch_financials_batch: MULTI_BATCH_SIZE(100) 단위로 fnlttMultiAcnt.json, corp_code 별로 묶어 같은 파서
fetch_shares_outstanding: SHARES_REPORT_FALLBACK(사업→3분기→반기→1분기) 순으로 stockTotqySttus.json ─ _parse_shares_outstanding
  (공시 없음 013 이거나 보통주 행을 못 정하면 다음 보고서, 요청 실패·다른 오류 status 면 None)
fetch_dividends: alotMatter.json(reprt_code 11011) ─ _parse_dividend_rows ─ _dividend_row_value
```

`_get_corp_code` 는 `asyncio.Lock` 안에서 `_corp_map_due` 를 보고 `load_corp_codes` 를 부른다. 매핑이 비었거나
`CORP_MAP_TTL`(1일)이 지났으면 받고, 다운로드가 실패하면 `CORP_MAP_RETRY_AFTER`(5분) 동안 다시 받지 않는다.
동시에 불려도 한 번만 받는다(`load_corp_codes` 를 직접 부르면 실패했을 때는 부를 때마다 다시 받는다). 한도 소진(020)이면 같은 키로는 그 5분 동안 다시 묻지 않고
`DartQuotaExceededError` 를 올린다. 호출자가 `_corp_map` 을 직접 채우면(받은 시각 없음) 그대로 쓴다.

### 네이버·KRX

```text
NaverScraper.fetch_stock_info ─ fetch(/stock/{t}/basic) + fetch(/stock/{t}/integration)
  ─ _detect_market ─ parse_total_infos ─ parse_unit_number | parse_krw_eok(억원) ─ InvestmentRatio
NaverScraper.search ─ fetch(NAVER_SEARCH_URL) ─ nationCode == "KOR" 만 → [SearchHit(code, name, Market|None)]
NaverConsensusScraper.fetch_consensus ─ /integration ─ parse_consensus
NaverConsensusScraper.fetch_estimate  ─ /finance/annual ─ parse_estimate
KrxScraper.fetch_* ─ _fetch_stat_csv ─ _get_otp (POST) ─ _download_csv (POST) ─ _decode_csv ─ _parse_csv_rows → _CsvTable(headers, rows)
```

## 4. 외부 의존 명세

### 엔드포인트

| 소스 | 클래스 | 메서드·URL | 인증 |
|---|---|---|---|
| DART | `DartScraper` | GET `https://opendart.fss.or.kr/api` + `/corpCode.xml`(ZIP), `/company.json`, `/fnlttSinglAcnt.json`, `/fnlttMultiAcnt.json`, `/stockTotqySttus.json`, `/alotMatter.json`, `/hyslrSttus.json`, `/exctvSttus.json` | 쿼리 `crtfc_key` |
| 네이버 | `NaverScraper`·`NaverConsensusScraper` | GET `https://m.stock.naver.com/api/stock/{ticker}/basic`, `/integration`, `/finance/annual` | 없음 |
| 네이버 검색 | `NaverScraper.search` | GET `https://ac.stock.naver.com/ac?q=…&target=stock` | 없음 |
| KRX | `KrxScraper` | POST `http://data.krx.co.kr/comm/fileDn/GenerateOTP/generate.cmd` → POST `http://data.krx.co.kr/comm/fileDn/download_csv/download.cmd` (헤더 `Referer: http://data.krx.co.kr/contents/MDC/MDI/mdiLoader`). 통계 코드 `MDCSTAT03501`(PER·PBR), `MDCSTAT01501`(시세·시총·상장주식수), `MDCSTAT03901`(업종) | 없음. 현재 차단 |

DART `reprt_code`: 사업 `11011`, 반기 `11012`, 1분기 `11013`, 3분기 `11014` (`REPORT_CODE`).

### 설정 (`config.py`)

설정 기본값의 출처는 `krx_fundamentals_client/config.py` 하나다. 이 모듈은 상수와 frozen dataclass 뿐이고
패키지의 다른 모듈을 import 하지 않으며 환경변수를 읽지 않는다. 설계 근거는
[docs/superpowers/specs/2026-12-07-typed-configs-and-schemas-design.md](docs/superpowers/specs/2026-12-07-typed-configs-and-schemas-design.md).

| 이름 | 종류 | 쓰는 곳 |
|---|---|---|
| `HttpConfig(min_delay, max_delay, timeout=15.0, max_retries=3)` | frozen dataclass, 만들 때 범위 검사(`ValueError`) | 스크레이퍼 생성자 `http=`, `BaseScraper.http_config` |
| `DEFAULT_HTTP`·`DART_HTTP`·`NAVER_HTTP`·`KRX_HTTP` | `HttpConfig` 상수 | 각 스크레이퍼 클래스 속성의 값 |
| `DART_BASE_URL`·`NAVER_BASE_URL`·`NAVER_SEARCH_URL`·`KRX_BASE_URL`·`KRX_OTP_URL`·`KRX_DOWNLOAD_URL`·`KRX_REFERER` | `str` 상수 | `base_url` 클래스 속성, `NaverScraper.search`, `krx.OTP_URL`·`DOWNLOAD_URL`·`REFERER`(별칭) |
| `DartLimits`·`DART_LIMITS` | frozen dataclass·상수 | `dart.CORP_MAP_TTL`(1일)·`CORP_MAP_RETRY_AFTER`(5분)·`MULTI_BATCH_SIZE`(100) 별칭 |

CLI 만 환경변수를 읽는다. `cli.CliSettings.from_env(environ=None)` 가 `DART_API_KEY` 를 읽어 앞뒤 공백을 지운다.
`--financials` 범위는 `cli.MIN_FINANCIAL_YEARS`·`MAX_FINANCIAL_YEARS`(1·10)다.

DART·KRX 프로토콜 표(`REPORT_CODE`·`ACCOUNT_MAP`·`CORP_CLS_TO_MARKET`·`MARKET_CODE`·`QUOTA_EXHAUSTED_STATUS`·
`RETRYABLE_4XX`)는 설정이 아니어서 쓰는 모듈에 그대로 있다.

### 요청 속도·재시도 (클래스 속성, 인스턴스에서 덮어쓸 수 있다)

| 클래스 | `min_delay` | `max_delay` | `timeout` | `max_retries` | 값의 출처 |
|---|---|---|---|---|---|
| `BaseScraper`(기본값) | 0.5 | 2.0 | 15.0 | 3 | `DEFAULT_HTTP` |
| `DartScraper` | 0.3 | 1.0 | 15.0 | 3 | `DART_HTTP` |
| `NaverScraper` | 0.3 | 1.0 | 15.0 | 3 | `NAVER_HTTP` |
| `NaverConsensusScraper` | 0.3 | 1.0 | 15.0 | 3 | `NAVER_HTTP` |
| `KrxScraper` | 1.0 | 3.0 | 30.0 | 3 | `KRX_HTTP` |

인스턴스별로 바꾸는 방법은 둘이다. 생성자에 `http=HttpConfig(...)`(키워드 전용, `DartScraper(api_key, http=...)`)를
넘기면 네 값을 인스턴스 속성으로 덮어쓴다. 만든 뒤 속성을 직접 바꿔도 된다(`naver.min_delay = 0.1`). 어느 쪽이든
클래스 기본값은 그대로고, `scraper.http_config` 가 지금 적용값을 `HttpConfig` 로 돌려준다.

요청마다 앞에 `uniform(min_delay, max_delay)` 초를 쉬고, 실패하면 `2**attempt + random()` 초(기본 3회 시도면 약 2·4초)를 쉰다.
429·503 에 초 단위 `Retry-After` 가 오면 대신 그 시간(최대 60초)을 쉰다. CLI 투자지표 경로만 `NaverScraper` 인스턴스 지연을
0.1~0.3초로 줄인다. 요청은 기본이 순차이고, `NaverScraper.fetch_batch(concurrency=...)` 만 여러 종목을 함께 진행한다
(요청 시작 간격은 `min_delay` 이상으로 유지).

### 데이터베이스·파일시스템

- DB: 없다.
- 런타임 파일 I/O: 없다. 라이브러리와 CLI 는 파일을 쓰지 않는다(CLI 는 stdout·stderr 만). `corp_code` 매핑은 인스턴스 메모리에만 있다.
- 파일을 쓰는 것은 레포 전용 스크립트뿐이다.
  - `scripts/make_hero.py` → `docs/images/hero-light.png`·`hero-dark.png`·`hero-data.json` (DART·네이버 실조회, `--from-json` 이면 그림만)
  - `scripts/make_social.py` → `docs/images/social-preview.png` (Playwright, 네트워크 없음)

### 환경변수

| 변수 | 읽는 곳 |
|---|---|
| `DART_API_KEY` | `cli.py`(`--financials` 일 때만, `CliSettings.from_env`), `examples/_display.py`(`require_dart_api_key`), `scripts/make_hero.py` |
| (없음) | 라이브러리 모듈(`easy`·`scrapers`·`frame`·`screening`)은 환경변수를 읽지 않는다. 키는 `DartScraper(api_key=...)`·`api_key=` 인자로만 받는다 |
| `GITHUB_REF_NAME` | `publish.yml` 태그·버전 대조 |
| `ALLOWED_EMAILS`·`OWNER_NAME` | `commit-identity.yml` 커밋 신원 검사 |

레포 루트 `.env` 의 `REDIS_URL`·`CORS_ORIGINS` 는 서버 시절 잔재로 코드가 읽지 않는다.

### 공개 API (`__all__`)

| 이름 | 모듈 | 용도 |
|---|---|---|
| `get_ratios` | `easy` | 종목명·코드 → `list[InvestmentRatio]` (동기, 네이버, 키 불필요) |
| `get_financials` | `easy` | 종목 하나 또는 여러 개·연도들 → `list[FinancialStatement]` (동기, DART) |
| `get_dividends` | `easy` | 종목 하나·연도들 → `list[Dividend]` (동기, DART) |
| `StockNotFoundError` | `easy` | 종목명을 하나로 정하지 못함 |
| `DartKeyError` | `easy` | DART 키가 비었거나 틀림 |
| `to_dataframe` | `frame` | 모델(들) → pandas DataFrame, `[pandas]` 필요 |
| `screen_stocks` | `screening` | `list[InvestmentRatio]` 조건 필터 (순수 함수) |
| `rank_stocks` | `screening` | `RankingMetric` 기준 정렬, 값 없는 종목 제외 (순수 함수) |
| `BaseScraper` | `scrapers.base` | 공통 httpx 클라이언트·쓰로틀·재시도 추상 클래스 |
| `DartScraper` | `scrapers.dart` | DART 기업개황·재무제표·발행주식수·배당·대주주·임원 (async) |
| `DartQuotaExceededError` | `scrapers.dart` | DART 일한도 소진(020) |
| `NaverScraper` | `scrapers.naver` | 네이버 투자지표·종목 검색 (async) |
| `NaverConsensusScraper` | `scrapers.naver` | 네이버 목표주가·투자의견·추정 EPS (async) |
| `KrxScraper` | `scrapers.krx` | KRX 전종목 CSV (차단됨) |
| `KrxBlockedError` | `scrapers.krx` | KRX 차단 |
| `Company`·`FinancialStatement`·`SharesOutstanding`·`InvestmentRatio`·`Dividend`·`Shareholder`·`Executive`·`SectorOverview` | `models.schemas` | 결과 모델 |
| `Market`·`ReportType`·`RankingMetric` | `models.schemas` | `StrEnum` (`kospi`·`annual`·`per` 등 소문자 값) |
| `SearchHit`·`ConsensusSnapshot`·`EpsEstimate` | `models.schemas` | `NamedTuple` 결과 (`search` 원소, `fetch_consensus`, `fetch_estimate`). 예전 튜플처럼 풀어 쓴다 |
| `HttpConfig` | `config` | 스크레이퍼별 지연·타임아웃·재시도 설정 (`http=`) |

`RankingMetric.REVENUE`·`NET_INCOME` 은 `InvestmentRatio` 에 필드가 없어 `rank_stocks` 에서 `market_cap` 으로 대체된다.
진입점 스크립트는 `krx-fundamentals`·`krx-fundamentals-client` 둘 다 `krx_fundamentals_client.cli:main` 이다.

## 5. 테스트·CI

- **네트워크 가드**: `tests/conftest.py` 의 autouse 픽스처가 `httpx.AsyncHTTPTransport.handle_async_request` 를
  `RuntimeError` 로 바꾼다. 목이 빠진 테스트가 DART 공유 키나 네이버로 나가지 못한다. HTTP 는 `pytest-httpx` 목과
  `tests/fixtures/*.json`(네이버 `basic`·`integration`, DART `alotMatter` 실응답)으로 대신한다.
- **문서 검사**: `tests/test_readme.py` 가 `README.md`·`README.en.md`·`docs/guide.md` 의 ```` ```python ```` 블록과
  `examples/quickstart.ipynb` 코드 셀을 `ast.parse` 하고 `krx_fundamentals_client` import 이름이 실제로 있는지 본다.
  PyPI 용 README 치환 뒤 상대 링크가 남지 않는지도 본다. `tests/test_social_preview.py` 는 소셜 카드 문구가 README 와 같은지 본다.
- **`ci.yml`** (`main`·`develop` push·PR):
  - `lint`: ubuntu, Python 3.12, `pip install ruff==0.16.2`, `ruff check src/ tests/`
  - `test`: ubuntu × 3.11·3.12·3.13·3.14 + windows × 3.12(비 UTF-8 기본 인코딩 회귀), `pip install -e ".[dev]"`, `pytest tests/ -v`.
    잡 이름을 `test (3.11)`·`test (windows, 3.12)` 꼴로 고정한다. 브랜치 규칙의 필수 체크가 이 이름을 본다.
  - `uv lock --check` 와 `ruff format` 은 CI 에서 돌지 않는다.
- **`publish.yml`** (`v*` 태그 push): `test` 잡이 통과하면 `build` 잡이 태그와 `pyproject.toml` 버전 대조 → `python -m build` →
  `twine check --strict` → 아티팩트 업로드. 빌드 도구 버전은 `.github/build-constraints.txt` 로 고정한다. `publish` 잡이 `release` environment 에서 Trusted Publishing(`id-token: write`,
  `pypa/gh-action-pypi-publish`)으로 올린다. 빌드 때 `hatch-fancy-pypi-readme` 가 README 상대 경로를 GitHub 절대 URL 로 바꾼다.
- **`commit-identity.yml`** (모든 push·PR): 소유자 이름으로 찍힌 author·committer 이메일이 허용 목록에 있는지 검사한다.

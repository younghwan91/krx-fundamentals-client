# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/scrapers/dart.py`

- 파일: `src/krx_fundamentals_client/scrapers/dart.py`
- 기준 커밋: `745e543` (`fix: keep the DART key out of logs, stop corpCode reload storms and 4xx retries`). 줄 번호는 모두 이 커밋 기준이다.
- 줄 수: 813
- 검토 방법: `git show 745e543:<path>` 로 원본만 읽었다. 테스트·린터·인터프리터는 돌리지 않았다. 실응답 표본으로 확인하지 못한 주장은 **추정**으로 표시한다.
- 함께 읽은 파일(같은 커밋): `scrapers/base.py`, `models/schemas.py`, `easy.py`, `cli.py`, `__init__.py`, `tests/test_scrapers.py`, `tests/test_dart_corp_map.py`, `tests/test_easy.py`, `tests/test_edge_easy.py`, `tests/test_cli.py`, `tests/conftest.py`, `tests/fixtures/dart_alotMatter_005930_2024.json`, `AUDIT_MASTER.md`, `ARCHITECTURE.md`, `docs/architecture.md`, `README.md`, `CHANGELOG.md`, `examples/*.py`, `scripts/make_hero.py`.

## 1. 개요

### 1.1 역할

`dart.py` 는 금융감독원 OpenDART(`https://opendart.fss.or.kr/api`)에서 기업개황·주요 재무계정·발행주식총수·배당·최대주주·임원 정보를 받아
`models/schemas.py` 의 Pydantic 모델(`Company`·`FinancialStatement`·`SharesOutstanding`·`Dividend`·`Shareholder`·`Executive`)로 바꾸는
스크레이퍼다. 모든 DART 조회는 6자리 종목코드가 아니라 8자리 DART 고유번호(`corp_code`)를 키로 쓰므로, 이 파일은 `corpCode.xml`(ZIP)을
받아 `{stock_code: corp_code}` 매핑을 인스턴스 메모리에 캐시하고(1일 TTL, 실패 뒤 5분 냉각, `asyncio.Lock` 으로 한 번만 받음) 그 매핑으로
각 엔드포인트를 부른다. DART 응답 `status` 를 검사해 `020`(일한도 소진)만 `DartQuotaExceededError` 로 올리고, 그 밖의 실패는 `None`·`[]` 로
돌려준다. HTTP 재시도·쓰로틀·로그 요약은 `BaseScraper`(`scrapers/base.py`)가 맡는다. 라이브러리는 환경변수를 읽지 않으며 키는 생성자 인자로만 받는다.

### 1.2 공개 표면

| 종류 | 이름 | 위치 | 비고 |
|---|---|---|---|
| 모듈 상수 | `QUOTA_EXHAUSTED_STATUS = "020"` | `dart.py:31` | 일한도 소진 status |
| 모듈 상수 | `CORP_MAP_TTL = timedelta(days=1)` | `dart.py:34` | 매핑 갱신 주기. `tests/test_dart_corp_map.py` 가 import |
| 모듈 상수 | `CORP_MAP_RETRY_AFTER = timedelta(minutes=5)` | `dart.py:37` | 다운로드 실패 뒤 냉각. 테스트가 import |
| 예외 | `DartQuotaExceededError(Exception)` | `dart.py:40-47` | 본문은 docstring 뿐. **quant-airflow 가 쓴다** |
| 모듈 상수 | `REPORT_CODE: dict[ReportType, str]` | `dart.py:49-54` | `ReportType` → `reprt_code` |
| 모듈 상수 | `CORP_CLS_TO_MARKET: dict[str, Market]` | `dart.py:56-60` | `corp_cls` → `Market` |
| 모듈 상수 | `ACCOUNT_MAP: dict[str, str]` | `dart.py:63-76` | 계정명 → 모델 필드 |
| 모듈 상수 | `SHARES_REPORT_FALLBACK: tuple[ReportType, ...]` | `dart.py:80-82` | 사업→3분기→반기→1분기 |
| 모듈 상수 | `MULTI_BATCH_SIZE = 100` | `dart.py:86` | `fnlttMultiAcnt` 1회 상한 |
| 모듈 상수 | `YOY_FIELDS: tuple[str, ...]` | `dart.py:91` | 전년동기·YoY 대상 손익 항목 |
| 비공개 헬퍼 | `_calc_yoy`, `_parse_financial_rows`, `_build_financial_statement`, `_dividend_row_value`, `_parse_dividend_rows`, `_parse_shares_outstanding` | `dart.py:94-233` | `_parse_shares_outstanding` 은 테스트가 직접 import |
| 비공개 상수 | `_SHARES_LABEL_EXCLUDE`, `_SHARES_LABEL_COMMON` | `dart.py:189`, `dart.py:193` | 발행주식수 라벨 판정 |
| 클래스 | `DartScraper(BaseScraper)` | `dart.py:236` | **quant-airflow 가 쓴다**. 패키지 최상위(`__init__.py:25`)에서 재수출 |
| 클래스 속성 | `source="dart"`, `base_url`, `min_delay=0.3`, `max_delay=1.0` | `dart.py:237-240` | `timeout=15.0`·`max_retries=3` 은 `BaseScraper` 기본값 상속 |
| 공개 메서드 | `load_corp_codes() -> dict[str, str]` | `dart.py:296-343` | `easy.open_dart` 가 키 확인에 쓴다 |
| 공개 메서드 | `get_corp_map() -> dict[str, str]` | `dart.py:345-347` | 레포 안 호출 없음(L10) |
| 공개 메서드 | `fetch_company(ticker) -> Company \| None` | `dart.py:392-433` | |
| 공개 메서드 | `fetch_financials(ticker, year, report_type=ANNUAL, on_status=None) -> FinancialStatement \| None` | `dart.py:439-475` | **quant-airflow** |
| 공개 메서드 | `fetch_financials_batch(tickers, year, report_type=ANNUAL, on_status=None) -> dict[str, FinancialStatement \| None]` | `dart.py:477-549` | **quant-airflow**(추정: 수집기가 배치를 쓰는지는 레포 밖이라 미확인) |
| 공개 메서드 | `fetch_shares_outstanding(ticker, year, on_status=None) -> SharesOutstanding \| None` | `dart.py:551-612` | **quant-airflow** |
| 공개 메서드 | `fetch_dividends(ticker, year) -> Dividend \| None` | `dart.py:618-648` | |
| 공개 메서드 | `fetch_shareholders(ticker, year) -> list[Shareholder]` | `dart.py:654-695` | |
| 공개 메서드 | `fetch_executives(ticker, year) -> list[Executive]` | `dart.py:701-746` | |
| 공개 메서드 | `scrape() -> dict` | `dart.py:752-813` | 서버 시절 계약(L9). 레포 안 호출 없음 |
| 상속 | `get_client`, `close`, `fetch`, `fetch_post`, `make_id`, `_request`, `_throttle` | `base.py:74-127` | |
| 인스턴스 속성 | `api_key`(공개), `_corp_map`, `_corp_map_loaded_at`, `_corp_map_attempted_at`, `_corp_map_lock` | `dart.py:244-248` | 테스트·`easy` 가 `_corp_map` 을 직접 채운다 |

**공개 API 호환 제약.** CLAUDE.md·AUDIT_MASTER 기준 quant-airflow(`collectors/dart_earnings.py`·`dart_shares.py`·`dart_filing_dates.py`)가
`DartScraper`·`DartQuotaExceededError`·`FinancialStatement`·`ReportType`·`SharesOutstanding` 을 쓴다. 그쪽은 Docker 이미지에서 `@main` 을 받으므로
main 에 머지한 변경이 다음 재빌드 때 그대로 들어간다. 따라서 이 파일에서는

- `DartScraper.__init__(api_key)`, `fetch_financials`·`fetch_financials_batch`·`fetch_shares_outstanding` 의 시그니처(위치 인자 순서, `on_status` 키워드, 반환 타입)를 바꾸지 않는다.
- `on_status(status, context)` 콜백이 받는 `status` 값의 집합을 넓히면(예: `"transport"`) 저쪽 콜백이 모르는 값을 받는다 — 바꾸기 전에 저쪽을 확인한다(AUDIT_MASTER 로드맵 2).
- `DartQuotaExceededError` 의 베이스 클래스(`Exception`)와 "020 이면 반드시 던진다"는 계약을 유지한다. 속성 추가(`partial`)는 하위 호환이다.
- `SharesOutstanding` 필드 의미(`stlm_dt` 기준일 vs `knowledge_date` 접수일)를 유지한다.

### 1.3 이 파일을 부르는 곳(호출자)

| 호출자 | 쓰는 것 | 비고 |
|---|---|---|
| `src/krx_fundamentals_client/__init__.py:25` | `DartQuotaExceededError`, `DartScraper` 재수출 | |
| `easy.py:25`, `easy.py:61-77` `open_dart` | `DartScraper(api_key=api_key.strip())`, `load_corp_codes()` | 빈 매핑이면 `DartKeyError`. 실패 시 `close()` 후 재발생 |
| `easy.py:153-166` `_dart_by_year` → `get_financials`(`easy.py:169-186`) | `fetch_financials(t, y, report_type=...)` | 연도마다 순차 호출, `None` 인 해는 뺀다 |
| `easy.py:189-193` `get_dividends` | `fetch_dividends(t, y)` | |
| `cli.py:32` | `DartQuotaExceededError` | |
| `cli.py:251-267` `run_financials` | `open_dart` → `fetch_financials(code, y)` | 종목×연도 단건 호출(M8) |
| `examples/basic_usage.py:26,45,80,92` | `fetch_company`, `fetch_financials`, `fetch_dividends`, `fetch_shareholders` | |
| `examples/portfolio_analysis.py:46,110` | `fetch_dividends` 를 `asyncio.gather` 로 동시 호출 | 잠금(`_corp_map_lock`)이 실제로 쓰이는 경로 |
| `scripts/make_hero.py:41-56` | `fetch_company`, `fetch_financials`, `fetch_dividends`, `fetch_shares_outstanding` | |
| quant-airflow(레포 밖) | 위 1.2 의 공개 API | 정확한 메서드 사용처는 레포 밖이라 **추정** |
| 테스트 | `tests/test_scrapers.py`, `tests/test_dart_corp_map.py`, `tests/test_easy.py`, `tests/test_edge_easy.py`, `tests/test_cli.py` | 7절 |

### 1.4 이 파일이 부르는 곳

| 대상 | 쓰는 것 |
|---|---|
| `scrapers/base.py` | `BaseScraper`(`fetch` → `_request` → `httpx.AsyncClient.request`, `_throttle`, `get_client`, `close`), `describe_http_error`, `parse_float`, `parse_int` |
| `models/schemas.py` | `Company`, `Dividend`, `Executive`, `FinancialStatement`, `Market`, `ReportType`, `Shareholder`, `SharesOutstanding` |
| 표준 라이브러리 | `asyncio.Lock`, `io.BytesIO`, `logging`, `xml.etree.ElementTree.fromstring`, `zipfile.ZipFile`, `datetime.now`, `timedelta`, `collections.abc.Callable` |
| 외부 HTTP | OpenDART 8개 엔드포인트(4절 표) |

`base.py` 에서 이 파일 동작에 직접 영향을 주는 사실:

- `_request`(`base.py:92-116`): 시도마다 먼저 `_throttle`(DART 는 `uniform(0.3, 1.0)` 초)로 잔 뒤 요청한다. `raise_for_status()` 로 4xx·5xx 를 예외로 바꾼다.
  5xx·408·429·전송 오류(`httpx.RequestError`)는 `max_retries`(3)까지 `2**attempt + random()` 초(약 2·4초) 쉬고 다시 보낸다. 그 밖의 4xx 는 바로 올린다.
  마지막 실패는 기다리지 않고 올린다. `max_retries < 1` 이면 `ValueError`.
- 재시도 경고(`base.py:111-114`)는 `url`(쿼리 없음)과 `describe_http_error(e)`(`"HTTP 500"`·`"ConnectError"`)만 적는다. DART 키는 `params` 로 넘어가므로 이 로그에 남지 않는다.
- `get_client`(`base.py:74-81`): `timeout=15.0`, `follow_redirects=True`, 무작위 User-Agent 하나로 `httpx.AsyncClient` 를 처음 쓸 때 만든다.
- `parse_float`(`base.py:14-24`): `None`·`""`·`"-"`·`"N/A"` → `None`, 쉼표 제거 후 `float`. `"nan"`·`"inf"` 는 그대로 통과한다. `parse_int`(`base.py:27-30`)는 `int(parse_float(v))` 라 `"nan"` 이면 `ValueError`, `"inf"` 면 `OverflowError`(L7).

## 2. 모듈 수준 상수·헬퍼

### 2.1 import·로거 (`dart.py:1-28`)

- `from __future__ import annotations` 로 모든 주석이 문자열이다.
- `logger = logging.getLogger(__name__)` → 이름 `krx_fundamentals_client.scrapers.dart`. 라이브러리는 핸들러를 달지 않는다.
- 발견: 없음.

### 2.2 `QUOTA_EXHAUSTED_STATUS = "020"` (`dart.py:31`)

- `_check_response` 만 쓴다(`dart.py:283`, 메시지 문자열 `dart.py:285` 에는 `"status=020"` 이 하드코딩돼 있다 — 상수를 바꾸면 메시지가 어긋난다. Nit).

### 2.3 `CORP_MAP_TTL`·`CORP_MAP_RETRY_AFTER` (`dart.py:34`, `dart.py:37`)

- `CORP_MAP_TTL` 은 `load_corp_codes` 의 자체 캐시 검사(`dart.py:305`)와 `_corp_map_due`(`dart.py:357`) 두 곳에서 쓴다.
- `CORP_MAP_RETRY_AFTER` 는 `_corp_map_due`(`dart.py:361`)에서만 쓴다. `load_corp_codes` 를 직접 부르는 경로(`easy.open_dart`, `scrape`)는 냉각을 거치지 않는다(F12).
- 둘 다 모듈 상수라 인스턴스별로 바꿀 수 없다(바꾸려면 모듈을 고쳐야 한다). Nit.

### 2.4 `DartQuotaExceededError` (`dart.py:40-47`)

- 시그니처: `class DartQuotaExceededError(Exception)`. 추가 속성 없음. 메시지는 `"DART API key exhausted daily quota (status=020[, context])"`(`dart.py:285`).
- 던지는 곳: `_check_response`(`dart.py:283-285`) 단 한 곳. 따라서 `_check_response` 를 거치는 모든 경로 — `load_corp_codes` 의 non-ZIP 분기(`dart.py:333`), `fetch_company`, `fetch_financials`, `fetch_financials_batch`, `fetch_shares_outstanding`, `fetch_dividends`, `fetch_shareholders`, `fetch_executives`, 그리고 이들을 부르는 `scrape` — 에서 올라올 수 있다.
- `_get_corp_code` 안에서 `load_corp_codes` 가 이 예외를 올리면 매핑을 쓰는 모든 `fetch_*` 가 첫 조회에서 이 예외를 올린다(corpCode 다운로드 자체가 한도를 쓴다).
- 발견:
  - 이미 받은 결과를 담을 자리가 없다(M3, F3).
  - 클래스 본문 뒤 빈 줄이 하나뿐이다(`dart.py:47-49`). PEP 8 E305 형식. CI ruff 규칙에 E3 이 없으면 통과한다(추정). Nit.

### 2.5 `REPORT_CODE` (`dart.py:49-54`)

- `ANNUAL→"11011"`, `HALF→"11012"`, `Q1→"11013"`, `Q3→"11014"`. DART 정기보고서 코드와 같다.
- `ReportType` 은 `StrEnum` 이라 `"annual"` 같은 평문 문자열로도 조회된다(같은 해시·동등). 목록에 없는 값이면 `KeyError` 가 네트워크 전에 난다(`dart.py:450`, `dart.py:503`, `dart.py:583`).
- `fetch_dividends`·`fetch_shareholders`·`fetch_executives` 는 이 표를 쓰지 않고 `"11011"` 을 하드코딩한다(`dart.py:632`, `dart.py:667`, `dart.py:714`). Nit — `REPORT_CODE[ReportType.ANNUAL]` 로 바꾸면 한곳에서 관리된다.

### 2.6 `CORP_CLS_TO_MARKET` (`dart.py:56-60`)

- `Y→KOSPI`, `K→KOSDAQ`, `N→KONEX`. DART 의 `E`(기타, 비상장)는 없으므로 `market=None` 이 된다(의도된 동작으로 본다).

### 2.7 `ACCOUNT_MAP` (`dart.py:63-76`)

| 계정명(`account_nm`, 앞뒤 공백 제거) | 필드 |
|---|---|
| `매출액`, `수익(매출액)`, `영업수익` | `revenue` |
| `영업이익`, `영업이익(손실)` | `operating_income` |
| `당기순이익`, `당기순이익(손실)`, `분기순이익`, `반기순이익` | `net_income` |
| `자산총계` | `total_assets` |
| `부채총계` | `total_liabilities` |
| `자본총계` | `total_equity` |

- 완전 일치만 본다. 내부 공백 차이(`"당기 순이익"`), `분기순이익(손실)`·`반기순이익(손실)`·`매출` 같은 변형은 버려진다(실응답에서 이런 변형이 나오는지는 **추정**, 표본 없음).
- 한 응답에 같은 필드로 가는 계정이 둘 이상(예: `매출액` 과 `영업수익`)이면 뒤 행이 앞 행을 덮는다(F9).

### 2.8 `SHARES_REPORT_FALLBACK` (`dart.py:80-82`)

- `(ANNUAL, Q3, HALF, Q1)`. `fetch_shares_outstanding` 의 시도 순서. 같은 `bsns_year` 안에서 최신 기준일 순서다.

### 2.9 `MULTI_BATCH_SIZE = 100` (`dart.py:86`)

- `fetch_financials_batch` 청크 크기. 청크는 **입력 티커 수** 기준이다(매핑 실패 티커가 섞이면 실제 `corp_code` 수는 더 적다).

### 2.10 `YOY_FIELDS` (`dart.py:91`)

- `("revenue", "operating_income", "net_income")`. 이 셋만 `_prior`·`_yoy` 를 만든다. 대차대조표 항목은 제외(주석 `dart.py:89-90`).

### 2.11 `_calc_yoy(current, prior) -> float | None` (`dart.py:94-98`)

- 입력: 당기·전년동기 금액(`float | None`).
- 출력: `(current - prior) / abs(prior) * 100`. `current`·`prior` 중 하나라도 `None` 이거나 `prior == 0` 이면 `None`.
- 경계:
  - 분모에 `abs(prior)` 를 써서 적자→흑자 전환이 양수로 나온다(테스트 `test_dart_fetch_financials_batch_fills_prior_and_yoy` 가 `(10M - -20M) / 20M * 100 = 150` 을 확인).
  - `prior` 가 `nan` 이면(`parse_float("nan")`) 결과가 `nan` 이다(L7 과 같은 뿌리). DART 가 `"nan"` 을 보낼 가능성은 낮다(추정).
  - `prior` 가 아주 작으면 수천 % 가 나온다. 의도된 동작.
- 발견: 없음(0 나눗셈 방어 있음).

### 2.12 `_parse_financial_rows(rows) -> dict[str, float | None]` (`dart.py:101-123`)

- 입력: `fnlttSinglAcnt`·`fnlttMultiAcnt` 응답 `list` 중 한 회사분 행.
- 동작:
  1. `values = {}` (`dart.py:109`).
  2. 행마다 `fs_div = row.get("fs_div", "")`, `account_nm = row.get("account_nm", "").strip()`(`dart.py:111-112`), `ACCOUNT_MAP` 에 없으면 건너뛴다(`dart.py:113-115`).
  3. 이미 그 필드가 `values` 에 **키로** 있고 이번 행이 `OFS`(개별)면 건너뛴다(`dart.py:116-117`). 즉 CFS(연결)가 먼저 오면 OFS 가 덮지 못하고, OFS 가 먼저 오면 뒤의 CFS 가 덮는다 → 순서와 무관하게 연결 우선.
  4. `values[field] = parse_float(row["thstrm_amount"])`(`dart.py:118`). `YOY_FIELDS` 면 `values[f"{field}_prior"] = parse_float(row["frmtrm_amount"])`(`dart.py:119-120`).
  5. 끝에 `YOY_FIELDS` 각각 `values[f"{field}_yoy"] = _calc_yoy(...)`(`dart.py:121-122`). 행이 하나도 안 맞아도 `*_yoy` 키 3개는 항상 생긴다(값 `None`).
- 출력: 최대 15키 dict(본 필드 6 + `_prior` 3 + `_yoy` 3; `_prior` 는 해당 행이 있을 때만).
- 경계:
  - CFS 행의 금액이 `"-"`·빈 값이면 `values[field] = None` 인데 키가 생겼으므로 뒤의 OFS 값이 들어오지 못한다(F9).
  - 같은 `fs_div` 안에서 같은 필드로 가는 행이 둘이면 뒤 행이 이긴다(F9).
  - `fs_div` 가 없거나 `"CFS"`·`"OFS"` 가 아닌 값이면 CFS 처럼 다뤄 덮어쓸 수 있다.
  - `account_nm` 값이 JSON `null` 이면 `row.get("account_nm", "")` 이 `None` 을 돌려 `.strip()` 에서 `AttributeError`(F10, 추정: DART 가 null 을 보내는 표본 없음).
  - `currency` 열을 보지 않는다(L17, F8).
  - 분·반기 보고서의 `thstrm_amount` 가 3개월치인지 누적인지(DART 는 누적을 `thstrm_add_amount` 로 따로 준다)는 확인하지 않는다(L17, F8, 추정).
- 발견: F8, F9, F10. 연결 우선 규칙을 확인하는 테스트가 없다(7절).

### 2.13 `_build_financial_statement(ticker, year, report_type, values) -> FinancialStatement` (`dart.py:126-146`)

- `values.get(...)` 12개를 `FinancialStatement` 필드에 그대로 옮긴다. `currency` 는 모델 기본값 `"KRW"`, `collected_at` 은 `datetime.now()`(모델 default_factory).
- 경계: `values` 가 비어도 예외 없이 모든 금액이 `None` 인 객체를 만든다 — 호출부가 "자료 없음"과 구분하지 않는다(F11).
- 발견: F11(호출부 쪽).

### 2.14 `_dividend_row_value(items, se_contains) -> float | None` (`dart.py:149-163`)

- 동작:
  1. `se` 에서 공백을 모두 지운 문자열이 `se_contains` 를 **포함**하는 행만 고른다(`dart.py:155`). `se` 가 `None` 이면 `""`.
  2. 그중 `stock_knd` 에 `"보통주"` 가 들어간 첫 행이 있으면 그 행의 `thstrm` 을 `parse_float` 해 **값이 `None` 이어도 바로** 돌려준다(`dart.py:156-158`).
  3. 보통주 행이 없으면 `thstrm` 이 `None` 이 아닌 첫 행 값을 돌려준다(`dart.py:159-162`).
  4. 아무것도 없으면 `None`.
- 경계:
  - 보통주 행의 값이 `"-"`(무배당)면 우선주 값으로 대체하지 않고 `None` — "지어내지 않는다" 원칙과 맞는다.
  - 포함 검사라 `"현금배당성향"` 은 `"(연결)현금배당성향(%)"`·`"(별도)현금배당성향(%)"` 둘 다 잡는다. 호출부가 연결을 먼저 따로 찾으므로(`dart.py:173-175`) 결과는 "연결 → 별도" 순서가 된다.
  - 당기(`thstrm`)만 본다. 전기(`frmtrm`)·전전기(`lwfr`)는 버린다.
- 발견: 없음(픽스처 테스트로 실응답 표본 검증됨).

### 2.15 `_parse_dividend_rows(items) -> dict` (`dart.py:166-183`)

- 출력 키: `dividend_per_share`(`주당현금배당금`), `dividend_yield`(`현금배당수익률`), `payout_ratio`(`(연결)현금배당성향` → 없으면 `현금배당성향`), `total_dividends`(`현금배당금총액`), `stlm_dt`(값이 있는 첫 행의 `stlm_dt`, 없으면 `""`).
- `stlm_dt` 생성식(`dart.py:176`)의 `it.get("stlm_dt") or ""` 는 `if it.get("stlm_dt")` 로 이미 걸렀으므로 `or ""` 는 쓰이지 않는다. Nit.
- `items` 가 비면 모든 값이 `None`, `stlm_dt=""` 인 dict(F11).
- 발견: 없음.

### 2.16 `_SHARES_LABEL_EXCLUDE`·`_SHARES_LABEL_COMMON` (`dart.py:189`, `dart.py:193`)

- 제외: `합계`, `비고`, `우선`, `종류`, `기타`, `의결권없`. 보통주: `보통주`, `의결권있는주식`.
- 제외 판정이 먼저다. 보통주 라벨 안에 제외어가 들어가면(예: `"보통주(우선주 전환분 제외)"`) 그 행은 조용히 빠지고 후보가 0개가 되어 경고 없이 `None` 이 된다. 실응답에 그런 라벨이 있는지는 **추정**(표본 없음). Nit.

### 2.17 `_parse_shares_outstanding(rows, context="") -> tuple[int, str, str] | None` (`dart.py:196-233`)

- 입력: `stockTotqySttus` 응답 `list`, 로그용 `context`.
- 동작:
  1. 행마다 `label = "".join(se.split()).replace("의결권이", "의결권")`(`dart.py:214`) — 모든 공백·개행 제거, 토 `이` 제거.
  2. 제외어가 들어가면 건너뛴다(`dart.py:215-216`).
  3. 보통주어가 들어가면 `candidates`, 아니면 `unknown` 에 넣는다(`dart.py:217-220`). `se` 가 비면 `""` 라 `unknown` 이 된다.
  4. `unknown` 이 있거나 후보가 2개 이상이면 WARNING(`"라벨을 가릴 수 없어 값을 버린다"`) 후 `None`(`dart.py:221-226`).
  5. 후보가 없으면 조용히 `None`(`dart.py:227-228`).
  6. 후보 1개의 `istc_totqy` 를 `parse_int(default=0)`, 0 이하면 `None`(`dart.py:230-232`).
  7. `(istc_totqy, stlm_dt.strip(), rcept_no.strip())`(`dart.py:233`).
- 경계:
  - `istc_totqy` 가 `"nan"`/`"inf"` 면 `parse_int` 가 `ValueError`/`OverflowError` 를 올려 `fetch_shares_outstanding` 밖으로 나간다(L7, F22).
  - `stlm_dt` 형식은 DART 원문 그대로다. 테스트 표본은 `"2021-12-31"` 과 `"20251231"` 이 섞여 있고, `SharesOutstanding.stlm_dt` 주석(`schemas.py:89`)은 `YYYYMMDD` 다. 같은 모델의 `knowledge_date` 는 늘 `YYYYMMDD` 다(F23, 추정: 실응답 형식은 `alotMatter` 픽스처처럼 `YYYY-MM-DD` 일 가능성이 높다).
  - 전환 진행 중인 회사처럼 보통주 행이 둘 있는 응답은 값을 버린다(의도된 "추측하지 않는다").
- 발견: F22, F23.

## 3. `DartScraper` 메서드

모든 `fetch_*` 메서드의 공통 뼈대:

```
corp_code ← _require_corp_code(ticker)   # 키 없음·매핑 없음 → 빈 반환
resp ← await self.fetch(url, params={"crtfc_key": api_key, "corp_code": ..., ...})
        except Exception as e → WARNING(describe_http_error(e)) → 빈 반환
data ← resp.json()                       # try 밖 (M1)
_check_response(data, context[, on_status])  # 020 → raise, 그 밖 non-000 → 빈 반환
파싱 → 모델
```

동시성 공통: 같은 인스턴스의 `fetch_*` 를 `asyncio.gather` 로 동시에 불러도 된다. `httpx.AsyncClient` 하나를 공유하고, `corp_code` 매핑만
`_corp_map_lock` 으로 직렬화한다. 쓰로틀(`_throttle`)은 요청마다 각자 자는 것이라 동시 호출 수를 제한하지 않는다(F29). 다른 이벤트 루프에서 같은
인스턴스를 다시 쓰면 `AsyncClient`(L3)·잠금이 처음 루프에 묶여 실패할 수 있다. `asyncio.CancelledError` 는 `BaseException` 이라 `except Exception`
에 잡히지 않고 그대로 전파된다(올바름).

### 3.1 `__init__(self, api_key: str) -> None` (`dart.py:242-248`)

- 동작: `BaseScraper.__init__`(`_client=None`) 후 `api_key` 를 그대로 저장, `_corp_map={}`, `_corp_map_loaded_at=None`, `_corp_map_attempted_at=None`, `_corp_map_lock=asyncio.Lock()`.
- 부수효과: 없음(네트워크·로그 없음). Python 3.11 의 `asyncio.Lock()` 은 생성 시 루프에 묶이지 않고 처음 경합할 때 묶인다(`requires-python >=3.11`).
- 경계: `api_key` 를 `strip()`·검증하지 않는다. 공백만 있는 키는 `_check_api_key` 를 통과해 DART 에서 010 이 된다(F19). `easy.open_dart` 는 `strip()` 한 값을 넘긴다.
- 발견: F19.

### 3.2 `_check_api_key(self) -> bool` (`dart.py:254-258`)

- 동작: `api_key` 가 falsy(빈 문자열·`None`)면 WARNING `"[dart] DART API key is not configured"` 후 `False`, 아니면 `True`.
- 부수효과: 키가 없으면 호출마다 WARNING 한 줄. `fetch_financials_batch` 는 청크 루프 전에 한 번만 부르지만, 단건 메서드를 종목마다 부르면 종목 수만큼 찍힌다. Nit.
- 발견: 없음.

### 3.3 `_check_response(data, context="", on_status=None) -> bool` (staticmethod, `dart.py:264-290`)

- 입력: DART JSON(dict), 로그·예외용 `context`, 선택 콜백 `on_status(status, context)`.
- 동작:
  1. `status = data.get("status", "")`(`dart.py:280`).
  2. `status != "000"` 이고 콜백이 있으면 `on_status(status, context)` 를 **먼저** 부른다(`dart.py:281-282`). 020 도 여기서 콜백을 받은 뒤 예외가 난다.
  3. `status == "020"` 이면 `DartQuotaExceededError` 를 던진다(`dart.py:283-285`).
  4. 그 밖의 non-000 이면 WARNING `"[dart] {context} — status=…, message=…"` 후 `False`(`dart.py:286-289`). `message` 가 없으면 `"unknown error"`.
  5. `000` 이면 `True`.
- 반환·예외: `True` / `False` / `DartQuotaExceededError` / 콜백이 던진 예외 그대로 / `data` 가 dict 가 아니면(`list` 등) `AttributeError`(F18).
- 부수효과: non-000 마다 WARNING. 013(공시 없음, 정상 상황)도 WARNING 이라 배치 수집에서 로그가 많다(F17).
- `status` 가 아예 없는 dict(`{}`)는 `status=""` → 실패로 본다. `load_corp_codes` 의 JSON 파싱 실패 경로가 이것을 이용한다(`dart.py:332-333`).
- 로그에 키가 들어가지 않는다(`context` 는 티커·연도·보고서 종류만 담는다).
- 발견: F17, F18.

### 3.4 `load_corp_codes(self) -> dict[str, str]` (`dart.py:296-343`)

- 엔드포인트: `GET {base_url}/corpCode.xml`, 파라미터 `crtfc_key` 하나. 응답은 정상이면 ZIP(안에 `CORPCODE.xml` 하나), 오류면 JSON(`{"status": "...", "message": "..."}`).
- 동작:
  1. 키가 없으면 `{}`(`dart.py:298-299`). 이때 `_corp_map` 은 건드리지 않는다.
  2. **자체 캐시 검사**: `_corp_map` 이 비지 않았고 `_corp_map_loaded_at` 이 있고 TTL 안이면 `_corp_map` 을 그대로 돌려준다(`dart.py:302-307`). `loaded_at` 이 `None`(호출자가 직접 채운 매핑)이면 다시 받는다 — `_corp_map_due` 와 다르다(F12).
  3. `self.fetch(url, params=...)`(`dart.py:311`). 예외(재시도 소진한 5xx·408·429·전송 오류, 즉시 올라온 그 밖의 4xx, `max_retries<1` 의 `ValueError` 포함)는 모두 WARNING(`describe_http_error`) 후 **기존 `_corp_map`** 을 돌려준다(`dart.py:312-314`). 처음이면 `{}`, 오래된 매핑이 있으면 그것(stale-on-error).
  4. `zipfile.ZipFile(io.BytesIO(resp.content))` → `namelist()[0]` 를 통째로 읽고(`dart.py:318-320`) `ET.fromstring` 으로 트리 전체를 만든다(`dart.py:321`). 이벤트 루프 위에서 동기로 돈다(M10, F7).
  5. `root.iter("list")` 의 각 항목에서 `corp_code`·`stock_code` 를 `strip()`, 둘 다 있으면 `mapping[stock_code] = corp_code`(`dart.py:322-326`). 비상장사(`stock_code` 공백)는 빠진다. 같은 `stock_code` 가 두 번 나오면 뒤 항목이 이긴다(F28, 추정).
  6. `BadZipFile`(오류 JSON·HTML·빈 본문)이면 `resp.json()` 을 시도하고 실패하면 `{}`(`dart.py:329-332`), `_check_response(data, "corp_codes")`(`dart.py:333`) — 020 이면 여기서 `DartQuotaExceededError` 가 메서드 밖으로 나간다. 아니면 WARNING(status) + ERROR(`"non-ZIP payload: {data}"`) 두 줄 후 기존 `_corp_map` 반환(`dart.py:334-335`).
  7. 그 밖의 예외(빈 ZIP 의 `IndexError`, XML `ParseError` 등)는 `logger.exception`(트레이스백 포함) 후 기존 `_corp_map` 반환(`dart.py:336-338`).
  8. 성공하면 `_corp_map = mapping`, `_corp_map_loaded_at = now()`, INFO `"Loaded N corp code mappings"`(`dart.py:340-342`). **`mapping` 이 비어도**(ZIP·XML 은 정상인데 항목 0개) 덮어쓴다(F13).
- 반환: 성공 시 새 매핑, 실패 시 이전 매핑(처음이면 `{}`), 키 없으면 `{}`. 반환하는 dict 는 내부 `_corp_map` 과 **같은 객체**다.
- 예외: `DartQuotaExceededError`(non-ZIP 응답의 status 020)만 밖으로 나간다. `asyncio.CancelledError` 도 전파.
- 부수효과: `_corp_map`·`_corp_map_loaded_at` 갱신(성공 시만). `_corp_map_attempted_at` 은 **바꾸지 않는다**(그건 `_get_corp_code` 가 한다). 로그: WARNING/ERROR/INFO, `logger.exception`.
- 동시성: 이 메서드 자체는 잠금을 잡지 않는다. `_get_corp_code` 경로로 오면 잠금 안이지만 `easy.open_dart`·`scrape` 처럼 직접 부르면 잠금 밖이라 동시 호출 시 ZIP 을 여러 번 받는다(F12).
- 비용: 할당량 1회(추정: DART 가 corpCode 다운로드도 일한도에 센다), ZIP 수 MB·XML 수십 MB(M10 추정치).
- 발견: F7(M10), F12, F13, F24, F28. 직접 단위 테스트가 없다(7절).

### 3.5 `get_corp_map(self) -> dict[str, str]` (`dart.py:345-347`)

- 내부 `_corp_map` 을 복사 없이 돌려준다. 호출자가 고치면 캐시가 바뀐다(F16). 레포 안 호출 없음(L10). 네트워크·로그 없음.

### 3.6 `_corp_map_due(self, now: datetime) -> bool` (`dart.py:349-361`)

- 동작:
  - `_corp_map` 이 비지 않았고, `loaded_at` 이 `None` 이거나 TTL 안이면 `False`(받지 않는다, `dart.py:356-359`).
  - 그렇지 않으면(비었거나 TTL 지남) `attempted_at` 이 `None` 이거나 그로부터 5분 이상 지났으면 `True`(`dart.py:360-361`).
- 순수 함수(상태를 읽기만 한다). `now` 는 `datetime.now()`(벽시계, naive). 시계가 뒤로 가면 TTL 이 길어지고 앞으로 가면 짧아진다(F25).
- 발견: F25.

### 3.7 `_get_corp_code(self, ticker: str) -> str | None` (`dart.py:363-376`)

- 동작:
  1. `async with self._corp_map_lock`(`dart.py:368`): `now = datetime.now()`, `_corp_map_due(now)` 면 `_corp_map_attempted_at = now` 를 **먼저** 적고 `await self.load_corp_codes()`(`dart.py:369-372`).
  2. 잠금 밖에서 `_corp_map.get(ticker)`. 없으면 DEBUG `"No corp_code found for ticker=…"`(`dart.py:373-375`).
- 반환: `corp_code` 문자열 또는 `None`. 티커는 정규화하지 않는다(`"5930"`·`"005930 "`·소문자 영문 코드는 못 찾는다).
- 예외: `load_corp_codes` 의 `DartQuotaExceededError` 가 그대로 나간다. 이때 `attempted_at` 은 이미 적혀 있어 이후 5분 동안 같은 인스턴스는 다시 받지 않고 조용히 `None` 을 돌려준다(F14).
- 동시성: 잠금 덕분에 동시 호출이 와도 다운로드는 한 번이다(`test_concurrent_lookups_download_once`). 잠금을 잡은 채 네트워크(최대 3회 시도 × 15초 타임아웃 + 약 6초 백오프 + 쓰로틀 ≈ 50초)를 기다리므로, TTL 이 지나 재다운로드하는 동안에는 오래된 매핑으로 답할 수 있는 조회도 모두 기다린다(F36).
- 부수효과: `_corp_map_attempted_at` 갱신, 간접적으로 `load_corp_codes` 의 상태 변경·로그.
- 발견: F5(매핑 없음이 `None` 으로만 드러남), F14, F36.

### 3.8 `_require_corp_code(self, ticker: str) -> str | None` (`dart.py:378-386`)

- `_check_api_key()` 가 `False` 면 `None`, 아니면 `_get_corp_code(ticker)`. 호출부(`fetch_company`·`fetch_financials`·`fetch_shares_outstanding`·`fetch_dividends`·`fetch_shareholders`·`fetch_executives`)는 `None` 이면 각자의 빈 값으로 끝낸다.
- 이 단계의 실패는 `on_status` 로 알려지지 않는다(F5).

### 3.9 `fetch_company(self, ticker: str) -> Company | None` (`dart.py:392-433`)

- 엔드포인트: `GET /company.json`, 파라미터 `crtfc_key`, `corp_code`.
- 파싱:
  - `corp_cls → CORP_CLS_TO_MARKET.get` (없으면 `None`).
  - `acc_mt` 기본 `"12"`, `int()` 실패(`ValueError`·`TypeError`)면 12(`dart.py:414-418`) — 결산월을 모르면 12월로 **지어낸다**(F20).
  - 나머지는 문자열 그대로(4절 표).
- 반환:
  - `Company` — status 000.
  - `None` — 키 없음 / 매핑 없음 / 전송 실패(WARNING) / non-000(WARNING).
  - 예외 — 020(`DartQuotaExceededError`), 비-JSON 본문(`json.JSONDecodeError`, M1), dict 아닌 JSON(`AttributeError`), corpCode 다운로드 중 020.
- 부수효과: 로그만. `on_status` 인자가 없다.
- 발견: F1, F2, F20.

### 3.10 `fetch_financials(self, ticker, year, report_type=ReportType.ANNUAL, on_status=None) -> FinancialStatement | None` (`dart.py:439-475`)

- 엔드포인트: `GET /fnlttSinglAcnt.json`(단일회사 주요계정), 파라미터 `crtfc_key`, `corp_code`, `bsns_year=str(year)`, `reprt_code=REPORT_CODE[report_type]`.
- 순서: `_require_corp_code` → `REPORT_CODE[report_type]`(`KeyError` 가능, 매핑 조회 **뒤**라 잘못된 `report_type` 이어도 corpCode 는 먼저 받는다) → `fetch` → `resp.json()` → `_check_response(context="financials({ticker},{year},{report_type})", on_status)` → `_parse_financial_rows(data.get("list", []))` → `_build_financial_statement`.
- 반환:
  - `FinancialStatement` — status 000. `list` 가 비었거나 매핑되는 계정이 없어도 모든 금액이 `None` 인 객체를 돌려준다(F11).
  - `None` — 키 없음 / 매핑 없음 / 전송 실패 / non-000.
  - 예외 — 020, 비-JSON(M1), `KeyError`(잘못된 `report_type`), `AttributeError`(null `account_nm`, F10 추정).
- `on_status`: non-000 일 때만 불린다. 키 없음·매핑 없음·전송 실패에는 불리지 않는다(M2, F2, F5).
- 부수효과: 로그(전송 실패 WARNING, non-000 WARNING).
- quant-airflow 의 주 사용 API 인데 이 메서드를 직접 부르는 단위 테스트가 없다(7절, F37).
- 발견: F1, F2, F5, F8, F9, F10, F11, F37.

### 3.11 `fetch_financials_batch(self, tickers, year, report_type=ReportType.ANNUAL, on_status=None) -> dict[str, FinancialStatement | None]` (`dart.py:477-549`)

- 엔드포인트: `GET /fnlttMultiAcnt.json`(다중회사 주요계정), 파라미터 `crtfc_key`, `corp_code`(쉼표로 이은 최대 100개), `bsns_year`, `reprt_code`.
- 동작:
  1. `result = dict.fromkeys(tickers, None)`(`dart.py:499`) — 중복 티커는 한 키로 합쳐지고, 입력 순서를 지킨다.
  2. 키가 없으면 전부 `None` 인 `result`(`dart.py:500-501`).
  3. `reprt_code = REPORT_CODE[report_type]`(`dart.py:503`).
  4. 입력을 100개씩 자른다(`dart.py:505-506`). 청크 안에서 티커마다 `_get_corp_code`(잠금 경유)로 `corp_to_ticker` 를 만든다(`dart.py:507-511`). 하나도 없으면 다음 청크(`dart.py:512-513`).
  5. `fetch`(`dart.py:517-525`). 예외면 WARNING(`len(batch)` — 실제 보낸 `corp_code` 수가 아니라 청크 티커 수) 후 다음 청크(`dart.py:526-531`).
  6. `resp.json()`(`dart.py:533`, try 밖 — 실패하면 이미 채운 앞 청크 결과까지 잃는다, M1).
  7. `_check_response(context="financials_batch({year},{report_type})", on_status)` — non-000 이면 다음 청크(`dart.py:534-536`). 020 이면 예외로 앞 청크 결과를 잃는다(M3).
  8. 응답 행을 `item["corp_code"]` 로 묶는다(`dart.py:538-540`).
  9. `corp_to_ticker` 의 각 회사에 행이 있으면 `_parse_financial_rows` → `_build_financial_statement` 로 `result[ticker]` 를 채운다(`dart.py:542-547`). 행이 없으면 `None` 그대로.
- 반환: 입력 티커 전부를 키로 가진 dict. 값은 `FinancialStatement` 또는 `None`. 빈 `tickers` 면 `{}`(네트워크 없음).
- 예외: 020(이미 모은 결과 소실), 비-JSON(소실), `KeyError`(잘못된 `report_type`, 키 확인 뒤·네트워크 전), corpCode 로드 중 020.
- `on_status`: 청크당 non-000 한 번. `context` 에 청크를 가리키는 정보(첫 티커·청크 번호)가 없어 어느 종목들의 013 인지 알 수 없다(F26). 021(회사 수 초과)은 `MULTI_BATCH_SIZE` 를 지키므로 정상 경로에서는 오지 않는다.
- 단건 메서드와의 차이: 단건은 status 000 에 행이 없으면 빈 `FinancialStatement`, 배치는 `None`(F11).
- 응답 행에 `corp_code` 열이 있다는 가정에 기댄다(`dart.py:540`). 테스트 목은 이 열을 넣는다. 실제 `fnlttMultiAcnt` 응답이 `corp_code` 를 주는지는 레포 안 실응답 표본이 없어 **추정**이다 — 만약 `stock_code` 만 준다면 모든 값이 `None` 이 된다. 실응답 픽스처 하나로 고정할 것을 권한다(F38).
- 동시성: 청크를 순차로 처리한다. 매핑 조회는 티커마다 잠금을 잡지만 실제 다운로드는 첫 번째에서만 일어난다.
- 발견: F1, F2, F3, F11, F26, F38.

### 3.12 `fetch_shares_outstanding(self, ticker, year, on_status=None) -> SharesOutstanding | None` (`dart.py:551-612`)

- 엔드포인트: `GET /stockTotqySttus.json`(주식의 총수 현황), 파라미터 `crtfc_key`, `corp_code`, `bsns_year`, `reprt_code`(`SHARES_REPORT_FALLBACK` 순서로 최대 4회).
- 동작(보고서마다):
  1. `fetch` 예외 → WARNING 후 **다음 보고서로**(`dart.py:586-591`). 사업보고서 조회가 일시 실패하면 3분기 값을 정답처럼 돌려준다(M2, F2).
  2. `resp.json()`(`dart.py:593`, try 밖, M1).
  3. `_check_response(context="shares_outstanding({ticker},{year},{report_type})", on_status)` — non-000(013 포함, 010·800 등도)이면 다음 보고서(`dart.py:594-596`). 020 이면 예외.
  4. `_parse_shares_outstanding(list, context)` 가 `None` 이면 다음 보고서(`dart.py:598-600`).
  5. 값이 잡히면 `SharesOutstanding(ticker, year, shares_outstanding, report_type=그 보고서, stlm_dt, knowledge_date=rcept_no[:8])` 반환(`dart.py:602-610`).
- 반환: `SharesOutstanding` / 네 보고서 모두 실패하면 `None` / 키 없음·매핑 없음이면 `None`.
- 예외: 020, 비-JSON, `parse_int` 의 `ValueError`·`OverflowError`(`"nan"`·`"inf"`, L7·F22).
- `on_status`: 보고서마다 non-000 이면 불린다 → 한 종목에 최대 4번(예: 4번 모두 013). 010·800 처럼 다음 보고서에서도 같을 실패도 4번 다 시도한다(F31).
- 부수효과: 로그(전송 실패·non-000 WARNING, 라벨 판정 실패 WARNING). 할당량 최대 4회.
- `knowledge_date`: `rcept_no` 가 비면 `""`. 14자리 접수번호의 앞 8자리가 접수일이라는 DART 관례에 기댄다.
- 발견: F1, F2, F22, F23, F31.

### 3.13 `fetch_dividends(self, ticker: str, year: int) -> Dividend | None` (`dart.py:618-648`)

- 엔드포인트: `GET /alotMatter.json`(배당에 관한 사항), 파라미터 `crtfc_key`, `corp_code`, `bsns_year`, `reprt_code="11011"` 고정. 주석(`dart.py:623`)대로 `alotDvdnd.json` 은 없는 URL 이다.
- 파싱: `_parse_dividend_rows(data.get("list", []))` → `Dividend(ticker, year, **parsed)`(`dart.py:646-648`).
- 반환: `Dividend`(status 000, 목록이 비면 모든 값 `None`, F11) / `None`(키 없음·매핑 없음·전송 실패·non-000) / 예외(020, 비-JSON).
- `on_status` 없음. `ex_dividend_date`·`payment_date` 는 채우지 않는다(L12).
- 테스트: 픽스처 기반 정상 경로, 013, 020, 키 유출(500·403) 경로가 있다.
- 발견: F1, F2, F11.

### 3.14 `fetch_shareholders(self, ticker: str, year: int) -> list[Shareholder]` (`dart.py:654-695`)

- 엔드포인트: `GET /hyslrSttus.json`(최대주주 현황), 파라미터 `crtfc_key`, `corp_code`, `bsns_year`, `reprt_code="11011"`.
- 파싱(행마다, `dart.py:682-694`): `nm` 를 `strip()`, 비면 건너뛴다. `shares = parse_int(trmend_posesn_stock_co, default=0)`, `ownership_pct = parse_float(trmend_posesn_stock_qota_rt) or 0.0`, `report_date = f"{year}"`.
- 반환: `list[Shareholder]`(없으면 `[]`) / `[]`(키 없음·매핑 없음·전송 실패·non-000) / 예외(020, 비-JSON, `parse_int("nan")`).
- 경계:
  - 합계 행(`nm == "계"`)이 섞인다(M4, F4, DART 문서 기준·실응답 미확인).
  - 같은 사람이 `stock_knd`(보통주·우선주)별로 두 행이면 두 번 들어간다. 모델에 주식 종류 필드가 없어 구분할 수 없다(F21).
  - `ownership_pct` 가 없을 때와 0% 를 구분하지 못한다. `report_date` 는 날짜가 아니라 연도 문자열이다(F21). `change_shares` 는 `bsis_posesn_stock_co` 로 계산할 수 있는데 채우지 않는다(L12).
- 테스트: 없음(7절).
- 발견: F1, F2, F4, F21, F22.

### 3.15 `fetch_executives(self, ticker: str, year: int) -> list[Executive]` (`dart.py:701-746`)

- 엔드포인트: `GET /exctvSttus.json`(임원 현황), 파라미터 `crtfc_key`, `corp_code`, `bsns_year`, `reprt_code="11011"`.
- 파싱(행마다, `dart.py:729-745`): `nm` 비면 건너뜀. `birth_year←birth_ym`, `gender←sexdstn`, `position←ofcps`, `role←main_work`, `tenure←term_end_on`, `is_registered = rgist_exctv_at.strip() == "등기임원"`.
- 반환: `list[Executive]` / `[]`(키 없음·매핑 없음·전송 실패·non-000) / 예외(020, 비-JSON).
- 경계:
  - `main_work`·`term_end_on` 은 OpenDART 임원현황 응답 키가 아닐 가능성이 높다(추정: 개발가이드상 담당업무는 `chrg_job`, 재직기간은 `hffc_pd`, 임기만료일은 `tenure_end_on`). 그렇다면 `role`·`tenure` 는 늘 빈 문자열이다(F6). 레포에 이 엔드포인트의 실응답 픽스처가 없어 확인하지 못했다.
  - `birth_year` 는 `"1968년 03월"` 같은 원문이 그대로 들어간다(추정). 필드 이름과 형식이 맞지 않는다. Nit.
  - `.get(key, "")` 는 JSON `null` 이면 `None` 을 돌려 Pydantic `str` 필드 검증에서 `ValidationError` 가 날 수 있다(추정, 표본 없음).
- 테스트: 없음.
- 발견: F1, F2, F6.

### 3.16 `scrape(self) -> dict` (`dart.py:752-813`)

- `BaseScraper.scrape` 추상 메서드 구현. 서버 시절 계약이며 레포 안 호출이 없다(L9).
- 동작: 키 없으면 빈 dict(5개 키, 모두 `[]`). `load_corp_codes()` 를 **잠금 없이 직접** 부른다(`dart.py:761`). 매핑이 비면 WARNING 후 빈 dict. `current_year = datetime.now().year`, 매핑의 모든 티커(약 4천, 추정)에 대해 순차로 `fetch_company`, `fetch_financials(ticker, current_year-1, ANNUAL)`, `fetch_dividends`, `fetch_shareholders`, `fetch_executives` 를 부른다. 끝에 INFO 집계.
- 반환: `{"companies": [...], "financials": [...], "dividends": [...], "shareholders": [...], "executives": [...]}`.
- 경계·비용:
  - 호출 약 4천 × 5 ≈ 2만 회로 DART 일한도(2만, 추정)에 닿는다. 쓰로틀 평균 0.65초만 쳐도 3.5시간 이상(F15).
  - 020 이 중간에 나면 예외가 나가 모은 결과를 모두 잃는다. 비-JSON 하나도 전체를 깬다(M1).
  - 1~3월에는 직전 사업연도 사업보고서가 아직 없어 대부분 013 이다.
  - `_corp_map_attempted_at` 을 적지 않아 이후 `_get_corp_code` 의 냉각이 이 실패를 모른다(F12).
- 발견: F12, F15.

## 4. 데이터 흐름 명세

### 4.1 입력 → 출력 단계

```
입력
  api_key  (생성자, 검증·strip 없음)          ── 빈 값 → _check_api_key False → None/[]/{t: None}
  ticker   (str, 정규화 없음, 6자리 가정)
  year     (int → str(year) 로 bsns_year)
  report_type (ReportType → REPORT_CODE → reprt_code, 없으면 KeyError)
  on_status (선택 콜백)
      │
      ▼
corp_code 매핑  _require_corp_code → _get_corp_code
  [lock] _corp_map_due(now)? → attempted_at=now → load_corp_codes
           GET /corpCode.xml?crtfc_key=…  → ZIP → XML → {stock_code: corp_code}
  _corp_map.get(ticker)  ── 없으면 None (DEBUG 로그, on_status 없음)
      │
      ▼
HTTP  BaseScraper.fetch → _request
  throttle uniform(0.3,1.0)s → GET base_url/<endpoint>  params={crtfc_key, corp_code, bsns_year, reprt_code}
  raise_for_status: 5xx/408/429/전송오류 → 최대 3회(백오프 ~2s, ~4s) / 그 밖 4xx → 즉시 예외
  최종 예외 → 메서드가 잡아 WARNING("HTTP 500"|"ConnectError") → None/[]/continue
      │
      ▼
본문  resp.json()   ── 비-JSON 이면 JSONDecodeError 가 메서드 밖으로 (M1)
      │
      ▼
status 검사  _check_response
  != "000" & on_status → on_status(status, context)
  == "020" → DartQuotaExceededError
  그 밖 non-000 → WARNING, False → None/[]/continue
      │
      ▼
파싱  data["list"] → _parse_financial_rows | _parse_shares_outstanding | _parse_dividend_rows | 행 루프
      │
      ▼
모델  FinancialStatement | SharesOutstanding | Dividend | Company | Shareholder | Executive (Pydantic 검증)
```

### 4.2 엔드포인트 표

| 메서드 | 엔드포인트 | 파라미터(키 제외) | 응답에서 읽는 위치 |
|---|---|---|---|
| `load_corp_codes` | `/corpCode.xml` | 없음 | ZIP 첫 파일 XML `<list><corp_code/><stock_code/></list>` |
| `fetch_company` | `/company.json` | `corp_code` | 최상위 키 |
| `fetch_financials` | `/fnlttSinglAcnt.json` | `corp_code`, `bsns_year`, `reprt_code` | `list[]` |
| `fetch_financials_batch` | `/fnlttMultiAcnt.json` | `corp_code`(쉼표, ≤100), `bsns_year`, `reprt_code` | `list[]`, `corp_code` 로 묶음 |
| `fetch_shares_outstanding` | `/stockTotqySttus.json` | `corp_code`, `bsns_year`, `reprt_code`(폴백 4종) | `list[]` |
| `fetch_dividends` | `/alotMatter.json` | `corp_code`, `bsns_year`, `reprt_code=11011` | `list[]` |
| `fetch_shareholders` | `/hyslrSttus.json` | `corp_code`, `bsns_year`, `reprt_code=11011` | `list[]` |
| `fetch_executives` | `/exctvSttus.json` | `corp_code`, `bsns_year`, `reprt_code=11011` | `list[]` |

### 4.3 필드별 출처

**`Company`** (`dart.py:420-433`)

| 모델 필드 | DART JSON 키 | 변환 |
|---|---|---|
| `ticker` | (인자) | 그대로 |
| `corp_code` | corpCode.xml `corp_code` | `strip()` |
| `name` | `corp_name` | 없으면 `""` |
| `name_en` | `corp_name_eng` | 없으면 `""` |
| `market` | `corp_cls` | `Y/K/N → KOSPI/KOSDAQ/KONEX`, 그 밖 `None` |
| `industry` | `induty_code` | 업종 **코드**(KSIC) 문자열. 업종명이 아니다 |
| `ceo` | `ceo_nm` | 그대로 |
| `address` | `adres` | 그대로 |
| `website` | `hm_url` | 그대로 |
| `ir_url` | `ir_url` | 그대로 |
| `established_date` | `est_dt` | 원문(`YYYYMMDD`) |
| `fiscal_month` | `acc_mt` | `int()`, 실패 시 12(F20) |
| `sector`, `phone`, `listing_date` | — | 채우지 않음(`""`). `phone` 은 `phn_no` 로 채울 수 있다(추정, L12) |
| `updated_at` | — | `datetime.now()` |

**`FinancialStatement`** (`dart.py:101-146`)

| 모델 필드 | 계정명(`account_nm`) | JSON 키 | 변환 |
|---|---|---|---|
| `revenue` | `매출액`·`수익(매출액)`·`영업수익` | `thstrm_amount` | `parse_float`, CFS 우선 |
| `operating_income` | `영업이익`·`영업이익(손실)` | `thstrm_amount` | 같음 |
| `net_income` | `당기순이익`·`당기순이익(손실)`·`분기순이익`·`반기순이익` | `thstrm_amount` | 같음 |
| `total_assets` | `자산총계` | `thstrm_amount` | 같음 |
| `total_liabilities` | `부채총계` | `thstrm_amount` | 같음 |
| `total_equity` | `자본총계` | `thstrm_amount` | 같음 |
| `revenue_prior`·`operating_income_prior`·`net_income_prior` | 위 손익 계정 | `frmtrm_amount` | `parse_float`, 본 값과 같은 행 |
| `revenue_yoy`·`operating_income_yoy`·`net_income_yoy` | — | — | `_calc_yoy(본 값, _prior)` % |
| `ticker`·`year`·`report_type` | — | — | 인자 |
| `currency` | (`currency` 열 무시) | — | 늘 `"KRW"`(L17) |
| `collected_at` | — | — | `datetime.now()` |

**`SharesOutstanding`** (`dart.py:196-233`, `dart.py:603-610`)

| 모델 필드 | JSON 키 | 변환 |
|---|---|---|
| `shares_outstanding` | 보통주 행의 `istc_totqy` | `parse_int(default=0)`, ≤0 이면 그 보고서 실패 |
| `report_type` | — | 값이 잡힌 `SHARES_REPORT_FALLBACK` 항목 |
| `stlm_dt` | 보통주 행의 `stlm_dt` | `strip()`, 원문 형식(F23) |
| `knowledge_date` | 보통주 행의 `rcept_no` | `strip()[:8]` |
| `ticker`·`year` | — | 인자 |

**`Dividend`** (`dart.py:149-183`, `dart.py:646-648`)

| 모델 필드 | `se`(공백 제거 후 포함) | JSON 키 | 변환 |
|---|---|---|---|
| `dividend_per_share` | `주당현금배당금` | `thstrm` | 보통주 행 우선, `parse_float` |
| `dividend_yield` | `현금배당수익률` | `thstrm` | 같음 |
| `payout_ratio` | `(연결)현금배당성향` → 없으면 `현금배당성향` | `thstrm` | 같음 |
| `total_dividends` | `현금배당금총액` | `thstrm` | 백만원 단위 그대로 |
| `stlm_dt` | (아무 행) | `stlm_dt` | 값이 있는 첫 행 |
| `ex_dividend_date`·`payment_date` | — | — | 채우지 않음 |

**`Shareholder`** (`dart.py:682-694`)

| 모델 필드 | JSON 키 | 변환 |
|---|---|---|
| `name` | `nm` | `strip()`, 비면 행 생략 |
| `shares` | `trmend_posesn_stock_co` | `parse_int(default=0)` |
| `ownership_pct` | `trmend_posesn_stock_qota_rt` | `parse_float(...) or 0.0` |
| `report_date` | — | `str(year)` |
| `change_shares` | — | 채우지 않음 |

**`Executive`** (`dart.py:729-745`)

| 모델 필드 | 코드가 읽는 키 | 비고 |
|---|---|---|
| `name` | `nm` | `strip()`, 비면 행 생략 |
| `birth_year` | `birth_ym` | 원문 |
| `gender` | `sexdstn` | 원문 |
| `position` | `ofcps` | 원문 |
| `role` | `main_work` | DART 키는 `chrg_job` 로 보인다(F6, 추정) |
| `tenure` | `term_end_on` | DART 키는 `hffc_pd`/`tenure_end_on` 로 보인다(F6, 추정) |
| `is_registered` | `rgist_exctv_at` | `== "등기임원"` |

### 4.4 corpCode 캐시 상태 기계

상태 변수: `_corp_map`(M), `_corp_map_loaded_at`(L), `_corp_map_attempted_at`(A). `now` 는 `datetime.now()`.

| 상태 | 조건 | `_corp_map_due` | 조회 결과 |
|---|---|---|---|
| **EMPTY** | M 비어 있음, A 없음 | True | 다운로드 후 조회 |
| **FAILED-COOLDOWN** | M 비어 있음, `now - A < 5분` | False | 늘 `None`(조용히) |
| **EMPTY-RETRY** | M 비어 있음, `now - A ≥ 5분` | True | 다시 다운로드 |
| **FRESH** | M 있음, L 있음, `now - L < 1일` | False | 캐시 조회 |
| **INJECTED** | M 있음, L 없음 | False | 캐시 조회(영원히 갱신 안 함) |
| **STALE** | M 있음, `now - L ≥ 1일`, (A 없음 또는 `now - A ≥ 5분`) | True | 다시 다운로드, 실패하면 오래된 M 으로 조회 |
| **STALE-COOLDOWN** | M 있음, `now - L ≥ 1일`, `now - A < 5분` | False | 오래된 M 으로 조회 |

전이(`_get_corp_code` 경로, 잠금 안):

```
EMPTY ──due──► (A=now) load ─┬─ 성공, mapping 비지 않음 ─► FRESH (M=mapping, L=now)
                             ├─ 성공, mapping 비어 있음 ─► FAILED-COOLDOWN (M={}, L=now)  (F13)
                             ├─ 전송·4xx·5xx 실패 ───────► FAILED-COOLDOWN (M 그대로 {})
                             ├─ non-ZIP, status≠020 ─────► FAILED-COOLDOWN
                             ├─ non-ZIP, status=020 ─────► FAILED-COOLDOWN + DartQuotaExceededError 전파 (F14)
                             └─ ZIP/XML 파싱 예외 ───────► FAILED-COOLDOWN (logger.exception)
FAILED-COOLDOWN ──5분 경과──► EMPTY-RETRY ──► (위와 같음)
FRESH ──1일 경과──► STALE ──due──► (A=now) load ─┬─ 성공(비지 않음) ─► FRESH
                                                ├─ 성공(비어 있음) ─► FAILED-COOLDOWN (오래된 M 을 {} 로 잃음, F13)
                                                └─ 실패 ───────────► STALE-COOLDOWN (오래된 M 유지)
STALE-COOLDOWN ──5분 경과──► STALE
INJECTED ── (_get_corp_code 로는 전이 없음)
```

`load_corp_codes` 직접 호출 경로(`easy.open_dart`, `scrape`, 사용자 코드)는 잠금을 잡지 않고 A 를 적지 않는다. 자체 검사(`dart.py:302-307`)는
"M 있음 ∧ L 있음 ∧ TTL 안"일 때만 건너뛰므로 INJECTED 상태에서도 다시 받는다. 즉 같은 상태에서 두 진입점의 판단이 다르다(F12).

## 5. 오류 처리 매트릭스

약어: **N** = `None`, **[]** = 빈 리스트, **skip** = 다음 청크/보고서로 넘어감, **raise X** = 메서드 밖으로 예외, **old** = 기존 `_corp_map` 반환.
"전송 실패"는 `_request` 재시도(5xx·408·429·`RequestError` 최대 3회)를 다 쓴 뒤의 예외다. "그 밖 4xx"는 첫 시도에서 바로 올라온다.

| 실패 종류 | `load_corp_codes` | `fetch_company` | `fetch_financials` | `fetch_financials_batch` (청크) | `fetch_shares_outstanding` (보고서) | `fetch_dividends` | `fetch_shareholders` | `fetch_executives` | `scrape` |
|---|---|---|---|---|---|---|---|---|---|
| 빈 `api_key` | `{}` | N | N | 전부 N | N | N | [] | [] | 빈 dict |
| corp_code 없음(매핑 실패·미상장·우선주 코드) | — | N | N(on_status 없음) | 그 티커 N | N | N | [] | [] | 그 티커 생략 |
| 네트워크 오류(`RequestError`) | WARNING, old | WARNING, N | WARNING, N(on_status 없음) | WARNING, skip | WARNING, skip → **하위 보고서 값 반환 가능** | WARNING, N | WARNING, [] | WARNING, [] | 하위 메서드대로 |
| HTTP 5xx·408·429(재시도 소진) | WARNING, old | N | N | skip | skip(위와 같음) | N | [] | [] | 같음 |
| HTTP 그 밖 4xx(401·403·404 등, 즉시) | WARNING, old | N | N | skip | skip | N | [] | [] | 같음 |
| `max_retries < 1`(`ValueError`) | WARNING `"ValueError"`, old | N | N | skip | skip | N | [] | [] | 같음 |
| 200 + 비-JSON 본문(HTML 점검 페이지 등) | BadZipFile 분기 → `data={}` → WARNING(status="") + ERROR, old | raise `JSONDecodeError` | raise `JSONDecodeError` | raise(앞 청크 결과 소실) | raise(폴백 중단) | raise | raise | raise | raise(전체 소실) |
| 200 + JSON 이 dict 아님 | (BadZipFile 뒤 `_check_response` 에서) raise `AttributeError` | raise `AttributeError` | raise | raise | raise | raise | raise | raise | raise |
| status `013`(조회 데이터 없음) | WARNING + ERROR, old | WARNING, N | WARNING, on_status, N | WARNING, on_status, skip | WARNING, on_status, skip | WARNING, N | WARNING, [] | WARNING, [] | 생략 |
| status `010`·`011`·`012`·`901`(키 문제) | WARNING + ERROR, old → 이후 모든 조회 N | (corpCode 단계에서 막혀 보통 여기 안 옴) WARNING, N | on_status, N | on_status, skip | on_status, skip ×4 | N | [] | [] | 매핑 없음 → 빈 dict |
| status `020`(일한도) | raise `DartQuotaExceededError` | raise | on_status 후 raise | on_status 후 raise(앞 청크 소실, M3) | on_status 후 raise | raise | raise | raise | raise(전체 소실) |
| status `021`(회사 수 초과) | — | — | — | on_status, skip(정상 경로에서는 안 옴) | — | — | — | — | — |
| status `100`·`101`(파라미터·URL 오류) | WARNING + ERROR, old | N | on_status, N | on_status, skip | on_status, skip | N | [] | [] | 생략 |
| status `800`(점검)·`900`(정의되지 않은 오류) | WARNING + ERROR, old | N | on_status, N | on_status, skip | on_status, skip ×4 | N | [] | [] | 생략 |
| status 없음(`{}`) | (비-JSON 과 같음) | WARNING `status=`, N | on_status(`""`), N | on_status(`""`), skip | on_status(`""`), skip | N | [] | [] | 생략 |
| `BadZipFile`(오류 JSON·HTML·빈 본문) | 위 status 별 처리 | — | — | — | — | — | — | — | — |
| ZIP 은 맞으나 파일 없음(`IndexError`)·XML `ParseError` | `logger.exception`, old | — | — | — | — | — | — | — | 매핑 없음 → 빈 dict |
| ZIP·XML 정상, 항목 0개 | **성공 처리**: `M={}` 로 덮어씀, INFO `Loaded 0`(F13) | 이후 N | N | N | N | N | [] | [] | 빈 dict |
| 숫자 필드 `"nan"`/`"inf"` | — | — | `nan`/`inf` 값 그대로(예외 없음) | 같음 | raise `ValueError`/`OverflowError`(L7) | `nan` 그대로 | raise(`shares`) | — | raise |
| `account_nm`·`se` 등이 JSON `null` | — | — | raise `AttributeError`(`account_nm`) | 같음 | 안전(`or ""`) | 안전(`or ""`) | 안전(`or ""`) | 안전(`nm`), 다른 필드 `None` → `ValidationError` 가능(추정) | raise |
| 잘못된 `report_type` | — | — | raise `KeyError`(매핑 조회 뒤) | raise `KeyError`(키 확인 뒤) | — | — | — | — | — |
| `on_status` 콜백이 예외 | — | — | 그 예외 전파 | 전파 | 전파 | — | — | — | — |
| `asyncio.CancelledError` | 전파 | 전파 | 전파 | 전파 | 전파 | 전파 | 전파 | 전파 | 전파 |

로그 안전성: 위 모든 경로에서 이 파일의 로그는 `describe_http_error` 요약과 `context`(티커·연도·보고서)만 남긴다. `logger.exception`(`dart.py:337`)은
ZIP·XML 파싱 예외에만 쓰이며 그 예외 메시지에 URL 이 들어가지 않는다. 단, `httpx` 자체 로거는 INFO 에서 키가 든 전체 URL 을 찍는다 —
README 가 `logging.getLogger("httpx").setLevel(logging.WARNING)` 을 안내한다(H1 잔여 위험, 라이브러리 밖).

## 6. 발견 사항

심각도 기준은 AUDIT_MASTER 와 같다(그대로 배포됐을 때 사용자가 겪는 결과). H1·H2·H3 은 이 커밋에서 고쳐졌음을 코드로 확인했다:
H1 — 모든 `except` 가 `describe_http_error` 로 요약하고 `logger.exception` 은 파싱 예외 한 곳뿐(`dart.py:313`, `405`, `465`, `529`, `589`, `638`, `673`, `720`);
H2 — `_corp_map_lock`·`_corp_map_due`·`CORP_MAP_RETRY_AFTER`(`dart.py:349-376`); H3 — `base.py:48-52`, `base.py:108-109`.

| # | 심각도 | 위치 | 내용 | 근거(코드) | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| F1 | Medium | `dart.py:409`, `469`, `533`, `593`, `642`, `677`, `724` | `resp.json()` 이 try 밖이다. 200 + HTML(점검·방화벽) 하나가 `JSONDecodeError` 로 나가고, 배치는 앞 청크 결과까지, `fetch_shares_outstanding` 은 폴백까지 잃는다 | `data = resp.json()` 바로 다음 줄이 `_check_response` | 아래 diff A | M1 |
| F2 | Medium | `dart.py:462-467`, `526-531`, `586-591` (그 밖 `403-407`, `635-640`, `670-675`, `717-722`) | 전송 실패가 "공시 없음"과 같은 `None` 이 되고 `on_status` 가 불리지 않는다. 발행주식수는 사업보고서 조회가 일시 실패하면 3분기 값을 `report_type=Q3` 로 정답처럼 돌려준다 | `except Exception as e: logger.warning(...); continue` (`dart.py:586-591`) | 아래 diff B. 콜백 status 집합이 넓어지므로 quant-airflow 확인 후 | M2 |
| F3 | Medium | `dart.py:535` | 배치 도중 020 이면 이미 채운 `result` 를 버린다(27청크 중 20번째면 약 1,900건) | `if not self._check_response(data, context, on_status=on_status):` 가 예외를 그대로 올림 | 아래 diff C(`partial` 속성은 하위 호환) | M3 |
| F4 | Medium | `dart.py:683-685` | 최대주주 목록에 합계 행(`nm == "계"`)이 섞여 지분율 합이 두 배가 된다(DART 문서 기준, 실응답 미확인 — 추정) | `if not name: continue` | `if not name or name.replace(" ", "") in ("계", "합계"): continue` | M4 |
| F5 | Medium | `dart.py:333`, `373-376`, `384-386`, `446-448` | 틀린 키(010·011·901)로 corpCode 가 실패하거나 티커가 매핑에 없으면(신규 상장 전 갱신, 우선주 코드 등) `DartScraper` 직접 사용자는 `None` 만 받고 `on_status` 도 불리지 않는다. quant-airflow 가 "콜백 없는 None"을 "자료 없음"으로 처리하면 조용한 결측이 된다(그쪽 처리 방식은 추정) | `_check_response(data, "corp_codes")` 에 콜백 없음; `if not corp_code: return None` | `fetch_financials`·`fetch_shares_outstanding`·배치에서 매핑 실패 시 `on_status("no_corp_code", context)` 를 부르거나, `load_corp_codes` 의 마지막 status 를 `self.corp_map_status` 로 노출. 콜백 집합 변경은 F2 와 같이 quant-airflow 확인 | (M2 와 같은 계열, 신규) |
| F6 | Medium(추정) | `dart.py:741-742` | 임원 `role`·`tenure` 가 늘 빈 문자열일 가능성. OpenDART `exctvSttus` 응답 키는 `chrg_job`(담당업무)·`hffc_pd`(재직기간)·`tenure_end_on`(임기만료일)로 알려져 있고 `main_work`·`term_end_on` 은 아니다. 레포에 실응답 픽스처가 없어 확인 못 함 | `role=item.get("main_work", "")`, `tenure=item.get("term_end_on", "")` | 실응답 한 건을 `tests/fixtures/` 에 저장해 키를 확인한 뒤 `role=item.get("chrg_job") or ""`, `tenure=item.get("hffc_pd") or ""` | 신규 |
| F7 | Medium | `dart.py:318-326` | corpCode ZIP 전체를 메모리에 올리고 XML 트리 전체를 이벤트 루프에서 동기로 만든다(추정 0.5~1.5초 멈춤, 순간 메모리 수백 MB) | `xml_bytes = zf.read(names[0])`; `root = ET.fromstring(xml_bytes)` | `mapping = await asyncio.to_thread(_parse_corp_zip, resp.content)` + `ET.iterparse` 와 `el.clear()` (AUDIT M10 diff) | M10 |
| F8 | Low(추정) | `dart.py:118-120`, `130-146` | (a) DART 행의 `currency` 를 무시하고 늘 `"KRW"`. (b) 분·반기 보고서의 `thstrm_amount` 는 3개월치이고 누적은 `thstrm_add_amount` 로 따로 오는 것으로 알려져 있다 — 반기 `FinancialStatement` 가 상반기가 아니라 2분기 값일 수 있다. 실응답 확인 필요 | `values[field] = parse_float(row.get("thstrm_amount"))` | 실응답 픽스처로 확인 후 `currency` 를 행에서 읽고, 누적값이 필요하면 별도 필드(`*_cumulative`)를 추가(하위 호환) | L17 |
| F9 | Low | `dart.py:116-118` | (a) CFS 행 금액이 `"-"`·빈 값이면 키가 생겨 OFS 값이 들어오지 못한다. (b) 같은 `fs_div` 에서 같은 필드로 가는 계정이 둘이면(`매출액`+`영업수익`) 뒤 행이 앞 행을 덮는다. 연결 우선 규칙 자체를 확인하는 테스트가 없다 | `if field in values and fs_div == "OFS": continue` | `if values.get(field) is not None and (fs_div == "OFS" or fs_div == prev_div[field]): continue` 형태로 "값 있는 연결 > 값 있는 개별, 같은 구분 안에서는 첫 행" 규칙을 명시하고 OFS→CFS 순서·CFS `"-"` 케이스 테스트 추가 | 신규 |
| F10 | Low(추정) | `dart.py:111-112` | `account_nm` 이 JSON `null` 이면 `row.get("account_nm", "")` 이 `None` 이라 `.strip()` 에서 `AttributeError`. 다른 파서(`_dividend_row_value`·`_parse_shares_outstanding`)는 `or ""` 로 막는데 여기만 다르다 | `account_nm = row.get("account_nm", "").strip()` | `(row.get("account_nm") or "").strip()`, `row.get("fs_div") or ""` | 신규 |
| F11 | Low | `dart.py:474-475`, `544-547`, `646-648` | "자료 없음"의 모양이 메서드마다 다르다. 단건 재무는 status 000 에 행이 없어도 모든 값이 `None` 인 객체, 배치는 `None`, 배당은 모든 값이 `None` 인 `Dividend` | `values = _parse_financial_rows(data.get("list", []))` → 무조건 `_build_financial_statement` | 매핑된 값이 하나도 없으면 `None` 을 돌려주게 통일(동작 변경이라 CHANGELOG·quant-airflow 확인) | 신규 |
| F12 | Low | `dart.py:302-307`, `761`; `easy.py:69` | `load_corp_codes` 의 자체 캐시 검사가 `_corp_map_due` 와 다르다: 직접 채운 매핑(`loaded_at` 없음)도 다시 받고, `_corp_map_attempted_at` 을 적지 않으며, 잠금을 잡지 않는다. `easy.open_dart`·`scrape` 가 이 경로다 | `if (self._corp_map and self._corp_map_loaded_at and ...)` | 공개 `load_corp_codes` 를 잠금+`_corp_map_due`+`attempted_at` 을 쓰는 얇은 래퍼로 만들고 실제 다운로드를 `_download_corp_codes` 로 분리 | H2 잔여 |
| F13 | Low | `dart.py:340-342` | ZIP·XML 이 정상인데 항목이 0개면(스키마 변경 등) 성공으로 보고 오래된 매핑을 `{}` 로 덮는다. 로그도 INFO | `self._corp_map = mapping` (빈 dict 검사 없음) | `if not mapping: logger.warning("[dart] corp code XML had no stock mappings; keeping previous map"); return self._corp_map` | 신규 |
| F14 | Low | `dart.py:371-372` | corpCode 다운로드 중 020 이 나면 `attempted_at` 이 이미 적혀 있어, 같은 인스턴스는 5분 동안 예외 없이 조용히 `None` 을 돌려준다. 호출자가 `scraper.api_key` 를 다음 키로 바꿔 재시도해도 5분간 매핑을 받지 않는다(그런 사용 방식인지는 추정) | `self._corp_map_attempted_at = now` 뒤 `await self.load_corp_codes()` | `try: await self.load_corp_codes()` / `except DartQuotaExceededError: self._corp_map_attempted_at = None; raise` | 신규 |
| F15 | Low | `dart.py:752-813` | `scrape()` 는 약 4천 종목 × 5회 ≈ 2만 회(일한도 수준, 추정), 순차·3.5시간+, 020·비-JSON 하나에 전체 소실, 1~3월엔 대부분 013. 레포 안 호출 없음 | `for ticker in tickers: ... fetch_company ... fetch_executives` | `warnings.warn(..., DeprecationWarning, stacklevel=2)` 로 한 버전 예고 후 삭제(quant-airflow 미사용 확인 후) | L9 |
| F16 | Low | `dart.py:345-347` | `get_corp_map()` 이 내부 dict 를 그대로 돌려줘 호출자가 고치면 캐시가 바뀐다. 레포 안 호출 없음 | `return self._corp_map` | `return dict(self._corp_map)` 또는 L10 대로 예고 후 정리 | L10 |
| F17 | Low | `dart.py:286-289` | 013(공시 없음, 정상)도 WARNING 이라 전 종목 배치·발행주식수 폴백에서 로그가 대량으로 남는다 | `logger.warning("[dart] %s — status=%s, message=%s", ...)` | `logger.log(logging.DEBUG if status == "013" else logging.WARNING, ...)` | 신규 |
| F18 | Low | `dart.py:280` | `data` 가 dict 가 아니면(`[]`, 문자열 JSON) `AttributeError`. 콜백 예외도 020 판정 전에 그대로 나간다(문서화 필요) | `status = data.get("status", "")` | `if not isinstance(data, dict): data = {}` | 신규 |
| F19 | Low | `dart.py:244`, `255` | 키를 `strip()` 하지 않아 공백·개행이 붙은 키(환경변수 복사)는 `_check_api_key` 를 통과하고 DART 에서 010 → 모든 조회 `None`. `easy` 만 strip 한다 | `self.api_key = api_key` | `self.api_key = (api_key or "").strip()` (값이 같으면 동작 불변) | 신규 |
| F20 | Low | `dart.py:414-418`, `426` | `acc_mt` 를 못 읽으면 결산월을 12로 지어낸다("값을 지어내지 않는다" 원칙과 다름). `industry` 에는 업종명 대신 `induty_code` 가 들어간다. `phn_no` 가 있는데 `phone` 을 채우지 않는다(추정) | `except (ValueError, TypeError): fiscal_month = 12` | 모델 기본값을 지키려면 그대로 두되 docstring·README 에 "모르면 12" 를 적는다. `phone=data.get("phn_no", "")` 추가 | L12 |
| F21 | Low | `dart.py:686-693` | `ownership_pct` 가 없을 때와 0% 를 구분 못 함(`or 0.0`), `report_date` 가 날짜가 아닌 연도, 보통주·우선주 행이 같은 사람으로 두 번 들어감, `change_shares` 미계산 | `ownership_pct=parse_float(...) or 0.0`, `report_date=f"{year}"` | `stock_knd` 가 보통주인 행만 받거나 모델에 필드 추가(하위 호환), `change_shares = trmend - bsis` | L12 |
| F22 | Low | `dart.py:230`, `690` (`base.py:21-30`) | `parse_int("nan")` → `ValueError`, `"inf"` → `OverflowError` 가 `fetch_shares_outstanding`·`fetch_shareholders` 밖으로 나간다 | `istc_totqy = parse_int(row.get("istc_totqy"), default=0)` | `base.parse_float` 에 `math.isfinite` 검사(AUDIT L7 diff) | L7 |
| F23 | Low(추정) | `dart.py:233`, `608-609`; `schemas.py:89-90` | `SharesOutstanding.stlm_dt` 는 DART 원문 형식(실응답은 `YYYY-MM-DD` 로 보임, `alotMatter` 픽스처 근거)인데 스키마 주석은 `YYYYMMDD`, 같은 모델의 `knowledge_date` 는 `YYYYMMDD`. 날짜 비교 시 형식이 섞인다 | `(row.get("stlm_dt") or "").strip()` | 실응답 확인 후 `.replace("-", "")` 로 `YYYYMMDD` 에 맞추거나 주석을 고친다(quant-airflow 가 이 값을 비교·저장하므로 확인 필수) | 신규 |
| F24 | Nit | `dart.py:333-334`, `337` | non-ZIP 응답은 `_check_response` WARNING 과 ERROR 두 줄로 남는다. 파싱 예외는 `logger.exception` 트레이스백 — 키는 안 들어가지만 H1 이후 "트레이스백 없음" 방침과 어긋난다 | `logger.error("[dart] corp code download returned non-ZIP payload: %s", data)`; `logger.exception(...)` | ERROR 한 줄로 합치고, 파싱 예외는 `logger.warning("... %s", type(e).__name__)` | H1 잔여 |
| F25 | Nit | `dart.py:305`, `341`, `357`, `361`, `369` | TTL·냉각을 벽시계(`datetime.now()`, naive)로 잰다. 시계 조정에 흔들린다 | `datetime.now() - self._corp_map_loaded_at < CORP_MAP_TTL` | `time.monotonic()` 초 단위로 저장(비공개 속성이라 호환 영향 없음. 단 테스트가 `datetime` 으로 상태를 주입한다) | 신규 |
| F26 | Nit | `dart.py:528-529`, `534` | 배치 실패 로그는 `len(batch)`(청크 티커 수)를 찍고 실제 보낸 `corp_code` 수와 다르다. `on_status` context 에 청크 식별 정보가 없어 어느 종목의 013 인지 모른다 | `len(batch), year, report_type`; `context = f"financials_batch({year},{report_type})"` | context 에 `i // MULTI_BATCH_SIZE` 와 첫 티커를 넣는다(문자열 형식 변경은 quant-airflow 가 context 를 파싱하는지 확인 후) | 신규 |
| F27 | Nit | `dart.py:47-49`, `632`, `667`, `714`, `285` | 클래스 뒤 빈 줄 1개(PEP 8 E305). `"11011"` 하드코딩 3곳, 메시지의 `"status=020"` 하드코딩 | — | `REPORT_CODE[ReportType.ANNUAL]`, `f"status={QUOTA_EXHAUSTED_STATUS}"` | 신규 |
| F28 | Low(추정) | `dart.py:325-326` | corpCode.xml 에 같은 `stock_code` 가 두 번 나오면(재사용된 종목코드 등, 실재 여부 미확인) 뒤 항목이 조용히 이긴다 | `mapping[stock_code] = corp_code` | 중복을 세어 DEBUG 로그, 필요하면 `modify_date` 가 최신인 쪽 선택 | 신규 |
| F29 | Low | `base.py:88-90` (DART 영향) | 쓰로틀이 요청마다 자는 방식이라 `asyncio.gather` 로 N개를 동시에 부르면 N개가 거의 동시에 나간다(`examples/portfolio_analysis.py`). DART 분당 제한(추정)에 걸릴 수 있다 | `delay = random.uniform(...); await asyncio.sleep(delay)` | 인스턴스 단위 `asyncio.Semaphore`/최소 간격 잠금(AUDIT M9 와 같은 방식) | (M9 계열) |
| F30 | Nit | `dart.py:450`, `503` | 잘못된 `report_type` 의 `KeyError` 가 단건에서는 corpCode 를 받은 **뒤** 난다(불필요한 다운로드·할당량) | `corp_code = await self._require_corp_code(ticker)` 다음 줄에서 `REPORT_CODE[report_type]` | `reprt_code = REPORT_CODE[report_type]` 를 메서드 첫 줄로 | 신규 |
| F31 | Low | `dart.py:594-596` | 발행주식수 폴백이 010·011·800·900 처럼 다음 보고서에서도 같을 실패에도 4번 다 시도하고 `on_status` 를 4번 부른다 | `if not self._check_response(...): continue` | 013 일 때만 다음 보고서로, 그 밖 non-000 은 `return None` | 신규 |
| F36 | Low | `dart.py:368-372` | TTL 갱신 중에는 잠금을 잡은 채 최대 약 50초 네트워크를 기다려, 오래된 매핑으로 답할 수 있는 동시 조회도 모두 멈춘다 | `async with self._corp_map_lock: ... await self.load_corp_codes()` | STALE 상태(매핑 있음)면 잠금 밖에서 오래된 매핑으로 바로 답하고 갱신은 한 작업만 하게(stale-while-revalidate) | 신규 |
| F37 | Medium | `tests/` 전체 | quant-airflow 의 주 API 인 `fetch_financials`(단건), 그리고 `load_corp_codes`(ZIP·XML·non-ZIP·020)·`fetch_shareholders`·`fetch_executives`·`scrape` 를 직접 부르는 테스트가 없다. `easy`·`cli` 테스트는 이 메서드들을 목으로 바꾼다 | 7절 grep 결과 | 7절 목록의 테스트 추가 | 신규 |
| F38 | Low(추정) | `dart.py:539-540` | 배치가 응답 행의 `corp_code` 열에 기대는데, 이 가정을 고정한 실응답 픽스처가 없다(목만 있음). 실응답에 `corp_code` 가 없으면 배치 결과가 전부 `None` 이 된다 | `by_corp.setdefault(item.get("corp_code", ""), []).append(item)` | `fnlttMultiAcnt` 실응답 축약 픽스처 추가. 방어적으로 `corp_code` 가 없으면 `stock_code` → 티커로 묶는 폴백 | 신규 |

(번호 F32~F35 는 위 항목에 합쳤다: 우선주 코드 미매핑은 F5, 배치 청크 식별은 F26, `_dividend_row_value` 보통주 `None` 은 의도된 동작, ZIP 메모리는 F7.)

### 6.1 제안 diff

**A. 비-JSON 본문(F1, M1)** — 단건 메서드 예시(`fetch_financials`). 배치·발행주식수는 `return None` 대신 `continue`.

```diff
-        data = resp.json()
-        context = f"financials({ticker},{year},{report_type})"
+        context = f"financials({ticker},{year},{report_type})"
+        try:
+            data = resp.json()
+        except ValueError:
+            logger.warning("[dart] %s non-JSON body (HTTP %s)", context, resp.status_code)
+            return None
         if not self._check_response(data, context, on_status=on_status):
```

**B. 전송 실패 구분(F2, M2)** — `fetch_shares_outstanding` 은 하위 보고서로 넘어가지 않는다.

```diff
             except Exception as e:
+                if on_status is not None:
+                    on_status("transport", f"{context}: {describe_http_error(e)}")
                 logger.warning(
                     "[dart] Failed to fetch shares outstanding for %s/%d/%s: %s",
                     ticker, year, report_type, describe_http_error(e),
                 )
-                continue
+                return None
```

(`context` 를 `try` 앞으로 옮겨야 한다. `"transport"` 는 quant-airflow 콜백이 모르는 값이다.)

**C. 할당량 소진 시 부분 결과 보존(F3, M3)**

```diff
 class DartQuotaExceededError(Exception):
     """..."""
+
+    #: 한도 소진 전까지 받은 결과(있으면). 배치는 dict.
+    partial: dict | list | None = None
@@ fetch_financials_batch
-            if not self._check_response(data, context, on_status=on_status):
+            try:
+                ok = self._check_response(data, context, on_status=on_status)
+            except DartQuotaExceededError as e:
+                e.partial = result
+                raise
+            if not ok:
                 continue
```

**D. 빈 매핑으로 덮지 않기(F13)**

```diff
+        if not mapping:
+            logger.warning("[dart] corp code XML had no stock mappings; keeping previous map")
+            return self._corp_map
         self._corp_map = mapping
         self._corp_map_loaded_at = datetime.now()
```

**E. 020 뒤 냉각 해제(F14)**

```diff
             if self._corp_map_due(now):
                 self._corp_map_attempted_at = now
-                await self.load_corp_codes()
+                try:
+                    await self.load_corp_codes()
+                except DartQuotaExceededError:
+                    self._corp_map_attempted_at = None  # 키를 바꾸면 바로 다시 받는다
+                    raise
```

## 7. 테스트 커버리지

`tests/conftest.py` 의 `_no_network` 가 모든 실제 HTTP 를 막는다. DART 메서드 테스트는 `scraper.fetch = AsyncMock(...)`(`MagicMock` 응답) 또는 `pytest-httpx` 를 쓴다.

### 7.1 메서드별

| 대상 | 덮는 테스트 | 덮이지 않는 경로 |
|---|---|---|
| `__init__` | `test_scrapers.py::test_dart_scraper_init` | 잠금·`attempted_at` 초깃값 |
| `_check_api_key` | `test_dart_check_api_key_empty`, `test_dart_check_api_key_set` | 경고 로그 |
| `_check_response` | 간접: 020 테스트들, `test_dart_fetch_financials_batch_on_status_called_for_non_success`, `..._not_called_on_success`, `test_dart_fetch_dividends_none_on_non_success_status` | status 없는 dict, dict 아닌 JSON, 020 에서 콜백이 먼저 불리는 순서, 콜백 예외 |
| `load_corp_codes` | **직접 테스트 없음.** `test_easy.py`·`test_edge_easy.py::test_quota_during_load_corp_codes_propagates_and_closes`·`test_cli.py` 는 목으로 바꾼다 | ZIP→XML 파싱, `stock_code` 공백 행 제외, 자체 TTL 캐시, 전송 실패 시 old 반환, BadZipFile+JSON(013·010·020), BadZipFile+비-JSON, 빈 ZIP·XML ParseError, 항목 0개(F13) |
| `get_corp_map` | 없음 | 전부 |
| `_corp_map_due` / `_get_corp_code` | `test_dart_corp_map.py::test_failed_corp_map_load_is_not_repeated_per_ticker`, `test_failed_corp_map_load_is_retried_after_cooldown`, `test_stale_corp_map_is_reloaded_after_ttl`, `test_fresh_corp_map_is_not_reloaded`, `test_injected_corp_map_without_timestamp_is_used_as_is`, `test_concurrent_lookups_download_once` | STALE 에서 재다운로드 실패 시 오래된 매핑 유지, STALE-COOLDOWN, `load_corp_codes` 가 020 을 올릴 때의 냉각(F14) |
| `_require_corp_code` | 간접: `test_dart_fetch_company_no_api_key` | 매핑 없는 티커 |
| `fetch_company` | `test_dart_fetch_company_no_api_key`, `test_dart_fetch_company_with_mock`, `test_dart_fetch_company_raises_on_quota_exhausted` | 전송 실패, non-000(013), 비-JSON, `acc_mt` 이상값, `corp_cls` `E`/미지값, `name_en`·`industry`·`address`·`website`·`ir_url`·`established_date` 매핑(목 응답에 있으나 단언 없음) |
| `fetch_financials` | **직접 테스트 없음**(`test_cli.py` 는 가짜 함수로 바꿈) | 엔드포인트·파라미터(`fnlttSinglAcnt`, `reprt_code`), 정상 파싱, `on_status`, 013, 020, 전송 실패, 비-JSON, 빈 `list`(F11), 잘못된 `report_type` |
| `fetch_financials_batch` | `test_dart_fetch_financials_batch_splits_by_corp_code`, `..._fills_prior_and_yoy`, `..._none_for_missing_corp`, `..._raises_on_quota_exhausted`, `..._chunks_over_100_tickers`, `..._on_status_called_for_non_success`, `..._on_status_not_called_on_success` | 키 없음, 매핑 없는 티커 섞임(청크가 비는 경우 포함), 전송 실패 청크 skip, 비-JSON, 중간 청크 020(F3), 중복 티커, 요청 파라미터(쉼표 join) 단언 |
| `_parse_financial_rows` | 간접: 배치 테스트(모두 CFS 행) | **CFS/OFS 우선순위**(OFS 먼저→CFS, CFS 먼저→OFS, CFS `"-"`), `영업이익(손실)`·`수익(매출액)` 등 별칭, `operating_income_yoy`, `_calc_yoy` 의 `prior == 0`, null `account_nm` |
| `fetch_shares_outstanding` | `test_dart_fetch_shares_outstanding_picks_common_stock_row`, `..._falls_back_through_reports`, `..._none_when_no_report_has_data`, `..._raises_on_quota_exhausted` | 전송 실패 시 폴백(M2), `on_status` 호출 횟수, 비-JSON, 라벨 판정 실패 뒤 다음 보고서, 키 없음·매핑 없음, 요청 `reprt_code` 순서 단언 |
| `_parse_shares_outstanding` | `test_parse_shares_accepts_real_common_labels`(11 케이스), `test_parse_shares_order_of_rows_does_not_matter`, `test_parse_shares_ambiguous_or_unknown_label_drops_value_and_warns`(6), `test_parse_shares_no_common_value_is_silent_none`(5) | `istc_totqy` `"nan"`(F22), `rcept_no` 빈 값, 보통주 라벨에 제외어가 든 경우 |
| `fetch_dividends` | `test_dart_fetch_dividends_uses_alot_matter_and_picks_common_stock`(실응답 픽스처), `test_dart_fetch_dividends_none_on_non_success_status`, `test_dart_fetch_dividends_raises_on_quota_exhausted`, `test_dart_corp_map.py::test_fetch_failure_logs_do_not_contain_api_key[500,403]` | 비-JSON, 빈 `list`(F11), `(연결)` 없이 `(별도)` 만 있는 배당성향, 보통주 행이 없는 응답 |
| `_dividend_row_value` / `_parse_dividend_rows` | 간접: 위 픽스처 테스트 | 보통주 행 값이 `"-"` 인 경우, `stlm_dt` 없는 응답 |
| `fetch_shareholders` | 없음 | 전부(합계 행 M4, 우선주 중복, 013, 020, 전송 실패) |
| `fetch_executives` | 없음 | 전부(F6 키 확인 포함) |
| `scrape` | 없음 | 전부 |
| 키 로그 유출(H1) | `test_fetch_failure_logs_do_not_contain_api_key`(`fetch_dividends` 만, 500·403) | 다른 `fetch_*` 와 `load_corp_codes` 의 실패 로그(코드는 같은 패턴이라 위험은 낮다) |

### 7.2 추가를 권하는 테스트(우선순위 순)

1. `fetch_financials` 단건: `pytest-httpx` 로 `fnlttSinglAcnt.json` URL·파라미터(`reprt_code=11013` 등)를 고정하고, CFS/OFS 가 섞인 행에서 연결 값이 뽑히는지, `on_status` 가 013 에서 불리는지(F37, F9).
2. `load_corp_codes`: 메모리에서 만든 작은 ZIP(`<result><list><corp_code>00126380</corp_code><stock_code>005930</stock_code></list><list><corp_code>X</corp_code><stock_code> </stock_code></list></result>`)으로 매핑·`loaded_at`; non-ZIP JSON 013 → old 반환; 020 → 예외; 빈 매핑(F13).
3. `fetch_financials_batch` 에서 두 번째 청크 020 시 첫 청크 결과 처리(F3 고친 뒤 `partial`), 비-JSON(F1 고친 뒤).
4. `fetch_shares_outstanding` 사업보고서 전송 실패 시 3분기로 넘어가지 않음(F2 고친 뒤).
5. `fetch_shareholders` 합계 행 제외(F4), `fetch_executives` 실응답 픽스처(F6), `fnlttMultiAcnt` 실응답 픽스처(F38). 실응답 수집은 공유 키 일한도를 쓰므로 사용자 확인 후 한 건씩.

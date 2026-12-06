# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/easy.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/easy.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 193 |
| 관련 감사 ID | M3, M7, L1, L14, L15 |

## 1. 역할

`await` 없이 부르는 동기 헬퍼(`get_ratios`·`get_financials`·`get_dividends`)와, CLI 와 함께 쓰는 종목명 해석(`is_ticker`·`same_name`·
`resolve_ticker`), 키 검증된 DART 열기(`open_dart`), 사용자용 예외 두 개(`StockNotFoundError`·`DartKeyError`)를 둔다.
동기 헬퍼는 호출마다 스크레이퍼를 새로 열고 닫는다. 이미 이벤트 루프가 도는 곳(Jupyter·Colab)에서는 별도 스레드에서
`asyncio.run` 을 돌려 "running event loop" 오류를 피한다(`_run`). 상태가 없고 환경변수를 읽지 않는다. `print` 가 없고,
알림은 `warnings.warn`(지표 누락)과 예외로만 한다.

### 공개 표면

| 이름 | 종류 | 줄 | top-level export |
|---|---|---|---|
| `StockNotFoundError` | 예외(`LookupError`) | `easy.py:33-51` | 예 |
| `DartKeyError` | 예외(`ValueError`) | `easy.py:54-58` | 예 |
| `open_dart` | async 함수 | `easy.py:61-77` | 아니오(CLI 가 씀) |
| `is_ticker` | 함수 | `easy.py:80-82` | 아니오(CLI 가 씀) |
| `same_name` | 함수 | `easy.py:85-87` | 아니오(CLI 가 씀) |
| `resolve_ticker` | async 함수 | `easy.py:90-103` | 아니오(CLI 가 씀) |
| `get_ratios` | 함수 | `easy.py:139-150` | 예 |
| `get_financials` | 함수 | `easy.py:169-186` | 예 |
| `get_dividends` | 함수 | `easy.py:189-193` | 예 |

private: `T`(`:28`), `_TICKER`(`:30`), `_run`(`:106-113`), `_as_list`(`:116-117`), `_as_years`(`:120-121`), `_ratios`(`:124-136`),
`_dart_by_year`(`:153-166`).

### 호출자와 피호출자

- 호출자: `krx_fundamentals_client/__init__.py:3-9`(재수출), `cli.py:23-30`(`DartKeyError`·`StockNotFoundError`·`is_ticker`·`open_dart`·`resolve_ticker`·`same_name`),
  사용자 스크립트·노트북(`examples/quickstart.ipynb`, `examples/screening.py`), 테스트.
- 피호출자: `NaverScraper.search`·`fetch_batch`·`close`, `DartScraper(api_key)`·`load_corp_codes`·`fetch_financials`·`fetch_dividends`·`close`,
  `asyncio.get_running_loop`·`asyncio.run`, `concurrent.futures.ThreadPoolExecutor`, `warnings.warn`, `re`.
- 테스트는 `easy.NaverScraper`·`easy.DartScraper` 를 모듈 속성으로 바꿔 끼운다(모듈 수준 이름 조회에 의존).

## 2. 모듈 수준 이름 상세

### `T = TypeVar("T")` (`easy.py:28`)

`_run` 의 반환 타입을 코루틴 결과 타입과 묶는다.

### `_TICKER = re.compile(r"^[0-9A-Z]{6}$")` (`easy.py:30`)

- 영문 대문자·숫자 6자. 숫자로 시작해야 한다는 조건이 없어 `"SAMSNG"`·`"ABCDEF"` 도 맞는다(L15).
- `$` 는 문자열 끝 개행 앞에서도 맞아 `"005930\n"` 이 통과한다(`tests/test_edge_easy.py::test_is_ticker_rejects_trailing_newline` xfail).
- `[0-9]` 는 ASCII 숫자만이다(전각 `０` 은 불일치).

### `class StockNotFoundError(LookupError)` (`easy.py:33-51`)

- `__init__(self, query: str, candidates: Sequence[str] = ())` (`:40-51`)
  - `:41-42` `self.query`, `self.candidates = list(candidates)` (튜플도 리스트로 복사).
  - `:43-48` 후보가 있으면 처음 5개를 `", "` 로 이어 `"'{query}' 이(가) 여러 종목에 걸립니다: {hint} — 정확한 종목명이나 6자리 코드를 쓰세요."`.
  - `:49-50` 없으면 `"'{query}' 에 맞는 종목을 찾지 못했습니다 — 종목명이나 6자리 코드를 확인하세요."`.
  - `:51` `super().__init__(msg)` → `args == (msg,)`.
- 후보가 1개여도 "여러 종목에 걸립니다" 문구가 나온다(`resolve_ticker` 는 1개면 예외를 내지 않으므로 직접 만들 때만 해당, `test_stock_not_found_single_candidate`).
- 네이버 검색이 네트워크 오류로 `[]` 를 돌려줘도 "찾지 못했습니다" 로 나온다(docstring `:37` 이 명시).
- pickle 왕복 시 `BaseException.__reduce__` 가 `(cls, args, __dict__)` 를 쓰므로 `cls(msg)` 로 다시 만들어져 메시지가
  `"'<원래 메시지>' 에 맞는 종목을 찾지 못했습니다 ..."` 로 겹친다. `query`·`candidates` 는 `__dict__` 로 복원된다(E-11).

### `class DartKeyError(ValueError)` (`easy.py:54-58`)

추가 속성 없음. `open_dart` 만 던진다. 이름은 "키 오류"지만 corpCode 다운로드 실패(네트워크, 5xx, DART 점검, 비 ZIP 응답 중 020 이 아닌 것)도 모두 이 예외다(E-8).

### `async def open_dart(api_key: str) -> DartScraper` (`easy.py:61-77`)

- `:63-66` `api_key` 가 falsy 거나 공백뿐이면 즉시 `DartKeyError("DART API 키가 비어 있습니다 — ...")`. 네트워크·객체 생성 없음.
  `api_key` 가 `None` 이면 `not api_key` 가 먼저 True 라 같은 예외다.
- `:67` `DartScraper(api_key=api_key.strip())`.
- `:68-76` `load_corp_codes()` (corpCode.xml ZIP, `dart.py:296-343`):
  - 빈 dict → `DartKeyError("DART 에서 종목 목록(corpCode)을 받지 못했습니다 — API 키가 맞는지(...), 네트워크가 되는지 확인하세요.")`.
  - corpCode 응답이 status 020 JSON 이면 `dart.py:333` `_check_response` 가 `DartQuotaExceededError` 를 던진다 → 그대로 전파.
  - `except BaseException:` 에서 `await dart.close()` 후 재발생(취소·`KeyboardInterrupt` 포함).
- `:77` 성공하면 열린 스크레이퍼를 돌려준다. **닫는 책임은 호출자**에게 넘어간다.
- 부수효과: HTTP GET 1회(수 MB ZIP, 쓰로틀 0.3~1.0초 + 실패 시 재시도). 매 호출 새로 받는다(M7).
- `load_corp_codes` 를 직접 부르므로 `_corp_map_attempted_at` 은 기록되지 않지만, 성공 시 `_corp_map_loaded_at` 이 채워져 이후 `_get_corp_code` 가 다시 받지 않는다(`dart.py:349-361`).
- 메시지에 키 값을 넣지 않는다.

### `def is_ticker(query: str) -> bool` (`easy.py:80-82`)

- `_TICKER.match(query.upper())`. 소문자 코드(`"0126z0"`)도 True.
- 앞뒤 공백이 있으면 False(`" 005930"`) → 검색으로 넘어간다. `str` 이 아니면 `AttributeError`(`get_ratios([5930])`).

### `def same_name(a: str, b: str) -> bool` (`easy.py:85-87`)

- ASCII 공백(`" "`)만 지우고 `lower()` 비교. 탭·NBSP(`\xa0`)·전각 공백(`　`)은 남는다(`test_same_name_differs` 가 탭을 고정).
- `""` 와 `"   "` 는 같다고 본다.

### `async def resolve_ticker(naver: NaverScraper, query: str) -> str` (`easy.py:90-103`)

- `:95-96` 코드처럼 보이면 `query.upper()` (검색 없음, 존재 확인 없음).
- `:97` `naver.search(query)` — 실패해도 `[]`.
- `:98-100` 이름이 정확히 같은(`same_name`) 결과가 있으면 첫 번째 코드.
- `:101-102` 결과가 정확히 1건이면 이름이 달라도 그 코드(ETF·우선주일 수 있다).
- `:103` 그 밖(0건 또는 2건 이상 비일치) → `StockNotFoundError(query, [모든 결과의 종목명])`.
- 반환: 대문자 6자리 코드. 예외: `StockNotFoundError` 만(취소 제외).
- `cli.resolve` 와 달리 애매하면 예외(L14).

### `def _run(coro: Coroutine[Any, Any, T]) -> T` (`easy.py:106-113`)

- `:108-111` 현재 스레드에 실행 중인 루프가 없으면(`get_running_loop` 의 `RuntimeError`) `asyncio.run(coro)`.
  - 새 루프를 만들고 끝나면 닫는다. SIGINT 는 메인 태스크 취소로 바뀌어 스크레이퍼 `finally` 가 돈다.
- `:112-113` 루프가 있으면 `ThreadPoolExecutor(max_workers=1)` 에 `asyncio.run(coro)` 를 맡기고 `.result()` 로 기다린다.
  - 호출 스레드(=루프 스레드)는 그동안 **막힌다**. Jupyter 에서는 셀이 끝날 때까지 기다리는 것과 같아 문제없지만, async 웹 앱에서
    부르면 그 루프의 다른 작업이 멈춘다(모듈 docstring `:6-7` 이 async 앱은 스크레이퍼를 직접 쓰라고 안내).
  - 코루틴 안 예외는 `.result()` 가 원래 타입 그대로 다시 던진다.
  - `contextvars` 는 작업 스레드로 복사되지 않는다(`submit` 은 컨텍스트를 넘기지 않는다).
  - Ctrl-C: 메인 스레드의 `.result()` 대기가 `KeyboardInterrupt` 로 깨지지만 `with` 블록을 나가며 `shutdown(wait=True)` 가
    작업 스레드의 코루틴이 끝날 때까지 기다린다. 작업은 취소되지 않는다(L1).
- 반환: 코루틴 결과.

### `def _as_list(stocks: str | Sequence[str]) -> list[str]` (`easy.py:116-117`)

- `str` 이면 `[stocks]`, 아니면 `list(stocks)` (복사). 빈 문자열은 `[""]` → 검색 `""` → 결과에 따라 예외.
- `bytes` 면 정수 목록, `dict` 면 키 목록, 정수면 `TypeError: 'int' object is not iterable`. 원소가 `str` 이 아니면 `is_ticker` 에서 `AttributeError`.

### `def _as_years(years: int | Iterable[int]) -> list[int]` (`easy.py:120-121`)

- `int`(그리고 `bool`, `int` 의 하위 클래스)면 `[years]`, 아니면 `list(years)`. 순서·중복을 그대로 둔다. 제너레이터 허용.
- `numpy.int64` 는 `int` 가 아니라 `list(np.int64(2023))` → `TypeError: 'numpy.int64' object is not iterable` (pandas 에서 꺼낸 연도).
- `"2023"` 은 `['2','0','2','3']` 이 되어 DART 를 4번 부르고(각 non-000 status, WARNING 로그) 빈 리스트를 돌려준다(E-7).
- `True` 는 `bsns_year="True"` 로 나간다.

### `async def _ratios(queries: list[str]) -> tuple[list[InvestmentRatio], list[str]]` (`easy.py:124-136`)

- `:125` `NaverScraper()` (기본 지연 0.3~1.0초 — CLI `run` 의 0.1~0.3초와 다르다).
- `:127-131` 질의마다 `resolve_ticker`. 하나라도 `StockNotFoundError` 면 즉시 전파 — 앞에서 해석한 종목도 버린다(all-or-nothing, E-5).
  중복 코드는 처음 것만(입력 순서 유지).
- `:132` `fetch_batch(tickers)` — 순차, 실패 종목은 빠짐. 빈 목록이어도 부른다(요청 없음).
- `:133-134` `finally: close()`.
- `:135-136` 반환 `(ratios, missing)`; `missing` 은 입력 순서의 미수신 코드.

### `def get_ratios(stocks: str | Sequence[str]) -> list[InvestmentRatio]` (`easy.py:139-150`)

- `_run(_ratios(_as_list(stocks)))`.
- 누락 코드마다 `warnings.warn(f"{code}: 네이버에서 투자지표를 받지 못했습니다.", UserWarning, stacklevel=2)` — 경고는 호출 스레드에서 나며
  `stacklevel=2` 로 사용자 코드 줄을 가리킨다. 기본 경고 필터는 같은 (메시지, 위치) 조합을 한 번만 보여 준다.
- 반환: 입력 순서·중복 제거된 `InvestmentRatio` 목록. `roe`·`roa`·`debt_ratio`·`psr`·`pcr`·`operating_margin`·`net_margin` 은 늘 `None`(docstring `:142` 은 ROE·부채비율만 언급).
- 예외: `StockNotFoundError`. 빈 입력은 `[]`(스크레이퍼는 열고 닫는다, `test_get_ratios_empty_input`).
- 부수효과: 이름 질의당 검색 1회, 종목당 GET 2회, 경고.

### `async def _dart_by_year(stock, years, api_key, fetch) -> list` (`easy.py:153-166`)

- `:154-155` 키가 비었으면 `await open_dart(api_key)` 로 `DartKeyError` 를 낸다(네이버 요청 전). `open_dart` 가 빈 키에서 반드시 던진다는 데 기대는
  간접 검사다 — 그 동작이 바뀌면 스크레이퍼가 열린 채 버려진다(E-9).
- `:156-160` `NaverScraper` → `resolve_ticker(stock)` → `close`. `StockNotFoundError` 면 DART 는 열지 않는다.
- `:161` `open_dart(api_key)` — `DartKeyError`·`DartQuotaExceededError` 전파(스스로 닫음).
- `:162-165` 연도마다 `await fetch(dart, ticker, y)` 순차. 어떤 예외든 `finally: close` 후 전파. **이미 받은 해는 버린다**(M3).
- `:166` `None` 을 뺀 목록(입력 연도 순서).
- 경계 사례:
  - `years == []` 여도 corpCode 를 받는다(키 검증 목적, `test_get_financials_empty_years_still_checks_key`). 할당량 1회 소모.
  - DART 매핑에 없는 코드(ETF·외국 기업 등)면 모든 해가 `None` → 빈 리스트, 경고 없음(E-6). `get_ratios` 는 누락을 경고하는데 여기는 하지 않는다.
  - 중복 연도는 중복 호출·중복 결과.
- `fetch` 는 타입 없는 콜러블, 반환은 `list` — 정적 타입 정보가 사라진다(공개 함수의 반환 타입 표기는 맞다).

### `def get_financials(stock, years, *, api_key, report_type=ReportType.ANNUAL) -> list[FinancialStatement]` (`easy.py:169-186`)

- `_run(_dart_by_year(stock, _as_years(years), api_key, lambda d, t, y: d.fetch_financials(t, y, report_type=report_type)))`.
- 반환: 연결 우선(없으면 개별) 재무제표, 공시 없는 해(status non-000 또는 전송 실패) 제외. 값 단위는 원.
- 예외: `DartKeyError`, `DartQuotaExceededError`, `StockNotFoundError`, `TypeError`(연도 타입), 그리고 스크레이퍼가 잡지 않는 예외(예 `JSONDecodeError`, M1).
- `report_type` 을 미리 검증하지 않는다 — 문자열 `"half"` 는 `StrEnum` 해시가 같아 동작하지만 `"semi"` 같은 값은 네이버 검색과 corpCode 다운로드 뒤에야 `REPORT_CODE[...]` 의 `KeyError`(E-13).

### `def get_dividends(stock, years, *, api_key) -> list[Dividend]` (`easy.py:189-193`)

- `fetch_dividends(t, y)` (사업보고서 `alotMatter`, `reprt_code=11011` 고정)로 같은 흐름.
- status 000 이면 값이 전부 `None` 이어도 `Dividend` 를 돌려주므로 "공시가 없는 해는 빠진다"는 013 같은 non-000 에서만 맞다.
- docstring 에 예외(`DartKeyError`·`DartQuotaExceededError`) 언급이 없다(E-17).

## 3. 데이터 흐름 명세

### 3.1 `get_ratios`

```text
stocks ─ _as_list ─► list[str]
_ratios(queries) 코루틴 생성
_run(coro)
  ├ 현재 스레드에 실행 중인 루프 없음 ─► asyncio.run(coro)
  └ 있음(Jupyter·Colab·async 앱) ─► ThreadPoolExecutor(1).submit(asyncio.run, coro).result()  (호출 스레드 블록)
       _ratios:
         NaverScraper()
         for q: resolve_ticker
               is_ticker → upper
               search → 정확 일치 첫 코드 | 결과 1건 | StockNotFoundError ──► 전파(close 후)
               중복 제거
         fetch_batch(tickers) ─ 종목마다 GET /basic, /integration → InvestmentRatio | None
         close()
         → (ratios, missing)
missing 마다 warnings.warn(UserWarning, stacklevel=2)
return ratios
```

### 3.2 `get_financials` / `get_dividends`

```text
years ─ _as_years ─► list   (numpy 정수 → TypeError, 문자열 → 글자 목록)
_run(_dart_by_year(stock, years, api_key, fetch))
  _dart_by_year:
    키가 비거나 공백 ─► open_dart → DartKeyError (네트워크 없음)
    NaverScraper ─ resolve_ticker(stock) ─ close     (StockNotFoundError → 전파, DART 안 엶)
    open_dart(api_key)
        DartScraper(key.strip()) ─ load_corp_codes (corpCode.xml ZIP)
          빈 매핑 → close → DartKeyError
          status 020 → close → DartQuotaExceededError
    for y in years: fetch(dart, ticker, y)
          get_financials: fetch_financials(ticker, y, report_type)  → FinancialStatement | None
          get_dividends : fetch_dividends(ticker, y)               → Dividend | None
          DartQuotaExceededError·기타 예외 → close → 전파 (받은 해 버림)
    close
    → [x for x in found if x is not None]
return list
```

## 4. 오류 처리 매트릭스

| 상황 | 함수 | 결과 | 자원 정리 | 사용자가 보는 것 |
|---|---|---|---|---|
| 이름 0건 / 애매 | 셋 다 | `StockNotFoundError`(`.query`, `.candidates`) | 네이버 `close` | 예외 메시지(후보 ≤5) |
| 네이버 검색 네트워크 실패 | 셋 다 | `StockNotFoundError`(후보 없음) | 네이버 `close` | "찾지 못했습니다" — 일시 오류와 구분 안 됨 |
| 종목 지표 조회 실패 | `get_ratios` | 결과에서 빠짐 | — | `UserWarning` + 라이브러리 WARNING 로그 |
| 빈·공백 키 | financials·dividends | `DartKeyError` | 연 것 없음 | 발급 URL 안내 |
| 틀린 키·네트워크·DART 장애 | financials·dividends | `DartKeyError` | `open_dart` 가 close | 키·네트워크 확인 안내 |
| 한도 소진(corpCode) | financials·dividends | `DartQuotaExceededError` | `open_dart` 가 close | 예외 |
| 한도 소진(조회 중) | financials·dividends | `DartQuotaExceededError` | `finally close` | 예외, 받은 해 손실 |
| 공시 없음(013 등) | financials·dividends | 그 해 제외 | — | WARNING 로그만 |
| DART 매핑에 없는 코드 | financials·dividends | `[]` | close | 아무 알림 없음 |
| DART 200 + HTML | financials·dividends | `JSONDecodeError` 전파 | close | 트레이스백 |
| 연도 타입 오류 | financials·dividends | `TypeError`(네트워크 전) 또는 문자열이면 `[]` | — | — |
| Ctrl-C (루프 있음) | 셋 다 | 작업이 끝날 때까지 대기 후 `KeyboardInterrupt` | 작업 스레드가 정상 종료 시 close | 지연 |

## 5. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| E-1 | Medium | `easy.py:162-165` | 한도 소진·기타 예외 시 이미 받은 해를 버린다 | `found = [await fetch(dart, ticker, y) for y in years]` 가 예외로 끊기면 `found` 미할당 | 루프를 풀어 `except DartQuotaExceededError as e: e.partial = [x for x in found if x]; raise` | M3 |
| E-2 | Medium | `easy.py:61-77` | 동기 헬퍼 호출마다 corpCode ZIP(수 MB)을 다시 받는다. 노트북에서 10종목 반복이면 10회 | `dart = DartScraper(...)`; `await dart.load_corp_codes()` 매번 | 키별 모듈 캐시 `{key: (map, loaded_at)}` 를 `CORP_MAP_TTL` 동안 재사용 | M7 |
| E-3 | Low | `easy.py:112-113` | 루프가 있는 곳에서 Ctrl-C 를 눌러도 조회가 끝날 때까지 기다리고, 그동안 호출 루프가 막힌다 | `with ThreadPoolExecutor(max_workers=1) as pool:` → `shutdown(wait=True)` | `pool = ThreadPoolExecutor(1)`; `try: return pool.submit(...).result()` `finally: pool.shutdown(wait=False, cancel_futures=True)` | L1 |
| E-4 | Low | `easy.py:30`, `:82` | 영문 6자(`"SAMSNG"`)를 코드로 보고 검색을 건너뛴다. 끝 개행도 통과 | `r"^[0-9A-Z]{6}$"` + `.match` | `re.compile(r"\d[0-9A-Z]{5}")` + `.fullmatch` | L15 |
| E-5 | Low | `easy.py:127-131` | 목록 중 하나라도 해석 실패면 전체가 예외 — 앞서 해석한 종목도 결과가 없다. 검색 네트워크 실패도 같은 예외 | `code = await resolve_ticker(naver, q)` 가 루프 안에서 전파 | 의도라면 docstring 에 "하나라도 실패하면 전체 실패" 명시; 선택지로 `on_missing="raise"|"warn"` | L14 |
| E-6 | Low | `easy.py:161-166` | DART 매핑에 없는 코드는 모든 해가 `None` → 빈 리스트, 경고 없음. `get_ratios` 와 알림 방식이 다르다 | `return [x for x in found if x is not None]` | `if ticker not in dart.get_corp_map(): warnings.warn(f"{ticker}: DART 고유번호가 없습니다", stacklevel=3)` | — |
| E-7 | Low | `easy.py:120-121` | `numpy.int64` 연도는 `TypeError`, `"2023"` 은 글자별 4회 호출 후 `[]`, `True` 도 통과 | `[years] if isinstance(years, int) else list(years)` | `if isinstance(years, str): raise TypeError`; `operator.index(years)` 로 정수류 허용 | — |
| E-8 | Low | `easy.py:54-58`, `:69-73` | 네트워크·DART 장애도 `DartKeyError`(`ValueError`). 재시도 판단을 못 한다 | `if not await dart.load_corp_codes(): raise DartKeyError(...)` | 메시지는 둘 다 안내하므로 유지하되, `dart.py` 가 실패 원인(status 또는 전송)을 남기면 예외 속성으로 노출 | — |
| E-9 | Nit | `easy.py:154-155` | 빈 키 검사가 `open_dart` 가 예외를 낸다는 데 기댄다. 바뀌면 열린 스크레이퍼가 새어 나간다 | `await open_dart(api_key)  # 네트워크 전에 DartKeyError` | `_check_key(api_key)` 동기 헬퍼로 빼서 두 곳에서 호출 | — |
| E-10 | Nit | `easy.py:85-87` | 탭·NBSP·전각 공백을 지우지 않는다 | `a.replace(" ", "")` | `"".join(a.split()).casefold()` (테스트 `("삼성\t전자", ...)` 기대값도 바꿔야 함) | — |
| E-11 | Nit | `easy.py:40-51` | pickle 왕복(멀티프로세싱·Airflow XCom 등)하면 메시지가 이중으로 감싸진다 | `super().__init__(msg)` 로 `args=(msg,)`, 생성자 첫 인자는 `query` | `def __reduce__(self): return (type(self), (self.query, self.candidates))` | — |
| E-12 | Nit | `easy.py:116-117` | `str` 이 아닌 원소(`5930`)에 친절한 오류가 없다(`AttributeError: 'int' object has no attribute 'upper'`) | `list(stocks)` 후 검증 없음 | 원소 타입 검사 후 `TypeError("종목은 문자열로 ...")` | — |
| E-13 | Nit | `easy.py:174`, `:184` | 잘못된 `report_type` 이 네이버·corpCode 호출 뒤에야 `KeyError` | 람다 안에서만 사용 | `report_type = ReportType(report_type)` 를 `get_financials` 첫 줄에 | — |
| E-14 | Nit | `easy.py:153` | `fetch` 무타입, 반환 `list` | `fetch) -> list:` | `Callable[[DartScraper, str, int], Awaitable[T | None]]` → `list[T]` | — |
| E-15 | Nit | `easy.py:125` vs `cli.py:163` | 동기 헬퍼의 네이버 지연(0.3~1.0초)이 CLI(0.1~0.3초)보다 길다. 의도 여부가 코드에 없다 | `NaverScraper()` 기본값 | 주석 또는 통일 | — |
| E-16 | Nit | `easy.py:142` | docstring 이 `None` 인 필드로 ROE·부채비율만 든다. PSR·PCR·ROA·영업이익률·순이익률도 늘 `None` | 네이버 파서 `naver.py:125-136` 에 해당 키 없음 | docstring 보강 | L12 |
| E-17 | Nit | `easy.py:189-190` | `get_dividends` docstring 에 예외 안내가 없다 | — | `get_financials` 와 같은 문장 추가 | — |

## 6. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| `StockNotFoundError` | `test_edge_easy.py::test_stock_not_found_no_candidates`, `::test_stock_not_found_single_candidate`, `::test_stock_not_found_shows_only_first_five_candidates`, `::test_stock_not_found_accepts_tuple_and_copies`, `::test_stock_not_found_empty_sequence_same_as_none` |
| `DartKeyError`·`open_dart` | `test_easy.py::test_get_financials_empty_key_raises_before_network`, `::test_get_financials_bad_key_raises`, `::test_get_dividends_bad_key_raises`, `test_edge_easy.py::test_quota_during_load_corp_codes_propagates_and_closes`, `::test_get_financials_strips_api_key`, `test_cli.py::test_financials_bad_key_says_so` |
| `is_ticker` | `test_edge_easy.py::test_is_ticker_true`, `::test_is_ticker_false`, xfail `::test_is_ticker_rejects_trailing_newline` |
| `same_name` | `test_edge_easy.py::test_same_name_ignores_spaces_and_case`, `::test_same_name_differs` |
| `resolve_ticker` | `test_edge_easy.py::test_resolve_ticker_lowercase_code_is_upper_and_skips_search`, `::test_resolve_ticker_single_non_exact_hit_is_chosen`, `::test_resolve_ticker_exact_name_with_spaces`, `::test_resolve_ticker_first_of_several_exact_matches`, `::test_resolve_ticker_no_hits_raises_with_empty_candidates`, `::test_resolve_ticker_ambiguous_lists_all_candidates` |
| `_run` | 루프 없음: 모든 동기 테스트. 루프 있음: `test_easy.py::test_sync_works_inside_running_loop` |
| `_as_list`·`_as_years` | `test_edge_easy.py::test_as_list_variants`, `::test_as_list_returns_a_copy`, `::test_as_years_variants`, `::test_get_financials_accepts_generator_years` |
| `get_ratios` | `test_easy.py::test_get_ratios_accepts_name_and_code`, `::test_get_ratios_single_string`, `::test_get_ratios_name_match_ignores_case`, `::test_get_ratios_drops_duplicates_keeping_order`, `::test_get_ratios_unknown_name_raises`, `::test_get_ratios_ambiguous_name_raises_with_candidates`, `::test_get_ratios_warns_for_missing_ratio`, `test_edge_easy.py::test_get_ratios_empty_input` |
| `get_financials` | `test_easy.py::test_get_financials_skips_missing_years`, `::test_get_financials_single_year_and_report_type`, `::test_get_financials_closes_dart_on_error`, `test_edge_easy.py::test_get_financials_quota_propagates_and_closes`, `::test_get_financials_empty_years_still_checks_key` |
| `get_dividends` | `test_easy.py::test_get_dividends_skips_missing_years`, `test_edge_easy.py::test_get_dividends_quota_propagates_and_closes`, `::test_get_dividends_unknown_name_never_opens_dart` |
| top-level 재수출 | `test_easy.py::test_helpers_exported_at_top_level` |

덮이지 않는 경로:

- `_run` 의 스레드 분기에서 예외 전파(현재 성공 경로만), Ctrl-C 동작.
- `get_dividends` 의 빈 키(`get_financials` 만 검사).
- 한도 소진 시 부분 결과(현재는 손실이 정답처럼 고정: `test_get_dividends_quota_propagates_and_closes` 는 `await_count == 1` 만 본다).
- 네이버 검색 네트워크 실패가 `StockNotFoundError` 가 되는 경로, DART 매핑에 없는 코드, `numpy` 정수·문자열 연도, 잘못된 `report_type`.
- `open_dart` 직접 호출 테스트(모두 헬퍼·CLI 경유), pickle 왕복.

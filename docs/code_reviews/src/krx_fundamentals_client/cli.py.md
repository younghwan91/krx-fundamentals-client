# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/cli.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/cli.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 345 |
| 진입점 | `pyproject.toml [project.scripts]` 의 `krx-fundamentals`, `krx-fundamentals-client` → `krx_fundamentals_client.cli:main`. `python -m krx_fundamentals_client.cli` 도 된다(`cli.py:344-345`) |
| 관련 감사 ID | M1(간접), M3, M6, M8, L14, L18 |

## 1. 역할

터미널에서 종목 몇 개의 투자지표(네이버, 키 불필요)를 나란히 비교하는 표를 찍거나, `--financials N` 이면 DART 사업보고서
재무 요약(매출액·영업이익·순이익·부채비율)을 연도별로 찍는 CLI 다. 출력은 표(기본), `--json`, `--csv` 세 가지다.
사용자 출력은 stdout, 안내·오류는 stderr 로 나누고, 종료 코드(0·1·2)로 결과를 알린다. 라이브러리 패키지 `__init__` 은
이 모듈을 import 하지 않으므로 `argparse` 등은 CLI 실행 때만 로드된다. 종목명 해석·DART 열기는 `easy.py` 의 함수를 재사용하고,
투자지표 경로만 자체 너그러운 해석기(`resolve`)를 쓴다.

### 공개 표면

| 이름 | 종류 | 줄 | 용도 |
|---|---|---|---|
| `display_width` | 함수 | `cli.py:41-43` | 동아시아 전각 글자를 2칸으로 센 표시 폭 |
| `range_bar` | 함수 | `cli.py:66-73` | 52주 최저~최고 안의 현재가 위치 막대 |
| `ROWS` | 상수 list | `cli.py:76-86` | 투자지표 표의 행 라벨·포매터 |
| `render_table` | 함수 | `cli.py:89-104` | 종목=열, 지표=행 비교표 문자열 |
| `SORT_KEYS` | 상수 dict | `cli.py:108-113` | `--sort` 값 → (필드, 내림차순 여부) |
| `sort_ratios` | 함수 | `cli.py:116-121` | 값 없는 종목을 뒤로 보내는 정렬 |
| `resolve` | async 함수 | `cli.py:124-136` | 너그러운 종목명 해석(첫 결과 허용) |
| `stdout_needs_ascii` | 함수 | `cli.py:139-145` | stdout 이 막대 글자를 못 쓰는지 |
| `print_models` | 함수 | `cli.py:148-156` | 모델 목록을 JSON 배열 또는 CSV 로 stdout 에 |
| `run` | async 함수 | `cli.py:159-188` | 투자지표 경로 본체, 종료 코드 반환 |
| `debt_ratio` | 함수 | `cli.py:196-200` | 부채총계/자본총계×100 |
| `FIN_COLUMNS` | 상수 list | `cli.py:203-209` | 재무 요약표 열 정의 |
| `render_financials` | 함수 | `cli.py:212-222` | 한 종목의 연도별 재무 요약표 |
| `run_financials` | async 함수 | `cli.py:225-288` | `--financials` 경로 본체, 종료 코드 반환 |
| `main` | 함수 | `cli.py:291-331` | argv 파싱·분기·`asyncio.run` |

private: `_BAR_WIDTH`(`:35`), `_BLOCKS`(`:37`), `_ASCII`(`:38`), `_pad`(`:46-48`), `_num`(`:51-52`), `_krw_eok`(`:55-63`),
`_won`(`:191-193`), `_years_arg`(`:334-341`).

### 호출자와 피호출자

- 호출자: 콘솔 스크립트 래퍼(`sys.exit(main())`), `cli.py:344-345`, 테스트(`tests/test_cli.py`, `tests/test_edge_cli.py`).
  패키지 안의 다른 모듈은 `cli` 를 import 하지 않는다.
- 피호출자:
  - `easy.is_ticker`, `easy.same_name`(→ `resolve`), `easy.resolve_ticker`, `easy.open_dart`, 예외 `easy.StockNotFoundError`·`easy.DartKeyError`
  - `scrapers.naver.NaverScraper` — `search`(`naver.py:181-199`), `fetch_batch`(`naver.py:201-228`), `close`(`base.py:83-86`)
  - `easy.open_dart` 가 돌려준 `DartScraper` — `fetch_financials`(`dart.py:439-475`), `close`
  - `scrapers.dart.DartQuotaExceededError`
  - `models.schemas.InvestmentRatio`, `FinancialStatement` (필드 읽기, `model_fields`, `model_dump`)
  - 표준 라이브러리: `argparse`, `asyncio.run`, `csv.DictWriter`, `json.dumps`, `os.environ`, `unicodedata.east_asian_width`, `datetime.date.today`

## 2. 모듈 수준 상수·함수 상세

### `_BAR_WIDTH = 10` (`cli.py:35`)

52주 막대의 칸 수. `range_bar` 만 쓴다.

### `_BLOCKS = ("█", "░", "─")`, `_ASCII = ("#", "-", "-")` (`cli.py:37-38`)

(채운 칸, 빈 칸, 구분선) 글자. 인덱스 0·1 은 `range_bar`, 인덱스 2 는 `render_table`·`render_financials` 의 구분선이 쓴다.
`stdout_needs_ascii` 는 `_BLOCKS` 세 글자를 붙여 인코딩 가능 여부만 본다.

### `display_width(text: str) -> int` (`cli.py:41-43`)

- 입력: 임의 문자열. 출력: 글자마다 `unicodedata.east_asian_width(ch)` 가 `"W"`·`"F"` 면 2, 아니면 1 을 더한 값.
- 빈 문자열은 0. 예외 없음(`str` 이 아니면 반복 자체가 실패한다).
- 경계 사례:
  - 폭 `"A"`(Ambiguous, 예 `·`, `°`, `Ⅱ`)는 1로 센다. CJK 로캘 터미널은 이를 2칸으로 그리므로 그 글자가 든 종목명이면 열이 어긋난다.
  - 결합 문자·제로폭 문자(`"Mn"`, ZWJ)도 1로 센다. 이모지는 대부분 `"W"` 라 2.
  - 탭·개행도 1.
- 발견: C-11.

### `_pad(text: str, width: int, right: bool) -> str` (`cli.py:46-48`)

- `width - display_width(text)` 만큼 공백을 왼쪽(`right=True`) 또는 오른쪽에 붙인다. 음수면 0 으로 자른다(`max(..., 0)`).
- 넘치는 문자열은 자르지 않는다(`tests/test_edge_cli.py::test_pad_left_right_and_overflow`).

### `_num(value: float | None, suffix: str = "", decimal: int = 2) -> str` (`cli.py:51-52`)

- `None` → `"-"`. 그 밖은 `f"{value:,.{decimal}f}{suffix}"` (천 단위 쉼표, 소수 `decimal` 자리).
- `int` 도 받는다(`5` → `"5.00배"`). 음수는 `-1,234.50%` 꼴.
- `nan` → `"nan배"`, `inf` → `"inf배"` (예외 없음). 네이버 경로는 `parse_unit_number` 가 숫자로 시작하는 문자열만 받아 `nan` 이 나오지 않는다(`naver.py:83,94-95`).
- 반올림은 `format` 의 round-half-even.

### `_krw_eok(value: float | None) -> str` (`cli.py:55-63`)

- 입력 단위는 **억원**. `None` → `"-"`.
- `:59` 부호를 **반올림 전 값**으로 정한다. `:60` `divmod(abs(round(value)), 10_000)` 으로 조·억.
- 반환:
  - 조·억 둘 다 0 이 아님 → `"{sign}{jo:,}조 {eok:,}억"`
  - 조만 → `"{sign}{jo:,}조"`, 억만(조 0) → `"{sign}{eok:,}억"`, 둘 다 0 → `"{sign}0억"`
- 경계 사례:
  - `round` 는 banker's rounding: `0.5` → `0억`, `1.5` → `2억`, `9_999.6` → `1조`(테스트 고정).
  - `-0.4` → 부호 `"-"`, 반올림 0 → `"-0억"` (L18, `tests/test_edge_cli.py` xfail 두 개).
  - `nan` → `round(nan)` 이 `ValueError`, `inf` → `OverflowError` (추정 경로 없음: 시총은 `parse_krw_eok`, 재무값은 `parse_float` → `parse_float("nan")` 은 `nan` 을 돌려주므로 DART 가 `"NaN"` 문자열을 주면 터진다. 실응답 사례 미확인).
- 발견: C-5.

### `range_bar(r: InvestmentRatio, ascii_only: bool = False) -> str` (`cli.py:66-73`)

- `:68` `price`·`low_52w`·`high_52w` 중 하나라도 `None` 이거나 `high <= low` 면 `"-"`.
- `:70` `pos = (price - low) / (high - low)` 를 [0, 1] 로 자른다(52주 범위 밖 현재가도 막대 끝에 붙는다).
- `:71` `filled = round(pos * 10)` (banker's rounding). `:72` 글자 세트 선택. `:73` `채움*filled + 빈칸*(10-filled) + f" {pos*100:3.0f}%"`.
- 반환 예: `"█████░░░░░  50%"`, `"########## 100%"`(퍼센트는 폭 3 오른쪽 정렬, 앞에 공백 1).
- 경계 사례:
  - 막대와 퍼센트의 반올림이 따로 돌아 `pos=0.25` 면 막대 2칸(20%)인데 숫자는 `" 25%"`. `pos=0.35` → 4칸·`" 35%"`.
  - `price` 가 `nan` 이면 `max(nan, 0.0)` → `nan`, `min(nan, 1.0)` → `nan`, `round(nan)` → `ValueError` (추정: 네이버 `closePrice` 가 `"NaN"` 일 때만. `parse_float` 는 `"nan"` 을 거르지 않는다 — L7 수정 후에는 사라진다).
- 발견: C-12.

### `ROWS` (`cli.py:76-86`)

`(라벨, InvestmentRatio → str)` 목록. 순서대로:

| 라벨 | 식 | 출력 예 |
|---|---|---|
| 시장 | `r.market.value.upper()` 또는 `"-"` | `KOSPI` |
| 현재가 | `_num(r.price, "원", 0)` | `55,300원` |
| 시가총액 | `_krw_eok(r.market_cap)` (억원) | `1,002조 6,368억` |
| PER | `_num(r.per, "배")` | `5.39배` |
| PBR | `_num(r.pbr, "배")` | |
| EPS | `_num(r.eps, "원", 0)` | |
| BPS | `_num(r.bps, "원", 0)` | |
| 배당수익률 | `_num(r.dividend_yield, "%")` | |
| 외국인소진율 | `_num(r.foreign_ratio, "%")` | 네이버 `foreignRate`(키 `외인소진율`) |

`52주 위치` 행은 `ascii_only` 에 따라 글자가 달라 `render_table` 이 따로 붙인다(`:86` 주석, `:94`).
라벨 "외국인소진율"은 네이버 값의 의미와 맞다. 모델 주석(`schemas.py:120` "외국인비율")과는 다르다(schemas 문서 S-1).

### `render_table(ratios: Sequence[InvestmentRatio], ascii_only: bool = False) -> str` (`cli.py:89-104`)

- `:91` 머리글 1행: 첫 칸 `""`, 종목마다 `r.name or r.ticker`. `:92` 머리글 2행: 종목코드.
- `:93` 본문: `ROWS` 마다 라벨 + 포매터 결과. `:94` `"52주 위치"` 행 추가.
- `:96` 열마다 모든 행의 `display_width` 최대값.
- `:98-101` `line`: 첫 칸 왼쪽 정렬, 나머지 오른쪽 정렬, 칸 사이 공백 2, 오른쪽 공백 `rstrip`.
- `:103` 구분선 길이 = `sum(widths) + 2*(열수-1)` (전체 행 표시 폭과 같다).
- `:104` `[머리글, 코드행, 구분선, 본문...]` 을 개행으로 잇는다. 끝 개행 없음.
- 빈 `ratios` 면 라벨 열만 있는 표가 된다. `run` 은 빈 목록으로 부르지 않는다(`:179-180`).
- 부수효과 없음.

### `SORT_KEYS` (`cli.py:108-113`)

| `--sort` | 필드 | 내림차순 |
|---|---|---|
| `per` | `per` | 아니오(낮은 순) |
| `pbr` | `pbr` | 아니오 |
| `dividend` | `dividend_yield` | 예 |
| `cap` | `market_cap` | 예 |

argparse `choices=sorted(SORT_KEYS)` → `['cap', 'dividend', 'pbr', 'per']`.

### `sort_ratios(ratios, key: str) -> list[InvestmentRatio]` (`cli.py:116-121`)

- `:118` 모르는 `key` 는 `KeyError` (argparse 가 막으므로 CLI 경로에서는 안 난다; `test_sort_ratios_unknown_key_raises`).
- `:119-120` 값이 있는 종목만 안정 정렬(`list.sort` 는 `reverse=True` 에서도 동점 순서 유지).
- `:121` 값이 `None` 인 종목을 입력 순서대로 뒤에 붙인다. 입력은 바꾸지 않는다(새 리스트).
- 경계 사례:
  - PER·PBR 이 음수(적자·자본잠식)면 오름차순 맨 앞, 즉 "가장 싼" 자리에 온다. 0 도 값으로 취급.
  - `nan` 이 섞이면 비교가 모두 False 라 정렬 결과가 입력 순서에 의존한다(추정 경로 없음, 네이버는 `nan` 을 만들지 않는다).
- 발견: C-6.

### `resolve(naver: NaverScraper, query: str) -> str | None` (`cli.py:124-136`)

- `:130-131` `is_ticker(query)` (`^[0-9A-Z]{6}$`, 대문자화 후)면 검색 없이 `query.upper()`.
- `:132` `naver.search(query)` — 네이버 자동완성. 요청이 실패해도 예외 없이 `[]`(`naver.py:187-194`).
- `:133-134` 결과가 없으면 `None`.
- `:135-136` `same_name`(공백·대소문자 무시)으로 정확히 같은 이름이 있으면 그중 첫 코드, 없으면 **첫 검색 결과**의 코드.
- 반환: 6자리 코드(대문자) 또는 `None`. 예외: `naver.search` 는 예외를 삼키므로 사실상 없음(취소 제외).
- 경계 사례:
  - `"SAMSNG"` 처럼 영문 6자는 코드로 통과해 검색 없이 `fetch_batch` 로 간다(L15) → "지표를 받지 못했습니다".
  - 네트워크 실패도 "찾지 못했습니다"로 보인다.
  - `"삼성"` 같은 부분 이름은 첫 결과(ETF 일 수 있음)를 고른다. 표 머리글에 종목명이 나오므로 사용자가 알아챌 수 있다는 것이 설계 근거(docstring `:127-128`).
- 발견: C-8 (L14 와 같은 뿌리).

### `stdout_needs_ascii() -> bool` (`cli.py:139-145`)

- `"█░─".encode(sys.stdout.encoding or "ascii")` 가 `UnicodeEncodeError` 또는 `LookupError`(모르는 코덱)면 True.
- `encoding` 이 `None`·`""` 이면 `"ascii"` 로 보고 True.
- **한글 인코딩 가능 여부는 보지 않는다.** cp1252·latin-1 stdout 이면 True 를 돌려주지만 표 라벨·종목명이 여전히 한글이라 `print` 에서 `UnicodeEncodeError` (M6).
- `sys.stdout` 이 `None`(pythonw) 이거나 `encoding` 속성이 없는 대체 객체면 `AttributeError` (Nit).
- 발견: C-1.

### `print_models(models, model: type[BaseModel], fmt: str) -> None` (`cli.py:148-156`)

- `:150` `model_dump(mode="json")` — `datetime` 은 ISO 문자열, enum 은 값 문자열, `None` 은 JSON `null`.
- `:151-153` `fmt == "json"` → `json.dumps(rows, ensure_ascii=False, indent=2)` 한 번 `print`.
- `:154-156` 그 밖의 모든 `fmt` → CSV. 헤더 = `model.model_fields` 순서, `lineterminator="\n"`, `None` 은 빈 칸.
- 부수효과: stdout 쓰기. 빈 `models` 면 JSON `[]` 또는 헤더만.
- 경계 사례:
  - `ensure_ascii=False` 라 비 UTF-8 stdout 에서 `UnicodeEncodeError` (M6). CSV 도 종목명이 한글이면 헤더를 쓴 뒤 첫 행에서 터져 반쪽 파일이 남는다.
  - BOM 이 없어 Excel 에서 UTF-8 CSV 를 열면 한글이 깨진다(Windows 리다이렉트는 cp949 라 오히려 괜찮다).
  - Windows 텍스트 모드 stdout 은 `"\n"` 을 `"\r\n"` 으로 바꾸므로 `lineterminator="\n"` 이 맞다(`"\r\n"` 이면 `\r\r\n`).
  - `fmt` 를 검증하지 않아 `"table"` 을 넘겨도 CSV 가 나온다(호출자가 그렇게 부르지 않는다).
- 발견: C-13.

### `run(queries, fmt="table", sort=None, ascii_only=False) -> int` (`cli.py:159-188`)

- `:162-163` `NaverScraper()` 를 만들고 인스턴스 지연을 0.1~0.3초로 줄인다(클래스 기본 0.3~1.0, `naver.py:144-145`).
- `:164-174` `try/finally`:
  - `:166-171` 질의마다 `resolve`. `None` 이면 stderr `"'{q}' 에 맞는 종목을 찾지 못했습니다."` 후 계속. 이미 본 코드는 건너뛴다(입력 순서 유지).
  - `:172` 코드가 하나라도 있으면 `naver.fetch_batch(tickers)` (순차, 종목당 GET 2회), 없으면 `[]`.
  - `:174` 항상 `naver.close()`.
- `:176-178` 요청했는데 결과에 없는 코드를 **정렬된 코드 순서**로 stderr 에 `"{code}: 네이버에서 투자지표를 받지 못했습니다."`.
- `:179-180` 결과가 0건이면 1.
- `:181-182` `sort` 가 있으면 `sort_ratios`.
- `:183-187` 표면 `render_table` + 빈 줄 + 출처 문구, 아니면 `print_models(..., InvestmentRatio, fmt)`.
- `:188` 0.
- 예외: 이 경로의 네트워크 오류는 `search`·`fetch_stock_info` 가 모두 삼키므로 정상 흐름에서 예외가 올라오지 않는다. `print` 의 `UnicodeEncodeError`(M6), `BrokenPipeError`(`| head`), `KeyboardInterrupt` 는 올라간다.
- 부수효과: HTTP(검색 질의당 1회 + 종목당 2회), stdout·stderr 출력, 라이브러리 로그 WARNING 이 `logging.lastResort` 로 stderr 에 섞인다(예 `"[naver] Failed to fetch ticker 999999"`, 재시도 경고).
- 일부만 성공해도 0 (C-7).

### `_won(value: float | None) -> str` (`cli.py:191-193`)

원 단위 값을 `value / 1e8` 으로 억원으로 바꿔 `_krw_eok`. `None` → `"-"`. 0.5억 미만 손익은 `"0억"` 또는 `"-0억"`(L18). 1억 미만 정밀도는 버린다.

### `debt_ratio(fs: FinancialStatement) -> float | None` (`cli.py:196-200`)

- `total_liabilities` 가 `None` 이거나 `total_equity` 가 `None`·0·음수면 `None` (`not fs.total_equity` 가 `None`·0 을 같이 거르고 `<= 0` 이 음수를 거른다).
- 그 밖은 `부채총계 / 자본총계 * 100`. 부채 0 이면 `0.0`.
- `InvestmentRatio.debt_ratio` 필드(늘 `None`)와 이름이 같지만 별개다.

### `FIN_COLUMNS` (`cli.py:203-209`)

| 열 | 식 |
|---|---|
| 연도 | `str(f.year)` |
| 매출액 | `_won(f.revenue)` |
| 영업이익 | `_won(f.operating_income)` |
| 순이익 | `_won(f.net_income)` |
| 부채비율 | `_num(debt_ratio(f), "%")` |

### `render_financials(title, statements, ascii_only) -> str` (`cli.py:212-222`)

- `:216-217` 머리글 행 + 연도별 행. `:218` 열 폭. `:219-220` 첫 열 왼쪽, 나머지 오른쪽 정렬(머리글도 같은 규칙), 칸 사이 공백 2, `rstrip` 없음.
- `:221` 구분선 길이 = 머리글 행 표시 폭(빈 목록이면 40, `test_render_financials_empty_statements`).
- `:222` `[title, 머리글, 구분선, 행...]`.
- `statements` 순서를 그대로 쓴다(호출자는 연도 오름차순으로 준다).

### `run_financials(queries, years, api_key, fmt="table", ascii_only=False) -> int` (`cli.py:225-288`)

- `:232-233` `span = range(올해 - years, 올해)` — 올해는 빼고 직전 `years` 개 사업연도. 2026-12-07 에 `years=5` 면 2021~2025.
- `:234-246` `NaverScraper()`(기본 지연 0.3~1.0초). 질의마다 `easy.resolve_ticker`(엄격):
  - `StockNotFoundError` → 예외 메시지(후보 최대 5개)를 stderr 에 찍고 그 질의를 건너뛴다.
  - 같은 코드는 처음 질의만 남긴다(`targets: list[(질의, 코드)]`).
  - `finally` 에서 `naver.close()`.
- `:247-248` 대상이 없으면 1.
- `:250-257` `easy.open_dart(api_key)`:
  - `DartKeyError`(빈 키, corpCode 매핑 실패 — 틀린 키·네트워크·DART 장애 모두) → 메시지 stderr, 1.
  - `DartQuotaExceededError`(corpCode 다운로드가 status 020 JSON 을 줌) → 한도 안내 stderr, 1.
  - `open_dart` 는 실패 시 스스로 `close` 한다(`easy.py:74-76`).
- `:258-267` 대상마다 `span` 의 해마다 `dart.fetch_financials(code, y)` 를 **순차** 호출(종목×연도 회, M8). `None` 인 해는 뺀다.
  - `DartQuotaExceededError` → 한도 안내, **이미 모은 `found` 를 버리고** 1 (M3).
  - 그 밖의 예외(예: DART 가 200 + HTML 을 줘 `dart.py:469` `resp.json()` 이 `JSONDecodeError`, M1)는 잡지 않아 트레이스백·종료 코드 1, 역시 `found` 손실.
  - `finally` 에서 `dart.close()`.
- `:269-272` 재무제표가 한 해도 없는 종목마다 stderr `"{code}: {span[0]}~{span[-1]} 사업보고서 재무제표를 찾지 못했습니다."` (`years=1` 이면 `"2025~2025"`).
- `:273-275` 남은 종목이 없으면 1.
- `:276-278` JSON·CSV 면 모든 종목의 `FinancialStatement` 를 평탄화해 `print_models`, 0.
- `:279-288` 표면 종목마다 제목(`q.upper() == code` 면 코드, 아니면 `"{q} ({code})"` — 입력한 대소문자 그대로)과 `render_financials`, 블록 사이 빈 줄 하나(`"\n\n"`), 출처 문구, 0.
- 부수효과: Naver 검색, DART corpCode ZIP 1회(키당·실행당), `fnlttSinglAcnt` 종목×연도 회. DART 013(공시 없음) 등 non-000 status 는 `dart.py:288` WARNING 이 `lastResort` 로 stderr 에 찍힌다.
- 경계 사례:
  - 1~3월에는 직전 연도 사업보고서가 아직 없어(3월 말 제출) 마지막 해가 조용히 빠진다(그 해 호출 1회는 쓴다).
  - 결산월이 12월이 아닌 회사의 `bsns_year` 해석은 DART 규칙을 따른다(이 모듈은 관여하지 않는다).
  - DART 매핑에 없는 코드(ETF 등 `resolve_ticker` 가 단일 결과로 고른 종목)는 모든 해가 `None` → "찾지 못했습니다".
  - status 000 이지만 `ACCOUNT_MAP` 계정이 하나도 맞지 않으면(금융업 계정명 등, 추정) 모든 값이 `None` 인 행이 `"-"` 로 찍힌다.

### `main(argv: Sequence[str] | None = None) -> int` (`cli.py:291-331`)

- `:292-299` 파서: `prog="krx-fundamentals"`, 설명·예시.
- `:300` 위치 인자 `stocks`(`nargs="+"`, 1개 이상).
- `:301-303` `--json`·`--csv` 상호 배타 그룹.
- `:304-308` `--sort {cap,dividend,pbr,per}`.
- `:309-314` `--financials N`, 타입 `_years_arg`(`:334-341`, 정의가 `main` 뒤에 있지만 호출 시점에 이름을 찾으므로 문제없다).
- `:315` `parse_args` — 오류면 usage 와 메시지를 stderr 에 찍고 `SystemExit(2)`. `-h` 는 `SystemExit(0)`.
- `:316` `fmt` = `"json"` | `"csv"` | `"table"`.
- `:317` `ascii_only = stdout_needs_ascii()` (JSON·CSV 에서도 계산하지만 쓰지 않는다).
- `:318-319` `--financials` 가 없으면 `asyncio.run(run(...))` 결과를 반환.
- `:320-321` `--financials` 와 `--sort` 를 같이 주면 `parser.error` → `SystemExit(2)`.
- `:322-330` `DART_API_KEY` 를 `strip()` 해서 비면 안내(발급 URL 포함, **키 값은 찍지 않음**)를 stderr 에, 2 를 **반환**.
- `:331` `asyncio.run(run_financials(...))`.
- 경계 사례:
  - 이미 이벤트 루프가 도는 곳(Jupyter)에서 `cli.main([...])` 을 부르면 `asyncio.run` 이 `RuntimeError`, 코루틴은 "never awaited" 경고(C-10). `easy._run` 같은 분기가 없다.
  - Ctrl-C: `asyncio.run` 이 메인 태스크를 취소해 `finally` 의 `close` 가 돈 뒤 `KeyboardInterrupt` 트레이스백(종료 상태 130, 추정·POSIX).

### `_years_arg(text: str) -> int` (`cli.py:334-341`)

- `int(text)` 실패 → `ArgumentTypeError("정수가 아닙니다: '...'")` (`from None` 으로 원인 숨김).
- 1~10 밖 → `ArgumentTypeError("1~10 사이로 주세요 (DART 일일 호출 한도)")`.
- `int()` 가 받는 모든 표기를 받는다: `" 3 "`, `"+3"`, `"03"`, 전각 `"３"`, 아라비아-인도 숫자. `"3.0"`·`""` 는 거부.

### `if __name__ == "__main__": sys.exit(main())` (`cli.py:344-345`)

`python -m krx_fundamentals_client.cli` 지원. 패키지에 `__main__.py` 가 없어 `python -m krx_fundamentals_client` 는 안 된다.

## 3. 데이터 흐름 명세

### 3.1 공통 앞단

```text
argv ─ main() ─ argparse.parse_args
        ├ 파싱 오류 / --json+--csv / 잘못된 --sort / _years_arg 오류 ─► stderr usage+메시지, SystemExit(2)
        ├ -h ─► stdout 도움말, SystemExit(0)
        ├ fmt = json | csv | table
        ├ ascii_only = stdout_needs_ascii()      (막대 글자만 검사)
        ├ --financials 없음 ─► asyncio.run(run(stocks, fmt, sort, ascii_only))   ─► 3.2
        └ --financials N
            ├ --sort 도 있음 ─► parser.error ─► SystemExit(2)
            ├ DART_API_KEY.strip() 이 빔 ─► stderr 안내, return 2
            └ asyncio.run(run_financials(stocks, N, key, fmt, ascii_only))         ─► 3.3
```

### 3.2 투자지표 경로 (`run`)

```text
queries ─► NaverScraper (지연 0.1~0.3s)
  for q in queries:
     resolve(q): is_ticker → q.upper()
                 else search(q) ─ [] → None ─► stderr "'q' 에 맞는 종목을 찾지 못했습니다." (계속)
                                 ─ 정확히 같은 이름 → 그 코드, 아니면 첫 결과 코드
     중복 코드 제거(입력 순서 유지)
  tickers 있으면 fetch_batch(tickers): 종목마다 GET /basic + GET /integration → InvestmentRatio | None(버림)
  close()
missing = tickers - 받은 코드 ─► 정렬된 코드 순으로 stderr "{code}: 네이버에서 투자지표를 받지 못했습니다."
ratios 0건 ─► return 1
--sort ─► sort_ratios
table ─► render_table(ratios, ascii_only) + "\n출처: 네이버 증권 ..." ─► stdout
json  ─► json.dumps(model_dump(mode="json") 목록, ensure_ascii=False, indent=2) ─► stdout
csv   ─► DictWriter(InvestmentRatio.model_fields) ─► stdout
return 0
```

### 3.3 재무제표 경로 (`run_financials`)

```text
span = [올해-N, 올해-1]
NaverScraper (기본 지연) ─ for q: resolve_ticker(q)  (엄격)
     StockNotFoundError ─► stderr 메시지(후보 ≤5), 그 질의 건너뜀
     중복 코드 제거 ─ close()
targets 0건 ─► return 1
open_dart(key) ─ DartScraper(key) ─ load_corp_codes (corpCode.xml ZIP)
     DartKeyError ─► stderr, return 1
     DartQuotaExceededError ─► stderr 한도 안내, return 1
for (q, code) in targets: for y in span: fetch_financials(code, y)  (순차, 종목×연도 회)
     DartQuotaExceededError ─► stderr 한도 안내, found 버림, return 1
     그 밖의 예외 ─► 트레이스백, exit 1
dart.close()
재무제표 0건 종목 ─► stderr "{code}: {span[0]}~{span[-1]} ... 찾지 못했습니다."
남은 종목 0 ─► return 1
json/csv ─► print_models(평탄화한 FinancialStatement 목록) ─► return 0
table ─► 종목별 render_financials, "\n\n" 로 이음 + 출처 문구 ─► return 0
```

### 3.4 종료 코드

| 코드 | 조건 | 위치 |
|---|---|---|
| 0 | 투자지표 1건 이상 출력(일부 종목 실패 포함) | `cli.py:188` |
| 0 | 재무제표 1종목 이상 출력(일부 실패 포함) | `cli.py:278`, `:288` |
| 0 | `-h`/`--help` | `cli.py:315` (argparse `SystemExit(0)`) |
| 1 | 투자지표 0건(모든 질의 미해석 또는 모든 조회 실패) | `cli.py:179-180` |
| 1 | `--financials`: 해석된 종목 0 | `cli.py:247-248` |
| 1 | `--financials`: `DartKeyError` | `cli.py:252-254` |
| 1 | `--financials`: corpCode 단계 한도 소진 | `cli.py:255-257` |
| 1 | `--financials`: 조회 중 한도 소진 | `cli.py:263-265` |
| 1 | `--financials`: 모든 종목 재무제표 0건 | `cli.py:274-275` |
| 1 | 잡지 않은 예외(트레이스백): `JSONDecodeError`(M1), `UnicodeEncodeError`(M6), `BrokenPipeError` 등 | 파이썬 기본 동작 |
| 2 | argparse 오류(종목 없음, 모르는 옵션, `--json`+`--csv`, `--sort` 값, `--financials` 값) | `cli.py:315` (`SystemExit(2)`) |
| 2 | `--financials` 와 `--sort` 동시 사용 | `cli.py:321` (`SystemExit(2)`) |
| 2 | `--financials` 인데 `DART_API_KEY` 가 없거나 공백 | `cli.py:322-330` (return) |
| 130 (추정) | Ctrl-C | `KeyboardInterrupt` 미처리, POSIX 신호 종료 |

## 4. 오류 처리 매트릭스

| 실패 | 경로 | 감지 위치 | stdout | stderr | 종료 코드 | 자원 정리 |
|---|---|---|---|---|---|---|
| 종목명 검색 결과 없음 | run | `resolve` → `None` | 나머지 종목 | "찾지 못했습니다" | 다른 종목 있으면 0, 없으면 1 | `finally close` |
| 네이버 검색 네트워크 실패 | run | `naver.py:192-194` 가 `[]` | 위와 같음 | 라이브러리 WARNING + "찾지 못했습니다" | 위와 같음 | 위와 같음 |
| 종목명 애매(정확 일치 없음, 2건 이상) | run | 첫 결과 채택 | 첫 결과 종목 | 없음 | 0 | — |
| 종목명 애매 | financials | `StockNotFoundError` | — | 후보 목록 | 다른 종목 없으면 1 | `finally close` |
| 지표 조회 실패(404·5xx·파싱) | run | `fetch_stock_info` → `None` | 나머지 | WARNING + "지표를 받지 못했습니다" | 0 또는 1 | `finally close` |
| `DART_API_KEY` 없음 | financials | `main:322-323` | — | 발급 안내 | 2 | 연 것 없음 |
| 틀린 키·DART 장애·네트워크 | financials | `open_dart` → `DartKeyError` | — | 키·네트워크 확인 안내 | 1 | `open_dart` 가 close |
| 한도 소진(corpCode) | financials | `DartQuotaExceededError` | — | 한도 안내 | 1 | `open_dart` 가 close |
| 한도 소진(조회 중) | financials | `:263` | **없음(받은 결과 버림)** | 한도 안내 | 1 | `finally close` |
| DART 200 + HTML | financials | 잡지 않음(`dart.py:469`) | 없음 | 트레이스백 | 1 | `finally close` |
| 공시 없음(013) | financials | `fetch_financials` → `None` | 다른 해 | DART WARNING 로그 | 0 | — |
| 비 UTF-8·비 cp949 stdout | 둘 다 | 잡지 않음 | 일부만 | 트레이스백(`backslashreplace` 라 stderr 는 안 죽음) | 1 | `asyncio.run` 종료 시 |
| 파이프 끊김(`| head`) | 둘 다 | 잡지 않음 | 일부 | `BrokenPipeError` 트레이스백 | 1 (추정, 종료 시 flush 실패면 120) | — |

보안 확인: 키는 환경변수에서 읽어 `strip` 후 `DartScraper` 에 넘길 뿐 출력·로그에 쓰지 않는다. `DartKeyError` 메시지에 키가 없다.
DART 요청의 키는 `params` 로 넘어가 `base.py:111-114` 재시도 경고의 `url` 인자에 들어가지 않는다. CLI 는 로깅을 설정하지 않아
`httpx` 의 INFO 요청 로그(전체 URL)는 찍히지 않는다(`lastResort` 는 WARNING 이상만).

## 5. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| C-1 | Medium | `cli.py:139-145`, `:317` | 비 UTF-8·비 cp949 stdout(영어 Windows 리다이렉트 cp1252 등)에서 표·CSV·JSON 이 `UnicodeEncodeError` 로 죽는다. 검사가 막대 글자만 본다. stderr 는 파이썬 기본 `backslashreplace` 라 죽지 않고 `\uXXXX` 로 나온다 | `"".join(_BLOCKS).encode(sys.stdout.encoding or "ascii")` | `main` 첫머리에서 `"가"` 를 못 쓰는 스트림은 `stream.reconfigure(encoding="utf-8")`; `stdout_needs_ascii` 는 그 뒤에 부른다 | M6 |
| C-2 | Medium | `cli.py:259-265` | 조회 중 한도 소진이면 이미 받은 종목·연도까지 버리고 아무것도 출력하지 않는다 | `except DartQuotaExceededError: print(...); return 1` 이 `found` 를 쓰기 전에 반환 | 반환하지 말고 `quota_hit = True` 로 표시, 아래 출력 후 `return 1` | M3 |
| C-3 | Medium | `cli.py:259-267` (`dart.py:469`) | DART 가 점검·방화벽 HTML 을 200 으로 주면 `resp.json()` 이 try 밖이라 `JSONDecodeError` 가 CLI 까지 올라와 트레이스백, 받은 결과 손실 | `data = resp.json()` (`dart.py:469`), CLI 는 `DartQuotaExceededError` 만 잡음 | 근본은 M1(스크레이퍼에서 `None`). CLI 는 M1 전까지 `except Exception as e: print(f"DART 응답 오류: {type(e).__name__}", file=sys.stderr)` 로 받은 것까지 출력 | M1 |
| C-4 | Medium | `cli.py:260-261` | 종목×연도마다 `fnlttSinglAcnt` 단건 호출. 3종목×5년 = 15회 | `[await dart.fetch_financials(code, y) for y in span]` | `fetch_financials_batch(codes, y)` 로 연도당 1회 | M8 |
| C-5 | Low | `cli.py:59-60` | 0.5억 미만 손실이 `-0억` 으로 찍힌다 | `sign = "-" if value < 0 else ""` 가 `round` 앞 | `rounded = round(value); sign = "-" if rounded < 0 else ""` (xfail 3개 XPASS 됨) | L18 |
| C-6 | Low | `cli.py:108-121` | `--sort per`/`pbr` 이 음수 PER·PBR(적자·자본잠식)을 "가장 싼" 맨 앞에 둔다 | `("per", False)` 오름차순, 음수도 `known` | `per`·`pbr` 은 `<= 0` 을 `None` 처럼 뒤로 보내거나 도움말에 명시 | — |
| C-7 | Low | `cli.py:176-188`, `:269-278` | 일부 종목이 실패해도 종료 코드 0. 스크립트가 부분 실패를 못 가른다 | `if not ratios: return 1` 만 있음 | 문서화하거나 부분 실패 전용 코드(예 3) 도입 | — |
| C-8 | Low | `cli.py:124-136` | 종목명 해석이 `easy.resolve_ticker` 와 두 벌이고, 애매할 때 첫 결과(ETF 일 수 있음)를 조용히 고른다. 검색 네트워크 실패도 "찾지 못했습니다"로 보인다 | `return exact[0] if exact else hits[0][0]` | `resolve_ticker(..., strict=False)` 로 합치기 | L14 |
| C-9 | Low | `cli.py:232-233` | 1~3월에는 직전 연도 사업보고서가 없어 마지막 해가 조용히 빠지고 호출 1회를 쓴다 | `range(this_year - years, this_year)` | 마지막 해가 `None` 이면 stderr 에 "아직 공시 전일 수 있음" 한 줄, 또는 문서화 | — |
| C-10 | Nit | `cli.py:319`, `:331` | 실행 중인 루프 안에서 `main()` 을 부르면 `RuntimeError` | `asyncio.run(...)` | `easy._run` 재사용 | — |
| C-11 | Nit | `cli.py:41-43` | 폭 Ambiguous(`A`)·결합 문자를 1칸으로 세어 일부 종목명에서 열이 어긋날 수 있다 | `in "WF"` | 결합 문자(`unicodedata.combining`)는 0칸 | — |
| C-12 | Nit | `cli.py:70-73` | 막대(반올림 칸)와 퍼센트가 따로 반올림돼 0.25 → 2칸/25%. `price=nan` 이면 `round` 가 `ValueError`(추정 경로) | `filled = round(pos * _BAR_WIDTH)` | `math.isfinite` 가드 | L7 |
| C-13 | Nit | `cli.py:148-156` | `fmt` 를 검증하지 않아 json 이 아니면 모두 CSV. BOM 없음 | `if fmt == "json": ... ` 다음이 무조건 CSV | `assert fmt in ("json", "csv")`; Excel 용 `--csv` 는 문서에 UTF-8 안내 | — |
| C-14 | Nit | `cli.py:177` | 누락 종목을 입력 순서가 아닌 코드 정렬 순서로 알린다 | `for code in sorted(missing)` | `[t for t in tickers if t in missing]` | — |
| C-15 | Nit | `cli.py:162-163` vs `:234` | 두 경로의 네이버 지연이 다르다(0.1~0.3 vs 0.3~1.0) | `naver.min_delay, naver.max_delay = 0.1, 0.3` 가 `run` 에만 | 의도면 주석, 아니면 통일 | — |
| C-16 | Nit | `cli.py:271` | `--financials 1` 이면 `"2025~2025"` | `f"{span[0]}~{span[-1]}"` | 길이 1이면 한 해만 | — |
| C-17 | Nit | 전체 | 라이브러리 WARNING 로그(DART 013, 재시도)가 `lastResort` 로 stderr 에 섞여 CLI 안내와 형식이 다르다 | CLI 가 로깅을 설정하지 않음 | `main` 에서 `logging.getLogger("krx_fundamentals_client").setLevel(logging.ERROR)` 또는 `--verbose` | — |
| C-18 | Nit | `cli.py:319`, `:331` | `KeyboardInterrupt`·`BrokenPipeError` 가 트레이스백으로 나온다 | 처리 없음 | `except KeyboardInterrupt: return 130`, `BrokenPipeError` 는 `os.dup2(devnull, stdout)` 후 1 | — |
| C-19 | Nit | `cli.py:281` | 표 제목에 사용자가 친 대소문자(`sk하이닉스 (000660)`)가 그대로 나온다 | `f"{q} ({code})"` | 검색 결과의 종목명을 들고 다니기 | — |

## 6. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| `display_width` | `test_cli.py::test_display_width_counts_hangul_as_two`, `test_edge_cli.py::test_display_width_mixed` |
| `_pad` | `test_edge_cli.py::test_pad_left_right_and_overflow` |
| `_num` | `test_edge_cli.py::test_num_formats` |
| `_krw_eok` | `test_cli.py::test_krw_eok_formats_jo_and_eok`, `::test_krw_eok_negative`, `test_edge_cli.py::test_krw_eok_edges`, xfail `::test_krw_eok_small_negative_has_no_sign` |
| `_won` | `test_edge_cli.py::test_won_edges`, xfail `::test_won_small_loss_has_no_sign` |
| `range_bar` | `test_cli.py::test_range_bar_position_and_missing`, `test_edge_cli.py::test_range_bar_below_low_clamps_to_zero`, `::test_range_bar_at_low_is_zero`, `::test_range_bar_above_high_clamps_to_full`, `::test_range_bar_thirty_percent`, `::test_range_bar_degenerate_is_dash` |
| `render_table` | `test_cli.py::test_render_table_columns_line_up`, `::test_render_table_encodes_in_cp949`, `test_edge_cli.py::test_render_table_without_name_or_values_uses_ticker_and_dashes` |
| `sort_ratios` | `test_cli.py::test_sort_ratios_direction_and_missing_last`, `test_edge_cli.py::test_sort_ratios_all_missing_keeps_input_order`, `::test_sort_ratios_empty`, `::test_sort_ratios_unknown_key_raises`, `::test_sort_ratios_ties_are_stable`, `::test_sort_ratios_pbr_ascending_cap_descending`, `::test_sort_ratios_does_not_mutate_input` |
| `resolve` | `test_cli.py::test_resolve_ticker_passthrough_skips_search`, `::test_resolve_prefers_exact_name`, `::test_resolve_exact_name_ignores_case` |
| `stdout_needs_ascii` | `test_edge_cli.py::test_stdout_needs_ascii`, `test_cli.py::test_main_picks_ascii_for_cp949_stdout`, `::test_main_keeps_block_bars_on_utf8` |
| `print_models` | `test_cli.py::test_main_json_output`, `::test_csv_output_header`, `::test_financials_json`, `::test_financials_csv` |
| `run` | `test_cli.py::test_main_json_output`, `::test_main_fails_when_nothing_found`, `::test_main_sort_flag`, `::test_csv_output_header` |
| `debt_ratio` | `test_edge_cli.py::test_debt_ratio_undefined`, `::test_debt_ratio_values`, `test_cli.py::test_financials_table`(25.00%) |
| `render_financials` | `test_edge_cli.py::test_render_financials_empty_statements`, `::test_render_financials_ascii_rule`, `test_cli.py::test_financials_table` |
| `run_financials` | `test_cli.py::test_financials_table`, `::test_financials_json`, `::test_financials_csv`, `::test_financials_quota_exceeded`, `::test_financials_ambiguous_name_is_reported_not_guessed`, `::test_financials_bad_key_says_so` |
| `main`·`_years_arg` | `test_cli.py::test_csv_and_json_are_exclusive`, `::test_financials_without_key_exits_2`, `::test_financials_years_range`, `::test_financials_rejects_sort`, `::test_readme_cli_command_matches_entry_points`, `test_edge_cli.py::test_years_arg_valid`, `::test_years_arg_invalid` |

덮이지 않는 경로:

- `run`: 일부만 받은 경우의 "지표를 받지 못했습니다" stderr 와 종료 코드 0, 같은 코드 중복 입력 제거(`fake_naver.fetch_batch` 가 입력을 무시하고 고정 목록을 돌려줘 `missing` 경로가 사실상 검증되지 않는다).
- `run_financials`: corpCode 단계 한도 소진(`:255-257`), 모든 종목 0건(`:269-275`), 여러 종목 블록 이음, `"{q} ({code})"` 제목 분기, 조회 중간 한도 소진 시 부분 결과(현 테스트는 첫 호출에서 터져 손실 여부를 못 본다), 비 JSON 응답.
- `main`: `DART_API_KEY` 가 공백만인 경우, cp1252 stdout(M6), `__main__` 블록, Ctrl-C·파이프 끊김.

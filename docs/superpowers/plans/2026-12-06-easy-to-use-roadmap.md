# 쉽게 쓰는 krx-fundamentals-client — 개선 로드맵

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 파이썬을 조금 아는 개인 투자자도 설치 한 줄, 키 없이, 노트북(Jupyter·Colab)이나 Windows 터미널에서 바로 쓸 수 있게 한다.

**완료 기준(Done):** `pip install krx-fundamentals-client` 후 Jupyter/Colab 에서 `asyncio` 없이 3줄로 투자지표 DataFrame 을 얻고,
Windows 터미널에서 CLI 출력을 파일로 리다이렉트해도 깨지지 않는다. 검증: CI(ubuntu + windows) 통과, `tests/test_readme.py` 가 README 의 새 예제를 컴파일·import 확인, Colab 노트북을 새 런타임에서 한 번 실행.

**Architecture:** 기존 async 스크레이퍼는 그대로 두고(quant-airflow 가 쓰는 공개 API 불변), 그 위에 얇은 동기 파사드와 선택적 pandas 변환을 더한다. 서버·캐시·저장은 넣지 않는다(fec1bcb 결정).

**Tech Stack:** Python 3.11+, httpx, pydantic v2, pytest + pytest-httpx, 선택 의존성 pandas.

**Spec:** 이 문서 자체. 근거는 아래 "현재 상태".

## 현재 상태 (2026-12-06 실측)

| 항목 | 상태 | 쉽게 쓰는 데 미치는 영향 |
|---|---|---|
| PyPI | 404, 0.2.0 준비 완료(#21), `release` environment 있음 | 설치가 `pip install git+https://...` — 가장 큰 진입 장벽 |
| GitHub | 스타 0, 포크 1, 14일 조회 13(고유 11), 클론 487(고유 157) | 클론은 대부분 quant-airflow 이미지 빌드. 사람 유입은 거의 없음 |
| 이슈 | #12 닫힘(#17, 외부 기여 @sogav21). #13(테스트 추가)·#14(comparison 영어판) 열림, good first issue | 외부 기여자용으로 남겨 둔다 |
| API 형태 | 전부 async. README 예제가 `asyncio.run(main())` | Jupyter·Colab 에서 `asyncio.run()` 은 `RuntimeError`(이미 도는 루프). 초보자가 첫 줄에서 막힌다 |
| 결과 형태 | Pydantic 모델/리스트만 | pykrx·FinanceDataReader 사용자는 DataFrame 을 기대한다 |
| CLI(Windows) | 52주 막대에 `█`·`░` | 둘 다 cp949 로 인코딩 불가 → `krx-fundamentals 삼성전자 > out.txt` 가 Windows 에서 `UnicodeEncodeError` |
| `KrxScraper` | KRX 로그인 요구로 예외 없이 `[]` | 새 사용자가 "종목 없음"으로 오해. 문서로만 경고 |
| `NaverConsensusScraper` | 최상위 export 없음, tuple 반환 | README 예제만 `scrapers.naver` 에서 import. quant-airflow 가 tuple 시그니처를 쓰므로 반환형은 못 바꾼다 |
| CI | ubuntu, 3.11~3.13 | Windows 회귀를 잡지 못한다 |

## Global Constraints

- 공개 API(`DartScraper`·`DartQuotaExceededError`·`FinancialStatement`·`ReportType`·`NaverConsensusScraper`)의 시그니처·필드는 바꾸지 않는다 — quant-airflow 가 `@main` 으로 받는다. 추가만 한다.
- 라이브러리는 환경변수를 읽지 않는다. 예외: CLI(`cli.py`)는 사용자 진입점이므로 `DART_API_KEY` 를 읽어도 된다(Task 7).
- 필수 의존성은 지금 넷(`httpx`·`beautifulsoup4`·`lxml`·`pydantic`)을 유지한다. pandas 는 extra `[pandas]`.
- 값이 없으면 `None` — 지어내지 않는다. 빈 결과와 실패를 섞지 않는다.
- 커밋은 영어 Conventional Commits, 작은 PR 로 나눠 체크 통과 후 머지. `ruff format` 은 기능 커밋에 섞지 않는다.
- 실 DART API 대량 호출은 사용자 확인 후.

## Review Focus

1. **이미 이벤트 루프가 도는 환경(Jupyter·Colab·FastAPI 핸들러)에서 동기 파사드 호출** — 예외 없이 결과를 돌려줘야 한다 → Task 2 `test_sync_works_inside_running_loop`.
2. **Windows cp949 stdout 으로 CLI 출력** — 막대를 ASCII 로 바꿔 끝까지 출력 → Task 1 `test_render_table_encodes_in_cp949`.
3. **종목명이 여러 종목에 걸리거나 하나도 안 걸림**(`"삼성"`) — 조용히 첫 번째를 고르지 말고 어느 입력이 안 됐는지 알린다 → Task 2 `test_get_ratios_unknown_name_raises`.
4. **pandas 미설치 상태에서 `to_dataframe` 호출** — `pip install "krx-fundamentals-client[pandas]"` 안내가 담긴 `ImportError` → Task 3 `test_to_dataframe_without_pandas_hints_extra`.
5. **KRX 가 `LOGOUT` 을 돌려줄 때** — 빈 리스트가 아니라 원인이 적힌 예외 → Task 4 `test_krx_logout_raises_blocked`.

---

## 단계 0 — 설치 장벽 제거 (사용자 결정·작업 필요)

### Task 0: PyPI 0.2.0 배포와 설치 안내 교체

사용자 몫: pypi.org 에서 Trusted Publisher(pending publisher) 등록 — owner `younghwan91`, repo `krx-fundamentals-client`, workflow `publish.yml`, environment `release`. 그다음 `v0.2.0` 태그 푸시 승인.

**Files:** Modify `README.md`, `README.en.md`, `llms.txt`, `CONTRIBUTING.md`(설치 줄만)

- [ ] **Step 1:** 사용자 확인 후 `git tag v0.2.0 && git push origin v0.2.0`, `gh run watch` 로 publish 워크플로 성공 확인.
- [ ] **Step 2:** 익명으로 `curl -s https://pypi.org/pypi/krx-fundamentals-client/json | jq .info.version` → `"0.2.0"`, 새 venv 에서 `pip install krx-fundamentals-client && krx-fundamentals 삼성전자` 실행.
- [ ] **Step 3:** 문서의 `pip install git+https://...` → `pip install krx-fundamentals-client`, `uvx --from git+... krx-fundamentals` → `uvx krx-fundamentals-client`(같은 이름의 스크립트가 이미 있다). "PyPI 에 아직 없다" 문장 삭제, PyPI 버전 배지 추가. `CLAUDE.md` 의 "PyPI 에 아직 없다" 줄도 갱신.
- [ ] **Step 4:** `uv run pytest -q` 통과(`test_readme.py`), PR → 머지.

## 단계 1 — 첫 5분 경험 (코드)

### Task 1: Windows 에서 CLI 가 깨지지 않게 + Windows CI

**Files:**
- Modify: `src/krx_fundamentals_client/cli.py:48-95` (`range_bar`, `render_table`), `main()`
- Modify: `.github/workflows/ci.yml` (test 매트릭스에 `windows-latest` 를 3.12 하나로 추가)
- Test: `tests/test_cli.py`

**Interfaces:** Produces `range_bar(r: InvestmentRatio, ascii_only: bool = False) -> str`, `render_table(ratios, ascii_only: bool = False) -> str`. `main()` 은 `sys.stdout.encoding` 으로 `"█░─"` 인코딩을 시도해 실패하면 `ascii_only=True`(막대 `#`/`-`, 구분선 `-`).

- [ ] **Step 1:** 실패 테스트 — `test_render_table_encodes_in_cp949`: `render_table(ratios, ascii_only=True).encode("cp949")` 가 예외 없음, `"█" not in` 결과. `test_main_picks_ascii_for_cp949_stdout`: `monkeypatch` 로 `sys.stdout` 을 `io.TextIOWrapper(io.BytesIO(), encoding="cp949")` 로 바꾸고 `run` 을 목으로 대체한 뒤 `main(["005930"])` 가 0 반환.
- [ ] **Step 2:** `uv run pytest tests/test_cli.py -q` → FAIL.
- [ ] **Step 3:** 구현. 한글 텍스트는 cp949 로 인코딩되므로 막대·선만 바꾼다.
- [ ] **Step 4:** PASS 확인, `uv run ruff check src tests`.
- [ ] **Step 5:** `fix(cli): fall back to ASCII bars when stdout cannot encode block characters` — PR, ubuntu·windows 체크 통과 후 머지.

### Task 2: 동기 파사드 — Jupyter·Colab 에서 `await`/`asyncio` 없이

**Files:**
- Create: `src/krx_fundamentals_client/easy.py`
- Modify: `src/krx_fundamentals_client/__init__.py` (export 추가)
- Test: `tests/test_easy.py`

**Interfaces:**
- Consumes: `NaverScraper.search`, `NaverScraper.fetch_batch`, `DartScraper.fetch_financials`/`fetch_dividends`, `cli.resolve` 의 이름→코드 규칙(공용 함수로 `easy.py` 로 옮기고 `cli.py` 가 그것을 쓴다).
- Produces:
  - `get_ratios(stocks: str | Sequence[str]) -> list[InvestmentRatio]` — 종목명 또는 6자리 코드, 키 불필요.
  - `get_financials(stock: str, years: int | Iterable[int], *, api_key: str, report_type: ReportType = ReportType.ANNUAL) -> list[FinancialStatement]` — 공시 없는 해는 빠진다.
  - `get_dividends(stock: str, years: int | Iterable[int], *, api_key: str) -> list[Dividend]`
  - `class StockNotFoundError(LookupError)` — `.query` 속성.
  - 내부 `_run(coro)`: 도는 루프가 없으면 `asyncio.run`, 있으면 `concurrent.futures.ThreadPoolExecutor(1)` 에서 `asyncio.run` 후 `.result()`. `nest_asyncio` 같은 의존성은 넣지 않는다.

- [ ] **Step 1:** 실패 테스트 (`httpx_mock` 으로 네이버 응답 고정 — `tests/test_cli.py` 의 픽스처 재사용):
  - `test_get_ratios_accepts_name_and_code`: `get_ratios(["삼성전자", "000660"])` → 코드 `["005930", "000660"]` 순서 유지.
  - `test_get_ratios_single_string`: `get_ratios("005930")` → 길이 1.
  - `test_get_ratios_unknown_name_raises`: 검색 결과 0건 → `StockNotFoundError`, `e.query == "없는회사"`.
  - `test_sync_works_inside_running_loop`: `async def` 테스트 안에서 `get_ratios("005930")` 호출해 결과 받음.
  - `test_get_financials_skips_missing_years`: 2023 공시 있음, 2024 `None` → 길이 1.
- [ ] **Step 2:** FAIL 확인.
- [ ] **Step 3:** 구현. 이름이 여러 종목에 걸리면 `search` 의 정확히 같은 이름을 우선, 없으면 `StockNotFoundError`(후보 이름을 메시지에). 각 호출은 스크레이퍼를 열고 `finally` 에서 닫는다.
- [ ] **Step 4:** `uv run pytest -q` 전체 통과(`test_cli.py` 회귀 포함).
- [ ] **Step 5:** `feat: add sync helpers get_ratios/get_financials/get_dividends for notebooks` — PR → 머지.

### Task 3: pandas 변환 (선택 extra)

**Files:**
- Create: `src/krx_fundamentals_client/frame.py`
- Modify: `pyproject.toml` (`[project.optional-dependencies] pandas = ["pandas>=2.0"]`, dev 에 pandas 추가), `__init__.py`
- Test: `tests/test_frame.py`

**Interfaces:** Produces `to_dataframe(items: BaseModel | Sequence[BaseModel]) -> "pandas.DataFrame"` — 행 = 모델 하나, 열 = `model_dump()` 필드, enum 은 값 문자열. pandas 는 함수 안에서 import.

- [ ] **Step 1:** 실패 테스트 — `test_to_dataframe_columns_match_model_fields` (`InvestmentRatio` 2개 → `df.shape[0] == 2`, `"per" in df.columns`, `df["market"].iloc[0] == "kospi"`), `test_to_dataframe_empty_list` (빈 DataFrame), `test_to_dataframe_without_pandas_hints_extra` (`monkeypatch.setitem(sys.modules, "pandas", None)` → `ImportError` 메시지에 `krx-fundamentals-client[pandas]`).
- [ ] **Step 2~4:** FAIL → 구현 → PASS, `uv lock` 갱신 후 `uv lock --check`.
- [ ] **Step 5:** `feat: add to_dataframe behind the optional pandas extra` — PR → 머지.

### Task 4: `KrxScraper` 차단을 조용한 빈 리스트 대신 예외로

**Files:**
- Modify: `src/krx_fundamentals_client/scrapers/krx.py` (`_get_otp`, 220행 근처), `__init__.py`
- Test: `tests/test_scrapers.py`

**Interfaces:** Produces `class KrxBlockedError(RuntimeError)` (최상위 export). `_get_otp` 가 응답 본문 `"LOGOUT"` 이면 raise, 메시지에 `NaverScraper` 대안과 `docs/krx-blocked.md` 링크.

- [ ] **Step 1:** 사전 확인 — quant-airflow 에서 `grep -rn "KrxScraper" ~/git/quant-airflow` 0건이어야 진행(있으면 사용자에게 묻는다).
- [ ] **Step 2:** 실패 테스트 `test_krx_logout_raises_blocked`: OTP 엔드포인트가 `LOGOUT` 을 돌려주면 `fetch_ratios(...)` 가 `KrxBlockedError`.
- [ ] **Step 3~4:** 구현 → PASS. README·`llms.txt`·`docs/krx-blocked.md`·CLAUDE.md 함정 문단의 "예외 없이 빈 리스트" 서술을 새 동작으로 고친다. CHANGELOG 에 "바뀐 동작".
- [ ] **Step 5:** `fix(krx): raise KrxBlockedError instead of returning empty results when KRX requires login` — PR → 머지.

### Task 5: 컨센서스 최상위 export

**Files:** Modify `__init__.py`, `README.md`·`README.en.md` 예제 import 줄. Test `tests/test_readme.py`(기존).

- [ ] `NaverConsensusScraper` 를 `krx_fundamentals_client` 에서 바로 import 할 수 있게 추가(반환형 tuple 은 그대로 — quant-airflow). README 예제를 `from krx_fundamentals_client import NaverConsensusScraper` 로. `pytest -q` 통과 → `feat: export NaverConsensusScraper at the package top level` PR → 머지.

## 단계 2 — 문서와 진입로

### Task 6: README 를 "세 가지 출발점"으로 재구성 + Colab 노트북

Task 0·2·3 이후.

**Files:**
- Create: `examples/quickstart.ipynb` (셀: `!pip install "krx-fundamentals-client[pandas]"` → `get_ratios` → `to_dataframe` → `screen_stocks` → DART 키 입력(`getpass`) 후 `get_financials` 5개년 → 매출 막대그래프)
- Modify: `README.md`, `README.en.md`, `llms.txt`, `examples/README.md`

- [ ] **Step 1:** README 빠른 시작을 세 갈래로: ① 터미널(`uvx krx-fundamentals-client 삼성전자`), ② 노트북(동기 3줄 + DataFrame, "Open in Colab" 배지), ③ 앱(async, 지금 예제). 기존 async 예제는 `docs/guide.md` 로 옮기고 README 에는 하나만 남긴다(readme-update 스킬 사용).
- [ ] **Step 2:** 노트북을 새 Colab 런타임에서 처음부터 실행해 출력 셀을 저장한다(실측 날짜 표기).
- [ ] **Step 3:** `uv run pytest -q` (`test_readme.py` 가 새 블록 import 확인) → `docs: lead with CLI, notebook and async starting points` PR → 머지.

### Task 7: CLI 확장 — 재무제표와 CSV

**Files:** Modify `src/krx_fundamentals_client/cli.py`, Test `tests/test_cli.py`

**Interfaces:** 기존 `krx-fundamentals 종목...` 그대로. 추가: `--csv`(표 대신 CSV, `--json` 과 배타), `--financials N`(최근 N개 사업연도 매출·영업이익·순이익·부채비율; `DART_API_KEY` 환경변수 필요, 없으면 발급 링크와 함께 종료 코드 2).

- [ ] 테스트: `test_csv_output_header`(첫 줄이 `code,name,market,price,...`), `test_csv_and_json_are_exclusive`(argparse 오류), `test_financials_without_key_exits_2`(stderr 에 `opendart.fss.or.kr`). FAIL → 구현(Task 2 의 `get_financials` 재사용) → PASS → `feat(cli): add --csv and --financials` PR → 머지.

## 단계 3 — 확산 (Task 0 이후)

- **기여 이슈 보충:** #13·#14 는 외부 기여자 몫으로 남긴다. 단계 1~2 가 끝나면 good first issue 2~3개를 더 연다 — `docs/guide.md` 영어판, CLI `--sort roe` 같은 작은 것. 각 이슈는 #12 형식(무엇·왜 / 어디를 보면 / 완료 기준 / 로컬 실행)을 따른다.
- **런칭 글:** GeekNews·velog. Claude 는 velog **초안**까지만 만든다(공개 발행은 사용자). 글의 첫 화면은 CLI 출력과 Colab 링크.
- **llms.txt:** 동기 파사드·`to_dataframe`·`KrxBlockedError` 를 반영해 AI 코딩 도구가 맞는 코드를 쓰게 한다(Task 2~4 PR 에 각각 포함).

## 하지 않는 것

- 서버·캐시·DB 재도입, 웹 UI(코드 없이 보는 화면은 fin-checkup 이 맡는다).
- KRX 로그인 우회.
- `NaverConsensusScraper` 반환형 변경(quant-airflow 호환). 모델 반환 메서드가 필요하면 별도 이슈로.
- 자동 생성 API 레퍼런스 사이트 — 사용자가 늘고 요청이 생기면.

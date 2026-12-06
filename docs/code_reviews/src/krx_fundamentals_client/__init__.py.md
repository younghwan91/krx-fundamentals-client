# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/__init__.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/__init__.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 57 |
| 관련 감사 ID | L9·L10(공개 API 정리 시 이 파일의 `__all__` 영향), L12(재수출 모델) |

## 1. 역할

패키지의 공개 API 를 한곳에 모아 재수출하고 `__all__` 로 고정한다. 정의·로직이 없고 import 만 있다.
사용자는 `from krx_fundamentals_client import get_ratios, DartScraper, FinancialStatement` 처럼 최상위에서 가져온다.
`cli` 는 재수출하지 않는다(콘솔 스크립트는 `krx_fundamentals_client.cli:main` 을 직접 가리킨다).

### 줄별 내용

| 줄 | 내용 |
|---|---|
| `:1` | 모듈 docstring "krx-fundamentals-client — 국내 기업 펀더멘탈 Python 클라이언트 라이브러리." |
| `:3-9` | `easy` 에서 `DartKeyError`, `StockNotFoundError`, `get_dividends`, `get_financials`, `get_ratios` |
| `:10` | `frame.to_dataframe` |
| `:11-23` | `models.schemas` 에서 `Company`, `Dividend`, `Executive`, `FinancialStatement`, `InvestmentRatio`, `Market`, `RankingMetric`, `ReportType`, `SectorOverview`, `Shareholder`, `SharesOutstanding` |
| `:24` | `scrapers.base.BaseScraper` |
| `:25` | `scrapers.dart` 에서 `DartQuotaExceededError`, `DartScraper` |
| `:26` | `scrapers.krx` 에서 `KrxBlockedError`, `KrxScraper` |
| `:27` | `scrapers.naver` 에서 `NaverConsensusScraper`, `NaverScraper` |
| `:28` | `screening` 에서 `rank_stocks`, `screen_stocks` |
| `:30-57` | `__all__` 26개, 알파벳 순(대문자 먼저) |

### 공개 표면(`__all__`)

| 이름 | 출처 | 종류 | 외부 소비자 |
|---|---|---|---|
| `BaseScraper` | `scrapers.base` | 추상 클래스 | — |
| `Company` | `models.schemas` | 모델 | — |
| `DartKeyError` | `easy` | 예외(`ValueError`) | — |
| `DartQuotaExceededError` | `scrapers.dart` | 예외(`Exception`) | **quant-airflow** |
| `DartScraper` | `scrapers.dart` | 스크레이퍼 | **quant-airflow** |
| `Dividend` | `models.schemas` | 모델 | — |
| `Executive` | `models.schemas` | 모델 | — |
| `FinancialStatement` | `models.schemas` | 모델 | **quant-airflow** |
| `InvestmentRatio` | `models.schemas` | 모델 | — |
| `KrxBlockedError` | `scrapers.krx` | 예외(`RuntimeError`) | — |
| `KrxScraper` | `scrapers.krx` | 스크레이퍼(차단 중) | — |
| `Market` | `models.schemas` | `StrEnum` | — |
| `NaverConsensusScraper` | `scrapers.naver` | 스크레이퍼 | **quant-airflow** |
| `NaverScraper` | `scrapers.naver` | 스크레이퍼 | — |
| `RankingMetric` | `models.schemas` | `StrEnum` | — |
| `ReportType` | `models.schemas` | `StrEnum` | **quant-airflow** |
| `SectorOverview` | `models.schemas` | 모델 | — |
| `Shareholder` | `models.schemas` | 모델 | — |
| `SharesOutstanding` | `models.schemas` | 모델 | **quant-airflow** |
| `StockNotFoundError` | `easy` | 예외(`LookupError`) | — |
| `get_dividends` | `easy` | 동기 함수 | — |
| `get_financials` | `easy` | 동기 함수 | — |
| `get_ratios` | `easy` | 동기 함수 | — |
| `rank_stocks` | `screening` | 순수 함수 | — |
| `screen_stocks` | `screening` | 순수 함수 | — |
| `to_dataframe` | `frame` | 함수 | — |

import 한 이름 26개와 `__all__` 26개가 정확히 일치한다(빠짐·남음 없음).

재수출하지 않는 공개 이름(언더스코어 없음): `easy.open_dart`·`is_ticker`·`same_name`·`resolve_ticker`(CLI 가 씀),
`scrapers.base.parse_float`·`parse_int`·`describe_http_error`·`RETRYABLE_4XX`·`USER_AGENTS`,
`scrapers.dart.QUOTA_EXHAUSTED_STATUS`·`CORP_MAP_TTL`·`CORP_MAP_RETRY_AFTER`·`REPORT_CODE`·`ACCOUNT_MAP`·`MULTI_BATCH_SIZE` 등,
`scrapers.naver.parse_consensus`·`parse_estimate`·`parse_unit_number`·`parse_krw_eok`·`parse_total_infos`. 하위 모듈 경로로는 접근할 수 있다.

### 호출자와 피호출자

- 호출자: 모든 사용자 코드, `README.md`·`docs/guide.md` 예제(`tests/test_readme.py` 가 `hasattr` 로 이름 존재를 검사), `examples/`, quant-airflow.
- 피호출자: 위 다섯 하위 모듈. 하위 모듈끼리의 import 는 순환이 없다(`ARCHITECTURE.md` §3).

## 2. import 시점 동작(데이터 흐름)

```text
import krx_fundamentals_client
  ├ easy ── models.schemas (pydantic) , scrapers.dart ── scrapers.base (httpx) , scrapers.naver
  │        + asyncio, re, warnings, concurrent.futures
  ├ frame ── pydantic (pandas 는 import 하지 않음)
  ├ models.schemas (이미 로드)
  ├ scrapers.base / dart / krx / naver (krx: csv, io)
  └ screening
부수효과: 모듈 로거 생성(getLogger), 정규식 컴파일, 상수 정의뿐.
          네트워크 요청·환경변수 읽기·로깅 설정·핸들러 추가·스레드 생성 없음.
```

- 첫 import 에 `httpx`·`pydantic` 과 모든 스크레이퍼(차단된 KRX 포함)를 즉시 로드한다. `argparse`·`pandas` 는 로드하지 않는다.
- 패키지 로거(`krx_fundamentals_client.*`)에 `NullHandler` 를 붙이지 않는다. 사용자가 로깅을 설정하지 않으면 WARNING 이상이
  `logging.lastResort` 로 stderr 에 나간다(예: 네이버 실패, DART non-000 status). Jupyter 에서는 빨간 출력으로 보인다(I-2).

## 3. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| I-1 | Low | `__init__.py:30-57` | quant-airflow 가 쓰는 이름(`DartScraper`·`DartQuotaExceededError`·`FinancialStatement`·`ReportType`·`SharesOutstanding`·`NaverConsensusScraper`)과 그 import 경로를 지키는 테스트가 없다. `test_readme.py` 는 README 에 나온 이름만 본다 | `tests/` 에 `__all__`·소비자 이름 검사 없음 | `tests/test_public_api.py`: 위 이름이 `krx_fundamentals_client` 와 `krx_fundamentals_client.models.schemas`·`.scrapers.dart`·`.scrapers.naver` 양쪽에 있는지, `set(__all__)` 스냅숏 | L9, L10 |
| I-2 | Nit | 파일 전체 | 라이브러리 로거에 `NullHandler` 가 없어 로깅을 설정하지 않은 앱·CLI·노트북에 WARNING 이 그대로 찍힌다. 반대로 붙이면 지금 보이는 실패 경고가 사라지므로 선택의 문제다 | `logging.getLogger("krx_fundamentals_client").addHandler(...)` 없음 | 현 동작을 유지한다면 README 에 "로그 끄기: `logging.getLogger("krx_fundamentals_client").setLevel(logging.ERROR)`" 한 줄 | — |
| I-3 | Nit | 파일 전체 | `__version__` 이 없다. 사용자가 `krx_fundamentals_client.__version__` 으로 버전을 확인할 수 없다(`importlib.metadata.version("krx-fundamentals-client")` 는 된다) | — | `from importlib.metadata import version as _v; __version__ = _v("krx-fundamentals-client")` (`PackageNotFoundError` 대비) | — |
| I-4 | Nit | `__init__.py:3-9` | `easy.resolve_ticker`·`is_ticker`·`open_dart`·`same_name` 은 언더스코어가 없고 CLI·문서(`ARCHITECTURE.md` §2)가 이름을 들지만 `__all__` 밖이다. 공개 여부가 모호하다 | `easy.py:61,80,85,90` | 공개면 `__all__` 에 추가, 내부면 docstring 에 "내부용" 명시(L14 통합 시 함께 결정) | L14 |
| I-5 | Nit | `models/__init__.py`(빈 파일) | `from krx_fundamentals_client.models import FinancialStatement` 가 `ImportError` | 빈 `__init__` | 필요하면 `models/__init__.py` 에서 재수출(추가는 호환 안전) | — |
| I-6 | Nit | `__init__.py:26` | 차단된 `KrxScraper` 를 최상위에서 그대로 재수출한다. 쓰면 `KrxBlockedError` 가 나는 것이 문서(`docs/krx-blocked.md`)에만 있다 | — | 유지하되 클래스 docstring 첫 줄에 차단 상태 표기(krx.py 쪽) | — |

## 4. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| `get_ratios`·`get_financials`·`get_dividends`·`StockNotFoundError` 재수출 | `tests/test_easy.py::test_helpers_exported_at_top_level` |
| `to_dataframe` 재수출 | `tests/test_frame.py::test_to_dataframe_exported_at_top_level` |
| README·가이드·노트북이 쓰는 이름 존재 | `tests/test_readme.py::test_readme_block_compiles_and_imports_exist`, `::test_notebook_cell_compiles_and_imports_exist` |
| 진입점 | `tests/test_cli.py::test_readme_cli_command_matches_entry_points` |

덮이지 않는 것: `__all__` 과 실제 import 의 일치, quant-airflow 소비 이름·경로, `DartKeyError` 재수출(`test_helpers_exported_at_top_level` 은 `StockNotFoundError` 만 본다),
import 시 부수효과가 없다는 성질(예: 네트워크 가드 아래에서 import 만 하는 테스트는 conftest 덕분에 간접적으로 보장된다).

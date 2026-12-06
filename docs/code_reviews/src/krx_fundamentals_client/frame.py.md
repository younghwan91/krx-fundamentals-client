# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/frame.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/frame.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 32 |
| 관련 감사 ID | 직접 해당 없음(입력 모델 쪽 L12·L17 영향) |

## 1. 역할

Pydantic 모델 하나 또는 여러 개를 pandas `DataFrame` 으로 바꾸는 `to_dataframe` 한 함수만 둔다. pandas 는 선택 의존성
(`pyproject.toml` `[project.optional-dependencies] pandas = ["pandas>=2.0"]`)이라 모듈 import 시점이 아니라 함수 안에서 import 한다.
그래서 pandas 없이도 `import krx_fundamentals_client` 가 된다. 네트워크·로그·경고·상태 없음.

### 공개 표면

| 이름 | 종류 | 줄 | top-level export |
|---|---|---|---|
| `to_dataframe` | 함수 | `frame.py:15-32` | 예(`__init__.py:10`) |

### 호출자와 피호출자

- 호출자: `__init__.py:10`, `README.md:98-101` 예제, `examples/quickstart.ipynb`, 테스트(`tests/test_frame.py`, `tests/test_edge_frame.py`).
  CLI·`easy` 는 쓰지 않는다.
- 피호출자: `pandas.DataFrame.from_records`, `BaseModel.model_dump`, `enum.Enum`.

## 2. 상세

### 모듈 머리(`frame.py:1-12`)

- `:1` docstring 이 `[pandas]` extra 설치를 안내한다.
- `:3` `from __future__ import annotations` — 반환 주석 `pandas.DataFrame` 이 평가되지 않는다.
- `:11-12` `if TYPE_CHECKING: import pandas` — 타입 검사기 전용. 런타임에 `typing.get_type_hints(to_dataframe)` 를 부르면
  pandas 가 설치돼 있어도 모듈 전역에 `pandas` 이름이 없어 `NameError` 다(F-5).

### `to_dataframe(items: BaseModel | Sequence[BaseModel]) -> pandas.DataFrame` (`frame.py:15-32`)

- `:21-26` `import pandas as pd`. `ImportError` 면 설치 안내 메시지의 새 `ImportError` 를 원인 연결(`from e`)로 던진다.
  pandas 가 깨져서 나는 `ImportError`(예: numpy ABI 불일치)도 같은 "설치하세요" 메시지로 바뀐다(원인은 `__cause__` 에 남는다).
  빈 입력이어도 먼저 import 하므로 pandas 가 없으면 항상 예외.
- `:27` `BaseModel` 인스턴스면 `[items]`, 아니면 `list(items)` — 리스트·튜플·제너레이터 모두 받는다.
- `:28-31` 행마다 `row.model_dump()`(python 모드: `datetime` 은 `datetime`, enum 은 enum 멤버, `None` 은 `None`)를 만들고,
  **최상위 값**이 `Enum` 이면 `.value`(문자열)로 바꾼다.
- `:32` `pd.DataFrame.from_records(records)`.

반환:

| 입력 | 결과 |
|---|---|
| 모델 1개 | 1행, 열 = 그 모델 필드 순서 |
| 같은 모델 N개 | N행, 열 = 필드 순서 |
| 서로 다른 모델 섞임 | 열 = 처음 나온 순서의 합집합, 없는 칸은 `NaN`/`None` (`test_mixed_model_types_union_columns`) |
| 빈 리스트·빈 제너레이터 | 행도 **열도 없는** 빈 `DataFrame` |

dtype(pandas 추론 규칙, 테스트로 확인된 것은 표시):

| 필드 종류 | 결과 dtype |
|---|---|
| `datetime`(naive) | `datetime64[ns]` (확인: `test_to_dataframe_keeps_datetime`) |
| enum(`Market`·`ReportType`) | `object`(문자열), `None` 섞이면 `None` 유지 → `pd.isna` True (확인) |
| `float \| None` | `float64`, `None` → `NaN` (확인) |
| `int` (`year`, `shares_outstanding`) | `int64` |
| `int \| None` (`InvestmentRatio.volume`) 에 `None` 이 섞임 | `float64` 로 승격(추정, 테스트 없음) |
| `str` 빈 값 `""` | 결측이 아니라 빈 문자열 (확인: `test_dividend_list_columns_and_missing_values`) |
| 모델이 섞여 한쪽에 없는 `int` 열(`year`) | `float64`(추정) |

예외: `ImportError`(pandas 없음), `AttributeError`(원소가 모델이 아님 — 예 `to_dataframe("005930")` 은 글자마다 `'str' object has no attribute 'model_dump'`), `TypeError`(반복 불가 입력).

경계 사례:

- 중첩 모델·리스트 안 enum 은 변환하지 않는다(현재 모델에는 중첩 필드가 없어 해당 없음).
- 시각은 naive 로컬(`schemas.py` 기본값) 그대로 들어간다. 타임존 정보 없음.
- `model_dump()` 는 기본값 필드도 모두 포함한다. 늘 비는 필드(L12)도 열로 나온다(`psr`·`pcr`·`roe` 등 전부 `NaN`).

## 3. 데이터 흐름

```text
items ─ isinstance BaseModel? ─ [items] | list(items)
   └ for row: row.model_dump() ─ {k: v.value if Enum else v}
records ─ pd.DataFrame.from_records ─► DataFrame
(pandas 없음 → ImportError "pip install krx-fundamentals-client[pandas]")
```

## 4. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| F-1 | Nit | `frame.py:27-32` | 빈 입력이면 열도 없는 `DataFrame` 이라, 결과를 `pd.concat` 하거나 열 이름으로 접근하는 코드가 `KeyError` 를 낸다 | `pd.DataFrame.from_records([])` | 선택 인자 `model: type[BaseModel] \| None = None` 을 받아 빈 입력이면 `pd.DataFrame(columns=list(model.model_fields))` | — |
| F-2 | Low (추정) | `frame.py:32` | `int \| None` 열에 `None` 이 섞이면 `float64` 로 바뀌어 거래량이 `1.23e7` 처럼 보이고 정수 비교가 미묘해진다 | `from_records` 의 기본 추론 | docstring 에 명시하거나 `df.convert_dtypes()` 안내(기본 동작 변경은 하류 영향 확인 후) | — |
| F-3 | Nit | `frame.py:27` | 문자열·dict 등 잘못된 입력에 원인과 먼 `AttributeError` | `list(items)` 후 검증 없음 | `if not all(isinstance(r, BaseModel) for r in rows): raise TypeError("BaseModel 또는 그 목록만 받습니다")` | — |
| F-4 | Nit | `frame.py:29` | enum 변환이 최상위 값에만 적용된다 | `v.value if isinstance(v, Enum) else v` | `row.model_dump(mode="json")` 은 시각까지 문자열로 바꾸므로 부적합. 중첩 필드가 생기면 재귀 변환 추가 | — |
| F-5 | Nit | `frame.py:11-15` | `typing.get_type_hints(to_dataframe)` 가 `NameError` (Sphinx autodoc·런타임 타입 검사 도구) | `if TYPE_CHECKING: import pandas` | 영향이 작아 그대로 두어도 된다. 필요하면 반환 주석을 `"pd.DataFrame"` 대신 `Any` 로 | — |
| F-6 | Nit | `frame.py:22-26` | pandas 가 설치돼 있지만 깨진 경우에도 "설치하세요" 메시지 | `except ImportError as e` | `except ModuleNotFoundError` 로 좁히면 설치 문제만 안내 | — |

## 5. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| 열 = 필드, enum → 문자열, `None` → 결측 | `tests/test_frame.py::test_to_dataframe_columns_match_model_fields`, `tests/test_edge_frame.py::test_single_model_with_all_optional_fields_missing` |
| 모델 1개·datetime dtype | `test_frame.py::test_to_dataframe_keeps_datetime` |
| 빈 리스트 | `test_frame.py::test_to_dataframe_empty_list` |
| pandas 없음 | `test_frame.py::test_to_dataframe_without_pandas_hints_extra` |
| top-level 재수출 | `test_frame.py::test_to_dataframe_exported_at_top_level` |
| `Dividend` 목록·빈 문자열 | `test_edge_frame.py::test_dividend_list_columns_and_missing_values` |
| enum 과 `None` 이 섞인 열 | `test_edge_frame.py::test_enum_and_none_in_same_column` |
| 튜플·제너레이터 입력 | `test_edge_frame.py::test_tuple_and_generator_inputs` |
| 다른 모델 섞임 | `test_edge_frame.py::test_mixed_model_types_union_columns` |

덮이지 않는 경로: `int | None` 열의 dtype(F-2), 잘못된 입력 타입(F-3), 깨진 pandas(F-6), 빈 입력의 열 구성(현재 "열 없음"을 명시적으로 검사하지 않고 `df.empty` 만 본다).
모든 pandas 테스트는 `pytest.importorskip("pandas")` 로 시작하므로 pandas 가 없는 환경에서는 조용히 건너뛴다(`dev` extra 에 pandas 가 있어 CI 는 돈다).

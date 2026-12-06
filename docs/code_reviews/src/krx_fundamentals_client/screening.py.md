# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/screening.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/screening.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 81 |
| 관련 감사 ID | L11, L12, L13 |

## 1. 역할

`list[InvestmentRatio]` 를 받아 조건으로 거르는 `screen_stocks` 와, `RankingMetric` 기준으로 정렬하는 `rank_stocks` 두 순수 함수를 둔다.
네트워크·로그·경고·전역 상태가 없고 입력을 바꾸지 않는다(항상 새 리스트). 서버 시절 서비스 계층에서 옮겨 왔고(`:5-6` 주석),
그때의 지표 대체 동작을 보존한다.

### 공개 표면

| 이름 | 종류 | 줄 | top-level export |
|---|---|---|---|
| `screen_stocks` | 함수 | `screening.py:16-68` | 예 |
| `rank_stocks` | 함수 | `screening.py:71-81` | 예 |
| `_RANKING_ATTR` | private 상수 | `screening.py:7-13` | 아니오 |

### 호출자와 피호출자

- 호출자: `__init__.py:28`(재수출), `examples/screening.py:57-68`, `README.md` 예제(`:184-189`), `docs/guide.md:42-48`, 테스트.
  CLI 는 이 모듈을 쓰지 않는다(CLI 정렬은 `cli.sort_ratios`).
- 피호출자: `models.schemas` 의 `Market`(생성자), `InvestmentRatio`·`Company`(필드 읽기), `RankingMetric`(키).

## 2. 상세

### import (`screening.py:3`)

`Company`, `InvestmentRatio`, `Market`, `RankingMetric`. `from __future__ import annotations` 로 주석은 문자열.

### `_RANKING_ATTR` (`screening.py:7-13`)

| 키 | 필드 |
|---|---|
| `RankingMetric.MARKET_CAP` | `market_cap` (억원) |
| `RankingMetric.PER` | `per` |
| `RankingMetric.PBR` | `pbr` |
| `RankingMetric.ROE` | `roe` (네이버 데이터에서 늘 `None`) |
| `RankingMetric.DIVIDEND_YIELD` | `dividend_yield` |

`REVENUE`·`NET_INCOME` 은 없다 → `rank_stocks` 가 `market_cap` 으로 대체. `:5-6` 주석은 지워진 `services/cache.py` 를 가리킨다(L11).
키가 `StrEnum` 이라 문자열 `"per"` 로도 조회된다(해시·동등 비교가 같다).

### `screen_stocks(ratios, *, companies=None, market=None, sector=None, per_min=None, per_max=None, pbr_min=None, pbr_max=None, roe_min=None, roe_max=None, dividend_yield_min=None, market_cap_min=None) -> list[InvestmentRatio]` (`screening.py:16-68`)

입력:

| 인자 | 타입 | 의미 | 단위 |
|---|---|---|---|
| `ratios` | `list[InvestmentRatio]` | 대상(어떤 iterable 이든 반복만 한다) | |
| `companies` | `list[Company] \| None` | `sector` 필터용 회사 목록 | |
| `market` | `str \| None` | 시장 (`Market` 도 `str` 이라 받는다) | |
| `sector` | `str \| None` | 업종 부분 문자열 | |
| `per_min`·`per_max` | `float \| None` | PER 범위(포함) | 배 |
| `pbr_min`·`pbr_max` | `float \| None` | PBR 범위(포함) | 배 |
| `roe_min`·`roe_max` | `float \| None` | ROE 범위(포함) | % |
| `dividend_yield_min` | `float \| None` | 배당수익률 하한(포함) | % |
| `market_cap_min` | `float \| None` | 시가총액 하한(포함) | **억원** |

단위는 signature·docstring 어디에도 적혀 있지 않다(SC-5).

동작:

- `:35` `market` 이 `None` 이 아니면 `Market(market.lower())`. **반복 전에** 실행되므로 빈 `ratios` 여도 잘못된 시장은 `ValueError`
  (`"'nasdaq' is not a valid Market"` — 메시지는 소문자화된 값). `""` 도 `ValueError`. 앞뒤 공백은 지우지 않는다(`" kospi"` → `ValueError`).
  `str` 이 아닌 값(정수)은 `AttributeError`.
- `:36-60` 종목마다 순서대로 검사하고 하나라도 걸리면 `continue`:
  1. `:38` 시장 필터가 있으면 `r.market != market_filter` 인 종목 제외(시장 `None` 인 종목도 제외).
  2. `:40-51` PER·PBR·ROE 의 min/max: 필터가 있을 때 값이 `None` 이면 제외, 경계값은 포함(`<`·`>` 로 비교).
  3. `:52-55` 배당수익률 하한, `:56-59` 시가총액 하한: 같은 규칙.
  4. `:60` 통과 종목 추가.
- `:62-66` `sector` 가 truthy 면 `companies`(없으면 빈 목록) 중 `sector.lower() in c.sector.lower()` 인 회사의 `ticker` 집합을 만들고, 그 집합에 든 종목만 남긴다.
  `sector=""` 는 필터 없음. `companies` 를 안 주면 결과는 늘 `[]`.
- `:68` 새 리스트 반환(입력 순서 유지). 필터가 하나도 없으면 입력과 같은 내용의 새 리스트.

경계 사례:

- 0 은 값이다(`per=0.0` 은 `per_min=0.0` 통과).
- `min > max` 면 아무것도 통과하지 못한다(검증·경고 없음).
- 음수 PER 은 `per_max` 만 걸면 통과한다 — 적자 종목이 "저PER"에 섞인다(`test_screen_negative_per_passes_per_max` 가 고정). 예제(`examples/screening.py:57`)는 `per_min=0.1` 로 피한다.
- `nan` 값은 모든 비교가 False 라 **어떤 min/max 필터도 통과한다**(SC-4). 네이버 경로는 `nan` 을 만들지 않지만(`naver.py:83-95` 정규식), `parse_float("nan")` 은 `nan` 을 돌려주므로(L7) KRX 경로·사용자 데이터에서 가능(추정).
- `ROE` 필터는 네이버 데이터에서 늘 빈 결과(L13). 시장·sector 필터를 섞어도 같다.
- `Company.sector` 는 라이브러리가 채우지 않아 `sector` 필터는 사용자가 직접 만든 `companies` 로만 동작한다(L12).
- `sector=" "` 같은 공백 문자열은 공백을 포함한 업종명 모두와 맞는다(`strip` 없음).
- 같은 `ticker` 가 `ratios` 에 두 번 있으면 둘 다 남는다(중복 제거 없음).
- 상한이 없는 지표(배당수익률·시가총액)와 하한·상한이 다 있는 지표가 섞여 인자가 비대칭이다.

반환: `list[InvestmentRatio]`. 예외: `ValueError`(시장), `AttributeError`(시장 타입), `TypeError`(숫자 필터에 비교 불가 타입).

### `rank_stocks(ratios, metric: RankingMetric, *, ascending: bool = False) -> list[InvestmentRatio]` (`screening.py:71-81`)

- `:78` `_RANKING_ATTR.get(metric, "market_cap")` — 매핑에 없는 지표(`REVENUE`·`NET_INCOME`, 또는 아무 문자열)는 **경고 없이** 시가총액으로.
- `:79` 값이 `None` 인 종목을 **제외**한다(`cli.sort_ratios` 는 뒤로 보내는 것과 다르다). `getattr(..., None)` 의 기본값은 쓰일 일이 없다.
- `:80` `key=lambda r: getattr(r, attr, 0) or 0` — 이미 `None` 을 뺐으므로 `or 0` 은 `0.0` 을 `0` 으로 바꿀 뿐 의미가 없다.
  기본은 내림차순(`reverse=not ascending`). `list.sort` 는 안정 정렬이고 `reverse=True` 에서도 동점의 입력 순서를 지킨다.
- `:81` 새 리스트.
- 경계 사례:
  - `ascending=True` + `PER` 이면 음수 PER(적자)이 맨 앞(`test_rank_negative_values_order` 가 고정).
  - `ROE` 는 네이버 데이터에서 `[]`.
  - `nan` 이 섞이면 정렬 순서가 정의되지 않는다(추정 경로).
  - 빈 입력 → `[]`.

## 3. 데이터 흐름

```text
screen_stocks:
  ratios ──┬─ market? ─ Market(market.lower())  (ValueError 즉시)
           ├─ for r in ratios:
           │     market ≠ → 제외
           │     per/pbr/roe min·max, dividend_yield_min, market_cap_min:
           │         필터 있음 & 값 None → 제외;  값 < min 또는 > max → 제외  (nan 은 통과)
           │     통과 → filtered
           └─ sector? ─ companies 중 sector 부분 일치(대소문자 무시) ticker 집합 ─ 교집합
  → 새 list (입력 순서)

rank_stocks:
  metric ─ _RANKING_ATTR.get(…, "market_cap") ─ attr
  ratios ─ attr 값 None 제외 ─ 안정 정렬(기본 내림차순) ─► 새 list
```

## 4. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| SC-1 | Low | `screening.py:78` | `REVENUE`·`NET_INCOME`(그리고 모르는 문자열)을 조용히 `market_cap` 으로 정렬한다. 사용자는 매출 순위를 받았다고 믿는다 | `attr = _RANKING_ATTR.get(metric, "market_cap")` | `attr = _RANKING_ATTR.get(metric)`; 없으면 `warnings.warn(f"{metric} 는 InvestmentRatio 에 없어 market_cap 으로 정렬합니다", stacklevel=2)` | L11 |
| SC-2 | Low | `screening.py:48-51`, `:11` | ROE 필터·순위가 네이버 데이터에서 늘 빈 결과 | 네이버 파서에 `roe` 없음(`naver.py:125-136`) | docstring 에 명시하거나, 모든 행의 `roe` 가 `None` 이면 경고 | L13 |
| SC-3 | Low | `screening.py:62-66` | `sector` 필터에 쓸 `Company.sector` 를 라이브러리가 채우지 않는다. `companies` 를 안 주면 조용히 `[]` | `for c in (companies or [])` | `sector` 가 있는데 `companies` 가 없으면 `ValueError`, docstring 에 "직접 만든 Company 목록 필요" | L12 |
| SC-4 | Low (추정) | `screening.py:40-59` | `nan` 값이 모든 범위 필터를 통과한다 | `r.per < per_min` 이 `nan` 에서 False | 비교 전에 `math.isnan` 이면 `None` 처럼 제외. 근본은 L7(`parse_float` 가 비유한값을 `None` 으로) | L7 |
| SC-5 | Low | `screening.py:16-34` | 인자 단위(시가총액 억원, 배당수익률·ROE %)가 문서에 없다. 원 단위로 `market_cap_min=1e12` 를 넣으면 조용히 빈 결과 | docstring 에 단위 없음 | docstring 에 단위 표 추가 | — |
| SC-6 | Low | `screening.py:40-43`, `:80` | 음수 PER 이 `per_max` 를 통과하고 PER 오름차순 맨 앞에 온다(적자 종목이 "저평가"로 보임) | 테스트가 현 동작을 고정 | docstring 에 "음수 PER 을 빼려면 `per_min=0`" 명시. 동작 변경은 테스트 갱신 필요 | — |
| SC-7 | Nit | `screening.py:5-6` | 지워진 `services/cache.py` 를 가리키는 주석 | 주석 원문 | `# InvestmentRatio 에 없는 지표(REVENUE·NET_INCOME)는 market_cap 으로 대체한다(경고).` | L11 |
| SC-8 | Nit | `screening.py:79-80` | `getattr(..., None)`·`getattr(..., 0) or 0` 의 기본값·`or` 가 쓰이지 않는다 | `valid` 는 이미 `None` 제외 | `valid.sort(key=attrgetter(attr), reverse=not ascending)` | — |
| SC-9 | Nit | `screening.py:35` | 시장 문자열 앞뒤 공백을 지우지 않고, 비 `str` 은 `AttributeError` | `Market(market.lower())` | `Market(str(market).strip().lower())` (테스트 `test_screen_market_with_surrounding_space_is_rejected` 는 현 동작을 고정) | — |
| SC-10 | Nit | `screening.py:62-64` | `sector` 공백 문자열이 거의 모든 업종과 맞는다 | `if sector:` 다음 `sector.lower() in ...` | `sector = sector.strip()` 후 판단 | — |
| SC-11 | Nit | `screening.py:22-29` | `dividend_yield_max`·`market_cap_max` 가 없어 인자가 비대칭 | — | 필요 시 추가(기본 `None`, 호환 안전) | — |
| SC-12 | Nit | `screening.py:17`, `:72` | 주석은 `list` 지만 어떤 iterable 이든 받는다. `Sequence`/`Iterable` 로 표기하면 정확하다 | `for r in ratios` | `Iterable[InvestmentRatio]` | — |

## 5. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| `screen_stocks` 기본·시장 | `tests/test_screening.py::test_screen_stocks_no_filters_returns_all`, `::test_screen_stocks_by_market`, `::test_screen_stocks_by_market_accepts_case_and_enum`, `::test_screen_stocks_rejects_unknown_market`, `::test_screen_stocks_rejects_empty_market_string`, `::test_screen_stocks_excludes_missing_market_only_when_filtering`, `tests/test_edge_screening.py::test_screen_invalid_market_raises_even_for_empty_list`, `::test_screen_market_with_surrounding_space_is_rejected`, `::test_screen_market_enum_konex` |
| 숫자 필터 | `test_screening.py::test_screen_stocks_by_per_range_excludes_missing_values`, `::test_screen_stocks_by_pbr_roe_market_cap_excludes_missing_values`, `::test_screen_stocks_combined_filters_must_all_match`, `::test_screen_stocks_by_dividend_yield_min`, `test_edge_screening.py::test_screen_all_none_metrics_pass_without_filters_and_fail_with_any`, `::test_screen_min_equals_max_equals_value_is_included`, `::test_screen_min_greater_than_max_matches_nothing`, `::test_screen_zero_is_a_value_not_missing`, `::test_screen_negative_per_passes_per_max` |
| sector | `test_screening.py::test_screen_stocks_by_sector_requires_companies`, `test_edge_screening.py::test_screen_sector_without_companies_matches_nothing`, `::test_screen_empty_sector_string_is_no_filter`, `::test_screen_sector_substring_and_case_insensitive`, `::test_screen_sector_combined_with_market` |
| 입력 보존 | `test_edge_screening.py::test_screen_empty_list_returns_empty`, `::test_screen_returns_new_list_preserving_order` |
| `rank_stocks` | `test_screening.py::test_rank_stocks_descending_default`, `::test_rank_stocks_ascending`, `::test_rank_stocks_unknown_metric_falls_back_to_market_cap`, `test_edge_screening.py::test_rank_empty_list`, `::test_rank_all_none_returns_empty`, `::test_rank_drops_none_values`, `::test_rank_ties_keep_input_order`, `::test_rank_zero_value_is_kept`, `::test_rank_negative_values_order`, `::test_rank_dividend_yield_metric`, `::test_rank_net_income_falls_back_to_market_cap`, `::test_rank_does_not_mutate_input` |

덮이지 않는 경로: `nan` 값, `market` 에 비 `str`, `sector` 공백 문자열, `rank_stocks` 에 문자열 지표(`"per"`·`"foo"`), 중복 `ticker`, 비리스트 iterable 입력.
테스트는 현재 동작(음수 PER 통과, 공백 시장 거부, 조용한 대체)을 정답으로 고정하므로 SC-1·SC-6·SC-9 를 고치면 해당 테스트도 바꿔야 한다.

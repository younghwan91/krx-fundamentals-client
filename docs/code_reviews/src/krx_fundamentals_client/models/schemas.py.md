# 코드 리뷰·데이터 흐름 명세 — `src/krx_fundamentals_client/models/schemas.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/models/schemas.py` |
| 기준 커밋 | `745e543` (`fix/audit-critical-high`) |
| 줄 수 | 180 (`:179-180` 빈 줄) |
| 관련 감사 ID | L11, L12, L17 |

## 1. 역할

라이브러리가 돌려주는 모든 결과의 Pydantic v2 모델과 `StrEnum` 세 개를 정의한다. 로직은 없고 기본값과 타입 검증만 있다.
`model_config` 를 두지 않아 Pydantic 기본값(`extra="ignore"`, 가변, 할당 시 재검증 없음, lax 형변환)을 따른다.
`from __future__ import annotations` 를 쓰지만 `datetime` 을 모듈 수준에서 import 하므로 Pydantic 이 문자열 주석을 풀 수 있다.
`StrEnum` 때문에 Python 3.11 이상이 필요하다(`pyproject.toml` `requires-python = ">=3.11"` 과 일치).

### 공개 표면

| 이름 | 종류 | 줄 | top-level export | 외부 소비자 |
|---|---|---|---|---|
| `Market` | `StrEnum` | `schemas.py:9-12` | 예 | — |
| `ReportType` | `StrEnum` | `schemas.py:15-19` | 예 | **quant-airflow** |
| `RankingMetric` | `StrEnum` | `schemas.py:22-29` | 예 | — |
| `Company` | 모델 | `schemas.py:35-51` | 예 | — |
| `FinancialStatement` | 모델 | `schemas.py:57-78` | 예 | **quant-airflow** |
| `SharesOutstanding` | 모델 | `schemas.py:84-91` | 예 | **quant-airflow** |
| `InvestmentRatio` | 모델 | `schemas.py:97-122` | 예 | — |
| `Dividend` | 모델 | `schemas.py:128-138` | 예 | — |
| `Shareholder` | 모델 | `schemas.py:144-151` | 예 | — |
| `Executive` | 모델 | `schemas.py:157-166` | 예 | — |
| `SectorOverview` | 모델 | `schemas.py:172-178` | 예 | — |

`models/__init__.py` 는 빈 파일이라 `krx_fundamentals_client.models.X` 로는 접근할 수 없고, `krx_fundamentals_client.X` 또는
`krx_fundamentals_client.models.schemas.X` 두 경로만 있다. quant-airflow 가 어느 경로를 쓰는지 이 레포에서 확인할 수 없으므로 **두 경로 모두** 유지해야 한다.

### 호출자(생성하는 곳)와 읽는 곳

| 모델 | 생성 | 읽는 곳 |
|---|---|---|
| `Company` | `DartScraper.fetch_company` (`dart.py:420-433`) | `screening.screen_stocks`(`sector`), `frame` |
| `FinancialStatement` | `dart._build_financial_statement` (`dart.py:126-146`) ← `fetch_financials`·`fetch_financials_batch` | `cli`(`FIN_COLUMNS`, `debt_ratio`), `easy.get_financials`, `frame`, quant-airflow |
| `SharesOutstanding` | `DartScraper.fetch_shares_outstanding` (`dart.py:603-610`) | `frame`, quant-airflow |
| `InvestmentRatio` | `NaverScraper.fetch_stock_info` (`naver.py:165-171`), `KrxScraper.fetch_investment_ratios` (`krx.py:168-182`), `_enrich_ratios` 가 `market_cap` 대입(`krx.py:346-358`) | `cli`, `easy.get_ratios`, `screening`, `frame` |
| `Dividend` | `DartScraper.fetch_dividends` (`dart.py:646-648`) ← `_parse_dividend_rows` (`dart.py:166-183`) | `easy.get_dividends`, `frame` |
| `Shareholder` | `DartScraper.fetch_shareholders` (`dart.py:686-694`) | `frame` |
| `Executive` | `DartScraper.fetch_executives` (`dart.py:734-745`) | `frame` |
| `SectorOverview` | `KrxScraper.fetch_sectors` (`krx.py:327-334`, 현재 차단) | `frame` |

## 2. enum 상세

### `Market(StrEnum)` (`schemas.py:9-12`)

| 멤버 | 값 | 채우는 곳 |
|---|---|---|
| `KOSPI` | `"kospi"` | 네이버 `_detect_market`(이름에 KOSPI), DART `corp_cls="Y"`, KRX 인자 |
| `KOSDAQ` | `"kosdaq"` | 네이버 KOSDAQ, DART `"K"` |
| `KONEX` | `"konex"` | 네이버 KONEX, DART `"N"` |

DART `corp_cls="E"`(기타)는 `None`. `StrEnum` 이라 `Market.KOSPI == "kospi"` 이고 해시도 같다 → `dict[Market, ...]` 를 문자열로 조회할 수 있다.
`screen_stocks` 는 `Market(market.lower())` 로 받는다.

### `ReportType(StrEnum)` (`schemas.py:15-19`)

| 멤버 | 값 | DART `reprt_code` (`dart.py:49-54`) |
|---|---|---|
| `ANNUAL` | `"annual"` | `11011` 사업보고서 |
| `HALF` | `"half"` | `11012` 반기 |
| `Q1` | `"q1"` | `11013` 1분기 |
| `Q3` | `"q3"` | `11014` 3분기 |

quant-airflow 가 쓴다. 값 문자열은 `model_dump(mode="json")`·CSV·DataFrame 에 그대로 나가므로 바꾸면 하류 저장 데이터와 어긋난다.
멤버 정의 순서는 `SHARES_REPORT_FALLBACK`(`dart.py:80-82`)과 무관하다.

### `RankingMetric(StrEnum)` (`schemas.py:22-29`)

`MARKET_CAP`·`PER`·`PBR`·`ROE`·`DIVIDEND_YIELD`·`REVENUE`·`NET_INCOME`. `REVENUE`·`NET_INCOME` 은 `InvestmentRatio` 에 필드가 없어
`rank_stocks` 가 조용히 `market_cap` 으로 바꾼다(`screening.py:78`, L11). `ROE` 는 네이버 데이터에서 늘 `None` 이라 순위가 빈다.

## 3. 모델·필드 상세

공통: 모든 `collected_at`·`updated_at` 은 `Field(default_factory=datetime.now)` — **타임존 없는 로컬 시각**이다(S-3).
lax 모드라 `float` 필드는 `int`·숫자 문자열(`"1.5"`)을 받고, `int` 필드는 정수값 `float`(`3.0`)은 받지만 `3.5` 는 거부, `str` 필드는 `int` 를 거부한다.
알 수 없는 키워드는 조용히 버린다(`extra="ignore"`, S-13).

### `Company` (`schemas.py:35-51`)

| 필드 | 타입 | 기본값 | 단위·형식 | 채우는 곳 (`dart.py:420-433`) | 비고 |
|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | 6자리 코드(검증 없음, `Field(description=...)` 만) | 인자 | |
| `corp_code` | `str` | `""` | DART 고유번호 8자리 | `corp_code` | |
| `name` | `str` | 필수 | | `corp_name` | DART 가 `null` 이면 `ValidationError` 가 `fetch_company` 밖으로 샌다(추정, 실응답 미확인) |
| `name_en` | `str` | `""` | | `corp_name_eng` | |
| `market` | `Market \| None` | `None` | | `CORP_CLS_TO_MARKET[corp_cls]` | `"E"` → `None` |
| `sector` | `str` | `""` | | **채우는 곳 없음** | `screen_stocks(sector=...)` 가 라이브러리 데이터만으로는 늘 빈 결과(L12) |
| `industry` | `str` | `""` | | `induty_code` | **업종 코드**(KSIC 숫자)이지 업종명이 아니다(S-7) |
| `ceo` | `str` | `""` | | `ceo_nm` | |
| `address` | `str` | `""` | | `adres` | |
| `phone` | `str` | `""` | | **채우는 곳 없음** | DART `company.json` 에 `phn_no` 가 있다(DART 개발가이드 기준, 추정) (S-8) |
| `website` | `str` | `""` | | `hm_url` | |
| `ir_url` | `str` | `""` | | `ir_url` | |
| `established_date` | `str` | `""` | `YYYYMMDD` | `est_dt` | |
| `listing_date` | `str` | `""` | | **채우는 곳 없음** | L12 |
| `fiscal_month` | `int` | `12` | 결산월 | `int(acc_mt)`, 실패 시 12 | |
| `updated_at` | `datetime` | `datetime.now()` | naive 로컬 | 기본값 | |

### `FinancialStatement` (`schemas.py:57-78`) — quant-airflow 소비

| 필드 | 타입 | 기본값 | 단위 | 채우는 곳 (`dart.py:126-146`, 값은 `_parse_financial_rows` `:101-123`) | 비고 |
|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | | 인자 | |
| `year` | `int` | 필수 | 사업연도(`bsns_year`) | 인자 | 범위 검증 없음 |
| `report_type` | `ReportType` | 필수 | | 인자 | |
| `currency` | `str` | `"KRW"` | | **늘 기본값** | DART 행의 `currency` 를 무시(L17) |
| `revenue` | `float \| None` | `None` | **원** | `매출액`·`수익(매출액)`·`영업수익` 의 `thstrm_amount` | 단위가 주석에 없다(S-4) |
| `operating_income` | `float \| None` | `None` | 원 | `영업이익`·`영업이익(손실)` | |
| `net_income` | `float \| None` | `None` | 원 | `당기순이익`·`당기순이익(손실)`·`분기순이익`·`반기순이익` | |
| `total_assets` | `float \| None` | `None` | 원 | `자산총계` | |
| `total_liabilities` | `float \| None` | `None` | 원 | `부채총계` | |
| `total_equity` | `float \| None` | `None` | 원 | `자본총계` | |
| `revenue_prior` | `float \| None` | `None` | 원 | 같은 행의 `frmtrm_amount` | 주석 "(절대값)"은 "금액 그대로"라는 뜻이지 \|x\| 가 아니다(S-19) |
| `operating_income_prior` | `float \| None` | `None` | 원 | 〃 | |
| `net_income_prior` | `float \| None` | `None` | 원 | 〃 | |
| `revenue_yoy` | `float \| None` | `None` | % | `_calc_yoy` = (당기-전기)/\|전기\|×100, 전기 0·`None` 이면 `None` | 분기·반기의 기간 일치는 실응답 확인 필요(L17, 추정) |
| `operating_income_yoy` | `float \| None` | `None` | % | 〃 | |
| `net_income_yoy` | `float \| None` | `None` | % | 〃 | |
| `collected_at` | `datetime` | `datetime.now()` | naive 로컬 | 기본값 | |

연결(CFS)·개별(OFS) 행이 둘 다 오면 행 순서와 관계없이 CFS 가 남는다(`dart.py:116-117` 이 기존 값이 있을 때 OFS 만 건너뛴다).
계정이 하나도 맞지 않아도 status 000 이면 모든 금액이 `None` 인 객체가 생긴다.

### `SharesOutstanding` (`schemas.py:84-91`) — quant-airflow 소비

| 필드 | 타입 | 기본값 | 단위·형식 | 채우는 곳 (`dart.py:603-610`) | 비고 |
|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | | 인자 | |
| `year` | `int` | 필수 | | 인자 | |
| `shares_outstanding` | `int` | `0` | 주(보통주 `istc_totqy`) | `_parse_shares_outstanding` | 스크레이퍼는 0 이하이면 객체를 만들지 않는다. 다른 모델과 달리 "없음"이 `None` 이 아니라 0(S-14) |
| `report_type` | `ReportType \| None` | `None` | | 실제로 값을 얻은 보고서(사업→3분기→반기→1분기) | |
| `stlm_dt` | `str` | `""` | 주석은 `YYYYMMDD` | 응답의 `stlm_dt` 를 그대로 | DART 실응답(`alotMatter`, `tests/fixtures/dart_alotMatter_005930_2024.json`)은 `YYYY-MM-DD` 형식이고, `stockTotqySttus` 테스트 값 `"20251231"`(`tests/test_scrapers.py:338`)은 합성값이다. 실제 형식 미확인(S-5, 추정) |
| `knowledge_date` | `str` | `""` | `YYYYMMDD` | `rcept_no[:8]` | `rcept_no` 가 비면 `""` |
| `collected_at` | `datetime` | `datetime.now()` | naive 로컬 | 기본값 | |

### `InvestmentRatio` (`schemas.py:97-122`)

| 필드 | 타입 | 기본값 | 단위 | 네이버 (`naver.py:165-171`, `:125-136`) | KRX (`krx.py:168-182`, 차단) | 비고 |
|---|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | | 인자 | `종목코드` | |
| `name` | `str` | `""` | | `basic.stockName` 또는 `integration.stockName` | `종목명` | |
| `market` | `Market \| None` | `None` | | `_detect_market(stockExchangeName)` | 인자 | |
| `market_cap` | `float \| None` | `None` | **억원** | `parse_krw_eok(marketValue)` | `_enrich_ratios`: 원/1e8 (`krx.py:231`) | |
| `per` | `float \| None` | `None` | 배 | `totalInfos.per` | `PER` | 음수 가능(적자) |
| `pbr` | `float \| None` | `None` | 배 | `pbr` | `PBR` | |
| `psr` | `float \| None` | `None` | 배 | **없음** | 없음 | 늘 `None`(L12) |
| `pcr` | `float \| None` | `None` | 배 | **없음** | 없음 | 늘 `None` |
| `eps` | `float \| None` | `None` | 원 | `eps` | `EPS` | 주석에 단위 없음 |
| `bps` | `float \| None` | `None` | 원 | `bps` | `BPS` | |
| `roe` | `float \| None` | `None` | % | **없음** | 없음 | 늘 `None` → ROE 필터·순위가 빈다(L13) |
| `roa` | `float \| None` | `None` | % | **없음** | 없음 | 늘 `None` |
| `debt_ratio` | `float \| None` | `None` | % | **없음** | 없음 | 늘 `None`. CLI 는 `FinancialStatement` 로 따로 계산(`cli.debt_ratio`) |
| `operating_margin` | `float \| None` | `None` | % | **없음** | 없음 | 늘 `None` |
| `net_margin` | `float \| None` | `None` | % | **없음** | 없음 | 늘 `None` |
| `dividend_yield` | `float \| None` | `None` | % | `dividendYieldRatio` | `배당수익률` | 현재가 기준. `Dividend.dividend_yield`(DART 결산 기준)와 이름만 같다(S-16) |
| `price` | `float \| None` | `None` | 원 | `parse_float(basic.closePrice)` | `종가` | `parse_float` 는 `"nan"` 을 통과시킨다(L7) |
| `volume` | `int \| None` | `None` | 주 | `parse_int(accumulatedTradingVolume)` | 없음 | |
| `high_52w` | `float \| None` | `None` | 원 | `highPriceOf52WeeksAdjusted` 우선 | 없음 | 수정주가 |
| `low_52w` | `float \| None` | `None` | 원 | `lowPriceOf52WeeksAdjusted` 우선 | 없음 | |
| `foreign_ratio` | `float \| None` | `None` | % | `foreignRate` | 없음 | 주석은 "외국인비율"이지만 네이버 키 라벨은 **외인소진율**(`tests/fixtures/naver_integration_005930.json` `"key": "외인소진율"`). 외국인 한도가 있는 종목에서 두 값이 다르다(S-1) |
| `updated_at` | `datetime` | `datetime.now()` | naive 로컬 | 기본값 | 기본값 | |

모델이 가변이라 `krx.py` `_enrich_ratios` 가 `r.market_cap = ...` 로 직접 대입한다(재검증 없음).

### `Dividend` (`schemas.py:128-138`)

| 필드 | 타입 | 기본값 | 단위·형식 | 채우는 곳 (`dart.py:166-183`) | 비고 |
|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | | 인자 | |
| `year` | `int` | 필수 | | 인자 | |
| `dividend_per_share` | `float \| None` | `None` | 원 | `se` 에 `주당현금배당금`, 보통주 행 우선 | |
| `dividend_yield` | `float \| None` | `None` | % | `현금배당수익률`, 보통주 우선 | |
| `payout_ratio` | `float \| None` | `None` | % | `(연결)현금배당성향`, 없으면 `현금배당성향` | |
| `total_dividends` | `float \| None` | `None` | 백만원 | `현금배당금총액` | 다른 금액 필드(원)와 단위가 다르다 |
| `ex_dividend_date` | `str` | `""` | | **채우는 곳 없음** | L12 |
| `payment_date` | `str` | `""` | | **채우는 곳 없음** | L12 |
| `stlm_dt` | `str` | `""` | `YYYY-MM-DD` | 첫 행의 `stlm_dt` | 실응답 확인됨(fixture) |
| `collected_at` | `datetime` | `datetime.now()` | naive 로컬 | 기본값 | |

### `Shareholder` (`schemas.py:144-151`)

| 필드 | 타입 | 기본값 | 단위 | 채우는 곳 (`dart.py:686-694`) | 비고 |
|---|---|---|---|---|---|
| `ticker` | `str` | 필수 | | 인자 | |
| `name` | `str` | 필수 | | `nm`(빈 값 행은 버림) | 합계 행 `"계"` 가 섞인다(M4) |
| `shares` | `int` | `0` | 주 | `trmend_posesn_stock_co` | |
| `ownership_pct` | `float` | `0.0` | % | `trmend_posesn_stock_qota_rt` (없으면 0.0) | `None` 이 아니라 0.0 으로 결측을 덮는다 |
| `change_shares` | `int` | `0` | 주 | **채우는 곳 없음** | L12 |
| `report_date` | `str` | `""` | | `f"{year}"` | 날짜가 아니라 연도 문자열(S-9) |
| `collected_at` | `datetime` | `datetime.now()` | | 기본값 | |

주식 종류(`stock_knd`)별로 같은 주주가 여러 행일 수 있으나 구분 필드가 없다(DART `hyslrSttus` 문서 기준, 추정).

### `Executive` (`schemas.py:157-166`)

| 필드 | 타입 | 기본값 | 채우는 곳 (`dart.py:734-745`) | 비고 |
|---|---|---|---|---|
| `ticker` | `str` | 필수 | 인자 | |
| `name` | `str` | 필수 | `nm` | |
| `birth_year` | `str` | `""` | `birth_ym` | 연도가 아니라 "YYYY년 MM월" 꼴 텍스트(DART 문서 기준, 추정)(S-10) |
| `gender` | `str` | `""` | `sexdstn` | |
| `position` | `str` | `""` | `ofcps` | |
| `role` | `str` | `""` | `main_work` | DART `exctvSttus` 의 담당업무 필드는 `chrg_job` 이다(문서 기준, 추정) → 늘 `""` 일 가능성(S-6) |
| `tenure` | `str` | `""` | `term_end_on` | 문서상 필드는 `hffc_pd`(재직기간)·`tenure_end_on`(임기만료일) (추정) → 늘 `""` 일 가능성 |
| `is_registered` | `bool` | `False` | `rgist_exctv_at == "등기임원"` | |
| `collected_at` | `datetime` | `datetime.now()` | 기본값 | |

`item.get("birth_ym", "")` 등은 키가 있고 값이 `null` 이면 `None` 을 넘겨 `ValidationError` 가 된다(`fetch_executives` 는 이를 잡지 않는다, 추정).
테스트에 `exctvSttus` 응답 표본이 없어 필드명이 검증되지 않았다.

### `SectorOverview` (`schemas.py:172-178`)

| 필드 | 타입 | 기본값 | 채우는 곳 (`krx.py:327-334`) | 비고 |
|---|---|---|---|---|
| `sector` | `str` | 필수 | `업종명` | |
| `company_count` | `int` | `0` | **없음** | L12 |
| `total_market_cap` | `float \| None` | `None` | `시가총액` **원 단위 그대로** | `InvestmentRatio.market_cap`(억원)과 단위가 다르다(L17, S-11) |
| `avg_per` | `float \| None` | `None` | **없음** | |
| `avg_pbr` | `float \| None` | `None` | **없음** | |
| `avg_dividend_yield` | `float \| None` | `None` | **없음** | |

`collected_at` 이 없는 유일한 모델이다. KRX 가 막혀 있어 실제로는 생성되지 않는다.

## 4. 데이터 흐름

```text
DART JSON ─ dart.py 파서 ─► Company / FinancialStatement / SharesOutstanding / Dividend / Shareholder / Executive
네이버 JSON ─ naver.parse_total_infos ─► InvestmentRatio
KRX CSV(차단) ─► InvestmentRatio / SectorOverview
           │
           ├► easy.get_* (동기 반환)
           ├► cli: render_table / render_financials / print_models(model_dump(mode="json"))
           ├► screening.screen_stocks / rank_stocks (InvestmentRatio, Company.sector)
           └► frame.to_dataframe (model_dump() + enum → 값)
```

호환성 제약(quant-airflow): `FinancialStatement`·`SharesOutstanding` 의 필드 이름·타입·기본값, `ReportType` 의 멤버와 값 문자열을 바꾸지 않는다.
필드 추가는 기본값이 있으면 안전하다. `extra="forbid"`·`frozen=True` 도입, `shares_outstanding` 기본값 변경, tz-aware 기본값 전환은 소비자 쪽 확인 후에만 한다.

## 5. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거 | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| S-1 | Low | `schemas.py:120` | `foreign_ratio` 주석은 "외국인비율"인데 네이버가 채우는 값은 외인소진율(보유/한도). 외국인 한도가 있는 종목(통신·전력·항공 등)에서 의미가 다르다. CLI 라벨(`cli.py:85` "외국인소진율")만 맞다 | fixture `"code": "foreignRate", "key": "외인소진율"` | 필드명은 유지하고 주석·README 를 "외국인 한도소진율(%)"로 | — |
| S-2 | Low | `schemas.py:41,45,49,105-106,109-113,135-136,149,174,176-178` | 어디서도 채우지 않는 필드가 많다. `Company.sector` 가 비어 `screen_stocks(sector=)` 는 라이브러리 데이터만으로 늘 빈 결과 | 생성자 호출부 전수 확인(§3 표) | 지우지 말고(공개 스키마) 주석에 "현재 항상 None/빈 값" 명시 | L12 |
| S-3 | Low | `schemas.py:51,78,91,122,138,151,166` | `datetime.now` 기본값이 naive 로컬 시각. UTC 컨테이너(Airflow)와 KST 노트북에서 같은 순간이 9시간 다르게 찍힌다 | `Field(default_factory=datetime.now)` | 소비자 확인 전에는 문서화만. 바꾼다면 `lambda: datetime.now(timezone.utc)` | — |
| S-4 | Low | `schemas.py:61-68` | `currency` 는 늘 `"KRW"`, 금액 단위(원)가 주석에 없다. `Dividend.total_dividends` 는 백만원, `InvestmentRatio.market_cap` 은 억원이라 단위가 세 가지다 | `currency: str = "KRW"`, `revenue: float \| None = None  # 매출액` | 주석에 단위 명시, `currency` 는 DART 행 값을 쓰거나 "항상 KRW" 명시 | L17 |
| S-5 | Low (추정) | `schemas.py:89` | `SharesOutstanding.stlm_dt` 주석 `YYYYMMDD` 가 실제 DART 형식과 다를 수 있다. 같은 DART 의 `alotMatter` 실응답은 `YYYY-MM-DD`, 발행주식수 테스트 값은 합성 | `stlm_dt: str = ""  # 기준일 (... YYYYMMDD)`, `dart.py:233` 은 원문 그대로 | 실응답 표본을 fixture 로 추가해 확인 후 주석 수정. quant-airflow 가 이 값을 파싱하면 그쪽도 확인 | — |
| S-6 | Low (추정) | `schemas.py:163-164` (`dart.py:741-742`) | `Executive.role`·`tenure` 를 DART 문서에 없는 키(`main_work`·`term_end_on`)에서 읽어 늘 빈 값일 가능성 | `role=item.get("main_work", "")`, `tenure=item.get("term_end_on", "")` | `exctvSttus` 실응답 fixture 로 확인 후 `chrg_job`·`hffc_pd`/`tenure_end_on` 으로 | — |
| S-7 | Nit | `schemas.py:42` (`dart.py:426`) | `industry` 에 업종명이 아니라 업종 코드가 들어간다 | `industry=data.get("induty_code", "")` | 주석 "업종코드(KSIC)" 명시 | — |
| S-8 | Nit (추정) | `schemas.py:45` | `phone` 을 DART `phn_no` 로 채울 수 있는데 비워 둔다 | `fetch_company` 에 `phone=` 없음 | `phone=data.get("phn_no", "")` | L12 |
| S-9 | Nit | `schemas.py:150` (`dart.py:692`) | `Shareholder.report_date` 가 날짜가 아니라 사업연도 문자열 | `report_date=f"{year}"` | 주석 "사업연도" 명시 | — |
| S-10 | Nit | `schemas.py:160` | `birth_year` 에 연·월 텍스트가 들어간다(추정) | `birth_year=item.get("birth_ym", "")` | 주석 명시 | — |
| S-11 | Low | `schemas.py:175` (`krx.py:329-333`) | `SectorOverview.total_market_cap` 이 원 단위(시총 필드 중 유일) | `_parse_float(row[col["시가총액"]])` 나누기 없음 | `/ 1e8` 로 억원 통일(KRX 차단 중이라 영향 작음) | L17 |
| S-12 | Nit | `schemas.py:28-29` | `RankingMetric.REVENUE`·`NET_INCOME` 은 대응 필드가 없어 `market_cap` 으로 조용히 대체된다 | `screening.py:78` | 경고 추가(screening 문서 SC-1) | L11 |
| S-13 | Low | 모든 모델 | `extra="ignore"` 라 오타 키워드가 조용히 사라진다(`InvestmentRatio(ticker="x", PER=5)` → `per=None`) | `model_config` 없음 | 공개 모델이라 `forbid` 전환은 소비자 확인 후. 우선 테스트에서 생성 키를 검사 | — |
| S-14 | Nit | `schemas.py:87` | `shares_outstanding` 기본값 0 이 "없음"과 실제 0 을 구분하지 못한다 | `shares_outstanding: int = 0` | quant-airflow 소비 모델이라 유지, 문서화 | — |
| S-15 | Nit | `schemas.py:36,58,85,98` | `ticker` 형식(6자)·`year` 범위를 검증하지 않는다 | `Field(description="종목코드 (6자리)")` | 검증 추가는 호환성 위험이 있어 보류 | — |
| S-16 | Nit | `schemas.py:114`, `:132` | 같은 이름 `dividend_yield` 가 두 모델에서 기준이 다르다(네이버 현재가 기준 vs DART 결산 기준) | 주석 둘 다 "배당수익률 (%)" | 주석에 출처·기준 명시 | — |
| S-17 | Nit | `schemas.py:111` | `InvestmentRatio.debt_ratio`(늘 `None`)와 `cli.debt_ratio()`(계산값)가 이름이 같다 | — | 주석에 "네이버가 주지 않음, 재무제표에서 계산하려면 cli.debt_ratio 참고" | — |
| S-18 | Nit | `schemas.py:70-72` | 주석 "(절대값)"이 \|x\| 로 읽힌다. 실제로는 부호가 있는 금액 | `# 매출액 전년동기 (절대값)` | "(금액, %가 아님)" | — |

## 6. 테스트 커버리지

| 대상 | 테스트 |
|---|---|
| `Company` | `tests/test_models.py::test_company_all_fields`, `::test_company_minimal`, `tests/test_edge_screening.py`(sector) |
| `FinancialStatement` | `test_models.py::test_financial_statement_optional_fields`, `::test_financial_statement_with_values`, `tests/test_cli.py`(`_fs`), `tests/test_frame.py::test_to_dataframe_keeps_datetime` |
| `SharesOutstanding` | `tests/test_scrapers.py`(발행주식수 파서), `tests/test_edge_frame.py::test_enum_and_none_in_same_column` |
| `InvestmentRatio` | `test_models.py::test_investment_ratio_none_values`, `::test_investment_ratio_with_values`, CLI·screening·frame 테스트 전반 |
| `Dividend` | `test_models.py::test_dividend_creation`, `test_edge_frame.py::test_dividend_list_columns_and_missing_values`, `tests/test_scrapers.py`(alotMatter fixture) |
| `Shareholder` | `test_models.py::test_shareholder_creation` |
| `Executive` | `test_models.py::test_executive_creation` |
| `SectorOverview` | `test_models.py::test_sector_overview` |
| enum | `test_models.py::test_market_enum`, `::test_report_type_enum`, `::test_ranking_metric_enum` |

덮이지 않는 것:

- quant-airflow 호환 계약: `FinancialStatement`·`SharesOutstanding` 의 `model_fields` 이름·순서·기본값 스냅숏 테스트가 없다. 필드 하나를 지우거나 이름을 바꿔도 CI 가 통과한다.
- `ReportType` 값과 `REPORT_CODE` 매핑이 모든 멤버를 덮는지(`set(REPORT_CODE) == set(ReportType)`) 검사가 없다.
- `Executive` 실응답 매핑, `SharesOutstanding.stlm_dt` 실형식, `extra` 키 무시 동작, naive 시각.
- `test_models.py::test_financial_statement_with_values` 의 값(3억 원대 매출)이 실제 원 단위 규모와 맞지 않는다 — 단위 착오를 유도할 수 있다(Nit).

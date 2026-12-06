# 코드 리뷰·데이터 흐름 명세 — `scrapers/naver.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/scrapers/naver.py` |
| 기준 커밋 | `745e543` |
| 줄 수 | 294 |
| 읽은 방법 | `git show 745e543:<path>` 로만 읽었다. 테스트·인터프리터는 실행하지 않았다 |

## 1. 개요

### 1.1 역할

네이버 금융 모바일 JSON API(`m.stock.naver.com/api`)와 자동완성 API(`ac.stock.naver.com/ac`)에서 종목 단위 데이터를 받는다.
두 클래스가 있다. `NaverScraper` 는 종목 하나의 투자지표(`/basic` + `/integration` 두 번)를 `InvestmentRatio` 로 만들고,
종목명 검색(`search`)과 순차 배치(`fetch_batch`)를 준다. KRX 경로가 막힌 뒤(docs/krx-blocked.md) 투자지표의 실질적 대체 경로다.
`NaverConsensusScraper` 는 목표주가·투자의견 평균(`/integration` 의 `consensusInfo`)과 추정 EPS(`/finance/annual`)를 **튜플**로 돌려주며,
유일한 외부 소비자 quant-airflow(`collectors/naver_consensus.py`)가 쓰는 공개 API 다. 표시 문자열("9.73배"·"1,268조 6,425억")을 숫자로 바꾸는
순수 함수(`parse_unit_number`·`parse_krw_eok`·`parse_total_infos`·`parse_consensus`·`parse_estimate`)가 모듈 수준에 있다.
네트워크·재시도·쓰로틀은 `BaseScraper`(`base.py`)가 맡는다.

### 1.2 공개 표면

| 종류 | 이름 | 줄 | 공개 여부 |
|---|---|---|---|
| 모듈 변수 | `logger` | `naver.py:11` | 내부 |
| import 별칭 | `_parse_float`, `_parse_int` | `naver.py:8-9` | private (`base.parse_float`/`parse_int`) |
| 함수 | `_detect_market(market_name)` | `naver.py:14-24` | private |
| 함수 | `parse_consensus(payload)` | `naver.py:27-38` | 모듈 공개(테스트가 import) |
| 함수 | `parse_estimate(payload)` | `naver.py:41-80` | 모듈 공개 |
| 상수 | `_LEADING_NUMBER` | `naver.py:83` | private 정규식 |
| 상수 | `_KRW_EOK` | `naver.py:84` | private 정규식 |
| 함수 | `parse_unit_number(value)` | `naver.py:87-95` | 모듈 공개 |
| 함수 | `parse_krw_eok(value)` | `naver.py:98-107` | 모듈 공개 |
| 함수 | `parse_total_infos(payload)` | `naver.py:110-136` | 모듈 공개 |
| 클래스 | `NaverScraper(BaseScraper)` | `naver.py:139-241` | 패키지 공개(`__init__.py:27`) |
| 메서드 | `NaverScraper.fetch_stock_info(ticker)` | `naver.py:147-179` | 공개(async) |
| 메서드 | `NaverScraper.search(query)` | `naver.py:181-199` | 공개(async) |
| 메서드 | `NaverScraper.fetch_batch(tickers)` | `naver.py:201-228` | 공개(async) |
| 메서드 | `NaverScraper.scrape()` | `naver.py:230-236` | 공개(async, 서버 시절) |
| 메서드 | `NaverScraper.scrape_tickers(tickers)` | `naver.py:238-241` | 공개(async, 서버 시절) |
| 클래스 | `NaverConsensusScraper(BaseScraper)` | `naver.py:244-294` | 패키지 공개(`__init__.py:27`), **quant-airflow 사용** |
| 메서드 | `NaverConsensusScraper.fetch_consensus(ticker)` | `naver.py:256-272` | 공개(async), **quant-airflow 사용(추정: 메서드 단위 사용은 CLAUDE.md 의 클래스 목록에서 추정)** |
| 메서드 | `NaverConsensusScraper.fetch_estimate(ticker)` | `naver.py:274-290` | 공개(async), 위와 같음 |
| 메서드 | `NaverConsensusScraper.scrape()` | `naver.py:292-294` | 공개(async, 서버 시절) |

클래스 속성: 두 클래스 모두 `base_url = "https://m.stock.naver.com/api"`, `min_delay = 0.3`, `max_delay = 1.0`;
`source` 는 `"naver"`(`:142`), `"naver_consensus"`(`:251`). `timeout = 15.0`, `max_retries = 3` 은 base 기본값을 물려받는다.

### 1.3 호출자와 피호출자

- **피호출자**: `BaseScraper.fetch`(→ `_request`, `base.py:92-116`), `httpx.Response.json`, `base.parse_float`·`parse_int`,
  `models.schemas.InvestmentRatio`·`Market`, `re`, `logging`.
- **호출자(레포 안)**:
  - `fetch_stock_info`: `fetch_batch`(`:209`), `examples/basic_usage.py:59`, `examples/portfolio_analysis.py:45`, `scripts/make_hero.py:57`.
  - `search`: `easy.resolve_ticker`(`easy.py:97`), `cli.resolve`(`cli.py:132`).
  - `fetch_batch`: `easy._ratios`(`easy.py:132`, → `get_ratios`), `cli.run`(`cli.py:172`, 인스턴스 지연을 0.1~0.3초로 덮어씀 `cli.py:163`).
  - `scrape`·`scrape_tickers`·`NaverConsensusScraper.*`: 레포 안 호출 없음(테스트만).
- **호출자(레포 밖)**: quant-airflow `collectors/naver_consensus.py` → `NaverConsensusScraper`. CLAUDE.md 가 이 클래스의
  시그니처·필드를 바꾸면 그쪽을 확인하라고 적고 있다. 생성자 인자 없음, `fetch_consensus`/`fetch_estimate` 의 3-튜플 모양과 원소 순서,
  `close()` 가 호환성 표면이다. `BaseScraper` 의 재시도 정책(H3)도 상속으로 소비자 동작에 들어간다.

## 2. 함수·메서드별 상세

### 2.1 `_detect_market(market_name: str | None) -> Market | None` — `naver.py:14-24`

| 줄 | 동작 |
|---|---|
| 15-16 | falsy(`None`·`""`) → `None` |
| 17 | `name = market_name.upper()` — 문자열이 아니면 `AttributeError` |
| 18-23 | 부분 문자열 검사 순서 `KOSPI` → `KOSDAQ` → `KONEX`. 각각 `Market.KOSPI/KOSDAQ/KONEX` |
| 24 | 그 밖 → `None` (예: `"NASDAQ"`, `"NXT"`) |

- 입력 출처: `/basic` 의 `stockExchangeName`(`:168`), 자동완성 `typeCode`(`:196`).
- `"KOSDAQ"` 은 `"KOSPI"` 를 포함하지 않으므로 순서 문제 없음. `"KOSPI200"` 같은 값도 KOSPI 로 본다.
- 숫자 등 비문자열이 오면 `AttributeError` — `fetch_stock_info` 안에서는 두 번째 try 가 잡아 `None` 레코드, `search` 안에서는
  try 밖이라 전파된다(N-6).

### 2.2 `parse_consensus(payload: dict) -> tuple[float | None, float | None, str | None]` — `naver.py:27-38`

| 줄 | 동작 |
|---|---|
| 34 | `info = payload.get("consensusInfo") or {}` — 없음·`None`·빈 dict → `{}` |
| 35 | `target_mean = parse_float(info.get("priceTargetMean"))` — `"487,045"` → `487045.0` |
| 36 | `recomm_mean = parse_float(info.get("recommMean"))` — `"4.05"` → `4.05` |
| 37 | `base_date = info.get("createDate") or None` — 문자열 그대로(`"2026-09-03"`), 형식 검증·파싱 없음 |
| 38 | `(target_mean, recomm_mean, base_date)` |

- 반환 경우: 커버리지 없음 → `(None, None, None)`; 일부 키만 있으면 그 원소만 값; 숫자 아닌 값 → 그 원소 `None`.
- 예외: `payload` 가 dict 가 아니면(`list` 등) `AttributeError`; `consensusInfo` 가 truthy 비 dict(문자열 등)면 `AttributeError`.
  `fetch_consensus` 가 잡는다. 직접 부르면 전파.
- `recommMean` 의 척도(1~5, 높을수록 매수 쪽)는 네이버 표기에 따른다(추정 — 코드·픽스처에 척도 설명 없음).
- 페이로드의 `itemCode` 가 요청 종목과 같은지 확인하지 않는다(Nit).

### 2.3 `parse_estimate(payload: dict) -> tuple[float | None, float | None, int | None]` — `naver.py:41-80`

| 줄 | 동작 |
|---|---|
| 53 | `info = payload.get("financeInfo") or {}` |
| 54 | `tr_titles = info.get("trTitleList") or []` |
| 56-60 | `isConsensus == "Y"` 인 **첫** 항목의 `key` 를 `est_key` 로(그 항목에 `key` 가 없으면 `None` 이 되고 루프 종료) |
| 62-63 | `est_key is None` → `(None, None, None)` |
| 65-68 | `est_year = int(str(est_key)[:4])`, 실패(`ValueError`/`TypeError`) → `(None, None, None)` |
| 70 | `prev_key = f"{est_year - 1}{str(est_key)[4:]}"` — 같은 결산월의 직전 연도 컬럼(`"202612"` → `"202512"`) |
| 72-74 | `rowList` 를 돌며 `title != "EPS"` 면 건너뜀(정확히 `"EPS"` 만) |
| 75 | `columns = row.get("columns") or {}` |
| 76 | `fwd_eps = parse_float((columns.get(est_key) or {}).get("value"))` — **원래 `est_key`** 로 찾는다 |
| 77 | `prev_eps = parse_float((columns.get(prev_key) or {}).get("value"))` — **문자열 `prev_key`** 로 찾는다 |
| 78 | 첫 EPS 행에서 `(fwd_eps, prev_eps, est_year)` 반환 |
| 80 | EPS 행 없음 → `(None, None, est_year)` |

- 반환 경우:

| 조건 | 반환 |
|---|---|
| `financeInfo`·`trTitleList` 없음 또는 `isConsensus == "Y"` 없음 | `(None, None, None)` |
| 첫 Y 항목에 `key` 없음 | `(None, None, None)` (뒤의 Y 항목은 보지 않음) |
| `key` 앞 4자리가 숫자 아님 | `(None, None, None)` |
| EPS 행 없음 | `(None, None, est_year)` — **docstring(`:50-51`)은 "전부 None" 이라 적는다(N-2)** |
| EPS 행 있음, 추정 컬럼 값 `"-"`/없음 | `(None, prev_eps, est_year)` |
| 직전 연도 컬럼 없음(결산월 변경, 상장 1년차) | `(fwd_eps, None, est_year)` |
| 정상 | `(fwd_eps, prev_eps, est_year)` |

- 예외: `payload`·`info`·`title`·`row`·컬럼 값이 dict 가 아니면 `AttributeError`(`fetch_estimate` 가 잡음).
- 의미 가정: "첫 추정 컬럼의 직전 연도 = 최근 실적연도". 최근 사업연도 실적이 아직 반영되지 않아 두 해가 모두 추정이면
  첫 Y 는 더 이른 해이고 그 직전 해가 실적이므로 가정이 유지된다. 결산월이 바뀐 회사(예: `202503` → `202512`)는 `prev_key` 가 맞지 않아 `prev_eps = None`.
- `key` 가 숫자로 오면(`202612`) 76줄은 `columns.get(202612)`(정수 키)로 찾고 77줄은 문자열로 찾아 결과가 어긋난다(N-10, 추정 — 픽스처의 key 는 문자열).

### 2.4 정규식 상수 — `naver.py:83-84`

- `_LEADING_NUMBER = r"^[-+]?\d[\d,]*(?:\.\d+)?|^[-+]?\.\d+"`: 앞쪽 부호·숫자·쉼표·소수부. `"9.73배"` → `"9.73"`, `"-12.3%"` → `"-12.3"`,
  `".5"` → `".5"`, `"12.3.4"` → `"12.3"`, `"−5"`(U+2212) → 불일치.
- `_KRW_EOK = r"(?:([\d,]+)\s*조)?\s*(?:([\d,]+)\s*억)?"`: `fullmatch` 로 쓴다. 조·억 두 그룹 모두 선택. 소수·음수·`만`·`원` 접미사 불허.

### 2.5 `parse_unit_number(value: object) -> float | None` — `naver.py:87-95`

| 줄 | 동작 |
|---|---|
| 92-93 | `None` → `None` |
| 94 | `_LEADING_NUMBER.match(str(value).strip())` |
| 95 | 일치하면 `parse_float(group(0))`(쉼표 제거), 아니면 `None` |

- 단위(배·원·%)를 검사하지 않고 버린다. 네이버가 `"2.2만원"` 처럼 배수 단위를 붙이면 `2.2` 가 조용히 들어간다(N-8, 추정 위험).
- `"적자"`·`"N/A"`·`"-"`·`""` → `None`. 숫자형 입력은 문자열화 후 처리.
- 예외 없음. `nan`/`inf` 문자열은 정규식에 걸리지 않아 `None`(L7 영향 없음).

### 2.6 `parse_krw_eok(value: object) -> float | None` — `naver.py:98-107`

| 줄 | 동작 |
|---|---|
| 100-101 | `None` → `None` |
| 102 | `_KRW_EOK.fullmatch(str(value).strip())` |
| 103-104 | 불일치이거나 두 그룹이 모두 비면 `None` (`""`·`"-"`·`"123"`) |
| 105-106 | `jo = parse_float(g1) or 0.0`, `eok = parse_float(g2) or 0.0` |
| 107 | `jo * 10_000 + eok` (억원) |

| 입력 | 출력 |
|---|---|
| `"1,268조 6,425억"` | `12686425.0` |
| `"10조 4,189억"` | `104189.0` |
| `"3조"` | `30000.0` |
| `"651억"` | `651.0` |
| `"1,268조6,425억"`(공백 없음) | `12686425.0` |
| `"1.5조"`·`"1조원"`·`"8,500만"`·`"-1조"`·`"123"` | `None` (N-8) |
| `",조"` | `0.0` (그룹 `","` 가 truthy, `parse_float(",")` → `None` → `0.0`, Nit) |

- 단위: 억원. `InvestmentRatio.market_cap` 주석(`schemas.py:102`, "시가총액 (억원)")과 일치한다.

### 2.7 `parse_total_infos(payload: dict) -> dict` — `naver.py:110-136`

| 줄 | 동작 |
|---|---|
| 116-120 | `totalInfos` 항목을 돌며 `code` 가 있고 처음 본 것이면 `info[code] = item.get("value")` (중복 code 는 첫 값 유지) |
| 122-123 | `_first(*codes)`: 주어진 순서에서 **값이 `None` 이 아닌** 첫 값 |
| 125-136 | 아래 필드 표대로 dict 를 만든다 |

- 반환 dict 의 키는 항상 10개(`market_cap, per, pbr, eps, bps, dividend_yield, volume, high_52w, low_52w, foreign_ratio`), 값은 `float | int | None`.
- `totalInfos` 가 없으면 10개 모두 `None`.
- 예외: 항목이 dict 가 아니면 `AttributeError`; `accumulatedTradingVolume` 이 `"nan"` 같은 값이면 `parse_int` 가 `ValueError`(L7, 실응답에서는 비현실적).
- `_first` 는 수정주가 값이 `"-"` 처럼 None 이 아닌 무효 문자열이면 원주가로 넘어가지 않는다(N-12).
- 무시하는 코드: `lastClosePrice`·`openPrice`·`highPrice`·`lowPrice`·`accumulatedTradingValue`·`cnsPer`·`cnsEps`·`dividend`, 그리고 모든 항목의 `valueDesc`(기준 시점 `"2026.06."` 등).

### 2.8 `NaverScraper.fetch_stock_info(self, ticker: str) -> InvestmentRatio | None` — `naver.py:147-179`

| 줄 | 동작 |
|---|---|
| 155-156 | `basic = (await self.fetch(f"{base_url}/stock/{ticker}/basic")).json()` |
| 157-159 | `integration = (await self.fetch(f"{base_url}/stock/{ticker}/integration")).json()` — basic 성공 뒤에만 |
| 160-162 | 둘 중 어디서든 `Exception` → `logger.warning("[naver] Failed to fetch ticker %s")`(원인 없음, L8) → `None` |
| 164-171 | `InvestmentRatio(ticker=ticker, name=basic.stockName or integration.stockName or "", market=_detect_market(basic.stockExchangeName), price=parse_float(basic.closePrice), **parse_total_infos(integration))` |
| 172-179 | 생성 중 `Exception` → `logger.warning(..., exc_info=True)` → `None` |

- 외부 엔드포인트: `GET https://m.stock.naver.com/api/stock/{ticker}/basic`, `GET .../stock/{ticker}/integration`. 쿼리·추가 헤더 없음(클라이언트 기본 UA 만).
- `ticker` 는 검증·인코딩 없이 경로에 들어간다(`"005930/../x"`, `"005930?a=b"` 도 그대로, N-11). 반환 모델의 `ticker` 도 입력 그대로(대문자화·strip 없음).
- 반환 경우:

| 조건 | 결과 |
|---|---|
| 두 요청 성공, `totalInfos` 정상 | 채운 `InvestmentRatio` |
| `/basic` 4xx(404 등) | 1회 시도 후 `None` (H3 이후 대기 없음) |
| `/basic` 또는 `/integration` 5xx·연결 실패 | `max_retries` 회 시도(약 7~11초) 후 `None` |
| 본문이 JSON 아님 | `.json()` 의 `JSONDecodeError` → 첫 except → `None` |
| JSON 이 dict 아님 | 두 번째 except(`AttributeError`) → `None`, 트레이스백 로그 |
| `/integration` 에 `totalInfos` 없음(ETF·ETN·관리 종목 등, 추정) | 이름·시장·현재가만 있고 지표 10개가 모두 `None` 인 **non-None** 레코드(N-9) |
| `stockName` 이 basic·integration 모두 없음 | `name=""` |
| 거래량 값이 `"nan"` | `parse_int` 예외 → `None`(L7) |

- 부수효과: 요청 2회, 각 쓰로틀 0.3~1.0초(최소 0.6초/종목). 실패 시 WARNING 1줄(+ base 재시도 WARNING).
- `parse_total_infos` 반환 키와 명시 인자(`ticker`·`name`·`market`·`price`)가 겹치지 않아 `TypeError("multiple values")` 는 현재 없다.

### 2.9 `NaverScraper.search(self, query: str) -> list[tuple[str, str, Market | None]]` — `naver.py:181-199`

| 줄 | 동작 |
|---|---|
| 187-190 | `GET https://ac.stock.naver.com/ac`, `params={"q": query, "target": "stock"}` — `base_url` 을 쓰지 않는 하드코딩 URL |
| 191 | `items = resp.json().get("items") or []` |
| 192-194 | `Exception` → WARNING(원인 없음, L8) → `[]` |
| 195-199 | **try 밖**: `it.get("code")` 가 truthy 이고 `it.get("nationCode", "KOR") == "KOR"` 인 항목만 `(it["code"], it.get("name") or "", _detect_market(it.get("typeCode")))` |

- 반환: 순서는 네이버 순위 그대로, 중복 제거 없음. 해외 종목 제외. `nationCode` 키가 없으면 국내로 본다; `nationCode: null` 이면 제외.
- 실패와 "결과 없음"이 둘 다 `[]` 다. 그래서 네이버 장애 때 `easy.resolve_ticker` 는 `StockNotFoundError(query, [])` 를, `cli.resolve` 는
  "맞는 종목을 찾지 못했습니다"를 낸다(N-5).
- 항목이 dict 가 아니거나 `typeCode` 가 비문자열이면 195-199줄 예외가 그대로 나간다(N-6).
- 부수효과: 요청 1회 + 쓰로틀.

### 2.10 `NaverScraper.fetch_batch(self, tickers: list[str]) -> list[InvestmentRatio]` — `naver.py:201-228`

| 줄 | 동작 |
|---|---|
| 205-206 | `results = []`, `total = len(tickers)` |
| 208-211 | 순서대로 `fetch_stock_info` 를 `await`, `None` 이 아니면 추가 |
| 213-220 | 100개마다 INFO 진행 로그 |
| 222-227 | 끝나면 INFO 요약 로그 |
| 228 | `results` |

- 반환: 성공한 것만, 입력 순서 유지. 실패 종목은 빠지며 이유는 반환되지 않는다(호출자가 `ticker` 집합 차로 찾는다 — `easy.py:136`, `cli.py:176`).
- 중복 입력은 중복 요청·중복 결과(호출자들이 미리 중복을 없앤다).
- `fetch_stock_info` 가 모든 `Exception` 을 삼키므로 이 메서드는 예외를 내지 않는다(취소·`KeyboardInterrupt` 제외 — 그때 모은 결과는 버려진다).
- 시간: 정상 종목당 약 0.6~2.0초 + 2×RTT(쓰로틀 2회). 네이버가 5xx 를 계속 내면 종목당 약 7~11초를 쓰고, 끊는 장치가 없다(N-7).
- 동시성 없음(AUDIT M9). 무제한 `gather` 로 바꾸면 쓰로틀이 무력화된다(`base.py.md` B-3).

### 2.11 `NaverScraper.scrape(self) -> dict` — `naver.py:230-236`

`{"ratios": []}` 를 바로 돌려준다. 네트워크 없음. 추상 메서드를 채우기 위한 서버 시절 잔재(AUDIT L9).

### 2.12 `NaverScraper.scrape_tickers(self, tickers: list[str]) -> dict` — `naver.py:238-241`

`fetch_batch` 결과를 `{"ratios": [r.model_dump() for r in ratios]}` 로. `model_dump()` 는 python 모드라 `market` 은 `Market` 열거형,
`updated_at` 은 `datetime` 객체로 남는다(JSON 직렬화 불가). `KrxScraper.scrape` 는 모델 객체를 그대로 돌려주므로 모양이 다르다(N-13). 레포 안 호출 없음.

### 2.13 `NaverConsensusScraper.fetch_consensus(self, ticker: str) -> tuple[float | None, float | None, str | None]` — `naver.py:256-272`

| 줄 | 동작 |
|---|---|
| 263 | `url = f"{base_url}/stock/{ticker}/integration"` |
| 265-266 | `resp = await self.fetch(url)`; `return parse_consensus(resp.json())` |
| 267-272 | `Exception` → `logger.warning("[naver_consensus] Failed to fetch consensus for %s", ticker, exc_info=True)` → `(None, None, None)` |

- 반환 원소: `(목표주가 평균(원), 투자의견 평균, 컨센서스 기준일 문자열)`.
- **실패와 커버리지 없음이 같은 `(None, None, None)`** 이다(N-1). 소비자는 일시 장애를 "커버리지 없음"으로 적재할 수 있다(소비자 동작은 추정 — 레포 밖).
- `exc_info=True` 트레이스백에 URL 이 들어갈 수 있으나 네이버 URL 에는 키가 없다(H1 무관).
- 4xx 는 1회 시도 후, 5xx·연결 실패는 3회 시도 후 튜플. 쓰로틀 0.3~1.0초.

### 2.14 `NaverConsensusScraper.fetch_estimate(self, ticker: str) -> tuple[float | None, float | None, int | None]` — `naver.py:274-290`

| 줄 | 동작 |
|---|---|
| 281 | `url = f"{base_url}/stock/{ticker}/finance/annual"` |
| 283-284 | `fetch` → `parse_estimate(resp.json())` |
| 285-290 | `Exception` → WARNING(`exc_info=True`) → `(None, None, None)` |

- 반환 원소: `(추정 EPS, 직전 연도 실적 EPS, 추정연도 int)`. EPS 행이 없으면 `(None, None, est_year)` — docstring(`:279`)은
  "추정 컨센서스가 없거나 요청이 실패하면 `(None, None, None)`" 이라 적어 이 경우를 말하지 않는다(N-2).
- 실패와 "추정 없음" 구분 불가(N-1 과 같음).

### 2.15 `NaverConsensusScraper.scrape(self) -> dict` — `naver.py:292-294`

`{"consensus": []}`. 네트워크 없음(AUDIT L9).

## 3. 데이터 흐름 명세

### 3.1 `NaverScraper.fetch_stock_info`

```
ticker ─┬─ GET m.stock.naver.com/api/stock/{ticker}/basic        ─ .json() ─ basic
        └─ GET m.stock.naver.com/api/stock/{ticker}/integration  ─ .json() ─ integration
                                                                     │
        basic.stockName / stockExchangeName / closePrice ────────────┤
        integration.stockName (이름 대체)                            │
        integration.totalInfos[{code, value}] ─ parse_total_infos ───┤
                                                                     ▼
                                                           InvestmentRatio
```

필드별 출처(`InvestmentRatio`, `schemas.py:97-122`):

| 모델 필드 | 응답 | JSON 경로 / `totalInfos.code` | 예(픽스처 005930) | 변환 함수 | 단위 |
|---|---|---|---|---|---|
| `ticker` | — | 입력 인자 | `"005930"` | 없음 | — |
| `name` | basic → integration | `stockName` | `"삼성전자"` | `or` 대체, 없으면 `""` | — |
| `market` | basic | `stockExchangeName` | `"KOSPI"` | `_detect_market` | `Market` |
| `price` | basic | `closePrice` | `"217,000"` | `parse_float` | 원(장중에는 현재가) |
| `market_cap` | integration | `marketValue` | `"1,268조 6,425억"` | `parse_krw_eok` | 억원 |
| `per` | integration | `per` | `"9.73배"` | `parse_unit_number` | 배(`valueDesc` 기준 시점 버림) |
| `pbr` | integration | `pbr` | `"2.52배"` | `parse_unit_number` | 배 |
| `eps` | integration | `eps` | `"22,292원"` | `parse_unit_number` | 원 |
| `bps` | integration | `bps` | `"86,052원"` | `parse_unit_number` | 원 |
| `dividend_yield` | integration | `dividendYieldRatio` | `"0.77%"` | `parse_unit_number` | % |
| `volume` | integration | `accumulatedTradingVolume` | `"31,811,929"` | `parse_int` | 주(장중 누적) |
| `high_52w` | integration | `highPriceOf52WeeksAdjusted` → `highPriceOf52Weeks` | `"380,000"` | `_first` + `parse_unit_number` | 원(수정주가 우선) |
| `low_52w` | integration | `lowPriceOf52WeeksAdjusted` → `lowPriceOf52Weeks` | `"93,500"` | `_first` + `parse_unit_number` | 원 |
| `foreign_ratio` | integration | `foreignRate` (라벨 "외인소진율") | `"45.98%"` | `parse_unit_number` | % — 한도소진율이며 보유비율과 다를 수 있음(N-3) |
| `psr`·`pcr`·`roe`·`roa`·`debt_ratio`·`operating_margin`·`net_margin` | — | 없음 | — | 항상 `None` | AUDIT L12·L13 |
| `updated_at` | — | — | — | `datetime.now` 기본값 | 로컬 시각 |

### 3.2 `NaverScraper.search`

```
query ─ GET ac.stock.naver.com/ac?q={query}&target=stock ─ .json()["items"]
      ─ filter(code truthy, nationCode 기본 "KOR" == "KOR")
      ─ [(code, name or "", _detect_market(typeCode))]
```

| 튜플 원소 | 출처 키 | 변환 |
|---|---|---|
| 0 종목코드 | `items[].code` | 그대로 (`"0162Z0"` 같은 영숫자 코드 포함) |
| 1 종목명 | `items[].name` | 없으면 `""` |
| 2 시장 | `items[].typeCode` | `_detect_market` |

### 3.3 `NaverConsensusScraper`

| 튜플 원소 | 엔드포인트 | JSON 경로 | 변환 |
|---|---|---|---|
| `fetch_consensus[0]` 목표주가 평균 | `/stock/{t}/integration` | `consensusInfo.priceTargetMean` | `parse_float` |
| `fetch_consensus[1]` 투자의견 평균 | 같음 | `consensusInfo.recommMean` | `parse_float` |
| `fetch_consensus[2]` 기준일 | 같음 | `consensusInfo.createDate` | 그대로(`or None`) |
| `fetch_estimate[0]` 추정 EPS | `/stock/{t}/finance/annual` | `financeInfo.rowList[title=="EPS"].columns[est_key].value` | `parse_float` |
| `fetch_estimate[1]` 직전 연도 EPS | 같음 | `...columns[prev_key].value` | `parse_float` |
| `fetch_estimate[2]` 추정연도 | 같음 | `financeInfo.trTitleList[isConsensus=="Y"][0].key[:4]` | `int` |

`fetch_consensus` 와 `fetch_stock_info` 는 같은 `/integration` 을 따로 받는다. 두 값을 다 원하는 호출자는 같은 응답을 두 번 받는다(N-14).

## 4. 오류 처리 매트릭스

| 실패 종류 ＼ 메서드 | `fetch_stock_info` | `search` | `fetch_batch` | `fetch_consensus` | `fetch_estimate` | `parse_*` 직접 호출 |
|---|---|---|---|---|---|---|
| 4xx(404 등) | `None`, 1회 시도 | `[]` | 그 종목 빠짐 | `(None,)*3` | `(None,)*3` | — |
| 5xx·408·429 지속 | `None`, 3회 시도(~7~11초) | `[]` | 종목마다 반복, 끊김 없음 | `(None,)*3` | `(None,)*3` | — |
| 연결 실패·타임아웃 | `None` | `[]` | 위와 같음 | `(None,)*3` | `(None,)*3` | — |
| 본문 JSON 아님 | `None` | `[]` | 빠짐 | `(None,)*3` | `(None,)*3` | — |
| JSON 이 dict 아님 | `None`(트레이스백) | `[]` | 빠짐 | `(None,)*3` | `(None,)*3` | `AttributeError` |
| 항목 구조 이상(비 dict) | `None` | **예외 전파**(195-199) | 빠짐 | `(None,)*3` | `(None,)*3` | `AttributeError` |
| 데이터 없음(커버리지 없음·`totalInfos` 없음) | 지표 전부 `None` 인 레코드 | `[]` | 포함됨 | `(None,)*3` | `(None,)*3` 또는 `(None,None,year)` | 같은 값 |
| 표시 형식 변경(단위 접미사 추가) | 해당 필드 `None` 또는 잘못된 값 | — | 포함됨 | 해당 원소 `None` | 해당 원소 `None` | 같은 값 |
| `"nan"` 거래량 | `None` | — | 빠짐 | — | — | `parse_total_infos` 예외 |
| `max_retries < 1` | `None`(ValueError 를 삼킴) | `[]` | 전부 빠짐 | `(None,)*3` | `(None,)*3` | — |
| 취소 | 전파 | 전파 | 전파(모은 결과 버림) | 전파 | 전파 | — |

## 5. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거(코드) | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| N-1 | Medium | `naver.py:264-272`, `:282-290` | `NaverConsensusScraper` 가 요청 실패와 "커버리지 없음"을 같은 `(None, None, None)` 으로 돌려준다. 소비자가 일시 장애를 데이터 없음으로 적재할 수 있다(소비자 동작은 추정) | `except Exception: ... return None, None, None` | 반환 모양을 바꾸지 않는 opt-in 플래그 — 아래 diff 1 | M2 와 같은 부류(신규) |
| N-2 | Low | `naver.py:50-51`, `:80`, `:279` | `parse_estimate` docstring 은 "EPS 행이 없으면 전부 None" 이지만 코드는 `(None, None, est_year)` 를 돌려준다. 테스트(`test_parse_estimate_none_when_no_eps_row`)는 코드 쪽을 고정한다 | `return None, None, est_year` | 코드는 두고(소비자 호환) docstring 을 고친다 — diff 2 | 신규 |
| N-3 | Low | `naver.py:135`, `schemas.py:120` | `foreign_ratio` 를 `foreignRate`(라벨 "외인소진율", 외국인 한도 대비 소진율)에서 채운다. 모델 주석은 "외국인비율". 외국인 보유 한도가 있는 종목(통신·항공·방송 등)은 두 값이 다르다(도메인 지식 기반, 실응답 비교는 미확인 — 추정) | `"foreign_ratio": parse_unit_number(info.get("foreignRate"))` | 스키마 주석·README 를 "외국인 한도소진율"로 고치기(필드 이름은 유지) | 신규 |
| N-4 | Low | `naver.py:160-162`, `:192-194` | 실패 경고에 원인이 없다 | `logger.warning("[%s] Failed to fetch ticker %s", ...)` | `describe_http_error(e)` 를 붙인다(AUDIT L8 diff) | L8 |
| N-5 | Low | `naver.py:187-194` | `search` 실패가 `[]` 라, 네이버 장애 때 `easy.resolve_ticker` 가 `StockNotFoundError(query, [])`, CLI 가 "찾지 못했습니다"를 낸다 — 원인 오진 | `except Exception: ... return []` | 공개 시그니처 유지: `easy`/`cli` 가 쓰는 내부 경로에서만 예외를 올리는 `_search_or_raise` 를 두고 `search` 는 그것을 감싼다 | L8·L14 관련(신규) |
| N-6 | Low | `naver.py:195-199` | 결과 변환이 try 밖이라 항목이 dict 가 아니면 `AttributeError` 가 그대로 나간다. docstring("요청이 실패하면 빈 리스트")과 실패 모양이 다르다 | `for it in items if it.get("code") ...` | `isinstance(it, dict)` 필터 추가 | 신규 |
| N-7 | Medium | `naver.py:201-228` | 완전 순차이고, 네이버가 계속 5xx 를 내도 종목마다 3회 시도·백오프를 반복해 끊지 않는다(종목당 약 7~11초) | `for idx, ticker in enumerate(tickers, 1): ratio = await self.fetch_stock_info(ticker)` | opt-in 세마포어(AUDIT M9 diff) + 연속 N회 전송 실패면 중단하고 경고 | M9 |
| N-8 | Low | `naver.py:87-107` | 표시 문자열의 단위를 검증하지 않는다. `parse_unit_number` 는 단위를 버리고(`"2.2만원"` → 2.2, 추정 위험), `parse_krw_eok` 는 `"1조원"`·`"1.5조"` 를 조용히 `None` 으로 만든다. 형식 변경이 오류 없이 값 손실·오값으로 샌다 | `_LEADING_NUMBER.match(...)`, `_KRW_EOK.fullmatch(...)` | `parse_total_infos` 에서 코드별 기대 접미사(`per/pbr: 배`, `eps/bps: 원`, `%`)를 확인해 다르면 WARNING; `_KRW_EOK` 에 `(?:\s*원)?` 허용 | 신규 |
| N-9 | Low | `naver.py:164-171` | `/integration` 에 `totalInfos` 가 없어도 지표가 모두 `None` 인 레코드를 성공으로 돌려준다. `get_ratios` 의 "지표를 받지 못한 종목" 경고에 잡히지 않는다 | `**parse_total_infos(integration)` (빈 dict → 전부 None) | 10개가 모두 `None` 이면 DEBUG/WARNING 로그(반환은 유지) | 신규 |
| N-10 | Nit | `naver.py:76-77` | 추정 컬럼은 원래 `est_key` 로, 직전 컬럼은 문자열 `prev_key` 로 찾는다. `key` 가 정수로 오면 한쪽만 맞는다(픽스처는 문자열 — 추정) | `columns.get(est_key)` vs `columns.get(prev_key)` | `est_key = str(est_key)` 로 통일 | 신규 |
| N-11 | Nit | `naver.py:156,158,263,281` | `ticker` 를 검증·인코딩 없이 경로에 넣는다 | `f"{self.base_url}/stock/{ticker}/basic"` | `ticker.strip()` 후 `[0-9A-Z]{6}` 검사, 아니면 `None` | 신규 |
| N-12 | Nit | `naver.py:122-123` | `_first` 가 "None 아님"만 봐서 수정주가 값이 `"-"` 면 원주가로 넘어가지 않는다 | `if info.get(c) is not None` | 파싱한 값이 `None` 이 아닌 첫 값 선택 | 신규 |
| N-13 | Low | `naver.py:230-241`, `:292-294` | 서버 시절 `scrape`·`scrape_tickers` 가 남아 있고, `scrape_tickers` 는 python 모드 `model_dump` dict 를 돌려 KRX `scrape`(모델 객체)와 모양이 다르다 | `[r.model_dump() for r in ratios]` | L9 대로 DeprecationWarning 후 삭제. `NaverConsensusScraper.scrape` 는 quant-airflow 사용 여부 확인 후 | L9 |
| N-14 | Nit | `naver.py:263`, `:158` | 지표와 컨센서스를 다 원하면 `/integration` 을 두 번 받는다 | 두 클래스가 각자 fetch | 문서화, 또는 `NaverScraper` 에 `parse_consensus` 결과를 함께 주는 메서드 추가(새 API) | 신규 |
| N-15 | Low | `naver.py:132`, `base.py:30` | `accumulatedTradingVolume` 이 비유한 문자열이면 `parse_int` 예외로 레코드 전체가 `None` 이 된다 | `"volume": _parse_int(...)` | AUDIT L7 수정으로 함께 해소 | L7 |

diff 1 (N-1, 기본 동작·반환 모양 유지):

```diff
--- a/src/krx_fundamentals_client/scrapers/naver.py
+++ b/src/krx_fundamentals_client/scrapers/naver.py
+from krx_fundamentals_client.scrapers.base import describe_http_error
@@
     async def fetch_consensus(
-        self, ticker: str
+        self, ticker: str, *, raise_errors: bool = False,
     ) -> tuple[float | None, float | None, str | None]:
@@
-        except Exception:
+        except Exception as e:
+            if raise_errors:
+                raise
             logger.warning(
-                "[%s] Failed to fetch consensus for %s", self.source, ticker,
-                exc_info=True,
+                "[%s] Failed to fetch consensus for %s: %s",
+                self.source, ticker, describe_http_error(e),
             )
             return None, None, None
```

(`fetch_estimate` 도 같은 모양. 키워드 전용 인자라 quant-airflow 의 기존 호출 `fetch_consensus(ticker)` 는 그대로 동작한다.)

diff 2 (N-2):

```diff
-    찾거나 EPS 행이 없으면 전부 ``None``을 반환한다.
+    찾지 못하면 ``(None, None, None)``, EPS 행이 없으면 ``(None, None, est_year)``.
```

## 6. 테스트 커버리지

| 대상 | 덮는 테스트 | 덮이지 않는 경로 |
|---|---|---|
| `_detect_market` | 간접: `test_scrapers.py::test_naver_fetch_stock_info_reads_ratios_from_integration`(KOSPI), `test_naver_fetch_stock_info_kosdaq_prefers_adjusted_52w`(KOSDAQ), `test_cli.py::test_naver_search_parses_and_drops_foreign`(KOSPI) | KONEX, 알 수 없는 값, `None`, 비문자열 |
| `parse_consensus` | `test_parse_consensus_extracts_target_and_recomm`, `test_parse_consensus_none_when_no_coverage`, 간접 `test_naver_consensus_fetch_consensus_with_mock` | 일부 키만 있는 경우, 비 dict 페이로드 |
| `parse_estimate` | `test_parse_estimate_extracts_fwd_and_prev_eps`, `test_parse_estimate_none_when_no_consensus_column`, `test_parse_estimate_none_when_no_eps_row` | `key` 비숫자(65-68줄), 첫 Y 에 `key` 없음, 직전 컬럼 없음, 정수 `key` |
| `parse_unit_number` | `test_scrapers.py::test_parse_unit_number`(7개) | 음수, `".5"`, 유니코드 마이너스, 숫자형 입력 |
| `parse_krw_eok` | `test_scrapers.py::test_parse_krw_eok`(6개) | `"3조"` 단독, `"1조원"`, 소수, `",조"` |
| `parse_total_infos` | 간접: 위 두 `fetch_stock_info` 픽스처 테스트(수정주가 우선은 247540) | `totalInfos` 없음, 중복 code, 수정주가 `"-"` |
| `NaverScraper.fetch_stock_info` | `test_naver_fetch_stock_info_reads_ratios_from_integration`, `test_naver_fetch_stock_info_kosdaq_prefers_adjusted_52w`, `test_naver_fetch_stock_info_none_when_integration_fails`(500, `max_retries=1`) | `/basic` 실패, 비 JSON 본문, 두 번째 except(172-179), `name` 의 integration 대체, 4xx |
| `NaverScraper.search` | `test_cli.py::test_naver_search_parses_and_drops_foreign`(해외 제외·실패 시 `[]`) | `nationCode` 없음, `items` 없음, 비 dict 항목, 실제 요청 파라미터 |
| `NaverScraper.fetch_batch` | 없음 — `test_cli.py`·`test_easy.py`·`test_edge_easy.py` 는 `AsyncMock` 으로 바꿔 끼운다 | 본문 전체(None 제외, 진행 로그, 순서) |
| `NaverScraper.scrape`/`scrape_tickers` | 없음 | 전부 |
| `NaverScraper` 생성 | `test_naver_scraper_init` | — |
| `NaverConsensusScraper` 생성·export | `test_naver_consensus_scraper_init`, `test_consensus_scraper_exported_at_top_level` | — |
| `NaverConsensusScraper.fetch_consensus` | `test_naver_consensus_fetch_consensus_with_mock`, `test_naver_consensus_fetch_consensus_returns_none_tuple_on_error` | 요청 URL 확인(`fetch` 를 목으로 바꿔 URL 을 검증하지 않음) |
| `NaverConsensusScraper.fetch_estimate` | `test_naver_consensus_fetch_estimate_returns_none_tuple_on_error` | 성공 경로(스크레이퍼 경유), URL |
| `NaverConsensusScraper.scrape` | 없음 | 전부 |

# 코드 리뷰·데이터 흐름 명세 — `scrapers/krx.py`

| 항목 | 값 |
|---|---|
| 파일 | `src/krx_fundamentals_client/scrapers/krx.py` |
| 기준 커밋 | `745e543` |
| 줄 수 | 376 |
| 읽은 방법 | `git show 745e543:<path>` 로만 읽었다. 테스트·인터프리터는 실행하지 않았다 |
| 현재 상태 | **경로가 막혀 있다**(2026-08 OTP `LOGOUT`, 2026-12 CSV 다운로드 403/Akamai). 알려진 두 차단은 `KrxBlockedError` 로 올라간다(docs/krx-blocked.md) |

## 1. 개요

### 1.1 역할

KRX 정보데이터시스템(`data.krx.co.kr`)의 MDCSTAT 통계 화면 CSV 를 "OTP 발급 POST → OTP 로 CSV 다운로드 POST" 2단계로 받아
시장 전체 투자지표(PER·PBR·EPS·BPS·배당수익률·종가), 시가총액, 상장주식수, 업종별 시세를 모델·dict 로 바꾸는 스크레이퍼다.
종목 단위인 네이버와 달리 시장 단위 벌크 수집이다. 2026-08 이후 KRX 가 자동 수집을 막아 실제로는 데이터를 받지 못하며,
막힘을 빈 결과가 아니라 `KrxBlockedError`(원인과 대안 `NaverScraper` 안내 포함)로 알리는 것이 지금 이 모듈의 주된 기능이다.
quant-airflow 는 이 모듈을 쓰지 않는다(CLAUDE.md 의 소비자 API 목록에 없음).

### 1.2 공개 표면

| 종류 | 이름 | 줄 | 공개 여부 |
|---|---|---|---|
| 모듈 변수 | `logger` | `krx.py:19` | 내부 |
| import 별칭 | `_parse_float`, `_parse_int` | `krx.py:16-17` | private |
| 상수 | `OTP_URL` | `krx.py:21` | 모듈 공개 — `http://data.krx.co.kr/comm/fileDn/GenerateOTP/generate.cmd` |
| 상수 | `DOWNLOAD_URL` | `krx.py:22` | 모듈 공개 — `http://data.krx.co.kr/comm/fileDn/download_csv/download.cmd` |
| 상수 | `REFERER` | `krx.py:23` | 모듈 공개 — `http://data.krx.co.kr/contents/MDC/MDI/mdiLoader` |
| 상수 | `_BLOCKED_HINT` | `krx.py:24-28` | private — `{why}` 자리 하나, NaverScraper 안내, GitHub 문서 링크 |
| 예외 | `KrxBlockedError(RuntimeError)` | `krx.py:30-36` | 패키지 공개(`__init__.py:26`) |
| 상수 | `MARKET_CODE` | `krx.py:39-42` | 모듈 공개 — `{KOSPI: "STK", KOSDAQ: "KSQ"}` |
| 함수 | `_recent_business_day()` | `krx.py:45-53` | private |
| 함수 | `_decode_csv(content)` | `krx.py:56-63` | private |
| 함수 | `_parse_csv_rows(text)` | `krx.py:66-72` | private |
| 클래스 | `KrxScraper(BaseScraper)` | `krx.py:75-376` | 패키지 공개(`__init__.py:26`) |
| 메서드 | `_get_otp(params)` | `krx.py:86-105` | private(async) |
| 메서드 | `_download_csv(otp)` | `krx.py:107-121` | private(async) |
| 메서드 | `_fetch_stat_csv(url_code, extra_params)` | `krx.py:123-136` | private(async) |
| 메서드 | `fetch_investment_ratios(market, trd_dd=None)` | `krx.py:142-191` | 공개(async) |
| 메서드 | `fetch_market_cap(market, trd_dd=None)` | `krx.py:197-239` | 공개(async) |
| 메서드 | `fetch_listed_shares(market, trd_dd=None)` | `krx.py:245-296` | 공개(async) |
| 메서드 | `fetch_sectors(trd_dd=None)` | `krx.py:302-340` | 공개(async) |
| 메서드 | `_enrich_ratios(ratios, market, trd_dd=None)` | `krx.py:346-354` | private(async) |
| 메서드 | `scrape()` | `krx.py:360-376` | 공개(async, 서버 시절) |

클래스 속성(`krx.py:76-80`): `source = "krx"`, `base_url = "http://data.krx.co.kr"`(코드에서 쓰지 않음 — URL 은 상수로 하드코딩),
`min_delay = 1.0`, `max_delay = 3.0`, `timeout = 30.0`. `max_retries = 3` 은 base 기본값.

### 1.3 호출자와 피호출자

- **피호출자**: `BaseScraper.fetch_post`(→ `_request`, `base.py:92-116`), `httpx.HTTPStatusError`, `csv.reader`, `io.StringIO`,
  `datetime.now`, `base.parse_float`·`parse_int`, `models.schemas.InvestmentRatio`·`Market`·`SectorOverview`.
- **호출자(레포 안)**: 라이브러리 코드에서는 없다. `__init__.py:26` 이 export 하고, 테스트(`tests/test_scrapers.py`)만 부른다.
  `examples/screening.py` 는 네이버로 옮겨졌다(CHANGELOG "바뀐 동작").
- **호출자(레포 밖)**: quant-airflow 는 쓰지 않는다(CLAUDE.md 의 소비자 API 목록 기준).
- **문서**: `docs/krx-blocked.md`(차단 추적), `ARCHITECTURE.md:24,96-97,159,171`.

## 2. 함수·메서드별 상세

### 2.1 상수 — `krx.py:21-28`, `:39-42`

- URL 세 개 모두 **평문 `http://`** 다. 중간자가 CSV 를 바꿀 수 있다(K-6). `follow_redirects=True`(`base.py:79`)라 서버가 https 로 리다이렉트하면 따라간다.
- `_BLOCKED_HINT.format(why=...)` 결과 예: `"KRX 정보데이터시스템이 자동 수집을 막아 데이터를 주지 않습니다(OTP 응답 LOGOUT). 종목별 PER·PBR·시가총액은 NaverScraper 를 쓰세요. https://github.com/.../docs/krx-blocked.md"`.
  테스트가 `match="NaverScraper"` 로 이 안내를 고정한다.
- `MARKET_CODE` 에 `Market.KONEX` 가 없다 → 세 `fetch_*` 가 WARNING 후 빈 값(K-10).
- 28줄 `)` 와 30줄 `class` 사이 빈 줄이 하나뿐이다(PEP 8 은 둘). CI 가 통과하므로 ruff 가 잡지 않는 것으로 보인다(추정: E30x 가 ruff 에서 preview 규칙, K-12).

### 2.2 `KrxBlockedError(RuntimeError)` — `krx.py:30-36`

본문 없는 예외. `RuntimeError` 하위라 `except RuntimeError` 로도 잡힌다. 발생 지점: `krx.py:96-98`(OTP 401/403), `:102`(OTP `LOGOUT`),
`:117-119`(다운로드 401/403). `from e` 로 원래 `HTTPStatusError` 를 `__cause__` 에 남긴다(LOGOUT 은 원인 없음).

### 2.3 `_recent_business_day() -> str` — `krx.py:45-53`

| 줄 | 동작 |
|---|---|
| 47 | `today = datetime.now()` — **시스템 로컬 시간대, naive** |
| 48-52 | 토요일 −1일, 일요일 −2일 |
| 53 | `"%Y%m%d"` |

- 공휴일(설·추석·선거일 등)을 모른다 → 그날 CSV 가 비어 `[]`/`{}` + WARNING.
- 평일 장중·장 마감 전에도 오늘 날짜를 돌려준다 → 자료가 없거나 장중 값(추정).
- UTC 컨테이너(Airflow Docker 등)에서는 KST 00:00~09:00 사이에 날짜가 하루 이르다(K-2). 예: KST 월 08:00 = UTC 일 23:00 → 금요일.
- 테스트 없음(시간 의존).

### 2.4 `_decode_csv(content: bytes) -> str` — `krx.py:56-63`

| 줄 | 동작 |
|---|---|
| 58-62 | `utf-8-sig` → `utf-8` → `cp949` → `euc-kr` 순서로 디코드, 성공하면 반환 |
| 63 | 모두 실패 → `utf-8` `errors="replace"` |

- `utf-8-sig` 는 BOM 이 없어도 UTF-8 을 그대로 받으므로 2순위 `utf-8` 은 절대 성공하지 않는다(1순위가 실패한 바이트는 2순위도 실패). `euc-kr` 은 `cp949` 의 부분집합이라 4순위도 죽은 가지다.
  `LookupError` 도 코덱 이름이 고정이라 일어나지 않는다(K-7, Nit).
- 바이트가 HTML(차단 페이지)이어도 정상 디코드된다 — 내용 검사 없음(K-1).
- 예외 없음.

### 2.5 `_parse_csv_rows(text: str) -> tuple[list[str], list[list[str]]]` — `krx.py:66-72`

| 줄 | 동작 |
|---|---|
| 68 | `csv.reader(io.StringIO(text.strip()))` |
| 69 | 전부 리스트로 |
| 70-71 | 행이 2개 미만(빈 본문, 헤더만) → `([], [])` |
| 72 | `(rows[0], rows[1:])` |

- 헤더만 있는 CSV 도 헤더를 버리고 `([], [])` 로 만든다 — "자료 없음"과 "형식 이상"을 가를 수 없다.
- `csv.Error`(따옴표 깨짐 등)는 잡지 않는다 — docstring "Returns empty lists on failure" 와 다르다(K-8).
- 빈 줄은 `csv.reader` 가 `[]` 행으로 내놓는다 → 뒤의 `row[col[...]]` 에서 `IndexError` → 행 건너뜀.

### 2.6 `KrxScraper._get_otp(self, params: dict) -> str` — `krx.py:86-105`

| 줄 | 동작 |
|---|---|
| 88-93 | `fetch_post(OTP_URL, data=params, headers={"Referer": REFERER})` — form-urlencoded 본문 |
| 94-98 | `HTTPStatusError` 이고 401·403 → `KrxBlockedError("... OTP 발급 401|403 ...") from e` |
| 99 | 그 밖 상태 오류(5xx·404·429 …) → 그대로 재발생 |
| 100 | `otp = resp.text.strip()` |
| 101-102 | `otp == "LOGOUT"` → `KrxBlockedError("... OTP 응답 LOGOUT ...")` |
| 103-104 | 비었거나 500자 초과 → `ValueError(f"Unexpected OTP response (len={len(otp)})")` |
| 105 | `otp` |

- 헤더: 클라이언트 기본 `User-Agent` + `Referer`. 쿠키·세션 준비 단계 없음.
- `RequestError`(연결 실패·타임아웃)는 base 가 3회 시도 후 그대로 올린다(KrxBlockedError 아님).
- 500자 이하의 엉뚱한 본문(짧은 HTML 오류 페이지, `"Error"`, 소문자 `"logout"`)은 정상 OTP 로 통과해 다운로드 단계로 간다(K-1).
- 403 은 H3 이후 재시도하지 않으므로 이 예외까지 쓰로틀 1회(1~3초) + RTT 만 걸린다.

### 2.7 `KrxScraper._download_csv(self, otp: str) -> str` — `krx.py:107-121`

| 줄 | 동작 |
|---|---|
| 109-114 | `fetch_post(DOWNLOAD_URL, data={"code": otp}, headers={"Referer": REFERER})` |
| 115-120 | 401·403 → `KrxBlockedError("... CSV 다운로드 401|403 ...") from e`; 그 밖 상태 오류 재발생 |
| 121 | `_decode_csv(resp.content)` |

- 200 응답의 `Content-Type`·본문 모양을 확인하지 않는다. 차단 방식이 "200 + HTML/빈 본문"으로 바뀌면 그대로 파서로 간다(K-1).

### 2.8 `KrxScraper._fetch_stat_csv(self, url_code: str, extra_params: dict) -> tuple[list[str], list[list[str]]]` — `krx.py:123-136`

| 줄 | 동작 |
|---|---|
| 127-133 | `params = {"locale": "ko_KR", "csvxls_isNo": "false", "name": "fileDown", "url": url_code, **extra_params}` — `extra_params` 가 같은 키를 덮어쓸 수 있다 |
| 134 | `otp = await self._get_otp(params)` |
| 135 | `text = await self._download_csv(otp)` |
| 136 | `_parse_csv_rows(text)` |

- 요청 2회(POST 두 번), 각 쓰로틀 1~3초 → 최소 2~6초 + 2×RTT.
- 예외: `_get_otp`·`_download_csv` 의 모든 예외, `csv.Error` 를 그대로 전파.

### 2.9 `KrxScraper.fetch_investment_ratios(self, market: Market, trd_dd: str | None = None) -> list[InvestmentRatio]` — `krx.py:142-191`

| 줄 | 동작 |
|---|---|
| 146 | `date = trd_dd or _recent_business_day()` — `trd_dd` 형식 검증 없음 |
| 147-150 | `MARKET_CODE.get(market)` 가 `None`(KONEX, `"KOSPI"` 대문자 문자열 등) → WARNING, `[]` |
| 152-155 | `_fetch_stat_csv("dbms/MDC/STAT/standard/MDCSTAT03501", {"mktId", "trdDd", "share": "1", "money": "1"})` |
| 156-158 | 행 없음 → WARNING `"No ratio data"`, `[]` |
| 160 | `col = {헤더: 인덱스}` (같은 이름 헤더가 둘이면 마지막 것) |
| 163-183 | 행마다 `InvestmentRatio(ticker=종목코드.strip(), name=종목명.strip(), market=market, price/eps/per/bps/pbr/dividend_yield = parse_float(해당 열) if 열 있음 else None)` |
| 184-185 | `KeyError`(필수 헤더 `종목코드`·`종목명` 없음)·`IndexError`(짧은 행) → DEBUG 로그 후 건너뜀 |
| 187-190 | INFO `"Fetched %d investment ratios for %s (%s)"` — **`market.value`** |
| 191 | `results` |

- 반환 경우: 정상 리스트 / `[]`(미지원 시장, 행 없음, 모든 행 형식 이상) / 예외(`KrxBlockedError`, `HTTPStatusError`(401·403 외), `RequestError`, `ValueError`(OTP), `csv.Error`, `AttributeError`(아래)).
- `market` 을 `"kospi"` 같은 평문 문자열로 주면 `Market` 이 `StrEnum` 이라 `MARKET_CODE.get("kospi")` 는 `"STK"` 를 찾고(같은 해시·같음 비교 — Python 열거형 의미론에 따른 판단, 실행 확인은 안 함)
  다운로드·파싱까지 끝난 뒤 189줄 `market.value` 에서 `AttributeError` 가 난다(K-4).
- `market_cap` 은 여기서 채우지 않는다(`scrape` 의 `_enrich_ratios` 만 채움).
- 필수 헤더가 없으면 행마다 DEBUG 만 남기고 `[]` 를 돌려준다 — 차단 페이지가 200 으로 오면 조용한 빈 결과(K-1).
- `pydantic.ValidationError` 는 잡지 않는다(모든 숫자 필드가 `float | None` 이라 실제로는 일어나지 않음).

### 2.10 `KrxScraper.fetch_market_cap(self, market: Market, trd_dd: str | None = None) -> dict[str, float]` — `krx.py:197-239`

| 줄 | 동작 |
|---|---|
| 201-205 | 날짜 기본값, 미지원 시장 → WARNING, `{}` |
| 207-210 | `MDCSTAT01501`(전종목 시세), 같은 파라미터 |
| 211-213 | 행 없음 → WARNING, `{}` |
| 215-222 | `시가총액` 또는 `시가총액(원)` 열을 찾고 없으면 WARNING(헤더 목록 포함), `{}` |
| 224-233 | 행마다 `ticker=종목코드.strip()`, `raw=parse_float(시가총액)`; `raw` 가 있으면 `raw / 1_0000_0000`(= 1e8, 원 → 억원). `KeyError`·`IndexError` → 로그 없이 건너뜀 |
| 235-238 | INFO(`market.value`) |
| 239 | `mapping` |

- `1_0000_0000` 은 네 자리 묶음 표기일 뿐 값은 100,000,000 이다(정확).
- `종목코드` 열 존재는 확인하지 않는다 → 없으면 모든 행이 `KeyError` 로 조용히 빠지고 `{}`.
- `money: "1"` 이 원 단위 요청이라는 가정(추정, KRX 화면 파라미터).

### 2.11 `KrxScraper.fetch_listed_shares(self, market: Market, trd_dd: str | None = None) -> dict[str, int]` — `krx.py:245-296`

| 줄 | 동작 |
|---|---|
| 263-267 | 날짜 기본값, 미지원 시장 → WARNING, `{}` |
| 269-272 | `MDCSTAT01501` — `fetch_market_cap` 과 **같은 CSV 를 다시 받는다** |
| 273-275 | 행 없음 → WARNING, `{}` |
| 277-280 | `상장주식수`·`종목코드` 둘 다 있어야 함, 아니면 WARNING, `{}` |
| 282-290 | `parse_int(상장주식수)`(버림), `None` 이 아니면 매핑. `KeyError`·`IndexError` 건너뜀 |
| 292-295 | INFO(`market.value`) |
| 296 | `mapping` |

- docstring(`:248-261`)이 차단 상태와 예전 오해 문장을 설명한다. 내용은 코드와 맞는다(알려진 두 차단에서 `KrxBlockedError`).
- 헤더 검사가 있어 차단 페이지는 WARNING + `{}` 로 끝난다 — 예외는 아니다(K-1).

### 2.12 `KrxScraper.fetch_sectors(self, trd_dd: str | None = None) -> list[SectorOverview]` — `krx.py:302-340`

| 줄 | 동작 |
|---|---|
| 306 | 날짜 기본값 |
| 308-311 | `MDCSTAT03901`, `{"indTpCd": "1", "trdDd": date}` — 시장 인자 없음, 코드 `1` 하나(docstring "KSE 업종별 시세" — 유가증권시장 업종으로 추정) |
| 312-314 | 행 없음 → WARNING, `[]` |
| 319-325 | 행마다 `업종명` 열이 없으면 `continue`(행마다 같은 검사), 이름이 비면 `continue` |
| 326-335 | `SectorOverview(sector=업종명, total_market_cap=parse_float(시가총액) if 열 있음 else None)` |
| 336-337 | `KeyError`·`IndexError` → DEBUG 후 건너뜀 |
| 339-340 | INFO, `results` |

- `total_market_cap` 은 **원** 단위 그대로다. `InvestmentRatio.market_cap`(억원)과 단위가 다르다(AUDIT L17, K-3).
- `company_count`(기본 0)·`avg_per`·`avg_pbr`·`avg_dividend_yield` 는 채우지 않는다(AUDIT L12).
- `업종명` 헤더가 없으면 모든 행을 조용히 건너뛰어 `[]`(K-1).

### 2.13 `KrxScraper._enrich_ratios(self, ratios, market, trd_dd=None) -> list[InvestmentRatio]` — `krx.py:346-354`

`fetch_market_cap(market, trd_dd)` 결과에서 `ticker` 가 있는 비율 객체의 `market_cap` 을 **제자리 변경**한다(pydantic v2 기본 설정이라 대입 검증 없음).
같은 리스트를 돌려준다. `ratios` 가 비어도 시가총액 CSV 를 받는다(요청 2회 낭비, Nit). `fetch_market_cap` 의 예외는 그대로 전파.

### 2.14 `KrxScraper.scrape(self) -> dict` — `krx.py:360-376`

| 줄 | 동작 |
|---|---|
| 362 | `trd_dd = _recent_business_day()` 한 번 |
| 365-368 | KOSPI, KOSDAQ 차례로 `fetch_investment_ratios` → `_enrich_ratios` → 누적 |
| 370 | `fetch_sectors(trd_dd)` |
| 372-375 | INFO 요약 |
| 376 | `{"ratios": list[InvestmentRatio], "sectors": list[SectorOverview]}` — 모델 객체 그대로 |

- 정상이면 MDCSTAT 다운로드 5번 = POST 10회, 쓰로틀만 10~30초.
- 중간에 예외(예: KOSDAQ 단계 `KrxBlockedError`)가 나면 이미 받은 KOSPI 결과도 버린다.
- 지금은 첫 요청 묶음에서 `KrxBlockedError` 로 끝난다(약 2~6초). 레포 안 호출 없음(AUDIT L9).

## 3. 데이터 흐름 명세

### 3.1 공통 2단계 다운로드

```
fetch_*(market, trd_dd)
  ├ date   = trd_dd or _recent_business_day()           (로컬 시각, 주말만 보정)
  ├ mktId  = MARKET_CODE[market]                        (KOSPI→STK, KOSDAQ→KSQ; 없으면 빈 값)
  └ _fetch_stat_csv(url_code, extra)
      ├ POST OTP_URL       form{locale=ko_KR, csvxls_isNo=false, name=fileDown, url=<MDCSTAT 경로>, mktId, trdDd, share=1, money=1}
      │                    헤더 User-Agent(base), Referer=REFERER
      │   ├ 401/403            → KrxBlockedError("OTP 발급 4xx")
      │   ├ 본문 "LOGOUT"      → KrxBlockedError("OTP 응답 LOGOUT")      ← 2026-08 차단
      │   ├ 빈 본문/500자 초과 → ValueError
      │   └ otp 문자열
      ├ POST DOWNLOAD_URL  form{code=otp}, Referer
      │   ├ 401/403            → KrxBlockedError("CSV 다운로드 4xx")     ← 2026-12 차단(Akamai)
      │   └ bytes → _decode_csv (utf-8-sig | cp949 | replace)
      └ _parse_csv_rows → (headers, rows)  (2행 미만이면 ([], []))
```

### 3.2 엔드포인트별 파라미터

| 메서드 | `url`(MDCSTAT) | 추가 파라미터 |
|---|---|---|
| `fetch_investment_ratios` | `dbms/MDC/STAT/standard/MDCSTAT03501` | `mktId`, `trdDd`, `share=1`, `money=1` |
| `fetch_market_cap` | `dbms/MDC/STAT/standard/MDCSTAT01501` | 같음 |
| `fetch_listed_shares` | `dbms/MDC/STAT/standard/MDCSTAT01501` | 같음 |
| `fetch_sectors` | `dbms/MDC/STAT/standard/MDCSTAT03901` | `indTpCd=1`, `trdDd` |

### 3.3 필드별 출처

`InvestmentRatio` (`fetch_investment_ratios`, MDCSTAT03501):

| 모델 필드 | CSV 열 | 변환 | 비고 |
|---|---|---|---|
| `ticker` | `종목코드` | `.strip()` | 필수(없으면 행 건너뜀) |
| `name` | `종목명` | `.strip()` | 필수 |
| `market` | — | 인자 `market` | |
| `price` | `종가` | `parse_float` | 열 없으면 `None` |
| `eps` | `EPS` | `parse_float` | |
| `per` | `PER` | `parse_float` | |
| `bps` | `BPS` | `parse_float` | |
| `pbr` | `PBR` | `parse_float` | |
| `dividend_yield` | `배당수익률` | `parse_float` | % |
| `market_cap` | (MDCSTAT01501 `시가총액`/`시가총액(원)`) | `parse_float / 1e8` | `scrape` 의 `_enrich_ratios` 에서만, 억원 |
| `volume`·`high_52w`·`low_52w`·`foreign_ratio`·`psr` 등 | — | 항상 `None` | |

`fetch_market_cap` → `dict[str, float]`: 키 `종목코드.strip()`, 값 `parse_float(시가총액 | 시가총액(원)) / 100_000_000`(억원).

`fetch_listed_shares` → `dict[str, int]`: 키 `종목코드.strip()`, 값 `parse_int(상장주식수)`.
테스트 CSV 헤더(`tests/test_scrapers.py:418-425`): `종목코드, 종목명, 시장구분, 소속부, 종가, 대비, 등락률, 시가, 고가, 저가, 거래량, 거래대금, 시가총액, 상장주식수`.

`SectorOverview` (`fetch_sectors`, MDCSTAT03901):

| 모델 필드 | CSV 열 | 변환 | 비고 |
|---|---|---|---|
| `sector` | `업종명` | `.strip()`, 빈 값이면 행 건너뜀 | 필수 |
| `total_market_cap` | `시가총액` | `parse_float` | **원** 단위(L17) |
| `company_count` | — | 기본 0 | L12 |
| `avg_per`·`avg_pbr`·`avg_dividend_yield` | — | `None` | L12 |

## 4. 오류 처리 매트릭스

| 실패 종류 ＼ 메서드 | `_get_otp` | `_download_csv` | `fetch_investment_ratios` | `fetch_market_cap` | `fetch_listed_shares` | `fetch_sectors` | `scrape` |
|---|---|---|---|---|---|---|---|
| OTP 401/403 | `KrxBlockedError` | — | `KrxBlockedError` | 같음 | 같음 | 같음 | 같음(앞선 결과 버림) |
| OTP 본문 `LOGOUT` | `KrxBlockedError` | — | `KrxBlockedError` | 같음 | 같음 | 같음 | 같음 |
| OTP 빈 본문·500자 초과 | `ValueError` | — | `ValueError` | 같음 | 같음 | 같음 | 같음 |
| OTP 500자 이하 엉뚱한 본문 | 통과(오인) | 다운로드 진행 | 다운로드 결과에 따름 | | | | |
| 다운로드 401/403 | — | `KrxBlockedError` | `KrxBlockedError` | 같음 | 같음 | 같음 | 같음 |
| 5xx·429·408 지속 | `HTTPStatusError`(3회 후) | 같음 | `HTTPStatusError` | 같음 | 같음 | 같음 | 같음 |
| 그 밖 4xx(404 등) | `HTTPStatusError`(1회) | 같음 | 같음 | 같음 | 같음 | 같음 | 같음 |
| 연결 실패·타임아웃 | `RequestError`(3회 후, 최대 약 100초) | 같음 | 같음 | 같음 | 같음 | 같음 | 같음 |
| 다운로드 200 + 빈 본문 | — | `""` | `[]` + WARNING | `{}` + WARNING | `{}` + WARNING | `[]` + WARNING | 빈 결과 |
| 다운로드 200 + HTML(가상의 새 차단) | — | HTML 문자열 | **`[]`, 행마다 DEBUG 만** | `{}` + WARNING(열 없음) | `{}` + WARNING | **`[]`, 로그 없음** | 빈 결과 |
| 따옴표 깨진 CSV | — | — | `csv.Error` | 같음 | 같음 | 같음 | 같음 |
| 짧은 행 / 숫자 아닌 값 | — | — | 행 건너뜀 / 필드 `None` | 행 건너뜀 / 값 없음 | 같음 | 같음 | |
| 미지원 시장(KONEX) | — | — | `[]` + WARNING | `{}` + WARNING | `{}` + WARNING | 해당 없음 | 해당 없음 |
| `market` 평문 문자열 `"kospi"` | — | — | 성공 후 `AttributeError` | 같음 | 같음 | 해당 없음 | 해당 없음 |
| 공휴일·자료 미게시일 | — | — | `[]` + WARNING | `{}` | `{}` | `[]` | 빈 결과 |

## 5. 발견 사항

| # | 심각도 | 위치 | 내용 | 근거(코드) | 제안 | AUDIT |
|---|---|---|---|---|---|---|
| K-1 | Medium | `krx.py:100-105`, `:121`, `:156-185`, `:316-337` | 알려진 두 차단(LOGOUT, 401/403)만 예외가 된다. 차단이 "200 + HTML/빈 본문" 이나 짧은 엉뚱한 OTP 로 바뀌면 `fetch_investment_ratios`·`fetch_sectors` 는 행마다 DEBUG 만 남기거나 아무 로그 없이 `[]` 를, 나머지 둘은 WARNING + `{}` 를 돌려준다. CLAUDE.md 가 "차단 모습이 또 바뀌면 빈 결과로 새지 않는지 먼저 본다"고 경고하는 바로 그 경로다 | `if not otp or len(otp) > 500`, `return _decode_csv(resp.content)`, `except (KeyError, IndexError) as e: logger.debug(...)`, `if "업종명" not in col: continue` | 아래 diff 1: 본문이 HTML 이면 차단, 필수 헤더가 없으면 차단으로 올린다 | 신규(krx-blocked.md 연장) |
| K-2 | Low | `krx.py:45-53` | 기본 날짜가 시스템 로컬 시각(naive)이고 공휴일·자료 게시 전 시각을 모른다. UTC 컨테이너에서 KST 오전에는 하루 이른 날짜, 공휴일에는 빈 결과 | `today = datetime.now()` | `datetime.now(ZoneInfo("Asia/Seoul"))`, 빈 결과면 직전 영업일로 1~3회 물러나는 옵션 | 신규 |
| K-3 | Low | `krx.py:329-333` | `SectorOverview.total_market_cap` 이 원 단위라 `InvestmentRatio.market_cap`(억원)과 다르다 | `_parse_float(row[col["시가총액"]])` | `/ 1e8` 로 억원 통일(차단 중이라 영향 작음) | L17 |
| K-4 | Low | `krx.py:147,189`, `:202,237`, `:264,294` | `market` 에 평문 문자열(`"kospi"`)을 주면 `StrEnum` 덕에 `MARKET_CODE` 조회는 통과하고, 다운로드·파싱이 끝난 뒤 로그 줄 `market.value` 에서 `AttributeError` 가 난다(파이썬 열거형 의미론에 따른 판단, 실행 확인 안 함). 대문자 `"KOSPI"` 는 조용히 빈 값 | `len(results), market.value, date` | 메서드 첫 줄에서 `market = Market(market)`(잘못된 값은 `ValueError`) | 신규 |
| K-5 | Low | `docs/krx-blocked.md`("2026-12" 절) | 문서가 "재시도는 그대로라 예외까지 약 15초 걸린다"고 적지만 H3 이후 403 은 재시도하지 않아 약 2~6초(쓰로틀 2회)다 | `base.py:51` `not (400 <= code < 500) or code in RETRYABLE_4XX`, `krx.py:115-119` | 문서 문장 수정 | H3 후속 |
| K-6 | Low | `krx.py:21-23`, `:77` | 평문 `http://` 로 요청한다. `base_url` 속성은 쓰이지 않는다 | `OTP_URL = "http://data.krx.co.kr/..."` | `https://` 로 바꾸고(KRX 지원 여부 추정 — 확인 필요) 상수를 `base_url` 에서 만든다 | 신규 |
| K-7 | Nit | `krx.py:58-63` | `utf-8`(2순위)·`euc-kr`(4순위)·`LookupError` 처리가 죽은 가지다 | `for encoding in ("utf-8-sig", "utf-8", "cp949", "euc-kr")` | `("utf-8-sig", "cp949")` 로 줄인다 | 신규 |
| K-8 | Nit | `krx.py:66-72` | docstring 은 "실패 시 빈 리스트"지만 `csv.Error` 를 잡지 않고, 헤더만 있는 CSV 의 헤더를 버린다 | `if len(rows) < 2: return [], []` | docstring 을 "2행 미만이면 빈 리스트, csv.Error 는 전파"로 | 신규 |
| K-9 | Low | `krx.py:346-376` | 서버 시절 `scrape`·`_enrich_ratios`. 중간 예외 때 앞선 시장 결과를 버리고, 비율이 비어도 시가총액 CSV 를 받는다 | `ratios = await self._enrich_ratios(...)` | L9 대로 예고 후 삭제(레포·소비자 사용처 없음) | L9 |
| K-10 | Nit | `krx.py:39-42` | KONEX 가 없어 세 메서드가 WARNING + 빈 값으로 끝난다(오류 아님) | `MARKET_CODE = {KOSPI, KOSDAQ}` | `Market.KONEX: "KNX"` 추가(KRX 코드값은 추정) 또는 `ValueError` | 신규 |
| K-11 | Nit | `krx.py:302-311` | `fetch_sectors` 가 `indTpCd="1"` 하나만 받아 KOSDAQ 업종이 없다(유가증권시장 업종으로 추정) | `{"indTpCd": "1", "trdDd": date}` | `market` 인자 추가 또는 docstring 에 "유가증권 업종만" 명시 | 신규 |
| K-12 | Nit | `krx.py:28-30` | 클래스 앞 빈 줄 1개(PEP 8 은 2개) | 28줄 `)`, 29줄 빈 줄, 30줄 `class` | 빈 줄 추가(`ruff format` 은 따로 커밋 — CLAUDE.md) | 신규 |
| K-13 | Nit | `krx.py:184-185` vs `:232-233`, `:289-290` | 형식 이상 행 처리 로그가 메서드마다 다르다(DEBUG / 무로그) | `logger.debug(...)` vs `continue` | 건너뛴 행 수를 INFO 요약에 포함 | 신규 |
| K-14 | Nit | `krx.py:269-272` | `fetch_market_cap` 과 `fetch_listed_shares` 가 같은 MDCSTAT01501 을 따로 받는다 | 같은 `url_code`·파라미터 | 한 번 받아 둘 다 만드는 내부 헬퍼 | 신규 |

diff 1 (K-1):

```diff
--- a/src/krx_fundamentals_client/scrapers/krx.py
+++ b/src/krx_fundamentals_client/scrapers/krx.py
@@ async def _get_otp(self, params: dict) -> str:
         otp = resp.text.strip()
         if otp == "LOGOUT":
             raise KrxBlockedError(_BLOCKED_HINT.format(why="OTP 응답 LOGOUT"))
+        if otp.startswith("<"):
+            raise KrxBlockedError(_BLOCKED_HINT.format(why="OTP 대신 HTML"))
@@ async def _download_csv(self, otp: str) -> str:
-        return _decode_csv(resp.content)
+        text = _decode_csv(resp.content)
+        if text.lstrip().startswith("<"):
+            raise KrxBlockedError(_BLOCKED_HINT.format(why="CSV 대신 HTML"))
+        return text
@@ async def _fetch_stat_csv(
-        self, url_code: str, extra_params: dict,
+        self, url_code: str, extra_params: dict, required: tuple[str, ...] = (),
     ) -> tuple[list[str], list[list[str]]]:
@@
-        return _parse_csv_rows(text)
+        headers, rows = _parse_csv_rows(text)
+        if rows and not set(required) <= set(headers):
+            raise KrxBlockedError(_BLOCKED_HINT.format(why=f"CSV 헤더에 {required} 없음"))
+        return headers, rows
```

호출부는 `required=("종목코드", "종목명")`(비율), `("종목코드",)`(시총·주식수), `("업종명",)`(업종)을 넘긴다. 빈 본문(`rows == []`)은
"자료 없는 날"과 구별할 수 없으므로 지금처럼 WARNING + 빈 값으로 둔다.

## 6. 테스트 커버리지

| 대상 | 덮는 테스트 | 덮이지 않는 경로 |
|---|---|---|
| 상수·클래스 속성 | `tests/test_scrapers.py::test_krx_scraper_init`(`source`·`base_url`·`timeout`·`min_delay`) | `max_delay` |
| `KrxBlockedError`·`_BLOCKED_HINT` | `test_krx_blocked_raises`(4 메서드 × `logout`·`download_403`·`otp_403` = 12개, `match="NaverScraper"`), `KrxBlockedError` top-level import | `from e` 원인 연결, 401 |
| `_recent_business_day` | 없음 | 주말 보정, 시간대 |
| `_decode_csv` | 없음 — 테스트는 `_download_csv` 를 문자열 목으로 바꾸거나 403 으로 끝낸다 | 모든 분기(cp949 포함) |
| `_parse_csv_rows` | 간접: `test_krx_fetch_listed_shares_parses_shares`, `test_krx_fetch_listed_shares_empty_on_no_rows`(`""` → `([], [])`) | 헤더만, `csv.Error` |
| `_get_otp` | 간접: `test_krx_blocked_raises`(`fetch_post` 목 — `logout`, `otp_403`; `download_403` 모드에서 정상 OTP 경로) | 빈 본문/500자 초과 `ValueError`, 401·403 외 상태 재발생, base `_request` 와의 실제 결합(목이 `fetch_post` 를 통째로 바꿈) |
| `_download_csv` | 간접: `test_krx_blocked_raises[download_403]` | 성공 경로 디코드 |
| `_fetch_stat_csv` | 간접: 위 테스트들 | 파라미터 내용 검증 |
| `fetch_investment_ratios` | `test_krx_blocked_raises[ratios-*]` | **파싱 경로 전체**(필드 매핑, 형식 이상 행, 미지원 시장) |
| `fetch_market_cap` | `test_krx_blocked_raises[market_cap-*]` | **파싱 경로 전체**(억원 환산, `시가총액(원)` 열, 열 없음) |
| `fetch_listed_shares` | `test_krx_fetch_listed_shares_parses_shares`, `test_krx_fetch_listed_shares_empty_on_no_rows`, `test_krx_blocked_raises[listed_shares-*]` | 열 없음 WARNING, 미지원 시장, 비숫자 값 |
| `fetch_sectors` | `test_krx_blocked_raises[sectors-*]` | 파싱 경로 전체 |
| `_enrich_ratios` | 없음 | 전부 |
| `scrape` | 없음 | 전부 |

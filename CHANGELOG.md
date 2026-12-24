# Changelog

## 다음 버전

### 추가
- `Shareholder.stock_kind`: DART 는 주식 종류마다 행을 따로 주므로 같은 주주의 보통주와 우선주를 구분할 수 있게 했습니다.
- `DartScraper.fetch_dividends(..., on_status=...)`: 다른 메서드처럼 실패 status 를 받습니다.

- 타입 정보(`py.typed`)를 함께 배포합니다. 사용자 코드에서 mypy 가 이 라이브러리의 타입을 읽습니다.
- Python 3.14 를 CI 에서 시험합니다.

### 바뀐 동작
- 선택 설치 `[pandas]` 의 최저 버전이 2.2.2 입니다(그 아래는 numpy 2 와 함께 import 되지 않습니다).
- DART 재무제표: 연결과 개별 중 한 벌만 씁니다. 연결에 없는 계정을 개별 값으로 채우지 않고 `None` 으로 둡니다. 연결 행에 값이 하나도 없으면 개별을 씁니다.
- `get_financials`·`get_dividends`: DART 요청이 실패해 빠진 해를 `UserWarning` 으로 알립니다. CLI `--financials` 는 "찾지 못했습니다" 대신 실패한 연도를 알리고 종료 코드 1 을 냅니다.
- `fetch_shares_outstanding`: 공시 없음(013)이거나 보통주 행을 정하지 못했을 때만 다음 보고서로 넘어갑니다. 점검(800)·오류(900) 등에서 3분기 값을 그해 값으로 돌려주지 않습니다.
- DART 재무제표: 한 필드로 가는 계정이 둘이면(`매출액`·`영업수익`) 마지막 행이 아니라 값이 있는 첫 행을 씁니다.

### 고침
- `FinancialStatement.currency` 가 외화 공시에서도 늘 `"KRW"` 이던 것을 DART 행의 통화로 채웁니다. CLI `--financials` 는 외화 금액을 원화 조·억으로 찍지 않습니다.
- DART 순이익 계정 `분기순이익(손실)`·`반기순이익(손실)` 을 읽습니다.
- `Executive.role`·`tenure` 가 늘 비던 것을 고쳤습니다(DART 응답 키 `chrg_job`·`hffc_pd`). `is_registered` 는 `사내이사`·`사외이사`·`감사` 처럼 직책으로 적은 등기임원도 참입니다.
- `fetch()` 를 직접 부르다 HTTP 오류가 나면 예외 문구(트레이스백)에 DART API 키가 찍히던 것을 `crtfc_key=***` 로 가립니다. `httpx` 로거가 INFO 로 찍는 요청 URL 도 가립니다.
- DART corpCode 다운로드가 오류를 XML 로 줄 때도 status 를 읽습니다. 한도 소진(020)은 `DartQuotaExceededError` 로 올라옵니다.
- corpCode 다운로드가 취소되거나 한도로 끝난 뒤 5분 동안 모든 종목이 `None` 이던 것을 고쳤습니다. 다운로드가 실패해 종목을 못 찾은 조회는 그 까닭을 `on_status` 로 알립니다.
- `fetch_financials_batch`: corp_code 가 없는 종목(ETF 등)과 중복 종목이 100종목 호출의 자리를 차지하지 않습니다. 4,000종목 중 2,700종목만 매핑되면 40회 대신 27회 부릅니다.
- `NaverScraper.fetch_batch(concurrency=...)`: 이미 차례를 기다리던 요청도 `Retry-After` 를 따릅니다.
- `load_corp_codes()` 를 동시에 불러도 첫 다운로드가 성공하면 다시 받지 않습니다. 조회가 실패한 뒤 `api_key` 를 바꾸면 5분을 기다리지 않습니다. 한도가 끝난 키로 여러 조회를 동시에 돌리면 조회마다 다시 묻지 않고 바로 `DartQuotaExceededError` 를 냅니다.
- `close()` 하는 동안 다른 태스크가 연 연결이 닫히지 않고 남던 것을 고쳤습니다.
- `rank_stocks` 에 없는 지표 문자열(`"PER"` 등)을 주면 시가총액 순으로 정렬하지 않고 `ValueError` 를 냅니다.
- 같은 스크레이퍼를 두 번째 `asyncio.run` 에서 쓰면 조용히 `None` 이 나오던 것을, 연결을 새로 열어 고쳤습니다.
- 배치 메서드에 종목 목록 대신 문자열 하나를 주면 글자마다 조회하지 않고 `TypeError` 를 냅니다. DART 조회에 종목명이나 숫자를 주면 경고 로그를 남깁니다.
- `DartKeyError` 문구에 DART status 를 적어 틀린 키와 네트워크 문제를 구분합니다. `get_financials` 는 틀린 `report_type` 을 요청 전에 `ValueError` 로 알립니다.
- CLI: 표 아래에 조회 시각을 적고, 1~3월에 작년 재무제표가 없으면 아직 제출 전일 수 있다고 알립니다.
- 최대주주 합계 행과 배당 항목명에 줄바꿈·전각 공백이 섞여도 알아봅니다.
- DART 응답의 `list` 나 기업개황 항목이 `null` 이어도 예외가 나지 않습니다.
- `years="2022"` 를 2년·0년으로 조회하지 않고 `TypeError` 를 냅니다. 숫자로 준 종목코드도 `TypeError` 로 알립니다.
- 문서: 반기·3분기 손익이 3개월 값이라는 점과 `SharesOutstanding.stlm_dt` 의 실제 형식(YYYY-MM-DD)을 적었습니다.

## 0.3.0 — 2026-12-07

첫 PyPI 배포입니다. 0.2.0 은 준비만 하고 배포하지 않아 그 내용도 여기 담았습니다.

### 추가
- `NaverScraper.fetch_batch(tickers, concurrency=...)`: 여러 종목을 함께 진행합니다. 배치가 보내는 요청의 시작 간격은 `min_delay` 이상으로 유지돼 겹치는 것은 응답 대기뿐이고, 결과는 입력 순서를 따릅니다. 기본 1은 지금처럼 순차입니다. 호출자가 한 인스턴스를 직접 `gather` 로 나눠 쓰는 경우는 지금처럼 요청마다 따로 쉽니다 (#42).
- 429·503 응답에 초 단위 `Retry-After` 가 오면 고정 백오프 대신 그 시간(최대 60초)을 기다렸다 다시 보냅니다. `fetch_batch` 안이면 같은 배치의 다른 요청도 그만큼 미룹니다 (#42).
- 모든 스크레이퍼를 `async with DartScraper(api_key=...) as dart:` 처럼 쓸 수 있습니다. 블록을 나가면(예외가 나도) 연결을 닫습니다 (#44).
- `get_financials` 가 여러 종목을 받습니다(`get_financials(["삼성전자", "000660"], 2023, api_key=...)`). 종목 목록(corpCode)은 한 번만 받고 연도마다 배치 호출 한 번으로 받습니다. CLI `--financials` 도 같은 경로라 3종목×5년이 DART 호출 15회에서 5회로 줄었습니다 (#40).
- 동기 헬퍼 `get_ratios`·`get_financials`·`get_dividends`: `await`·`asyncio` 없이 종목명이나 코드로 받습니다. Jupyter·Colab 처럼 이벤트 루프가 이미 도는 곳에서도 동작합니다. 종목을 정하지 못하면 `StockNotFoundError`, DART 키가 비었거나 틀리면 빈 결과 대신 `DartKeyError`.
- `NaverConsensusScraper`를 `krx_fundamentals_client`에서 바로 import 합니다(기존 경로도 그대로).
- `to_dataframe`: 모델(또는 리스트)을 pandas DataFrame 으로 바꿉니다. 선택 설치 `pip install "krx-fundamentals-client[pandas]"`.
- [Colab 노트북](examples/quickstart.ipynb)과 README 빠른 시작을 터미널·노트북·async 앱 세 갈래로 나눴습니다.
- CLI `--csv`(표 대신 CSV)와 `--financials N`(DART 재무제표 최근 N개 사업연도의 매출·영업이익·순이익·부채비율, 환경변수 `DART_API_KEY` 필요). 애매한 종목명은 아무거나 고르지 않고 후보를 보여 줍니다.
- `HttpConfig`: 스크레이퍼마다 요청 지연·타임아웃·재시도를 한 번에 넘깁니다(`DartScraper(api_key=..., http=HttpConfig(0.5, 1.5))`, `NaverScraper(http=...)`). 범위를 벗어난 값은 만들 때 `ValueError`, 지금 적용값은 `scraper.http_config`. 기본값은 바뀌지 않았고 `naver.min_delay = 0.1` 처럼 속성을 직접 바꾸는 방법도 그대로입니다. 소스별 기본값·URL·DART 캐시 주기는 `krx_fundamentals_client.config` 한곳에 모았습니다.
- 이름 있는 결과 튜플 `SearchHit`(`NaverScraper.search` 원소), `ConsensusSnapshot`(`fetch_consensus`), `EpsEstimate`(`fetch_estimate`): `hit.code`·`snap.target_price_mean`·`est.fwd_eps` 처럼 이름으로 읽습니다. 튜플이라 예전처럼 풀어 쓰거나 `(None, None, None)` 과 비교하는 코드도 그대로 동작합니다.
- `krx-fundamentals` CLI: API 키 없이 종목명이나 6자리 코드로 투자지표(현재가·시가총액·PER·PBR·EPS·BPS·배당수익률·외국인소진율·52주 위치)를 나란히 비교합니다. `--sort per|pbr|dividend|cap`, `--json`.
- `NaverScraper.search(name)`: 종목명으로 `(종목코드, 종목명, Market)` 목록을 찾습니다.

### 바뀐 동작
- 쓰지 않던 필수 의존성 `beautifulsoup4`·`lxml` 을 뺐습니다. 이제 `httpx`·`pydantic` 둘만 설치됩니다 (#37).
- `KrxScraper`: KRX 가 막으면(2026-08 `LOGOUT` OTP, 2026-12 CSV 다운로드 403, OTP·다운로드 단계의 401/403) 빈 결과나 `httpx.HTTPStatusError` 대신 `KrxBlockedError`를 냅니다. `examples/screening.py`는 네이버(`get_ratios`)로 바꿨습니다.

### 폐기 예고
- 서버 시절에 쓰던 `DartScraper.scrape()`·`NaverScraper.scrape()`·`NaverConsensusScraper.scrape()`·`KrxScraper.scrape()`, `BaseScraper.make_id()`, `DartScraper.get_corp_map()` 은 `DeprecationWarning` 을 내고 다음 릴리스에서 사라집니다. 레포 안과 알려진 사용처에서 부르는 곳이 없습니다.

### 고침
- `parse_float`·`parse_int` 가 `"nan"`·`"inf"` 를 숫자로 받지 않습니다(`parse_int("nan")` 이 `ValueError` 로 죽던 것) (#43).
- 종목코드 판정은 숫자로 시작하는 6자리만 코드로 봅니다. `"SAMSNG"` 같은 영문 6자와 끝 개행이 붙은 코드는 이름 검색으로 갑니다 (#43).
- CLI: 1억 미만 손실이 `-0억` 대신 `0억` 으로 찍힙니다 (#43).
- DART: 점검 페이지 같은 JSON 아닌 응답이나 재시도 뒤의 요청 실패가 더는 "공시 없음"과 같은 `None` 으로 숨지 않습니다. `on_status` 로 `transport`·`invalid_json` 을 받고, 배치는 그 청크만 건너뜁니다. 발행주식수는 요청이 실패하면 다른 보고서 값으로 넘어가지 않습니다 (#35).
- DART 일한도가 중간에 떨어져도 받은 결과를 버리지 않습니다. `DartQuotaExceededError.partial` 에 배치·연도별 결과가 남고, CLI `--financials` 는 받은 종목을 출력한 뒤 종료 코드 1 (#36).
- 최대주주 목록에서 합계 행("계")을 뺍니다 (#38).
- DART API 키가 로그에 남지 않습니다. 요청 실패 로그에 URL(쿼리의 `crtfc_key`)과 트레이스백 대신 `HTTP 500`·`ConnectError` 같은 요약만 적습니다.
- DART `corp_code` 매핑: 다운로드가 실패해도 종목마다 다시 받지 않고 5분 뒤에 다시 시도합니다. 24시간이 지나면 실제로 갱신하고, 동시에 불려도 한 번만 받습니다.
- 재시도: 408·429 를 뺀 4xx(401·403·404 등)는 다시 보내지 않고, 마지막 시도 뒤에 기다리지 않습니다(잘못된 코드 하나에 약 17초 걸리던 것). `max_retries` 가 1 미만이면 `ValueError`.
- CLI: 출력 인코딩이 막대 글자(█░)를 못 쓰는 경우(Windows cp949 리다이렉트) `UnicodeEncodeError` 대신 ASCII 막대로 출력합니다.
- CLI: 음수 금액(영업손실 등)을 `-1조 2,345억`으로 씁니다.
- CLI: 종목명 일치 판정에서 대소문자를 무시합니다(`sk하이닉스`).
- DART `corp_code` 목록(수십 MB XML)을 스레드에서 한 원소씩 읽습니다. 받는 동안 이벤트 루프가 멈추지 않고 메모리도 덜 씁니다 (#39).
- CLI: 영어 Windows 에서 리다이렉트·파이프(cp1252)하면 한글에서 `UnicodeEncodeError` 로 죽던 것을 고쳤습니다. 한글을 못 쓰는 stdout·stderr 는 UTF-8 로 바꿉니다 (#41).
- `screen_stocks(market=...)`가 대소문자·`Market` enum을 받습니다. 지원하지 않는 시장은 `ValueError`, 시장 필터를 쓰면 시장 정보가 없는 종목은 뺍니다 (#17, @sogav21).
- DART 발행주식수: 보통주 라벨 표기 변형과 "의결권이 있는 주식" 표기를 받고, 애매하면 값을 버립니다.
- DART 배당·네이버 투자지표가 `None`으로만 오던 문제.

## 0.1.0

FastAPI 서버를 걷어내고 클라이언트 라이브러리로 바꾼 첫 버전입니다 (PyPI 미배포).

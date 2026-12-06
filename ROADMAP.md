# 로드맵

2026-12-07 기준입니다. 항목 ID(M1, L7 등)는 정적 감사 [AUDIT_MASTER.md](AUDIT_MASTER.md)의 번호이고, 이미 들어간 변경은 [CHANGELOG.md](CHANGELOG.md)에 있습니다.

## 지금 상태

DART 경로(기업개황·재무제표·100종목 배치 재무제표·발행주식수·배당·최대주주·임원)와 네이버 경로(종목별 투자지표·종목 검색·컨센서스)는 동작합니다. 그 위에 동기 헬퍼(`get_ratios`·`get_financials`·`get_dividends`), `to_dataframe`, CLI(`--csv`·`--financials`)가 main 에 들어가 있습니다. KRX 정보데이터시스템 경로(`KrxScraper`)는 2026-08 에는 로그인 요구로, 2026-12 에는 Akamai 403 으로 막혀 `KrxBlockedError`를 냅니다. 그래서 전 종목 일괄 지표·섹터는 지금 받을 수 없습니다([docs/krx-blocked.md](docs/krx-blocked.md)). PyPI 에는 아직 올라가지 않아(배포 태그 없음) git 에서 설치합니다. 감사 High 3건(로그의 API 키, corpCode 재다운로드 폭주, 4xx 재시도)은 PR #33 에서 고쳤습니다.

**진행 중**

- 파일별 코드 리뷰와 데이터 흐름 명세(`docs/code_reviews/`)
- `src/` 전체에 Google 스타일 docstring·타입 힌트, 서버 시절 `scrape()`·`make_id`·`get_corp_map` 에 `DeprecationWarning`
- CI 타입 검사(mypy)·pre-commit 설정·배포 액션 SHA 고정 (M5 의 일부)
- HTTP 설정·매직 넘버를 타입 있는 설정 객체로 모으고, tuple·dict 반환 구조를 명시 스키마로 바꾸는 리팩터링

## 우선순위별 남은 개선

### 높음 — 첫 PyPI 릴리스 전에

**1. DART 견고성: M1·M2·M3·M4** (이슈: [#35](https://github.com/younghwan91/krx-fundamentals-client/issues/35), [#36](https://github.com/younghwan91/krx-fundamentals-client/issues/36), [#38](https://github.com/younghwan91/krx-fundamentals-client/issues/38))
- 효과: DART 점검 페이지(HTML) 한 번에 배치 전체가 예외로 끝나고, 전송 실패가 "공시 없음"과 같은 `None` 이 되며, 일한도가 중간에 떨어지면 이미 받은 수천 건을 버립니다. 최대주주 합계 행이 지분율을 이중으로 셉니다. 고치면 실패 원인을 `on_status` 로 받고, 한도 소진 때도 받은 만큼은 남습니다.
- 파일: `src/krx_fundamentals_client/scrapers/dart.py`, `easy.py`, `cli.py`

**2. 쓰지 않는 의존성 정리: M11·L4** (이슈: [#37](https://github.com/younghwan91/krx-fundamentals-client/issues/37))
- 효과: 모든 설치(quant-airflow 이미지 포함)가 아무도 import 하지 않는 `beautifulsoup4`·`lxml` 을 받습니다. 첫 배포 전에 빼면 설치가 가벼워지고 README 의 의존성 설명도 맞게 됩니다. `.gitignore` 에는 `.env.*` 등 실수로 커밋될 수 있는 항목이 빠져 있습니다.
- 파일: `pyproject.toml`, `uv.lock`, `README.md`, `README.en.md`, `.gitignore`

**3. 배포 공급망 마무리: M5 나머지**
- 효과: PyPI 토큰을 발급받는 잡이 변경 가능한 도구를 받으면 오염된 패키지가 올라갈 수 있습니다. 진행 중인 작업이 CI 권한과 액션 SHA 를 고정하고, 남는 것은 `publish.yml` 의 `pip install build twine` 버전 고정, `commit-identity.yml` 의 `actions/checkout@v7` SHA 고정, 저장소 설정의 `release` environment 필수 리뷰어와 `v*` 태그 보호 규칙입니다. 저장소 설정은 관리자가 합니다.
- 파일: `.github/workflows/publish.yml`, `.github/workflows/commit-identity.yml`

### 보통

**4. DART 호출 비용 줄이기: M7·M8·M10** (이슈: [#39](https://github.com/younghwan91/krx-fundamentals-client/issues/39), [#40](https://github.com/younghwan91/krx-fundamentals-client/issues/40))
- 효과: corpCode XML(수십 MB) 파싱이 이벤트 루프를 1초 안팎 멈추고, 동기 헬퍼는 호출마다 ZIP 을 다시 받으며, CLI `--financials` 는 종목×연도마다 단건 호출로 할당량을 씁니다(3종목×5년 = 15회 → 배치면 5회).
- 파일: `scrapers/dart.py`, `easy.py`, `cli.py`

**5. 네이버 수집 속도와 서버 대기 존중: M9·L5** (이슈: [#42](https://github.com/younghwan91/krx-fundamentals-client/issues/42))
- 효과: `NaverScraper.fetch_batch` 는 완전히 순차라 21종목에 약 30초 걸립니다. 기본값은 그대로 두고 opt-in 동시성을 더하되 속도 제한은 유지합니다. 429 의 `Retry-After` 도 따릅니다.
- 파일: `scrapers/naver.py`, `scrapers/base.py`

**6. Windows CLI 인코딩: M6** (이슈: [#41](https://github.com/younghwan91/krx-fundamentals-client/issues/41))
- 효과: 영어 Windows(cp1252)에서 출력을 파일로 돌리면 한글 라벨·안내·`--json` 에서 `UnicodeEncodeError` 로 죽습니다. 지금은 막대 글자만 대체합니다.
- 파일: `cli.py`

### 낮음

**7. 입력·표시 엣지 케이스: L7·L15·L18** (이슈: [#43](https://github.com/younghwan91/krx-fundamentals-client/issues/43))
- 효과: `parse_int("nan")` 이 예외를 내고, `"SAMSNG"`·`"005930\n"` 이 검색 없이 종목코드로 들어가며, 1억 미만 손실이 `-0억` 으로 찍힙니다. 테스트가 `xfail` 로 이미 고정돼 있어 처음 기여하기 좋습니다.
- 파일: `scrapers/base.py`, `easy.py`, `cli.py`

**8. 스크레이퍼 수명 관리: L2·L3** (이슈: [#44](https://github.com/younghwan91/krx-fundamentals-client/issues/44))
- 효과: `async with DartScraper(...) as dart:` 로 쓰지 못해 호출자마다 `try/finally: await close()` 를 씁니다. 한 인스턴스를 여러 이벤트 루프에서 쓰면 실패한다는 점도 문서에 없습니다.
- 파일: `scrapers/base.py`, `README.md`

**9. 동기 헬퍼 다듬기: L1·L14**
- 효과: 노트북에서 Ctrl-C 를 눌러도 진행 중인 조회가 끝날 때까지 기다립니다. 종목명 해석이 `cli.resolve` 와 `easy.resolve_ticker` 두 벌이라 규칙이 어긋날 수 있습니다.
- 파일: `easy.py`, `cli.py`

**10. 조용한 빈 결과를 알리기: L8·L11·L12·L13**
- 효과: 네이버 실패 경고에 원인이 없어 일시 오류와 "종목 없음"을 가르지 못합니다. `rank_stocks(RankingMetric.REVENUE)` 는 말없이 시가총액으로 정렬하고, 네이버 데이터에서 `roe_min` 필터와 `sector` 필터는 늘 0건입니다. 늘 비는 모델 필드(`InvestmentRatio.roe`, `Company.sector` 등)를 문서와 경고로 드러냅니다. 공개 스키마라 필드는 지우지 않습니다.
- 파일: `scrapers/naver.py`, `screening.py`, `models/schemas.py`

**11. 서버 시절 API 삭제: L9·L10**
- 효과: 아무도 부르지 않는 `scrape()`(DART 는 한 번에 약 2만 회 호출)와 `make_id`·`get_corp_map` 을 지워 공개 표면을 줄입니다. 경고는 진행 중인 작업이 넣고, 삭제는 아래 릴리스 계획대로 한 릴리스 뒤에 합니다.
- 파일: `scrapers/base.py`, `dart.py`, `naver.py`, `krx.py`

**12. 데이터 정확성 실응답 확인: L17**
- 효과: `FinancialStatement.currency` 가 DART 행의 통화와 상관없이 늘 `"KRW"` 이고, 분기 보고서 `*_yoy` 의 비교 기간과 `SectorOverview.total_market_cap` 단위가 실응답으로 확인되지 않았습니다. 실 DART 호출이 필요해 관리자 확인 뒤 표본 응답을 픽스처로 남기고 고칩니다.
- 파일: `scrapers/dart.py`, `scrapers/krx.py`, `models/schemas.py`

**제외한 항목**

- **L6** (`max_retries = 0` → `TypeError`): 이미 고쳤습니다. `_request` 가 1 미만이면 `ValueError` 를 냅니다(`scrapers/base.py:170-171`).
- **L16** (빈 `src/krx_fundamentals_api/`): git 이 추적하지 않는 로컬 디렉터리라 저장소에서 고칠 것이 없습니다. 로컬에서 지우면 됩니다.

## 아키텍처 확장 방향

라이브러리는 서버가 아닙니다. FastAPI·캐시·스케줄러는 다시 넣지 않고, 상태와 저장은 호출자가 맡으며, 라이브러리는 환경변수를 읽지 않습니다. 아래 방향은 모두 이 선을 지킵니다.

**DART 요청 경로를 한 곳으로.** `DartScraper` 의 일곱 조회 메서드가 "요청 → JSON → status 판정 → 파싱"을 각자 되풀이합니다(`dart.py` 572~985행). M1·M2 가 일곱 군데를 똑같이 고쳐야 하는 이유가 이것입니다. `_get_json(endpoint, params, context, on_status)` 하나로 모으면 실패 분류가 한 곳에서 정해지고, 엔드포인트 하나를 더하는 일이 파서 하나를 쓰는 일로 줄어듭니다. 같은 데이터를 주는 두 번째 공급자가 실제로 생기기 전에는 소스 공통 인터페이스(Provider 프로토콜)까지 만들지 않습니다. 소스마다 응답 판정 방식이 달라(DART status 코드, 네이버 HTTP, KRX OTP) 미리 만든 추상은 맞지 않을 가능성이 큽니다.

**실패를 값으로 돌려주기.** 지금은 "공시 없음·전송 실패·매핑 없음·한도 소진"이 모두 `None` 이고, 호출자는 `on_status` 문자열을 모아 다시 추론합니다(quant-airflow 가 그렇게 합니다). 1단계는 `DartQuotaExceededError.partial` 로 받은 만큼 돌려주는 것(M3, 추가만 함)입니다. 2단계는 종목별 결과와 사유(`no_filing`·`transport`·`not_mapped`·`quota`)를 함께 담는 배치 결과 모델을 **새 메서드**로 더하는 것입니다. 기존 `fetch_financials_batch` 의 반환형과 `on_status` 는 소비자 호환을 위해 그대로 둡니다.

**opt-in 동시성과 공유 속도 제한기.** 지금 속도 제한은 요청마다 무작위로 잠드는 `_throttle` 이라, 같은 인스턴스로 `asyncio.gather` 를 쓰면 모든 요청이 함께 잠들었다 함께 나갑니다. 인스턴스가 가진 속도 제한기(최소 간격 또는 토큰 버킷)로 바꾸고, 호출자가 원하면 같은 제한기를 여러 인스턴스에 넘겨 나눠 쓰게 합니다. 동시성 기본값은 1이라 지금 동작은 바뀌지 않습니다. 제한기는 프로세스 메모리에만 있고, 여러 프로세스 간 조율은 호출자 몫입니다.

**설정은 인자로.** 진행 중인 설정 객체 리팩터링을 생성자 인자로 이어, 타임아웃·재시도·속도 제한을 `DartScraper(api_key=..., http=...)` 처럼 넘기게 합니다. 기본값만으로 지금과 똑같이 동작해야 하고, 환경변수는 CLI 와 `examples/` 만 읽습니다.

**KRX 대안.** 로그인 우회나 봇 차단 회피는 하지 않습니다. 전 종목 목록은 DART corpCode 매핑에 이미 상장 종목코드가 모두 들어 있어 KRX 없이 만들 수 있습니다. 다만 시장 구분까지 붙이려면 종목마다 기업개황을 불러야 해 호출 비용을 따져 봐야 합니다. 시가총액·상장주식수는 네이버(종목별)와 DART 발행주식수로 일부 대체됩니다. 공공데이터포털의 금융위원회 주식시세 API 같은 공식 공개 API 는 검토 대상이며 아직 실측하지 않았습니다. 대체 경로가 생기면 `KrxScraper` 자체를 폐기 예고합니다.

**공개 API 계약을 테스트로 고정.** quant-airflow 가 쓰는 `DartScraper`·`DartQuotaExceededError`·`FinancialStatement`·`ReportType`·`SharesOutstanding`·`NaverConsensusScraper` 의 시그니처와 모델 필드를 `inspect.signature`·`model_fields` 로 비교하는 테스트를 두면, 바꿀 때 테스트가 먼저 알려 주고 의도한 변경만 남습니다. `__all__` 을 공개 범위로 삼습니다.

## 릴리스 계획

**다음 릴리스 — 첫 PyPI 배포 (0.3.0 제안)**

- 담는 것: CHANGELOG "다음 버전"(동기 헬퍼, `to_dataframe`, CLI 확장, `KrxBlockedError`, High 3건 수정, 서버 시절 API 폐기 예고), 진행 중인 docstring·타입 힌트·mypy CI·설정 리팩터링(공개 API 를 바꾸지 않는 범위), 높음 1~3.
- 버전: 0.2.0 은 준비만 하고 배포하지 않았습니다(태그 없음). 그런데 CHANGELOG 0.2.0 절은 "첫 PyPI 배포"라고 적고 있습니다. 0.2.0 과 "다음 버전"을 0.3.0 하나로 합치고 그 문장을 고치기를 제안합니다. 태그는 `pyproject.toml` 버전과 같아야 `publish.yml` 을 통과합니다.
- 관리자 몫: pypi.org 에 Trusted Publisher 등록(workflow `publish.yml`, environment `release`), `release` environment 필수 리뷰어, 태그 푸시.

**그다음 릴리스 (0.4.0)**

- 폐기 예고한 `scrape()`(세 스크레이퍼와 `BaseScraper` 추상 메서드)·`make_id`·`get_corp_map` 을 지웁니다(11). 예고한 바로 다음 릴리스입니다.
- 보통 4~6, 공유 속도 제한기.

**이후**

- 낮음 7~10·12, 배치 결과 모델, KRX 대안 검토.

**버전 정책.** 1.0 전까지 minor 는 깨지는 변경을 담을 수 있지만 반드시 한 릴리스 앞서 `DeprecationWarning` 으로 예고하고, patch 는 고침만 담습니다. quant-airflow 는 `@main` 을 설치하므로 main 에 머지한 것이 다음 이미지에 바로 들어갑니다. 위 여섯 이름을 건드리는 PR 은 quant-airflow 쪽을 확인한 뒤 머지합니다. PyPI 배포 뒤에는 quant-airflow 도 버전을 고정해 받기를 권합니다.

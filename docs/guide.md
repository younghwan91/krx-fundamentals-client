# 사용 가이드

처음이라면 [README](../README.md)부터 보세요. · [English](guide.en.md)

<!-- toc -->
- [빠른 시작 상세](#빠른-시작-상세)
- [사용 예](#사용-예)
- [더 쓰기](#더-쓰기)
- [설정](#설정)
- [프로젝트 구조](#프로젝트-구조)
- [구조](#구조)
- [개발 환경](#개발-환경)
<!-- /toc -->

## 빠른 시작 상세

### 터미널에서

설치 없이 `uvx`로 바로 실행하거나 `pip install krx-fundamentals-client` 뒤 `krx-fundamentals`를 부릅니다. 종목명이나 6자리 코드를 넣으면 됩니다.

```bash
uvx krx-fundamentals-client 삼성전자 SK하이닉스 현대차 KB금융
```

```text
                     삼성전자       SK하이닉스           현대차           KB금융
                       005930           000660           005380           105560
────────────────────────────────────────────────────────────────────────────────
시장                    KOSPI            KOSPI            KOSPI            KOSPI
현재가              171,500원      1,055,000원        259,500원        145,500원
시가총액      1,002조 6,368억    745조 6,730억     52조 7,996억     51조 6,071억
PER                    5.39배           4.03배           9.07배           8.69배
PBR                    1.85배           2.43배           0.58배           0.84배
EPS                  31,809원        261,625원         28,621원         16,744원
BPS                  92,903원        433,826원        443,872원        172,316원
배당수익률              0.97%            0.28%            3.85%            3.00%
외국인소진율           45.84%           49.25%           23.88%           78.10%
52주 위치     ███░░░░░░░  26%  ██░░░░░░░░  21%  ░░░░░░░░░░   3%  ███░░░░░░░  34%

출처: 네이버 증권 · 투자 판단의 근거가 아닌 참고용 수치입니다.
```

<sub>2026-11-27 실제 출력입니다. <code>--sort per</code>(또는 <code>pbr</code>·<code>dividend</code>·<code>cap</code>)로 열 순서를 바꾸고, <code>--csv</code>·<code>--json</code>으로 표 대신 CSV·JSON을 출력합니다. DART 키가 있으면 <code>--financials 5</code>로 최근 5개년 재무제표를 봅니다. <a href="https://docs.astral.sh/uv/">uv</a>가 없다면 <code>pip install krx-fundamentals-client</code> 후 <code>krx-fundamentals 삼성전자</code>로 실행합니다.</sub>

재무제표 조회나 CSV 저장은 다음과 같이 실행합니다.

```bash
krx-fundamentals 삼성전자 SK하이닉스 --csv > ratios.csv   # CSV로 저장
export DART_API_KEY=...                                 # DART 키
krx-fundamentals 삼성전자 셀트리온 --financials 3
```

```text
삼성전자 (005930)
연도         매출액      영업이익        순이익  부채비율
──────────────────────────────────────────────────────────
2023  258조 9,355억   6조 5,670억  15조 4,871억    25.36%
2024  300조 8,709억  32조 7,260억  34조 4,514억    27.93%
2025  333조 6,059억  43조 6,011억  45조 2,068억    29.94%
...
```

### 노트북·스크립트에서

`await` 없이 부르는 함수가 있습니다. Jupyter·Colab처럼 이벤트 루프가 이미 도는 곳에서도 그대로 동작합니다.

```python
from krx_fundamentals_client import get_financials, get_ratios, to_dataframe

ratios = to_dataframe(get_ratios(["삼성전자", "현대차", "KB금융"]))       # 키 불필요
fs = to_dataframe(get_financials("삼성전자", range(2021, 2026), api_key="..."))  # 공시 없는 해는 빠짐
print(ratios[["name", "price", "per", "pbr", "dividend_yield"]])
```

종목명이 여러 종목에 걸리면(예: `"삼성"`) 아무거나 고르지 않고 후보와 함께 `StockNotFoundError`를, DART 키가 비었거나 틀리면 빈 결과 대신 `DartKeyError`를 냅니다. 여러 종목의 재무제표는 `get_financials(["삼성전자", "000660"], ...)`처럼 한 번에 넘깁니다. 종목 목록을 한 번만 받고 연도마다 DART 호출 한 번으로 끝납니다. 배당 이력은 `get_dividends`입니다. [Colab 노트북](../examples/quickstart.ipynb)에 실행 결과가 저장돼 있습니다.

### async 앱에서

스크레이퍼를 직접 쓰면 연결을 재사용하고 배치 조회(`fetch_financials_batch`, 최대 100종목/호출)를 쓸 수 있습니다. 삼성전자(`005930`) 8개년 재무제표를 조회합니다.

```python
import asyncio
from krx_fundamentals_client import DartScraper

async def main():
    async with DartScraper(api_key="...") as dart:   # 블록을 나가면 연결을 닫는다
        company = await dart.fetch_company("005930")
        print(company.name, company.ceo)
        for year in range(2018, 2026):
            fs = await dart.fetch_financials("005930", year)   # 사업보고서, 연결 우선(없으면 개별)
            if fs:
                print(year, f"매출 {fs.revenue:,.0f}", f"영업이익 {fs.operating_income:,.0f}")

asyncio.run(main())
```

실행하면 기업명·대표자명과 함께 연도별 매출·영업이익을 출력합니다. 다른 예제는 [`examples/`](../examples/)에 있습니다.

## 사용 예

아래 코드는 모두 실제로 실행했고, 출력도 그때 받은 값입니다(2026-11-26, 스크리닝 예제는 2026-12-06). DART 예제는 환경변수 `DART_API_KEY`에 키를 넣고 실행합니다.

<details open>
<summary><b>여러 종목 재무제표를 한 번에 받아 부채비율 계산하기</b> (DART <code>fnlttMultiAcnt</code>, 최대 100종목/호출)</summary>

```python
import asyncio, os
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key=os.environ["DART_API_KEY"])
    try:
        fs_by_ticker = await dart.fetch_financials_batch(["005930", "000660", "035420"], year=2025)
        for ticker, fs in fs_by_ticker.items():
            if fs and fs.total_equity:
                debt_ratio = fs.total_liabilities / fs.total_equity * 100
                print(ticker, f"부채비율 {debt_ratio:.1f}%", f"매출 YoY {fs.revenue_yoy:+.1f}%")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
005930 부채비율 29.9% 매출 YoY +10.9%
000660 부채비율 45.9% 매출 YoY +46.8%
035420 부채비율 41.9% 매출 YoY +12.1%
```

</details>

<details>
<summary><b>PBR·배당수익률로 거르고 PER 낮은 순으로 정렬하기</b> (네이버, 키 불필요)</summary>

`screen_stocks`의 `market`에는 `Market` enum 또는 대소문자 구분 없는 문자열(예: `"KOSPI"`)을 사용할 수 있으며, 지원하지 않는 값은 `ValueError`를 일으키고 시장 필터를 지정하면 시장 정보가 없는 종목은 제외됩니다.

```python
from krx_fundamentals_client import RankingMetric, get_ratios, rank_stocks, screen_stocks

ratios = get_ratios(["005930", "000660", "035420", "005380", "105560", "055550"])
cheap = screen_stocks(ratios, pbr_max=1.0, dividend_yield_min=3.0)
print("PBR 1 이하·배당수익률 3% 이상:", [r.name for r in cheap])
for r in rank_stocks(ratios, RankingMetric.PER, ascending=True)[:3]:
    print(r.name, r.per)
```

```text
PBR 1 이하·배당수익률 3% 이상: ['현대차', 'KB금융', '신한지주']
SK하이닉스 4.85
삼성전자 6.0
신한지주 7.56
```

</details>

<details>
<summary><b>배당 이력 보기</b> (DART <code>alotMatter</code>)</summary>

```python
import asyncio, os
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key=os.environ["DART_API_KEY"])
    try:
        for year in (2023, 2024, 2025):
            d = await dart.fetch_dividends("005930", year)
            if d:
                print(year, f"주당배당금 {d.dividend_per_share:,.0f}원", f"배당성향 {d.payout_ratio}%")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
2023 주당배당금 1,444원 배당성향 67.8%
2024 주당배당금 1,446원 배당성향 29.2%
2025 주당배당금 1,668원 배당성향 25.1%
```

</details>

<details>
<summary><b>애널리스트 컨센서스와 추정 EPS 받기</b> (네이버, 키 불필요)</summary>

```python
import asyncio
from krx_fundamentals_client import NaverConsensusScraper

async def main():
    naver = NaverConsensusScraper()
    try:
        target, opinion, as_of = await naver.fetch_consensus("005930")
        fwd_eps, prev_eps, est_year = await naver.fetch_estimate("005930")
        print(f"목표주가 평균 {target:,.0f}원 · 투자의견 {opinion} ({as_of})")
        print(f"{est_year} 추정 EPS {fwd_eps:,.0f} / 직전 실적 EPS {prev_eps:,.0f}")
    finally:
        await naver.close()

asyncio.run(main())
```

```text
목표주가 평균 458,182원 · 투자의견 4.0 (2026-11-24)
2026 추정 EPS 45,515 / 직전 실적 EPS 6,564
```

</details>

<details>
<summary><b>발행주식수를 기준일·공시일과 함께 받기</b> (백테스트에서 미래 정보가 섞이지 않게)</summary>

```python
import asyncio, os
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key=os.environ["DART_API_KEY"])
    try:
        s = await dart.fetch_shares_outstanding("005930", 2025)
        print(f"{s.shares_outstanding:,}주 · 기준일 {s.stlm_dt} · 공시일 {s.knowledge_date}")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
5,919,637,922주 · 기준일 2025-12-31 · 공시일 20260310
```

</details>

OpenDART를 직접 부를 때, pykrx·FinanceDataReader를 쓸 때와 무엇이 다른지는 [comparison.md](comparison.md)에 실측과 함께 정리했습니다.

## 더 쓰기

여러 종목의 재무제표를 한 번에 (DART `fnlttMultiAcnt`, 최대 100종목/호출):

```python
financials = await dart.fetch_financials_batch(["005930", "000660", "035420"], year=2025)
for ticker, fs in financials.items():
    if fs is not None:
        print(ticker, fs.revenue, fs.net_income)
```

키 여러 개를 순환할 때는 `DartQuotaExceededError`를 잡아 다음 키로 넘어갑니다:

```python
from krx_fundamentals_client import DartQuotaExceededError, DartScraper

async def fetch_with_rotation(tickers, keys):
    for key in keys:
        scraper = DartScraper(api_key=key)
        try:
            return [await scraper.fetch_company(t) for t in tickers]
        except DartQuotaExceededError:
            continue
        finally:
            await scraper.close()
    raise RuntimeError("모든 키가 일한도를 소진했습니다")
```

스크리닝·랭킹 — `NaverScraper`가 채운 PER·PBR로 그 자리에서 거르고 정렬합니다(KRX 벌크 경로는 막혀 있으니 종목을 넘겨 모읍니다):

```python
from krx_fundamentals_client import NaverScraper, RankingMetric, rank_stocks, screen_stocks

naver = NaverScraper()
try:
    ratios = await naver.fetch_batch(["005930", "000660", "035420", "005380"])
    value_stocks = screen_stocks(ratios, per_max=15.0, pbr_max=1.2)
    top_by_pbr = rank_stocks(ratios, RankingMetric.PBR)
finally:
    await naver.close()
```

`fetch_batch`는 한 종목씩 순서대로 받습니다(종목당 요청 2개, 요청마다 0.3~1.0초 쉽니다). 종목이 많으면
`fetch_batch(tickers, concurrency=4)`처럼 동시에 진행할 종목 수를 올립니다. 요청 시작 간격은 그대로라
겹치는 것은 응답 대기뿐이고, 결과는 입력 순서를 따릅니다. 429·503에 `Retry-After`(초)가 오면 그만큼
(최대 60초) 기다렸다 다시 보냅니다.

## 설정

라이브러리는 환경변수를 읽지 않습니다. 키와 요청 속도는 코드에서 직접 넘기거나 바꿉니다.

| 항목 | 기본값 | 설명 |
|---|---|---|
| `DartScraper(api_key=...)` | (필수) | [opendart.fss.or.kr](https://opendart.fss.or.kr)에서 무료로 받는 키입니다. `get_financials`·`get_dividends`는 `api_key=` 인자로 받습니다. |
| `http=HttpConfig(...)` | 소스별 기본값 | 아래 네 값을 한 번에 넘깁니다. 예: `DartScraper(api_key=..., http=HttpConfig(0.5, 1.5, timeout=20.0))`. 그 인스턴스에만 적용되고, 범위를 벗어난 값은 만들 때 `ValueError`가 납니다. 지금 적용값은 `scraper.http_config`로 봅니다. |
| `min_delay` / `max_delay` (초) | DART·네이버 `0.3` / `1.0`, KRX `1.0` / `3.0` | 요청마다 이 범위에서 무작위로 쉽니다. 인스턴스에서 바꿀 수 있습니다(예: `naver.min_delay = 0.1`). |
| `timeout` (초) | DART·네이버 `15.0`, KRX `30.0` | 요청 하나의 제한 시간입니다. |
| `max_retries` | `3` | 5xx·408·429 응답이나 연결 실패 시 시도 횟수입니다. 시도 사이에 약 2초, 4초를 기다립니다. 그 밖의 4xx는 다시 보내지 않습니다. |
| `[pandas]` extra | 설치 안 함 | `to_dataframe`을 쓸 때만 필요합니다: `pip install "krx-fundamentals-client[pandas]"` |

CLI(`krx-fundamentals`) 옵션은 다음과 같습니다.

| 옵션 | 설명 |
|---|---|
| `종목 ...` | 종목명이나 6자리 코드를 하나 이상 넣습니다. |
| `--json` / `--csv` | 표 대신 JSON·CSV로 출력합니다. 둘은 같이 쓸 수 없습니다. `market_cap`은 억원, `price`와 재무제표 금액은 원(외화 공시는 `currency`의 통화)입니다. |
| `--sort per\|pbr\|dividend\|cap` | 열 순서를 정합니다. `per`·`pbr`은 낮은 순, `dividend`·`cap`은 높은 순입니다. |
| `--financials N` | 투자지표 대신 DART 재무제표 최근 N개 사업연도(1~10)를 보여 줍니다. 환경변수 `DART_API_KEY`가 필요하고 `--sort`와는 같이 쓸 수 없습니다. |

## 프로젝트 구조

```text
src/krx_fundamentals_client/
├── __init__.py          # 공개 API
├── easy.py              # get_ratios·get_financials·get_dividends, 종목명 해석
├── cli.py               # krx-fundamentals 명령
├── frame.py             # to_dataframe
├── screening.py         # screen_stocks·rank_stocks
├── models/schemas.py    # Pydantic 모델과 Market·ReportType·RankingMetric
└── scrapers/
    ├── base.py          # 공통 httpx 클라이언트, 요청 간격, 재시도
    ├── dart.py          # DartScraper, DartQuotaExceededError
    ├── naver.py         # NaverScraper, NaverConsensusScraper
    └── krx.py           # KrxScraper, KrxBlockedError (현재 차단)
tests/                   # pytest. 실제 네트워크 요청은 conftest.py가 막습니다
examples/                # Colab 노트북과 예제 스크립트
docs/                    # 가이드·비교·구조·KRX 차단 기록
```

## 구조

```mermaid
flowchart LR
    Caller["호출자 코드"]

    subgraph Client["krx_fundamentals_client"]
        Dart["DartScraper\n(dart.py)"]
        Krx["KrxScraper\n(krx.py)"]
        Naver["NaverScraper\n(naver.py)"]
        Screen["screen_stocks / rank_stocks\n(screening.py, 순수 함수)"]
        Models["Pydantic 모델\n(models/schemas.py)"]
    end

    Dart -->|"corp_code 캐시(24h)"| DartAPI["DART OpenAPI\n기업개황·재무제표·배당·대주주·임원·발행주식수"]
    Krx -->|"OTP 2단계 다운로드"| KrxSite["KRX 정보데이터시스템\nPER·PBR·시가총액·섹터\n(⛔ 현재 로그인 차단)"]
    Naver --> NaverSite["네이버 금융 모바일 API\n시세·PER·PBR·EPS·BPS·배당수익률·시가총액"]

    Caller --> Dart
    Caller --> Krx
    Caller --> Naver
    Caller --> Screen

    Krx -->|"list[InvestmentRatio]"| Screen
    Naver -->|"list[InvestmentRatio]"| Screen
    Screen -->|"필터링/정렬 결과"| Caller

    Dart --> Models
    Krx --> Models
    Naver --> Models
    Models --> Caller
```

DART 상세 조회는 모두 `corp_code`가 필요합니다. 첫 호출에서 전체 매핑을 한 번 내려받아 인스턴스에 24시간 캐시하므로, 여러 종목을 볼 때는 스크레이퍼 인스턴스를 재사용합니다.

## 개발 환경

[uv](https://docs.astral.sh/uv/)로 개발 의존성을 설치하고 테스트와 린트를 돌립니다. 자세한 규칙은 [CONTRIBUTING.md](../CONTRIBUTING.md)에 있습니다.

```bash
uv sync --extra dev
uv run pytest -q                     # 테스트 (HTTP는 pytest-httpx 목)
uv run ruff check src tests          # 린트
```

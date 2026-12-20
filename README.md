<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/brand/wordmark-dark.svg">
  <img alt="krx-fundamentals-client" src="docs/images/brand/wordmark-light.svg" height="52">
</picture>

# krx-fundamentals-client

**국내 기업 펀더멘탈을 DART·KRX·네이버에서 모아 Pydantic 모델로 돌려주는 Python 라이브러리**

서버·캐시·스케줄러 없이 pip 한 줄로 설치해 호출할 때마다 소스에 직접 요청합니다.

[![PyPI](https://img.shields.io/pypi/v/krx-fundamentals-client)](https://pypi.org/project/krx-fundamentals-client/)
[![CI](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/younghwan91/krx-fundamentals-client)](LICENSE)

[Colab에서 열기](https://colab.research.google.com/github/younghwan91/krx-fundamentals-client/blob/main/examples/quickstart.ipynb) · [사용 가이드](docs/guide.md) · [다른 방법과 비교](docs/comparison.md) · [아키텍처](docs/architecture.md) · [예제](examples/) · [English](README.en.md)

</div>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img alt="삼성전자 한 종목의 DART 연결 재무제표 8개년(매출·영업이익)·배당과 네이버 PER·PBR·배당수익률을 라이브러리로 받아 한 스키마로 그린 그림" src="docs/images/hero-light.png" width="100%">
</picture>

<p align="center"><sub>삼성전자 FY2018~FY2025 연결 재무제표(<code>fetch_financials</code>), 주당배당금(<code>fetch_dividends</code>), 네이버 투자지표(<code>NaverScraper.fetch_stock_info</code>) 실제 호출 결과입니다 (<a href="docs/images/hero-data.json">hero-data.json</a>).</sub></p>

## 빠른 시작

설치 없이 `uvx`로 바로 실행하거나 PyPI에서 설치해 사용합니다. 투자지표(네이버)는 API 키가 필요 없고, 재무제표·배당(DART)은 [opendart.fss.or.kr](https://opendart.fss.or.kr) 무료 키가 필요합니다.

```bash
uvx krx-fundamentals-client 삼성전자 SK하이닉스 현대차 KB금융
pip install "krx-fundamentals-client[pandas]"   # 기본 설치는 pip install krx-fundamentals-client
krx-fundamentals 삼성전자 SK하이닉스 --csv > ratios.csv
```

종목명이나 6자리 코드를 넘기면 현재가·시가총액·PER·PBR·EPS·BPS·배당수익률·52주 위치를 표나 CSV/JSON으로 출력합니다.

Python에서는 `await` 없이 바로 호출하므로 Jupyter·Colab에서도 그대로 동작합니다.

```python
from krx_fundamentals_client import get_ratios

print(get_ratios(["삼성전자", "000660"]))
```

DART 재무제표·배당 조회, `to_dataframe`, 비동기 `DartScraper` 배치 호출, 실행 출력 예시는 [사용 가이드](docs/guide.md#빠른-시작-상세)와 [Colab 노트북](examples/quickstart.ipynb)에서 확인하세요.

## 무엇을 하나

| 소스 | 클래스 | 돌려주는 것 | 수집 단위 | 인증 |
|-----|-------|-----------|----------|------|
| [DART OpenAPI](https://opendart.fss.or.kr) | `DartScraper` | 기업개황, 재무제표(연간·반기·분기), 발행주식수, 배당, 대주주, 임원 | 종목 단위 (`fetch_financials_batch`는 최대 100종목/호출) | API 키 (무료) |
| [네이버 금융](https://m.stock.naver.com) | `NaverScraper` | `InvestmentRatio`: 현재가·시가총액·PER·PBR·EPS·BPS·배당수익률·거래량·52주 고저·외국인소진율 (2026-10 실측, ROE·부채비율은 `None`) | 종목 단위 (`fetch_batch`로 여러 종목) | 불필요 |
| [KRX 정보데이터시스템](http://data.krx.co.kr) | `KrxScraper` | PER·PBR·시가총액·섹터 | 시장 전체 벌크 CSV | 불필요 (현재 차단) |

- **단일 Pydantic 모델:** `Company`, `FinancialStatement`, `SharesOutstanding`, `InvestmentRatio`, `Dividend`, `Shareholder`, `Executive`, `SectorOverview`를 `krx_fundamentals_client`에서 바로 import합니다([`models/schemas.py`](src/krx_fundamentals_client/models/schemas.py)).
- **스크리닝·랭킹:** `screen_stocks`와 `rank_stocks`(`RankingMetric`)는 `list[InvestmentRatio]`를 받아 그 자리에서 거르고 정렬하는 순수 함수입니다.
- **동기 헬퍼와 DataFrame:** `get_ratios`·`get_financials`·`get_dividends`는 `await` 없이 종목명이나 코드로 받고, `to_dataframe`은 결과를 pandas DataFrame으로 바꿉니다(`[pandas]` 설치 시).
- **서버 없는 경량 클라이언트:** 의존성은 `httpx`, `pydantic` 둘뿐이며 상태와 저장은 호출자가 맡습니다.

배치 부채비율·스크리닝·배당 이력·컨센서스·시점별 발행주식수 코드는 [사용 예](docs/guide.md#사용-예)에, OpenDART 직접 호출·pykrx·FinanceDataReader 비교는 [docs/comparison.md](docs/comparison.md)에 있습니다.

재무비율 계산 쪽은 [fin-checkup](https://github.com/younghwan91/fin-checkup) 이 맡습니다 — DART 키 없이 재무비율 17개를 계산식과 함께 읽는 MCP 서버입니다.

## 왜 이렇게 만들었나

- **서버가 아닌 라이브러리:** FastAPI·캐시·스케줄러를 걷어내고 라이브러리로 바꿨습니다([kiwoom-client](https://github.com/younghwan91/kiwoom-client), [krx-news-client](https://github.com/younghwan91/krx-news-client)와 같은 구조입니다).
- **실패를 구분하는 설계:** DART 일한도 소진은 `DartQuotaExceededError` 예외로, 공시 없음은 `None`으로 돌려줍니다. `on_status` 콜백으로 DART status 코드(013, 010, 800, 900)와 요청 실패(`transport`·`invalid_json`)를 받을 수 있고, 중간에 한도가 다하면 그때까지 받은 결과가 `partial`에 남습니다.
- **막힌 경로의 투명한 공개:** KRX 경로가 막힌 것을 빈 결과로 숨기지 않고 `KrxBlockedError`로 알리며, [docs/krx-blocked.md](docs/krx-blocked.md)에 코드 추적까지 기록했습니다.

## 주의할 점

- **KRX 경로 차단(2026-12 실측):** KRX가 자동 수집을 막아 `KrxScraper`는 `KrxBlockedError`를 냅니다. 시세·PER·PBR 같은 종목별 투자지표는 `NaverScraper`를 사용하세요([docs/krx-blocked.md](docs/krx-blocked.md)).
- **누락 수치 처리:** 소스가 항목을 주지 않으면 값을 지어내지 않고 `None`으로 비워 둡니다.
- **DART `corp_code` 캐시:** 첫 호출에서 전체 매핑을 내려받아 인스턴스에 24시간 캐시하므로 여러 종목을 조회할 때는 인스턴스를 재사용하세요.
- **로그와 API 키:** DART는 키를 URL 쿼리로 받습니다. 이 라이브러리는 URL을 로그에 남기지 않지만 `httpx` 로거는 INFO 수준에서 요청 URL을 찍으므로, 로그를 모은다면 `logging.getLogger("httpx").setLevel(logging.WARNING)`으로 낮추세요.
- **인스턴스와 이벤트 루프:** 스크레이퍼 하나는 이벤트 루프 하나에서만 쓰세요. `asyncio.run`을 두 번 부르며 같은 인스턴스를 쓰면 "Event loop is closed"로 실패합니다.
- **CLI 출력 인코딩:** 한글을 못 쓰는 출력(영어 Windows 리다이렉트·파이프, cp1252)이면 CLI가 UTF-8로 전환해 씁니다.

## 문서

| 문서 | 내용 |
|---|---|
| [docs/guide.md](docs/guide.md) | 빠른 시작 상세, 사용 예 5종, 배치·키 순환, 설정·CLI 옵션, 구조·개발 환경 |
| [docs/comparison.md](docs/comparison.md) | OpenDART 직접 호출·pykrx·FinanceDataReader와 비교 (2026-11 실측) |
| [docs/architecture.md](docs/architecture.md) | 스크레이퍼 구조, 랭킹·스크리닝, DART 호출 순서 |
| [docs/krx-blocked.md](docs/krx-blocked.md) | KRX 차단 코드 추적 |
| [`examples/`](examples/) | Colab 노트북, 기본 사용·스크리닝·포트폴리오 예제 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 데이터 흐름, 호출 관계, 외부 API·환경변수 명세 |
| [ROADMAP.md](ROADMAP.md) | 남은 개선과 확장 방향, 우선순위별 이슈 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 개발 환경 설치, 테스트·린트·커밋 규칙 |

## 같이 쓰면 좋은 것

| 레포 | 한 줄 설명 |
|---|---|
| [fin-checkup](https://github.com/younghwan91/fin-checkup) | 같은 DART 재무제표를 지표 17개 신호등으로 읽어 주는 사이트입니다. 코드 없이 보고 싶을 때 [바로 열어 보세요](https://younghwan91.github.io/fin-checkup/). |
| [krx-news-client](https://github.com/younghwan91/krx-news-client) | DART 공시와 토스증권 뉴스를 한 스키마로 받는 Python 클라이언트입니다. |
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | 키움 REST API 클라이언트입니다. 시세·주문은 여기서, 펀더멘탈은 이 라이브러리에서 받습니다. |

## 기여 및 문의

- 기여 방법(개발 환경·테스트·커밋 규칙)은 [CONTRIBUTING.md](CONTRIBUTING.md), 처음이라면 [good first issue](https://github.com/younghwan91/krx-fundamentals-client/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)부터 보세요.
- 버그 제보, 질문, 기능 제안은 [GitHub Issues](https://github.com/younghwan91/krx-fundamentals-client/issues)에 남겨주세요.
- 만든 사람: **채영환 (Younghwan Chae)** · [GitHub @younghwan91](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/)

## 라이선스

[Apache-2.0](LICENSE)

# KRX 수집 경로 차단 — 코드 추적 (2026-08·2026-12 실측)

## 지금 동작

`KrxScraper` 의 공개 메서드(`fetch_investment_ratios`·`fetch_market_cap`·`fetch_listed_shares`·
`fetch_sectors`·`scrape`)는 차단을 만나면 **`KrxBlockedError`** 를 낸다. 메시지에 차단 방식과
대안(`NaverScraper`)이 담긴다. 이는 아래 두 가지 차단 방식에 한한 것이다. 차단 모습이 또 바뀌면 빈 결과가
나올 수 있고, 지원하지 않는 시장(KONEX)은 요청 없이 빈 리스트를 돌려주므로 빈 결과를 "종목 없음"으로 읽지 않는다.

```python
from krx_fundamentals_client import KrxBlockedError, KrxScraper, Market

try:
    ratios = await KrxScraper().fetch_investment_ratios(Market.KOSPI)
except KrxBlockedError:
    ...  # 종목별 투자지표는 NaverScraper / get_ratios 로
```

차단 모습은 두 번 바뀌었다. 아래는 두 방식을 각각 추적한 기록이다.

## 2026-12: CSV 다운로드가 403

OTP 발급은 다시 정상 토큰(44자)을 주지만, CSV 다운로드(`comm/fileDn/download_csv/download.cmd`)가
**403 Forbidden** 이다. 응답에 Akamai 봇 관리 쿠키(`ak_bmsc`)가 붙는다 — 브라우저가 아닌 요청을
막는다. 고치기 전 코드는 `BaseScraper._request` 의 재시도(3회, 약 15초) 뒤 `httpx.HTTPStatusError`
를 그대로 올렸다. 지금은 403 을 재시도하지 않고, `_post` 가 401·403 을 바로 `KrxBlockedError` 로 바꾼다.

## 2026-08: OTP 가 `LOGOUT`

KRX 정보데이터시스템이 MDCSTAT 계열에 회원 로그인을 걸면서, OTP 발급
(`comm/fileDn/GenerateOTP/generate.cmd`)이 토큰 대신 문자열 `LOGOUT` 을 돌려준다.

고치기 전 [`KrxScraper._get_otp`](../src/krx_fundamentals_client/scrapers/krx.py) 는 응답이 비었는지와
500자를 넘는지만 검사했다. `LOGOUT` 은 6자라 이 검사를 통과했고, 정상 OTP 로 간주돼 그대로
다운로드 단계로 넘어갔다. 다운로드는 빈 CSV 를 받고 파서는 **예외 없이 빈 리스트를 반환**했다.

```python
# 고치기 전 코드
otp = resp.text.strip()
if not otp or len(otp) > 500:
    raise ValueError(f"Unexpected OTP response (len={len(otp)})")
return otp
```

### 왜 조용히 넘어갔는가 (고치기 전)

호출자 입장에서는 예외가 없으니 정상 호출처럼 보인다 — `KrxScraper.fetch_investment_ratios()`
같은 메서드가 그냥 빈 리스트를 반환할 뿐이다. 라이브러리는 상태를 별도로 기록하지 않으므로,
**빈 결과와 "일시적으로 아무 종목도 없는 정상 상태"를 호출자가 구분할 방법이 없다** — 반환된
리스트가 비어 있으면 KRX 경로가 막혔을 가능성을 의심해야 한다.

지금은 `_get_otp` 가 `LOGOUT` 을 보면 다운로드로 넘어가지 않고 `KrxBlockedError` 를 낸다.

## 영향 범위

- **못 받는다**: KRX 가 채우기로 되어 있는 전 종목 투자지표(PER/PBR/배당수익률)·시가총액·상장주식수·섹터.
- **부분 복구**: 종목별 투자지표는 `NaverScraper`(또는 `get_ratios`)로 받는다. 전 종목 목록은 없어 종목 코드를 호출자가 정한다.
- **영향 없음**: DART 경로(기업개황·재무제표·배당) — `DartScraper`는 이 문제와 무관하다.

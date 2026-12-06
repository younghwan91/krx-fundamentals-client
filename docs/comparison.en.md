# Compared with other approaches

This page compares this library with three common ways to get Korean corporate fundamentals in Python: calling OpenDART directly, pykrx and FinanceDataReader.
The behavior in the tables below was **checked by running it on 2026-11-26** (pykrx 1.2.9, finance-datareader 0.9.202, this repo's main).
Results may change if the sites change on their side.

[한국어](comparison.md) · [README](../README.en.md)

## At a glance

| | This library | Calling OpenDART directly | pykrx | FinanceDataReader |
|---|---|---|---|---|
| Financial statements (revenue, operating income, net income, assets, liabilities, equity) | ✅ DART, Pydantic models | ✅ Raw JSON | ❌ | △ Scrapes Naver (wisereport) summary tables. Connection dropped when measured |
| Year-over-year change | ✅ `*_prior` and `*_yoy` fields | Compute it yourself (`frmtrm_amount`) | ❌ | ❌ |
| Dividends, shares outstanding, major shareholders, executives | ✅ DART | ✅ Raw JSON | DPS and dividend yield only (KRX login required) | ❌ |
| PER, PBR, EPS, BPS | ✅ Naver (per ticker) | ❌ | KRX login required | ❌ (not in `StockListing`) |
| Analyst consensus (target price, estimated EPS) | ✅ Naver | ❌ | ❌ | ❌ |
| Price history (OHLCV) | ❌ | ❌ | ✅ (works without login) | ✅ |
| Full stock list, market cap | ❌ (KRX path blocked) | Company list (corpCode.xml) only | KRX login required | ✅ `StockListing('KRX')` |
| Return type | Pydantic models, `async` plus sync helpers, `to_dataframe` (added 2026-12) | dict | pandas DataFrame, sync | pandas DataFrame, sync |
| What you need | DART API key (free) | DART API key (free) | KRX account (`KRX_ID`, `KRX_PW`) | Nothing |

In short, this library is for getting **disclosed numbers such as financial statements, dividends and shareholders, together with valuation ratios, in one schema**,
while pykrx and FinanceDataReader are strong at **prices and stock lists**. Many people use both.

## Calling OpenDART directly

OpenDART is the source. This library's `DartScraper` ends up calling the same endpoints (`fnlttSinglAcnt`, `fnlttMultiAcnt`, `alotMatter` and so on).
If you call it directly, you have to handle the following yourself. All of it was confirmed against real responses.

- **You can't call it by ticker.** Calling with `stock_code=005930` returns `status=100` ("필수값(corp_code,bsns_year,reprt_code)이 누락", i.e. required values are missing).
  You first have to download the `corpCode.xml` ZIP and build a ticker → `corp_code` mapping. `DartScraper` caches this mapping on the instance for 24 hours.
- **Amounts are comma-separated strings.** For example: `"thstrm_amount": "333,605,938,000,000"`. Converting them to numbers is up to the caller.
- **Consolidated (CFS) and separate (OFS) statements come mixed in one response.** The same account arrives twice. `DartScraper` prefers consolidated and uses separate only when consolidated is missing.
- **Accounts have to be found by `account_nm` (the Korean account name).** `DartScraper` maps six key accounts onto model fields.
- **Errors arrive as HTTP 200 with a `status` code.** Unless you tell "no filing" (`013`) apart from "daily limit used up" (`020`), "no data" and "key exhausted" get mixed up.
  `DartScraper` raises `020` as `DartQuotaExceededError` and passes other codes to the `on_status` callback.

**When calling it directly is better:** when you need detailed accounts beyond the six key ones (the full statements from `fnlttSinglAcntAll`), the original filing text, or endpoints this library doesn't wrap.

## pykrx

[pykrx](https://github.com/sharebook-kr/pykrx) gets prices, indices and valuation ratios from the KRX Information Data System and Naver as DataFrames.

- 1.2.9 logs in when fetching KRX data (environment variables `KRX_ID` and `KRX_PW`). Calling `get_market_fundamental("20261120", "20261125", "005930")` without them
  returned an **empty DataFrame** along with a "KRX 로그인 실패" (KRX login failed) message. With an account, you get BPS, PER, PBR, EPS, DIV and DPS by date.
- Under the same conditions, `get_market_ohlcv` returned prices without logging in.
- It does not cover financial statements (revenue, profit, assets, liabilities).

**When pykrx is better:** daily prices and indices, and date-by-date PER/PBR time series if you have a KRX account.

## FinanceDataReader

[FinanceDataReader](https://github.com/FinanceData/FinanceDataReader) gets Korean and overseas prices, stock lists and economic indicators as DataFrames.

- `fdr.StockListing('KRX')` returned 2,879 stocks. Its columns include `Code`, `Name`, `Market`, `Close`, `Marcap` and `Stocks`; there is no PER or PBR.
- `fdr.DataReader('005930', ...)` returned OHLCV.
- `fdr.SnapDataReader('NAVER/FINSTATE/005930')` is a path that scrapes Naver Finance (wisereport) summary financial statements,
  but both attempts on 2026-11-26 ended in `ConnectionError (Remote end closed connection without response)`.
  It also differs in being the summary table shown on screen, not DART filings.

**When FinanceDataReader is better:** price history, the full stock list and market cap, and overseas prices and indices.

## Limits of this library

- No price history or full stock list. The KRX bulk path (`KrxScraper`) is blocked by KRX and raises `KrxBlockedError` ([krx-blocked.md](krx-blocked.md), Korean).
- Naver valuation data doesn't include accounting ratios such as ROE or debt ratio, so they are `None`. If you need them, compute them yourself from DART financial statements.
- DART financial statements hold only the six key accounts and the year-over-year change.
- The scrapers are `async`. The sync helpers (`get_ratios`, `get_financials`, `get_dividends`) open a new connection per call, so for repeated queries over many stocks the scrapers are faster.

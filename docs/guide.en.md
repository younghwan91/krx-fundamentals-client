# Guide

Start with the [README](../README.en.md). · [한국어](guide.md)

<!-- toc -->
- [Quick start details](#quick-start-details)
- [Usage examples](#usage-examples)
- [Advanced patterns](#advanced-patterns)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Architecture](#architecture)
- [Development](#development)
<!-- /toc -->

## Quick start details

### Terminal

Run directly with `uvx` without installing, or install from PyPI (`pip install krx-fundamentals-client`) and call `krx-fundamentals` with Korean stock names or 6-digit codes.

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

<sub>Real output from 2026-11-27 (labels are in Korean). Reorder columns with <code>--sort per</code> (or <code>pbr</code>, <code>dividend</code>, <code>cap</code>); add <code>--csv</code> or <code>--json</code> for CSV or JSON. With a DART key, <code>--financials 5</code> shows five years of financial statements. Without <a href="https://docs.astral.sh/uv/">uv</a>, <code>pip install krx-fundamentals-client</code> and run <code>krx-fundamentals 005930</code>.</sub>

Export CSV or fetch multi-year DART financial statements from the CLI:

```bash
krx-fundamentals 삼성전자 SK하이닉스 --csv > ratios.csv   # save as CSV
export DART_API_KEY=...
krx-fundamentals 삼성전자 셀트리온 --financials 3            # revenue, operating income, net income, debt ratio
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

### Notebook or script

Sync helpers need no `await` and work where an event loop is already running (Jupyter, Colab):

```python
from krx_fundamentals_client import get_financials, get_ratios, to_dataframe

ratios = to_dataframe(get_ratios(["삼성전자", "현대차", "KB금융"]))       # no key
fs = to_dataframe(get_financials("삼성전자", range(2021, 2026), api_key="..."))  # years without a filing are skipped
print(ratios[["name", "price", "per", "pbr", "dividend_yield"]])
```

An ambiguous name such as `"삼성"` raises `StockNotFoundError` with the candidates instead of picking one, and an empty or wrong DART key raises `DartKeyError` instead of returning an empty list. Pass several stocks at once, as in `get_financials(["삼성전자", "000660"], ...)`: the company list is downloaded once and each year takes a single DART call. `get_dividends` returns dividend history. The [notebook](../examples/quickstart.ipynb) is saved with its outputs.

### Async app

Use the scrapers directly to reuse connections and batch calls (`fetch_financials_batch`, up to 100 tickers per call). Eight years of Samsung Electronics (`005930`) statements:

```python
import asyncio
from krx_fundamentals_client import DartScraper

async def main():
    async with DartScraper(api_key="...") as dart:   # closes the connection on exit
        company = await dart.fetch_company("005930")
        print(company.name, company.ceo)
        for year in range(2018, 2026):
            fs = await dart.fetch_financials("005930", year)   # annual report, consolidated first (separate as fallback)
            if fs:
                print(year, f"revenue {fs.revenue:,.0f}", f"operating income {fs.operating_income:,.0f}")

asyncio.run(main())
```

Running this prints the company name, CEO, and annual revenue and operating income. More runnable scripts live in [`examples/`](../examples/).

## Usage examples

All snippets below were run against live endpoints (2026-11-26; screening example 2026-12-06). For DART examples, set `DART_API_KEY` in the environment.

<details open>
<summary><b>Batch financial statements and debt ratio</b> (DART <code>fnlttMultiAcnt</code>, up to 100 tickers per call)</summary>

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
                print(ticker, f"debt ratio {debt_ratio:.1f}%", f"revenue YoY {fs.revenue_yoy:+.1f}%")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
005930 debt ratio 29.9% revenue YoY +10.9%
000660 debt ratio 45.9% revenue YoY +46.8%
035420 debt ratio 41.9% revenue YoY +12.1%
```

</details>

<details>
<summary><b>Screen by PBR and dividend yield, sort by lowest PER</b> (Naver, no key)</summary>

`market` in `screen_stocks` accepts a `Market` enum or a case-insensitive string (e.g. `"KOSPI"`). Unsupported values raise `ValueError`, and setting a market filter excludes stocks without market info.

```python
from krx_fundamentals_client import RankingMetric, get_ratios, rank_stocks, screen_stocks

ratios = get_ratios(["005930", "000660", "035420", "005380", "105560", "055550"])
cheap = screen_stocks(ratios, pbr_max=1.0, dividend_yield_min=3.0)
print("PBR <= 1 and yield >= 3%:", [r.name for r in cheap])
for r in rank_stocks(ratios, RankingMetric.PER, ascending=True)[:3]:
    print(r.name, r.per)
```

```text
PBR <= 1 and yield >= 3%: ['현대차', 'KB금융', '신한지주']
SK하이닉스 4.85
삼성전자 6.0
신한지주 7.56
```

</details>

<details>
<summary><b>Dividend history</b> (DART <code>alotMatter</code>)</summary>

```python
import asyncio, os
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key=os.environ["DART_API_KEY"])
    try:
        for year in (2023, 2024, 2025):
            d = await dart.fetch_dividends("005930", year)
            if d:
                print(year, f"DPS {d.dividend_per_share:,.0f} KRW", f"payout {d.payout_ratio}%")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
2023 DPS 1,444 KRW payout 67.8%
2024 DPS 1,446 KRW payout 29.2%
2025 DPS 1,668 KRW payout 25.1%
```

</details>

<details>
<summary><b>Analyst consensus and forward EPS</b> (Naver, no key)</summary>

```python
import asyncio
from krx_fundamentals_client import NaverConsensusScraper

async def main():
    naver = NaverConsensusScraper()
    try:
        target, opinion, as_of = await naver.fetch_consensus("005930")
        fwd_eps, prev_eps, est_year = await naver.fetch_estimate("005930")
        print(f"target price mean {target:,.0f} KRW · rating {opinion} ({as_of})")
        print(f"{est_year} est EPS {fwd_eps:,.0f} / prior EPS {prev_eps:,.0f}")
    finally:
        await naver.close()

asyncio.run(main())
```

```text
target price mean 458,182 KRW · rating 4.0 (2026-11-24)
2026 est EPS 45,515 / prior EPS 6,564
```

</details>

<details>
<summary><b>Point-in-time share counts with settlement and filing dates</b> (avoid look-ahead bias in backtests)</summary>

```python
import asyncio, os
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key=os.environ["DART_API_KEY"])
    try:
        s = await dart.fetch_shares_outstanding("005930", 2025)
        print(f"{s.shares_outstanding:,} shares · settlement {s.stlm_dt} · filed {s.knowledge_date}")
    finally:
        await dart.close()

asyncio.run(main())
```

```text
5,919,637,922 shares · settlement 2025-12-31 · filed 20260310
```

</details>

See [comparison.en.md](comparison.en.md) for measured differences against calling OpenDART directly, pykrx, and FinanceDataReader.

## Advanced patterns

Batch financial statements across tickers (DART `fnlttMultiAcnt`, up to 100 tickers per call):

```python
financials = await dart.fetch_financials_batch(["005930", "000660", "035420"], year=2025)
for ticker, fs in financials.items():
    if fs is not None:
        print(ticker, fs.revenue, fs.net_income)
```

Rotate across multiple DART keys by catching `DartQuotaExceededError`:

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
    raise RuntimeError("All keys exhausted their daily quota")
```

Screen and rank using `NaverScraper` ratios (since the KRX bulk path is blocked, pass tickers explicitly):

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

`fetch_batch` processes one ticker at a time by default (2 requests per ticker, 0.3–1.0 s pause per request). For larger batches, raise `concurrency`, e.g. `fetch_batch(tickers, concurrency=4)`: request start pacing stays the same so only response waiting overlaps, and results preserve input order. On 429 or 503 with a numeric `Retry-After`, it waits that duration (capped at 60 s) before retrying.

## Configuration

The library reads no environment variables. Pass the key and tune request pacing in code.

| Setting | Default | What it does |
|---|---|---|
| `DartScraper(api_key=...)` | (required) | Free key from [opendart.fss.or.kr](https://opendart.fss.or.kr). `get_financials` and `get_dividends` take it as `api_key=`. |
| `http=HttpConfig(...)` | per-source defaults | Sets the four values below at once, e.g. `DartScraper(api_key=..., http=HttpConfig(0.5, 1.5, timeout=20.0))`. Applies to that instance only; out-of-range values raise `ValueError` when you build the config. `scraper.http_config` shows the values in effect. |
| `min_delay` / `max_delay` (seconds) | DART, Naver `0.3` / `1.0`; KRX `1.0` / `3.0` | Each request waits a random time in this range. Change it on the instance, e.g. `naver.min_delay = 0.1`. |
| `timeout` (seconds) | DART, Naver `15.0`; KRX `30.0` | Time limit for one request. |
| `max_retries` | `3` | Attempts on a 5xx, 408 or 429 response or a connection failure, about 2 s and then 4 s apart. Other 4xx responses are not retried. |
| `[pandas]` extra | not installed | Needed only for `to_dataframe`: `pip install "krx-fundamentals-client[pandas]"` |

CLI (`krx-fundamentals`) options:

| Option | What it does |
|---|---|
| `STOCK ...` | One or more stock names or 6-character codes. |
| `--json` / `--csv` | Print JSON or CSV instead of the table. Not together. `market_cap` is in 100 million KRW; `price` and financial statement amounts are in KRW (or the filing's `currency`). |
| `--sort per\|pbr\|dividend\|cap` | Column order: `per` and `pbr` ascending, `dividend` and `cap` descending. |
| `--financials N` | Show the last N fiscal years (1–10) of DART statements instead of ratios. Needs the `DART_API_KEY` environment variable; not with `--sort`. |

## Project layout

```text
src/krx_fundamentals_client/
├── __init__.py          # public API
├── easy.py              # get_ratios, get_financials, get_dividends, name lookup
├── cli.py               # the krx-fundamentals command
├── frame.py             # to_dataframe
├── screening.py         # screen_stocks, rank_stocks
├── models/schemas.py    # Pydantic models and Market, ReportType, RankingMetric
└── scrapers/
    ├── base.py          # shared httpx client, pacing, retries
    ├── dart.py          # DartScraper, DartQuotaExceededError
    ├── naver.py         # NaverScraper, NaverConsensusScraper
    └── krx.py           # KrxScraper, KrxBlockedError (blocked)
tests/                   # pytest; conftest.py blocks real network calls
examples/                # Colab notebook and example scripts
docs/                    # guide, comparison, structure, KRX block notes
```

## Architecture

```mermaid
flowchart LR
    Caller["Caller code"]

    subgraph Client["krx_fundamentals_client"]
        Dart["DartScraper\n(dart.py)"]
        Krx["KrxScraper\n(krx.py)"]
        Naver["NaverScraper\n(naver.py)"]
        Screen["screen_stocks / rank_stocks\n(screening.py, pure functions)"]
        Models["Pydantic models\n(models/schemas.py)"]
    end

    Dart -->|"corp_code cache (24h)"| DartAPI["DART OpenAPI\ncompany, statements, dividends, shareholders, executives, shares"]
    Krx -->|"OTP 2-step CSV"| KrxSite["KRX Data System\nPER, PBR, market cap, sectors\n(currently login blocked)"]
    Naver --> NaverSite["Naver Finance mobile API\nprice, PER, PBR, EPS, BPS, yield, cap"]

    Caller --> Dart
    Caller --> Krx
    Caller --> Naver
    Caller --> Screen

    Krx -->|"list[InvestmentRatio]"| Screen
    Naver -->|"list[InvestmentRatio]"| Screen
    Screen -->|"filtered / sorted"| Caller

    Dart --> Models
    Krx --> Models
    Naver --> Models
    Models --> Caller
```

All DART company lookups require a `corp_code`. The first call downloads the full mapping once and caches it on the instance for 24 hours, so reuse a single scraper instance across tickers.

## Development

Install the dev dependencies with [uv](https://docs.astral.sh/uv/), then run the tests and lint. Rules are in [CONTRIBUTING.md](../CONTRIBUTING.md).

```bash
uv sync --extra dev
uv run pytest -q
uv run ruff check src tests
```

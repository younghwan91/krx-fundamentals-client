<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/brand/wordmark-dark.svg">
  <img alt="krx-fundamentals-client" src="docs/images/brand/wordmark-light.svg" height="52">
</picture>

# krx-fundamentals-client

**A Python library for Korean corporate fundamentals from DART, KRX and Naver as Pydantic models**

Install with one pip line; no server, cache or scheduler — each call queries the source directly.

[![CI](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/younghwan91/krx-fundamentals-client)](LICENSE)

[Open in Colab](https://colab.research.google.com/github/younghwan91/krx-fundamentals-client/blob/main/examples/quickstart.ipynb) · [Guide (KO)](docs/guide.md) · [Comparison](docs/comparison.en.md) · [Architecture (KO)](docs/architecture.md) · [Examples](examples/) · [한국어](README.md)

</div>

One terminal line, no install and no API key: compare Korean stocks side by side by name or 6-digit code.

```bash
uvx --from git+https://github.com/younghwan91/krx-fundamentals-client krx-fundamentals 삼성전자 SK하이닉스 현대차 KB금융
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

<sub>Real output from 2026-11-27 (labels are in Korean). Reorder columns with <code>--sort per</code> (or <code>pbr</code>, <code>dividend</code>, <code>cap</code>); add <code>--csv</code> or <code>--json</code> for CSV or JSON. With a DART key, <code>--financials 5</code> shows five years of financial statements. Without <a href="https://docs.astral.sh/uv/">uv</a>, <code>pip install</code> and run <code>krx-fundamentals 005930</code>.</sub>

In code it's two lines, with no `await`, so it also works in Jupyter and Colab:

```python
# pip install git+https://github.com/younghwan91/krx-fundamentals-client
from krx_fundamentals_client import get_ratios
print(get_ratios(["삼성전자", "000660"]))
```

More verified snippets (batch statements and debt ratio, screening, dividend history, analyst consensus, point-in-time share counts) are in the [Korean README](README.md#사용-예).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img alt="Eight years of Samsung Electronics consolidated revenue and operating income and the dividend from DART, plus PER, PBR and dividend yield from Naver, fetched through the library into one schema" src="docs/images/hero-light.png" width="100%">
</picture>

<p align="center"><sub>Live library output for Samsung Electronics FY2018–FY2025 consolidated statements (<code>fetch_financials</code>), dividends (<code>fetch_dividends</code>), and Naver ratios (<code>NaverScraper.fetch_stock_info</code>) (<a href="docs/images/hero-data.json">hero-data.json</a>).</sub></p>

## Quick start

Not on PyPI yet; install directly from git. Add `[pandas]` to get results as DataFrames:

```bash
pip install "krx-fundamentals-client[pandas] @ git+https://github.com/younghwan91/krx-fundamentals-client"
```

Ratios (Naver) need no key; financial statements and dividends (DART) need a free key from [opendart.fss.or.kr](https://opendart.fss.or.kr). Pick a starting point:

**Terminal**

```bash
krx-fundamentals 삼성전자 SK하이닉스 --csv > ratios.csv   # save as CSV
export DART_API_KEY=...
krx-fundamentals 삼성전자 셀트리온 --financials 3            # revenue, operating income, net income, debt ratio
```

**Notebook or script** [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/younghwan91/krx-fundamentals-client/blob/main/examples/quickstart.ipynb)

Sync helpers need no `await` and work where an event loop is already running (Jupyter, Colab):

```python
from krx_fundamentals_client import get_financials, get_ratios, to_dataframe

ratios = to_dataframe(get_ratios(["삼성전자", "현대차", "KB금융"]))       # no key
fs = to_dataframe(get_financials("삼성전자", range(2021, 2026), api_key="..."))  # years without a filing are skipped
print(ratios[["name", "price", "per", "pbr", "dividend_yield"]])
```

An ambiguous name such as `"삼성"` raises `StockNotFoundError` with the candidates instead of picking one, and an empty or wrong DART key raises `DartKeyError` instead of returning an empty list. Pass several stocks at once, as in `get_financials(["삼성전자", "000660"], ...)`: the company list is downloaded once and each year takes a single DART call. `get_dividends` returns dividend history. The [notebook](examples/quickstart.ipynb) is saved with its outputs.

**Async app**

Use the scrapers directly to reuse connections and batch calls (`fetch_financials_batch`, up to 100 tickers per call). Eight years of Samsung Electronics (`005930`) statements:

```python
import asyncio
from krx_fundamentals_client import DartScraper

async def main():
    dart = DartScraper(api_key="...")
    try:
        company = await dart.fetch_company("005930")
        print(company.name, company.ceo)
        for year in range(2018, 2026):
            fs = await dart.fetch_financials("005930", year)   # annual report, consolidated first (separate as fallback)
            if fs:
                print(year, f"revenue {fs.revenue:,.0f}", f"operating income {fs.operating_income:,.0f}")
    finally:
        await dart.close()

asyncio.run(main())
```

Running this prints the company name, CEO, and annual revenue and operating income. More runnable scripts live in [`examples/`](examples/).

## What it does

| Source | Class | Returns | Unit of collection | Auth |
|---|---|---|---|---|
| [DART OpenAPI](https://opendart.fss.or.kr) | `DartScraper` | Company profile, financial statements (annual, half, quarterly), shares outstanding, dividends, major shareholders, executives | Per ticker; statements also via `fetch_financials_batch`, up to 100 tickers per call | API key (free) |
| [Naver Finance](https://m.stock.naver.com) | `NaverScraper` | One `InvestmentRatio`: price, market cap, PER, PBR, EPS, BPS, dividend yield, volume, 52-week high/low, foreign ownership (measured 2026-10). Accounting ratios such as ROE and debt ratio stay `None` | Per ticker; `fetch_batch` for many | None |
| [KRX Information Data System](http://data.krx.co.kr) | `KrxScraper` | PER, PBR, market cap, sectors | Whole-market bulk CSV | None (currently blocked) |

- **Sync helpers and DataFrames:** `get_ratios`, `get_financials` and `get_dividends` take a stock name or code without `await`; `to_dataframe` turns results into a pandas DataFrame (with the `[pandas]` extra).
- **Unified Pydantic models:** Import `Company`, `FinancialStatement`, `SharesOutstanding`, `InvestmentRatio`, `Dividend`, `Shareholder`, `Executive`, and `SectorOverview` directly from `krx_fundamentals_client` ([`models/schemas.py`](src/krx_fundamentals_client/models/schemas.py)).
- **Screening and ranking:** `screen_stocks` and `rank_stocks` (`RankingMetric`) are pure functions that filter and sort a `list[InvestmentRatio]` in place.
- **Lightweight, zero-server client:** Two dependencies (`httpx`, `pydantic`); state and storage belong to the caller.

## Why it is built this way

- **A library, not a server:** FastAPI, cache and scheduler were removed in favor of a client library, matching [kiwoom-client](https://github.com/younghwan91/kiwoom-client) and [krx-news-client](https://github.com/younghwan91/krx-news-client).
- **Explicit failure semantics:** A spent DART daily quota raises `DartQuotaExceededError`, while a missing filing returns `None`. Pass an `on_status` callback to receive raw DART status codes (013, 010, 800, 900) without changing the return type. Request failures arrive as `transport` or `invalid_json`, and when the quota runs out midway, results fetched so far stay on the exception's `partial`.
- **Blocked paths documented openly:** A blocked KRX path raises `KrxBlockedError` instead of hiding behind an empty result; [docs/krx-blocked.md](docs/krx-blocked.md) traces it through the code.

## Caveats

- **KRX path blocked (measured 2026-12):** KRX blocks automated downloads, so `KrxScraper` raises `KrxBlockedError`. Use `NaverScraper` for per-ticker price and valuation ratios ([docs/krx-blocked.md](docs/krx-blocked.md)).
- **Optional numeric fields:** When a source does not provide an item, it stays `None` rather than being invented.
- **DART `corp_code` cache:** The first call downloads the full mapping once and caches it on the instance for 24 hours, so reuse one scraper across tickers.
- **Logs and the API key:** DART takes the key as a URL query parameter. This library keeps URLs out of its own logs, but the `httpx` logger prints request URLs at INFO. If you collect logs, lower it with `logging.getLogger("httpx").setLevel(logging.WARNING)`.
- **One instance per event loop:** Use a scraper in a single event loop. Reusing one instance across two `asyncio.run` calls fails with "Event loop is closed"; create a new one per loop.
- **CLI output encoding:** When stdout or stderr cannot encode Korean (redirects and pipes on English Windows use cp1252), the CLI switches them to UTF-8, so a file written with `> out.csv` is UTF-8.

## Configuration

The library reads no environment variables. Pass the key and tune request pacing in code.

| Setting | Default | What it does |
|---|---|---|
| `DartScraper(api_key=...)` | (required) | Free key from [opendart.fss.or.kr](https://opendart.fss.or.kr). `get_financials` and `get_dividends` take it as `api_key=`. |
| `http=HttpConfig(...)` | per-source defaults | Sets the four values below at once, e.g. `DartScraper(api_key=..., http=HttpConfig(0.5, 1.5, timeout=20.0))`. Applies to that instance only; out-of-range values raise `ValueError` when you build the config. `scraper.http_config` shows the values in effect. |
| `min_delay` / `max_delay` (seconds) | DART, Naver `0.3` / `1.0`; KRX `1.0` / `3.0` | Each request waits a random time in this range. Change it on the instance, e.g. `naver.min_delay = 0.1`. |
| `timeout` (seconds) | DART, Naver `15.0`; KRX `30.0` | Time limit for one request. |
| `max_retries` | `3` | Attempts on a 5xx, 408 or 429 response or a connection failure, about 2 s and then 4 s apart. Other 4xx responses are not retried. |
| `[pandas]` extra | not installed | Needed only for `to_dataframe`: `pip install "krx-fundamentals-client[pandas] @ git+https://github.com/younghwan91/krx-fundamentals-client"` |

CLI (`krx-fundamentals`) options:

| Option | What it does |
|---|---|
| `STOCK ...` | One or more stock names or 6-character codes. |
| `--json` / `--csv` | Print JSON or CSV instead of the table. Not together. |
| `--sort per\|pbr\|dividend\|cap` | Column order: `per` and `pbr` ascending, `dividend` and `cap` descending. |
| `--financials N` | Show the last N fiscal years (1–10) of DART statements instead of ratios. Needs the `DART_API_KEY` environment variable; not with `--sort`. |

## Docs

| Doc | What's inside |
|---|---|
| [docs/guide.md](docs/guide.md) | Batch calls, key rotation, screening/ranking, structure diagram, dev commands (Korean) |
| [docs/comparison.en.md](docs/comparison.en.md) | Versus calling OpenDART directly, pykrx and FinanceDataReader, measured 2026-11 |
| [docs/architecture.md](docs/architecture.md) | Scraper structure, ranking/screening, DART call order (Korean) |
| [docs/krx-blocked.md](docs/krx-blocked.md) | Code walkthrough of the KRX block (Korean) |
| [`examples/`](examples/) | Basic usage, screening, portfolio examples |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Data flow, call graph, external API and environment spec (Korean) |
| [ROADMAP.md](ROADMAP.md) | Remaining work, extension plans and prioritized issues (Korean) |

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

## Development

Install the dev dependencies with [uv](https://docs.astral.sh/uv/), then run the tests and lint. Rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
uv sync --extra dev
uv run pytest -q
uv run ruff check src tests
```

## Related projects

| Repo | What it is |
|---|---|
| [fin-checkup](https://github.com/younghwan91/fin-checkup) | The same DART statements as a site: 17 metrics as traffic lights, no code needed ([open it](https://younghwan91.github.io/fin-checkup/)). |
| [krx-news-client](https://github.com/younghwan91/krx-news-client) | DART filings and Toss Securities news in one schema, as a Python client. |
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | Kiwoom REST API client for quotes and orders; pair it with this library for fundamentals. |

## Contributing & Support

- Report bugs, ask questions, or suggest features in [GitHub Issues](https://github.com/younghwan91/krx-fundamentals-client/issues).
- Author: **Younghwan Chae** · [GitHub @younghwan91](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/)

## License

[Apache-2.0](LICENSE)

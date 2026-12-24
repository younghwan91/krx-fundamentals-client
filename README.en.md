<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/brand/wordmark-dark.svg">
  <img alt="krx-fundamentals-client" src="docs/images/brand/wordmark-light.svg" height="52">
</picture>

# krx-fundamentals-client

**A Python library for Korean corporate fundamentals from DART, KRX and Naver as Pydantic models**

Install with one pip line; no server, cache or scheduler — each call queries the source directly.

[![PyPI](https://img.shields.io/pypi/v/krx-fundamentals-client)](https://pypi.org/project/krx-fundamentals-client/)
[![CI](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/krx-fundamentals-client/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/younghwan91/krx-fundamentals-client)](LICENSE)

[Open in Colab](https://colab.research.google.com/github/younghwan91/krx-fundamentals-client/blob/main/examples/quickstart.ipynb) · [Guide](docs/guide.en.md) · [Comparison](docs/comparison.en.md) · [Architecture (KO)](docs/architecture.md) · [Examples](examples/) · [한국어](README.md)

</div>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img alt="Eight years of Samsung Electronics consolidated revenue and operating income and the dividend from DART, plus PER, PBR and dividend yield from Naver, fetched through the library into one schema" src="docs/images/hero-light.png" width="100%">
</picture>

<p align="center"><sub>Live library output for Samsung Electronics FY2018–FY2025 consolidated statements (<code>fetch_financials</code>), dividends (<code>fetch_dividends</code>), and Naver ratios (<code>NaverScraper.fetch_stock_info</code>) (<a href="docs/images/hero-data.json">hero-data.json</a>).</sub></p>

## Quick start

Run directly with `uvx` without installing, or install from PyPI. Valuation ratios (Naver) need no key; financial statements and dividends (DART) need a free key from [opendart.fss.or.kr](https://opendart.fss.or.kr).

```bash
uvx krx-fundamentals-client 삼성전자 SK하이닉스 현대차 KB금융
pip install "krx-fundamentals-client[pandas]"   # or without pandas: pip install krx-fundamentals-client
krx-fundamentals 삼성전자 SK하이닉스 --csv > ratios.csv
```

Pass Korean stock names or 6-digit codes to print price, market cap, PER, PBR, EPS, BPS, dividend yield, and 52-week range as a table, CSV, or JSON.

In Python, sync helpers run without `await`, so they work in Jupyter and Colab as well.

```python
from krx_fundamentals_client import get_ratios

print(get_ratios(["삼성전자", "000660"]))
```

See the [Guide](docs/guide.en.md#quick-start-details) and the [Colab notebook](examples/quickstart.ipynb) for DART statements and dividends, `to_dataframe`, async `DartScraper` batching, and sample outputs.

## What it does

| Source | Class | Returns | Unit of collection | Auth |
|---|---|---|---|---|
| [DART OpenAPI](https://opendart.fss.or.kr) | `DartScraper` | Company profile, financial statements (annual, half, quarterly), shares outstanding, dividends, major shareholders, executives | Per ticker (`fetch_financials_batch` up to 100 tickers/call) | API key (free) |
| [Naver Finance](https://m.stock.naver.com) | `NaverScraper` | One `InvestmentRatio`: price, market cap, PER, PBR, EPS, BPS, dividend yield, volume, 52-week high/low, foreign ownership (measured 2026-10; ROE and debt ratio stay `None`) | Per ticker (`fetch_batch` for many) | None |
| [KRX Information Data System](http://data.krx.co.kr) | `KrxScraper` | PER, PBR, market cap, sectors | Whole-market bulk CSV | None (currently blocked) |

- **Unified Pydantic models:** Import `Company`, `FinancialStatement`, `SharesOutstanding`, `InvestmentRatio`, `Dividend`, `Shareholder`, `Executive`, and `SectorOverview` directly from `krx_fundamentals_client` ([`models/schemas.py`](src/krx_fundamentals_client/models/schemas.py)).
- **Screening and ranking:** `screen_stocks` and `rank_stocks` (`RankingMetric`) are pure functions that take a `list[InvestmentRatio]` and return a new filtered or sorted list.
- **Sync helpers and DataFrames:** `get_ratios`, `get_financials`, and `get_dividends` take a stock name or code without `await`; `to_dataframe` converts results to a pandas DataFrame (with the `[pandas]` extra).
- **Lightweight, zero-server client:** Two dependencies (`httpx`, `pydantic`); state and storage belong to the caller.

See [Usage examples](docs/guide.en.md#usage-examples) for batch debt ratios, screening, dividend history, analyst consensus, and point-in-time share counts, and [docs/comparison.en.md](docs/comparison.en.md) for measured differences against OpenDART, pykrx, and FinanceDataReader.

Ratio calculation is handled by [fin-checkup](https://github.com/younghwan91/fin-checkup) — an MCP server that reads 17 financial ratios with their formulas, no DART API key needed.

## Why it is built this way

- **A library, not a server:** FastAPI, cache, and scheduler were removed in favor of a client library, matching [kiwoom-client](https://github.com/younghwan91/kiwoom-client) and [krx-news-client](https://github.com/younghwan91/krx-news-client).
- **Explicit failure semantics:** A spent DART daily quota raises `DartQuotaExceededError`, while a missing filing returns `None`. Pass `on_status` to receive raw DART status codes (013, 010, 800, 900) and request failures (`transport`, `invalid_json`), and if quota runs out midway, results fetched so far stay on `partial`.
- **Blocked paths documented openly:** A blocked KRX path raises `KrxBlockedError` instead of hiding behind an empty result; [docs/krx-blocked.md](docs/krx-blocked.md) traces it through the code.

## Caveats

- **KRX path blocked (measured 2026-12):** KRX blocks automated downloads, so `KrxScraper` raises `KrxBlockedError`. Use `NaverScraper` for per-ticker price and valuation ratios ([docs/krx-blocked.md](docs/krx-blocked.md)).
- **Optional numeric fields:** When a source does not provide an item, it stays `None` rather than being invented.
- **DART `corp_code` cache:** The first call downloads the full mapping once and caches it on the instance for 24 hours, so reuse one scraper across tickers.
- **Logs and the API key:** DART takes the key as a URL query parameter. The key is masked as `crtfc_key=***` in error messages for requests sent by this library and in `httpx` INFO logs. An exception's `request.url` still holds the real key, so do not print it.
- **One instance per event loop:** Use a scraper in a single event loop. Reusing one instance across two `asyncio.run` calls fails with "Event loop is closed".
- **CLI output encoding:** When stdout or stderr cannot encode Korean (redirects and pipes on English Windows use cp1252), the CLI switches them to UTF-8.

## Docs

| Doc | What's inside |
|---|---|
| [docs/guide.en.md](docs/guide.en.md) | Detailed quick start, 5 usage examples, batch & key rotation, configuration & CLI options, layout & dev setup |
| [docs/comparison.en.md](docs/comparison.en.md) | Versus calling OpenDART directly, pykrx, and FinanceDataReader (measured 2026-11) |
| [docs/architecture.md](docs/architecture.md) | Scraper structure, ranking/screening, DART call order (Korean) |
| [docs/krx-blocked.md](docs/krx-blocked.md) | Code walkthrough of the KRX block (Korean) |
| [`examples/`](examples/) | Colab notebook, basic usage, screening, and portfolio examples |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Data flow, call graph, external API and environment spec (Korean) |
| [ROADMAP.md](ROADMAP.md) | Remaining work, extension plans, and prioritized issues (Korean) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Dev setup, tests, lint, and commit rules (Korean, with English summary) |

## Related projects

| Repo | What it is |
|---|---|
| [fin-checkup](https://github.com/younghwan91/fin-checkup) | The same DART statements as a site: 17 metrics as traffic lights, no code needed ([open it](https://younghwan91.github.io/fin-checkup/)). |
| [krx-news-client](https://github.com/younghwan91/krx-news-client) | DART filings and Toss Securities news in one schema, as a Python client. |
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | Kiwoom REST API client for quotes and orders; pair it with this library for fundamentals. |

## Contributing & Support

- See [CONTRIBUTING.md](CONTRIBUTING.md) for dev setup, tests, and commit rules, or start with a [good first issue](https://github.com/younghwan91/krx-fundamentals-client/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
- Report bugs, ask questions, or suggest features in [GitHub Issues](https://github.com/younghwan91/krx-fundamentals-client/issues).
- Author: **Younghwan Chae** · [GitHub @younghwan91](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/)

## License

[Apache-2.0](LICENSE)

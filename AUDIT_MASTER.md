# AUDIT_MASTER — 정적 코드 감사 (2026-12-07)

기준 커밋 `5926870`(main, PR #31 머지 직후). 코드를 실행하지 않고 읽기만으로 감사했다(테스트·린터·인터프리터 실행 없음).
버그·보안(감사 A)과 성능·데드코드(감사 B)를 메인 오케스트레이터가 원본과 대조해 등급을 다시 매겼다.
등급은 "그대로 배포됐을 때 사용자가 겪는 결과" 기준이다.

| 등급 | 뜻 | 건수 |
|---|---|---|
| Critical | 데이터 손상·키 유출이 외부로 나가는 문제 | 0 |
| High | 키가 로그에 남거나, 실패가 수 시간 단위 지연·할당량 낭비로 번지는 문제 | 3 |
| Medium | 특정 조건에서 결과가 틀리거나 조용히 사라지는 문제, 비용 큰 비효율 | 11 |
| Low | 드문 입력, 문서·주석 불일치, 정리 대상 | 18 |

소비자 제약: quant-airflow 가 `DartScraper`·`DartQuotaExceededError`·`FinancialStatement`·`ReportType`·`SharesOutstanding`·
`NaverConsensusScraper` 를 쓴다. 아래 수정안은 이 이름들의 시그니처·필드를 바꾸지 않는다.

---

## 1. 치명적 버그와 엣지 케이스

### [High] H1. DART API 키가 로그에 남는다

- `src/krx_fundamentals_client/scrapers/base.py:79-86` — 재시도 경고가 예외 문자열 `e` 를 그대로 찍는다.
- `src/krx_fundamentals_client/scrapers/dart.py:299, 370, 427, 491, 551, 600, 634, 680` — `logger.exception` 이 트레이스백을 찍는다.

DART 는 키를 쿼리 `crtfc_key` 로 받는다. 4xx·5xx 면 `httpx.HTTPStatusError` 메시지에
`... for url 'https://opendart.fss.or.kr/api/fnlttSinglAcnt.json?crtfc_key=XXXX&corp_code=...'` 가 들어가고,
재시도마다 WARNING 한 줄, 마지막에 ERROR 트레이스백이 남는다. quant-airflow 처럼 태스크 로그를 보관·전송하는 환경에서
DART 5xx 한 번이 키를 3~4줄 남긴다. 별개로 `httpx` 자체 로거가 INFO 에서 요청 URL 을 찍으므로 문서로 알린다.

```diff
--- a/src/krx_fundamentals_client/scrapers/base.py
+++ b/src/krx_fundamentals_client/scrapers/base.py
+def describe_http_error(exc: BaseException) -> str:
+    """로그용 오류 요약. URL(쿼리의 API 키 포함)을 담지 않는다."""
+    if isinstance(exc, httpx.HTTPStatusError):
+        return f"HTTP {exc.response.status_code}"
+    return type(exc).__name__
@@
                 logger.warning(
                     "[%s] %s %s attempt %d failed: %s, retry in %.1fs",
-                    self.source, method, url, attempt, e, wait,
+                    self.source, method, url, attempt, describe_http_error(e), wait,
                 )
--- a/src/krx_fundamentals_client/scrapers/dart.py
+++ b/src/krx_fundamentals_client/scrapers/dart.py
-        except Exception:
-            logger.exception("[dart] Failed to fetch financials for %s/%d/%s", ticker, year, report_type)
+        except Exception as e:
+            logger.warning("[dart] Failed to fetch financials for %s/%d/%s: %s",
+                           ticker, year, report_type, describe_http_error(e))
```

검증: 목 500 응답 뒤 `caplog.text` 에 키 문자열이 없어야 한다.

### [High] H2. corpCode 다운로드가 실패하면 종목마다 다시 받는다. 24시간 갱신도 동작하지 않는다

`src/krx_fundamentals_client/scrapers/dart.py:335-342` (`_get_corp_code`), 호출처 `dart.py:473`(배치), `:410` 등.

- `_get_corp_code` 는 `_corp_map` 이 **비었을 때만** `load_corp_codes` 를 부른다. 다운로드가 실패하면(틀린 키 010, 네트워크, 5xx)
  매핑이 빈 채로 남아, 다음 종목마다 수 MB ZIP 을 다시 받는다. `fetch_financials_batch` 2,600종목이면 2,600번,
  실패마다 재시도·백오프(약 17초)가 붙어 수 시간이 걸리고 매번 할당량을 쓴다.
- 반대로 한 번 받은 뒤에는 다시 부르지 않아, `load_corp_codes` 안의 24시간 만료가 일반 경로에서 발동하지 않는다
  (docs/architecture.md·README 의 "24시간 캐시" 설명과 다르다). 하루 넘게 사는 인스턴스는 신규 상장을 못 본다.
- 새 인스턴스에서 `asyncio.gather` 로 동시에 부르면 모두 빈 매핑을 보고 동시에 ZIP 을 받는다.

```diff
--- a/src/krx_fundamentals_client/scrapers/dart.py
+++ b/src/krx_fundamentals_client/scrapers/dart.py
+CORP_MAP_TTL = timedelta(days=1)
+CORP_MAP_RETRY_AFTER = timedelta(minutes=5)
@@ def __init__(self, api_key: str) -> None:
         self._corp_map_loaded_at: datetime | None = None
+        self._corp_map_attempted_at: datetime | None = None
+        self._corp_map_lock = asyncio.Lock()
@@
     async def _get_corp_code(self, ticker: str) -> str | None:
-        if not self._corp_map:
-            await self.load_corp_codes()
+        async with self._corp_map_lock:
+            if self._corp_map_due(datetime.now()):
+                self._corp_map_attempted_at = datetime.now()
+                await self.load_corp_codes()
         code = self._corp_map.get(ticker)
```

`_corp_map_due` 는 "매핑이 신선하지 않고(비었거나 24시간 지남), 최근 5분 안에 시도한 적도 없을 때" True.
호출자가 직접 채운 매핑(`_corp_map` 설정, `loaded_at` 없음)은 신선한 것으로 본다(기존 동작 유지).

### [High] H3. 4xx 도 재시도하고, 마지막 실패 뒤에도 잠든다

`src/krx_fundamentals_client/scrapers/base.py:73-87` (`_request`).

- 401·403·404 같은 클라이언트 오류는 다시 보내도 같다. 그런데도 3번 시도하고 사이마다 2·4·8초를 쉰다.
- 세 번째 실패 뒤에도 약 8초를 더 쉰 다음 예외를 올린다. 이 대기는 아무 의미가 없다.
- 결과: 잘못된 6자리 코드 하나에 약 17초(`get_ratios`), KRX 403 이 `KrxBlockedError` 가 되기까지 약 21초,
  테스트도 재시도 경로에서 실제로 잔다.

```diff
--- a/src/krx_fundamentals_client/scrapers/base.py
+++ b/src/krx_fundamentals_client/scrapers/base.py
+#: 다시 보내면 결과가 달라질 수 있는 4xx — 나머지 4xx 는 바로 올린다.
+RETRYABLE_4XX = frozenset({408, 429})
@@
             except (httpx.HTTPStatusError, httpx.RequestError) as e:
                 last_exc = e
+                if isinstance(e, httpx.HTTPStatusError):
+                    code = e.response.status_code
+                    if 400 <= code < 500 and code not in RETRYABLE_4XX:
+                        raise
+                if attempt >= self.max_retries:
+                    break
                 wait = 2**attempt + random.random()
```

quant-airflow 영향: DART 는 오류를 보통 200 + status 코드로 주므로 경로가 거의 같다. 4xx 를 만나면 더 빨리 `None` 이 된다.

---

### [Medium] M1. `resp.json()` 이 try 밖이라 HTML 응답 하나가 배치 전체를 깬다

`src/krx_fundamentals_client/scrapers/dart.py:373, 433, 497, 557, 605, 639, 685`.
DART 가 점검·방화벽 HTML 을 200 으로 주면 `JSONDecodeError` 가 그대로 나가고, `fetch_financials_batch` 는 이미 모은 청크까지 버린다.

```diff
-            data = resp.json()
+            try:
+                data = resp.json()
+            except ValueError:
+                logger.warning("[dart] %s non-JSON body (HTTP %s)", context, resp.status_code)
+                continue  # 단건 메서드는 return None
```

### [Medium] M2. DART 전송 실패가 "공시 없음"과 같은 `None` 이 된다

`src/krx_fundamentals_client/scrapers/dart.py:426-431, 490-495, 550-555`. `on_status` 콜백이 불리지 않아
quant-airflow 가 013(공시 없음)과 진짜 실패를 가르지 못한다. 발행주식수는 사업보고서 조회가 일시 실패하면 3분기 보고서 값을 돌려준다.

```diff
-        except Exception:
-            logger.exception(...)
-            return None
+        except Exception as e:
+            if on_status is not None:
+                on_status("transport", f"{context}: {describe_http_error(e)}")
+            logger.warning("[dart] %s transport failure: %s", context, describe_http_error(e))
+            return None
```

`fetch_shares_outstanding` 은 전송 실패면 다음 보고서로 넘어가지 말고 `None` 으로 끝낸다.

### [Medium] M3. 할당량이 중간에 떨어지면 이미 받은 결과를 버린다

- `src/krx_fundamentals_client/scrapers/dart.py:463-513` — 27개 청크 중 20번째에서 020 이면 앞의 약 1,900건이 사라진다.
- `src/krx_fundamentals_client/easy.py` `_dart_by_year`, `src/krx_fundamentals_client/cli.py` `run_financials` 의 `except DartQuotaExceededError` — 받은 해·종목을 버린다.

```diff
 class DartQuotaExceededError(Exception):
+    #: 한도 소진 전까지 받은 결과(있으면). 배치는 dict, 연도 루프는 list.
+    partial: dict | list | None = None
@@ fetch_financials_batch
-            if not self._check_response(data, context, on_status=on_status):
+            try:
+                ok = self._check_response(data, context, on_status=on_status)
+            except DartQuotaExceededError as e:
+                e.partial = result
+                raise
+            if not ok:
```

CLI 는 `found` 를 먼저 출력하고 한도 안내 뒤 종료 코드 1.

### [Medium] M4. 최대주주 목록에 합계 행("계")이 섞인다

`src/krx_fundamentals_client/scrapers/dart.py:644-647`. `hyslrSttus.json` 은 끝에 `nm == "계"` 합계 행을 준다(DART 문서 기준, 실응답 표본으로는 미확인).
`ownership_pct` 를 더하면 이중 계산된다.

```diff
-            if not name:
+            if not name or name.replace(" ", "") in ("계", "합계"):
                 continue
```

### [Medium] M5. CI 토큰 권한과 배포 액션이 고정돼 있지 않다

`.github/workflows/ci.yml`(최상위 `permissions` 없음), `.github/workflows/publish.yml`(`pypa/gh-action-pypi-publish@release/v1` 브랜치 ref, `pip install build twine` 무고정).
`id-token: write` 를 가진 잡에서 변경 가능한 ref 를 쓰면, 그 액션이 오염됐을 때 PyPI 토큰을 발급받을 수 있다.

```diff
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
+permissions:
+  contents: read
--- a/.github/workflows/publish.yml
+++ b/.github/workflows/publish.yml
-        uses: pypa/gh-action-pypi-publish@release/v1
+        uses: pypa/gh-action-pypi-publish@<commit-sha> # release/v1
```

`release` environment 에 필수 리뷰어, `v*` 태그 규칙도 권한다(저장소 설정).

### [Medium] M6. 영어 Windows(cp1252) 에서 CLI 가 한글 때문에 죽는다

`src/krx_fundamentals_client/cli.py` `stdout_needs_ascii`(막대 글자만 검사). 리다이렉트·레거시 콘솔이 cp1252 면 표 라벨·stderr 안내·`--json`(ensure_ascii=False)이 `UnicodeEncodeError`.

```diff
 def main(argv=None) -> int:
+    for stream in (sys.stdout, sys.stderr):
+        if hasattr(stream, "reconfigure") and not _can_encode(stream, "가"):
+            stream.reconfigure(encoding="utf-8")
```

---

## 2. 성능과 리소스 병목

### [Medium] M7. 동기 헬퍼 호출마다 corpCode ZIP 을 다시 받는다

`src/krx_fundamentals_client/easy.py` `open_dart`. 노트북에서 10종목을 반복하면 ZIP 다운로드·파싱 10번(각 1~2초 추정, 할당량 1회).
키별 모듈 캐시(키 하나당 한 항목)로 줄인다.

```diff
+_CORP_CACHE: dict[str, tuple[dict[str, str], datetime]] = {}
 async def open_dart(api_key: str) -> DartScraper:
     dart = DartScraper(api_key=api_key.strip())
+    if (hit := _CORP_CACHE.get(dart.api_key)) and datetime.now() - hit[1] < CORP_MAP_TTL:
+        dart._corp_map, dart._corp_map_loaded_at = hit
     ...
+    _CORP_CACHE[dart.api_key] = (dart._corp_map, dart._corp_map_loaded_at)
```

### [Medium] M8. `--financials` 가 종목×연도마다 단건 호출한다

`src/krx_fundamentals_client/cli.py` `run_financials`. 3종목×5년 = 15회(할당량 15). `fetch_financials_batch` 로 연도당 1회(5회)면 된다.

```diff
-        for q, code in targets:
-            statements = [await dart.fetch_financials(code, y) for y in span]
+        codes = [c for _, c in targets]
+        by_year = {y: await dart.fetch_financials_batch(codes, y) for y in span}
+        for q, code in targets:
+            statements = [by_year[y][code] for y in span]
```

### [Medium] M9. `NaverScraper.fetch_batch` 가 완전히 순차다

`src/krx_fundamentals_client/scrapers/naver.py:201-228`. 종목당 요청 2개 × 평균 0.65초 쓰로틀 → 21종목 약 30초.
기본값을 바꾸지 않는 opt-in 동시성(세마포어)으로 줄인다. 무제한 `gather` 는 쓰로틀을 무력화하므로 쓰지 않는다.

```diff
-    async def fetch_batch(self, tickers: list[str]) -> list[InvestmentRatio]:
+    async def fetch_batch(self, tickers: list[str], concurrency: int = 1) -> list[InvestmentRatio]:
+        sem = asyncio.Semaphore(max(1, concurrency))
+        async def one(t: str) -> InvestmentRatio | None:
+            async with sem:
+                return await self.fetch_stock_info(t)
+        got = await asyncio.gather(*(one(t) for t in tickers))
+        results = [r for r in got if r is not None]
```

### [Medium] M10. corpCode XML 을 이벤트 루프에서 한 번에 파싱한다

`src/krx_fundamentals_client/scrapers/dart.py:304-312`. `zf.read` 로 XML 전체(수십 MB 추정)를 읽고 `ET.fromstring` 으로 트리 전체를 만든다.
그동안 루프가 멈춘다(추정 0.5~1.5초, 순간 메모리 수백 MB).

```diff
+def _parse_corp_zip(content: bytes) -> dict[str, str]:
+    mapping: dict[str, str] = {}
+    with zipfile.ZipFile(io.BytesIO(content)) as zf, zf.open(zf.namelist()[0]) as fh:
+        for _, el in ET.iterparse(fh):
+            if el.tag == "list":
+                stock, corp = (el.findtext("stock_code") or "").strip(), (el.findtext("corp_code") or "").strip()
+                if stock and corp:
+                    mapping[stock] = corp
+                el.clear()
+    return mapping
@@
-            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf: ...
+            mapping = await asyncio.to_thread(_parse_corp_zip, resp.content)
```

### [Low] L1. 동기 헬퍼에서 Ctrl-C 를 눌러도 진행 중인 조회가 끝날 때까지 기다린다

`src/krx_fundamentals_client/easy.py` `_run` 의 `with ThreadPoolExecutor(...)` — 빠져나갈 때 `shutdown(wait=True)`.

```diff
-    with ThreadPoolExecutor(max_workers=1) as pool:
-        return pool.submit(asyncio.run, coro).result()
+    pool = ThreadPoolExecutor(max_workers=1)
+    try:
+        return pool.submit(asyncio.run, coro).result()
+    finally:
+        pool.shutdown(wait=False, cancel_futures=True)
```

### [Low] L2. `BaseScraper` 에 `async with` 지원이 없다

`src/krx_fundamentals_client/scrapers/base.py:47-63`. 모든 호출자가 `try/finally: await close()` 를 써야 한다.

```diff
+    async def __aenter__(self) -> Self:
+        return self
+
+    async def __aexit__(self, *exc: object) -> None:
+        await self.close()
```

### [Low] L3. 한 인스턴스를 여러 이벤트 루프에서 쓰면 실패한다

`src/krx_fundamentals_client/scrapers/base.py:52-59`. `AsyncClient` 는 처음 루프에 묶인다. `asyncio.run` 두 번이면 "Event loop is closed".
`easy` 는 호출마다 새로 만들어 해당 없음. 문서에 한 줄 적는다.

---

## 3. 운영 안정성과 보안

- **시크릿 하드코딩:** 없다. 키는 인자(`DartScraper(api_key=...)`)와 CLI 의 `DART_API_KEY` 로만 들어온다. `DartKeyError` 메시지에 키가 들어가지 않는다.
- **키 로그 노출:** H1.
- **`.env` 와 `.gitignore`:** [Low] L4 아래.
- **타임아웃·재시도·백오프:** 타임아웃(DART·네이버 15초, KRX 30초)과 지수 백오프는 있다. 4xx 재시도·마지막 대기는 H3,
  호출 전체 마감 시간과 `Retry-After` 무시는 [Low] L5.
- **`print` 사용처:** 라이브러리 코드(`scrapers/`·`easy.py`·`frame.py`·`screening.py`)에는 없다. `cli.py` 의 `print` 는 사용자 출력(stdout)과
  안내(stderr)라 로거로 바꾸면 CLI 가 깨진다. `examples/`·`scripts/` 의 `print` 도 사용자 출력이다. 바꿀 대상 없음.

### [Low] L4. `.gitignore` 누락 항목

`.gitignore` 에 `.env.*`, `.superpowers/`, `.mypy_cache/`, `.coverage`, `htmlcov/`, `.ipynb_checkpoints/`, `.claude/settings.local.json` 이 없다.

```diff
+.env.*
+.superpowers/
+.mypy_cache/
+.coverage
+htmlcov/
+.ipynb_checkpoints/
+.claude/settings.local.json
```

### [Low] L5. 요청 전체 마감 시간이 없고 `Retry-After` 를 무시한다

`src/krx_fundamentals_client/scrapers/base.py:69-87`. 429 에 서버가 준 대기 시간을 따르지 않는다.

```diff
+                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429:
+                    wait = float(e.response.headers.get("Retry-After", wait))
```

### [Low] L6. `max_retries = 0` 이면 `raise None`(`TypeError`)

`src/krx_fundamentals_client/scrapers/base.py:87`.

```diff
-        raise last_exc  # type: ignore[misc]
+        if last_exc is None:
+            raise ValueError("max_retries must be >= 1")
+        raise last_exc
```

### [Low] L7. `parse_int("nan")` 이 `ValueError` 로 죽는다

`src/krx_fundamentals_client/scrapers/base.py:15-30`. `parse_float("nan")` 은 `nan` 을 돌려주고 `int(nan)` 이 터진다.

```diff
+import math
@@ def parse_float(value):
-        return float(text.replace(",", ""))
+        number = float(text.replace(",", ""))
+        return number if math.isfinite(number) else None
```

### [Low] L8. 네이버 실패 경고에 원인이 없다

`src/krx_fundamentals_client/scrapers/naver.py:160-162`, `:192-194`. 예외 종류가 남지 않아 일시 오류와 "종목 없음"을 로그로도 못 가른다.

```diff
-        except Exception:
-            logger.warning("[%s] Failed to search %r", self.source, query)
+        except Exception as e:
+            logger.warning("[%s] Failed to search %r: %s", self.source, query, describe_http_error(e))
```

---

## 4. 데드 코드와 의존성 정리

### [Medium] M11. 런타임 의존성 `beautifulsoup4`·`lxml` 을 아무도 import 하지 않는다

`pyproject.toml:15-16`. `src/`·`examples/`·`scripts/` 어디에도 `bs4`·`lxml` import 가 없다(`dart.py` 는 표준 `xml.etree`).
모든 설치(quant-airflow Docker 이미지 포함)가 두 패키지를 받는다. README 의 "의존성은 넷뿐" 문장도 함께 고친다. `uv.lock` 재생성이 필요하다.

```diff
 dependencies = [
     "httpx>=0.27.0",
-    "beautifulsoup4>=4.12.0",
-    "lxml>=5.0.0",
     "pydantic>=2.0.0",
 ]
```

### [Low] L9. 서버 시절 `scrape()` 계약이 남아 있다

`src/krx_fundamentals_client/scrapers/base.py:100-103`(추상), `dart.py:713-774`, `naver.py:230-241, 292-294`, `krx.py:346-376`(`_enrich_ratios`·`scrape`).
레포 안에서 부르는 곳이 없다. `DartScraper.scrape()` 는 매핑된 약 4천 종목 × 5회 ≈ 2만 회로 키 하루 한도에 가깝다. 공개 메서드라
quant-airflow 가 `.scrape()` 를 안 쓰는지 확인한 뒤 `DeprecationWarning` 으로 한 버전 예고하고 지운다.

```diff
     async def scrape(self) -> dict:
+        warnings.warn("scrape() 는 다음 버전에서 사라집니다", DeprecationWarning, stacklevel=2)
```

### [Low] L10. `BaseScraper.make_id`·`DartScraper.get_corp_map` 을 레포 안에서 쓰지 않는다

`src/krx_fundamentals_client/scrapers/base.py:95-98`(테스트만 사용, `hashlib` import 이유), `dart.py:331-333`. 공개 API 라 L9 와 같이 예고 후 정리.

### [Low] L11. 서버 시절 주석과 조용한 지표 대체

`src/krx_fundamentals_client/screening.py:5-6` 은 지워진 `services/cache.py` 를 가리킨다. `screening.py:78` 은
`RankingMetric.REVENUE`·`NET_INCOME` 을 조용히 `market_cap` 으로 바꾼다.

```diff
-# InvestmentRatio에 없는 지표(revenue, net_income)는 market_cap으로 대체한다 —
-# 기존 서비스 계층(services/cache.py)의 동작을 그대로 보존한 것.
+# InvestmentRatio 에 없는 지표(REVENUE·NET_INCOME)는 market_cap 으로 대체한다(경고).
@@ def rank_stocks(...):
-    attr = _RANKING_ATTR.get(metric, "market_cap")
+    attr = _RANKING_ATTR.get(metric)
+    if attr is None:
+        warnings.warn(f"{metric} 는 InvestmentRatio 에 없어 market_cap 으로 정렬합니다", stacklevel=2)
+        attr = "market_cap"
```

### [Low] L12. 어디서도 채우지 않는 모델 필드

`src/krx_fundamentals_client/models/schemas.py`: `InvestmentRatio.psr·pcr·roe·roa·debt_ratio·operating_margin·net_margin`,
`Company.sector·phone·listing_date`, `Shareholder.change_shares`, `Dividend.ex_dividend_date·payment_date`, `SectorOverview.company_count·avg_*`.
`Company.sector` 가 늘 비어 `screen_stocks(sector=...)` 는 이 라이브러리 데이터로는 절대 맞지 않는다. 공개 스키마라 지우지 말고 "항상 None/빈 값"으로 문서화한다.

### [Low] L13. ROE 필터가 네이버 데이터에서 늘 빈 결과다

`src/krx_fundamentals_client/screening.py:48-51`. 네이버는 `roe` 를 주지 않는다. `screen_stocks` docstring 에 적거나, 모든 행의 `roe` 가 `None` 이면 경고.

### [Low] L14. 종목명 해석이 두 벌이다

`src/krx_fundamentals_client/cli.py` `resolve` 와 `src/krx_fundamentals_client/easy.py` `resolve_ticker`. 애매할 때의 처리만 다르다.

```diff
-async def resolve_ticker(naver: NaverScraper, query: str) -> str:
+async def resolve_ticker(naver: NaverScraper, query: str, *, strict: bool = True) -> str | None:
```

### [Low] L15. 티커 정규식이 영문 6자도 코드로 본다

`src/krx_fundamentals_client/easy.py:30` `^[0-9A-Z]{6}$` — `"SAMSNG"` 이 검색 없이 코드로 들어가 "지표를 받지 못함" 경고만 남는다. 국내 단축코드는 숫자로 시작한다.
`$` 는 끝 개행 앞에서도 맞아 `"005930\n"` 도 코드로 본다(`tests/test_edge_easy.py` xfail).

```diff
-_TICKER = re.compile(r"^[0-9A-Z]{6}$")
+_TICKER = re.compile(r"\d[0-9A-Z]{5}")
@@ def is_ticker(query: str) -> bool:
-    return bool(_TICKER.match(query.upper()))
+    return bool(_TICKER.fullmatch(query.upper()))
```

### [Low] L18. 1억 미만 손실이 `-0억` 으로 찍힌다

`src/krx_fundamentals_client/cli.py:55-63` `_krw_eok`. 부호를 반올림 전 값으로 정해 `_krw_eok(-0.4)`·`_won(-3e7)`(3천만 원 손실)이 `-0억` 이 된다(`tests/test_edge_cli.py` xfail).

```diff
-    sign = "-" if value < 0 else ""
-    jo, eok = divmod(abs(round(value)), 10_000)
+    rounded = round(value)
+    sign = "-" if rounded < 0 else ""
+    jo, eok = divmod(abs(rounded), 10_000)
```

### [Low] L16. 서버 시절 빈 디렉터리 `src/krx_fundamentals_api/`

추적되지 않는 `__pycache__` 만 남은 로컬 디렉터리다. 패키징(`pyproject.toml:41`)에 포함되지 않는다. 로컬에서 지워도 된다.

### [Low] L17. 데이터 정확성 의심(실응답 확인 필요)

- `src/krx_fundamentals_client/models/schemas.py:61`, `dart.py:118-134` — `currency` 가 늘 `"KRW"`. DART 행의 `currency` 를 무시한다.
- `dart.py:106-108` — 반기·분기 보고서의 `thstrm_amount`(3개월)와 `frmtrm_amount` 기간이 다를 수 있어 분기 `*_yoy` 를 실응답으로 확인해야 한다.
- `src/krx_fundamentals_client/scrapers/krx.py:329-333` — `SectorOverview.total_market_cap` 이 원 단위로, `InvestmentRatio.market_cap`(억원)과 다르다(KRX 차단 중이라 영향 작음).

---

## 5. 패치 로드맵

H1·H2·H3 은 `fix/audit-critical-high` 에서 고쳤다(회귀 테스트: `tests/test_dart_corp_map.py`, `tests/test_edge_base.py`).

| 순서 | 묶음 | 항목 | 비고 |
|---|---|---|---|
| 1 | `fix/audit-critical-high` | H1, H2, H3 | quant-airflow 가 쓰는 시그니처 불변. 4xx 가 빨리 실패하는 것만 동작 차이 |
| 2 | DART 견고성 | M1, M2, M3, M4 | `on_status("transport", ...)` 는 quant-airflow 콜백이 모르는 status 를 받으므로 그쪽 확인 후 |
| 3 | 성능 | M7, M8, M9(opt-in), M10 | 쓰로틀 유지. 동시성은 세마포어로만 |
| 4 | 의존성·CI | M11(`uv lock` 필요), M5 | M11 은 lock 재생성이 필요해 로컬 실행 금지 기간에는 보류 |
| 5 | CLI·노트북 | M6, L1, L15 | good first issue 후보 |
| 6 | 정리 | L2~L14, L16~L18 | L9·L10 은 DeprecationWarning 한 버전 뒤 삭제 |

정적 테스트(감사 D): `tests/test_edge_*.py` 5개 파일, 194개. 위 L7·L15·L18 은 올바른 동작을 기대하는
`xfail(strict=False, reason="AUDIT: ...")` 6개로 고정했다. 고치면 XPASS 가 되므로 그때 마크를 지운다.

**처리 현황 (2026-12-07 추가).** 위 표의 2~5 와 L2·L3·L4·L5·L7·L15·L18 은 이슈 #35~#44 로 옮겨 모두 고쳤다
(PR #49~#57, 항목별 대응은 [ROADMAP.md](ROADMAP.md) "끝낸 것"). L7·L15·L18 의 `xfail` 6개는 PR #51 에서 지웠다.
M9 는 계획과 달리 요청 간격 유지를 `fetch_batch` 한 번 안으로 한정했다 — quant-airflow 가 한 인스턴스를
`Semaphore(8)` 로 나눠 쓰므로 인스턴스 전체를 줄 세우면 그쪽 수집이 약 8배 느려진다. 남은 것은 M5 일부와 L1·L8~L14·L17.

감사 A 가 `examples/`·`scripts/` 를 직접 열지 못해 그 두 디렉터리는 감사 B·C 의 읽기 결과만 반영했다.

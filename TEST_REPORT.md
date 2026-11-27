# Market Compass 0.2.0 — verification report

## Executed

- `python -m pytest -q`: **21 passed** (9 Phase 1 regression tests, 12 Phase 2 tests).
- `node --check frontend/app.js` and `node --check frontend/research.js`: passed.
- Uvicorn application startup and shutdown: passed (server logs show startup complete).
- FastAPI TestClient: requests for all ten chart timeframes, profile, peer and search endpoints, app assets, failure paths, health version, encrypted credentials, WebSocket and existing overview behavior passed.

### Quantitative and data checks

Known-value SMA/EMA, Wilder RSI/ATR, MACD and Bollinger calculations; RSI flat/rising/falling cases; Supertrend transitions; VWAP resets and missing volume; causal prefix invariance; invalid/duplicate/future OHLCV rejection; unit normalization; matching-period ROCE; daily range consistency and weekly aggregation; missing-data semantics; public-provider mock and cache reuse. The test fixtures are synthetic and are not investment evidence.

## Not verified / blocked

- Chromium launched, but navigation to localhost returned `net::ERR_BLOCKED_BY_ADMINISTRATOR`. Interactive desktop/mobile browser behavior, visuals and accessibility are therefore not end-to-end verified. `backend/tests/browser_research.py` is supplied for local execution. The original Phase 1 browser smoke is retained.
- The optional yfinance package was not installed in the authoring runtime. Real Yahoo Finance responses, broker credentials/entitlements, actual symbol availability, all-company fundamentals and exact market-data latency were not tested. Public tests use mocks.
- Docker execution and remote deployment not verified. No public URL was created.
- Not an audited multi-user production service. Full exchange master, exchange shareholding filings, live history/ticks, verified corporate-action dataset and true AI models are not delivered in this phase. No real market predictive accuracy has been calculated.

## Phase 3 validation — 2026-11-27

`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q backend/tests` returned **30 passed** (21 prior + 9 new), 8 benign LightGBM/sklearn feature-name warnings, 10.99s. Tests include causal feature prefix, malformed data/benchmark alignment, purged folds, causal LSTM windows, costs/tax, next-open nonoverlapping execution, zero-trade behavior, report API rejection of fixture and full 3-model synthetic run including SHAP. Separately `python -m ml.train --fixture --epochs 1 --output /tmp/mc3-validation/fixture_report.json` completed six folds, exit 0. No synthetic metric is claimed as market performance. Yahoo direct HTTPS request failed DNS; yfinance not installed in validation environment. No real backtest, live connection, browser E2E, Docker or deployment verified. Node syntax and Python compile checks performed. Full ML integration verified on local Python 3.13, sklearn 1.8.0, XGBoost 3.1.3, LightGBM 4.6.0, torch 2.10.0 CPU and SHAP 0.50.0.

## Phase 4 verification (2026-11-27)

- 41 pytest tests passed (30 inherited regression tests and 11 added Phase 4 tests); 18 LightGBM/sklearn feature-name warnings, no failures in the run. All frontend JavaScript files passed `node --check`.
- Tested native-model round trip and deterministic inference, historical input revision rejection, manifest tampering, isolated synthetic registry, risk sizing including fees, stop-first ambiguity, gap exits, no-entry gaps, target/time exits, expiry/calendar handling, completed-bar scanner and demo refusal, empty advisor/API validation/admin protection, and mocked forward plan creation/idempotence/settlement.
- No real historical market-data validation: DNS lookup of Yahoo Finance failed. No genuine model accuracy, profitable candidate, market backtest or intraday prediction is bundled. Fixture results never exposed as market data. Mocked passing eligibility is a software branch test, not market performance.
- Browser end-to-end, Docker build, actual market API entitlements, and public deployment not verified. Live exchange circuit/halts/news and long-horizon/intraday models not available. See PHASE4.md.

## Phase 5 — actual verification

Command: `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m pytest -q backend/tests`

Result: **55 passed, 18 warnings in 11.85s** (41 inherited + 14 new). Warnings are inherited scikit-learn LightGBM feature-name warnings. All frontend JS files passed `node --check`. Python module compilation and API HTML checks passed. Tests use temporary SQLite stores, fixtures marked in test code and mocked HTTP/SMTP transports; no real messages or model accuracy are produced.

New tests cover headline normalization/keyword boundaries/unsafe URLs and timestamps, hardened RSS parsing, deduplication, failure persistence, stale/missing news risk and calendar blocking, FinBERT output schema, date-only calendar, mocked NewsAPI/GNews/Finnhub, alert opt-in and dedup, mocked Telegram/WhatsApp request construction, mocked SMTP TLS and check-only behavior, API auth/rate limiting/offline defaults, imported events/plan expiry and provider failure. All passing.

Direct DNS resolution failed for economictimes.indiatimes.com, www.federalreserve.gov and huggingface.co (temporary failure in name resolution). Transformers is not installed in the test environment and checkpoint weights are absent; actual FinBERT inference is unverified. No external API credentials were provided; no actual delivery attempted. Browser end-to-end, Docker and public deployment not tested. No real news or sentiment accuracy values bundled. See PHASE5.md for details.

## Phase 6 — actual verification (2026-11-27)

- Full regression suite: **66 passed**, 18 inherited LightGBM/scikit-learn feature-name warnings (no failures). 11 new Phase 6 tests and 55 inherited tests.
- New tests cover FIFO partial sales, XIRR numerical examples and conservative rejection, atomic/idempotent CSV import, invalid prices/quantities, missing/synthetic/stale marks, ₹10 lakh virtual cash/fees/slippage, paper mark expiry, overselling/overspending, source-aware one-shot price crossings, cancellation, admin access, journal and quiz persistence, allocation and removal, mocked quote-based fills and concurrent cash serialization.
- All frontend JavaScript files passed `node --check`. FastAPI TestClient exercised new endpoints and static HTML. Uvicorn reached successful startup.
- Chromium launched but navigation to localhost returned `net::ERR_BLOCKED_BY_ADMINISTRATOR`. `backend/tests/browser_portfolio.py` is included for independent local verification; browser E2E and responsive layout remain unverified.
- Provider quote tests used explicit mocked fixture data. No real quote connection, live alert delivery, external FinBERT inference, market backtest, Docker runtime or public deployment verified. No financial accuracy or performance claims. No personal portfolio, actual quotes or synthetic performance report packaged.

# Phase 7 verification — 0.7.0 release candidate

The inherited Phase 1–6 sections above are historical. The final suite ran on Python 3.13.5 in the authoring runtime; the deployment recipe targets Python 3.12 (not independently executed here). Command:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q backend/tests
```

**Final result: 79 passed, 1 skipped, 0 failed, 18 warnings, 17.13 seconds.** The skipped test is the actual PostgreSQL/Redis integration round-trip; no services or driver packages were installed. The 18 warnings are inherited LightGBM/scikit-learn feature-name warnings, not assertion failures. Two inherited assertions were updated: Phase 6 accepts later health version phases, and the Phase 5 token-auth regression exercises private local mode because token-only public hosting is now rejected at startup. Phase 7 separately verifies rejection of insecure public startup and secure public-session cookies. The complete suite was rerun after fixing a new test fixture's missing parent directory.

## New automated coverage

- Anonymous requests blocked; root redirects to sign-in in account mode.
- Two-account watchlist and API credential isolation, including no fallback to shared operator credentials.
- Independent paper holdings and separate private AI plan history.
- Invalid-password handling, secret input redaction, stored session token hashes, logout revocation.
- CSRF origin denial; public startup configuration; HTTPS cookie and HSTS checks.
- WebSocket authentication; account preferences default off and isolated.
- PSI on known identical and shifted synthetic distributions; absence of drift reports shown as not checked.
- PostgreSQL/Redis round trip included but skipped without test service DSNs.

## Other observed checks

| Check | Result |
|---|---|
| JavaScript syntax | Passed (`node --check` on frontend JS) |
| Python compilation | Passed (`compileall` on backend, ml, deploy) |
| Local Uvicorn HTTP health | Passed, HTTP 200 with `{"status":"ok","version":"0.7.0","phase":7}` |
| YAML parsing | Passed for Compose and CI files; not runtime validation |
| Static frontend generator | Passed with `https://backend.example.invalid` as deliberately nonfunctional test hostname |
| Browser smoke | Blocked: Chromium `net::ERR_BLOCKED_BY_ADMINISTRATOR` on local URL and intercepted test URL |
| Real market data | Yahoo chart endpoint DNS resolution failed; yfinance not installed |
| Broker connectivity | Kite and Upstox DNS lookups failed |
| FinBERT model | Hugging Face DNS lookup failed; actual checkpoint inference not evaluated |
| Alert delivery | Telegram DNS lookup failed; no real messages sent |
| PostgreSQL and Redis | Drivers and services unavailable locally; CI integration test unexecuted |
| Docker | Executable unavailable; build/run not verified |
| CI on remote runner | Workflow supplied; not executed |
| Vercel / persistent backend | Vercel team access confirmed, backend hosting connection absent; no deployment created |
| Genuine model accuracy, returns and forward results | Not evaluated; no market metrics invented or included |

Software tests are not investment accuracy. No real-market dataset or trained market report is packaged. The release remains a local-first candidate pending independent security review, real data evaluation, integration/browser checks, and cloud deployment.

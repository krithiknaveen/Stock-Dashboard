# Phase 4 — model registry, swing paper advisor and scanner

Release 0.4.0 extends all previous phases. No broker order endpoint, automatic execution, or bundled model/market report. Default is HOLD. The 2026 NSE regular calendar is inherited; after 2026 planning is disabled until reviewed calendar code is updated. This is educational, private local research; not a production or SEBI-registered advisory platform.

## Run locally (Windows PowerShell)

From the extracted `market-compass` directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Preserve the existing `.env`, vault key and data directory when upgrading. Never commit credentials. Open http://127.0.0.1:8000. Choose **AI advisor & swing** or **Intraday scanner**. Public market data requires `ENABLE_PUBLIC_DATA=true` and network connectivity. The default offline overview still works. Model dependencies are required to read the registry and are not required for basic overview. `DATA_DIR` defaults to `data` when run from the project root; keep CLI and server working directory and settings consistent. No API key required for optional public historical adapter; provider terms and entitlements still apply.

## Train and register a model

Run a separate PowerShell window from the same directory. Start with an isolated software smoke run (not market data):

```powershell
.\.venv\Scripts\python.exe -m ml.advisor train --symbol TEST.NS --fixture --epochs 1
```

This writes only `data/fixture_registry/TEST.NS`; never populates the advisor or performance page. For actual market research, supply an NSE ticker and a split-free daily interval, using an exclusive end date. For example (dates illustrative):

```powershell
.\.venv\Scripts\python.exe -m ml.advisor train --symbol SBIN.NS --start 2020-01-01 --end 2026-11-27 --horizon 5 --threshold 0.70
```

Alternative: `--stock-csv stock.csv --nifty-csv nifty.csv` with `date,open,high,low,close,volume` columns; all dates ascending and stock dates present in benchmark. Do not use synthetic CSV as market data. CSV authenticity is not independently verifiable. Use `--reviewed` at training only after you personally confirm source, licensing, completed sessions, historical prices and corporate actions. This is an operator attestation, not an external audit. Do not use it to bypass failed data quality checks. Unreviewed models can be inspected but cannot produce candidates.

Training runs the Phase 3 walk-forward evaluator, evaluates the predeclared barrier rules on nonoverlapping OOS windows, then refits base models and calibration on purged latest available labels. Native XGBoost JSON, LightGBM text, PyTorch tensor-only LSTM state, and JSON scaling/stacking/return coefficients are stored with immutable version directories, normalized input CSV snapshots, OOS report, barrier scorecard and hash manifest. Current version pointer is updated atomically. Never load a registry from an untrusted source. Hashes detect corruption, not malicious modification by someone with filesystem access. Phase 3 performance page reads the last market report; the advisor reads all per-symbol registry reports. Previous versions remain on disk. Re-run for each symbol to compare candidates; ranking is by probability, not a statistically normalized cross-sectional investment score.

## Paper plan inference and outcomes

After the scheduled market close and before the next scheduled open, obtain the latest completed daily bar. Use the same source and start date as training, extending the end date to include the latest completed session. Review the updated data before adding `--reviewed`:

```powershell
.\.venv\Scripts\python.exe -m ml.advisor plan --symbol SBIN.NS --start 2020-01-01 --end 2026-11-28 --reviewed
.\.venv\Scripts\python.exe -m ml.advisor settle --symbol SBIN.NS --start 2020-01-01 --end 2026-11-28 --reviewed
```

Use the appropriate dates when running. These commands are manual, not scheduled. The latest expected session is computed from the inherited calendar, with 15:45 IST as conservative same-day data availability cutoff. Inference rejects a modified historical prefix or incomplete latest features; retrain if provider revisions occur. The next-open plan expires at 09:15 IST; the outcome is settled separately using completed daily bars. Each symbol/decision day is saved once, subsequent invocations return the same plan rather than overwriting it. Forward outcomes use a fixed ₹10 lakh illustrative capital and 1% risk, independent per plan, not a combined portfolio or actual fill. Historical replay uses a sequential capital balance and skips overlapping full horizon windows. Saved plans and outcome JSON are under `data/plans`; they are local private records. No outcome is invented when bars are missing; unresolved entries need reviewed complete data. Do not edit data files or run parallel CLI writers. No scheduler, brokerage ticket, alerts, cross-portfolio accounting or market-depth execution exists yet.

### Historical eligibility gate (not a guarantee)

- Explicit operator provenance review; no fixture registry access by advisor.
- At least 3 walk-forward folds, 200 directional OOS samples, better accuracy than the training-majority baseline.
- At least 30 completed nonoverlapping barrier trades, observed net trade win rate at least 70%, positive cumulative net replay return. These are engineering defaults, not established optimal thresholds; gate selection on OOS data can create selection bias. An untouched prospective period is still needed.
- Model input end within 30 calendar days; latest stock/benchmark day equal to expected last completed session. Final model P(up) at least the predeclared 70% (configurable up to 95%) and expected gross fixed-horizon return positive. No live quote or event clearance. Output is always paper research only even if all gates pass.
- Abstain if latest daily range exceeds 5% of close or recent daily-return volatility exceeds 4% (20 bars); this is a heuristic, not a complete event risk system. Calendar is regular schedule only. Missing live exchange halts, circuits, news, spread and liquidity mean no live BUY/SELL signals.

### Fixed paper strategy and risk

For a reference close R, entry zone is 0.995R–1.005R; stop 0.98R; target 1.04R; valid only at next session open. Skip if open outside zone; market slippage may move simulated fill outside raw zone. Stop-gap exits at the opening price minus slippage; target gaps conservatively fill at target minus slippage. If both hit on a daily candle, stop first. Otherwise exit at horizon close. 2–20 session model horizon. Price levels are not tick-rounded broker orders. No fills guaranteed; no volume/queue model. Fees and conservative tax reserve follow Phase 3 configurable delivery assumptions (not updated or independently reverified in Phase 4). Stop risk includes estimated fees and slippage but excludes gap loss. Risk controls default 1% per idea, maximum 2%, allocation cap 20%, self-reported daily loss cutoff 2% and existing single-name exposure. UI quantity estimates may differ from fixed scorecard assumptions. No real risk enforcement over broker account.

### Intraday scanner

`GET /api/advisor/scanner/{ticker}` uses optional Yahoo five-minute candles; only complete, contiguous regular-session bars today, earliest 09:15. It checks 15-minute opening range, last up-to-20-bar breakout/breakdown, volume >=2x prior available average, 30-minute absolute momentum >=1%, and opening gap >=1% if a prior closing bar is present. Timestamp and age shown, latency unknown; >20-minute age marked stale. No new observations outside regular schedule or after 15:15 IST. Demo bars blocked. Scanner is on-demand per ticker, not exchange-wide streaming. No intraday probability, entry or exit instruction, as no intraday model is validated. Long-term fundamental ranking is also withheld (no point-in-time data or validated horizon).

## API and deployment

- `GET /api/advisor?capital=1000000&risk=0.01&daily_loss=0&existing_exposure=0&sector=IT` returns model diagnostics, current paper candidates, outcomes, and last 100 retrospective records per model. The last 200 forward plans are displayed. Admin token required when set. Public deployment flag requires token; do not expose the application to public networks before Phase 7.
- `GET /api/advisor/scanner/SBIN.NS` returns descriptive observations or abstention.
- Docker baseline: `docker compose up --build`. Optional ML build: set `INSTALL_ML=true` in shell or `.env` before building, then `docker compose up --build`. Model dependencies can be large. Run CLI inside the same container with `docker compose exec dashboard python -m ml.advisor ...`; use mounted data for CSVs. Docker not verified in the execution environment.

## Tests

`python -m pip install -r requirements-dev.txt -r requirements-ml.txt` then `python -m pytest -q backend/tests`. Tests use fixtures/mocks only. No real-data accuracy claim. See TEST_REPORT.md. For UI smoke testing run server and manually visit #advisor and #scanner; confirm HOLD/no records without market data, risk errors, mobile layout, and demo scanner refusal. Existing browser smoke tests cover earlier phases; no full Phase 4 browser automation was executed here.

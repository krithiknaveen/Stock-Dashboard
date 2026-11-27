# Phase 6 — Portfolio, paper trading and beginner academy

Release 0.6.0. This is a private, single-owner, local-first research application. All Phase 1–5 modules are retained. There are no broker order endpoints and no real-money execution. No market data, model weights, performance reports, personal holdings or credentials are shipped. Phase 6 adds no predictive models.

## Start on Windows

Extract the complete ZIP, open PowerShell in `market-compass`, then:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. The four new sidebar pages are My portfolio, Watchlist & alerts, Paper trading and Learn. No keys needed for ledger, manual paper practice or lessons. To enable optional daily public data install `requirements-public.txt` and set `ENABLE_PUBLIC_DATA=true`. ML and FinBERT dependencies are optional: see PHASE3–5 guides. If upgrading, stop the old server and back up its entire `data` folder (including encrypted settings and vault key) and `.env`, then preserve these in the new directory; merge new .env variables instead of replacing credentials. The new `portfolio.sqlite3` tables are created automatically. Never upload private data or .env to a public repository. Docker: `docker compose up --build` after creating .env; existing named volume preserves all data. Docker execution is not verified here.

## 1. Personal holdings and CSV

Enter historical buy and sell executions using exact NSE/BSE equity ticker (e.g. INFY.NS or numeric BSE code), date, quantity, executed price and total actual fees. An exact ticker can be entered outside the catalog, but marks and sector classifications are currently available only for the tracked NSE quote universe. No fabricated fallback values are allowed. A sale without sufficient prior holdings is rejected. Same-day executions follow input order; backdated entries are replayed chronologically. Only the last chronological real transaction can be deleted; keep an independent broker record and backups. No automated corporate actions, dividend, interest, transfers or income-tax reconciliation: do not use this as a tax ledger.

The downloadable blank CSV template has columns:

```csv
date,symbol,side,quantity,price,fee,note,request_id
```

`note` and `request_id` are optional. Each execution must have positive integer shares, positive INR price and nonnegative fees. Dates cannot be in the future. The import is all-or-nothing; repeated identical file text is deduplicated. For overlapping or modified CSV imports, supply unique stable request IDs per actual broker execution. Do not assume arbitrary broker contract-note CSV formats are supported. Limits: 500 rows per batch, 14,000 text characters and 16,384-byte global HTTP body limit (JSON escaping can reduce actual size), 10,000 stored transactions per ledger. The UI shows the last 500 transactions; full ledger remains in SQLite. Input date and trade ordering matter for FIFO, especially same-day sales. The example CSV is a header-only template, not fabricated holdings.

### Calculations

- Currency amounts are rounded half-up to integer paise. Purchase fees enter lot basis. FIFO consumption uses proportional basis, retaining paise remainder in the unsold lot; realized P&L = sale proceeds − sale fees − disposed lot basis. Unrealized P&L = eligible marked value − remaining basis. All P&L is before income tax.
- Real marks: timestamped provider observation up to 20 minutes old or daily bar with explicit session date up to four calendar days old; neither is a guaranteed live executable price or completed session. Future, stale, missing, non-INR and synthetic quotes are rejected. Marks earlier than latest remaining acquisition date are omitted. Portfolio totals, XIRR and weights are withheld if any open holding lacks an eligible mark. A warning identifies non-synchronous valuations. Provider timestamp/entitlement and corporate actions still require verification.
- XIRR is annualized money-weighted return for invested holdings: purchases (including fees) are negative external flows; sale proceeds net of fees are positive flows; terminal holding value is added at today's date. No idle cash account or dividends included. Rates solve discounted cash flows on a 365-day basis; require ≥30 days and a single cash-flow sign change (conservative unique-root rule). For open holdings all marks must be dated today; otherwise XIRR unavailable. Multiple sign changes may have multiple roots or valid roots that this version intentionally withholds. Extreme roots outside the bounded numerical search are withheld. Closed holdings can be evaluated without marks.
- Sector and stock weights use full marked holdings only. Unknown sectors are grouped explicitly. Effective number of stocks = 1 / sum(weight²), equivalent to the number of equally weighted stocks at that concentration; not a measure of correlation or a guarantee of diversification. Warnings at 20% single-stock cost/market weight and 40% sector weight are illustrative. Stress estimate assumes all marked stocks fall 10% simultaneously (not a forecast). No covariance/VaR, time-series beta, actual daily MTM, benchmark attribution, automated rebalancing or personalized investment advice.

## 2. Paper trading

The virtual account starts with ₹10,00,000, persists after restart and has its own transaction journal. The paper ledger is never merged with real holdings. Record a long-only simulated delivery buy/sell. Manual mode uses a user-specified fictional reference price and works offline. Provider mode uses a server-selected timestamped stock quote no older than five minutes, during a verified regular scheduled NSE session. It still is a hypothetical fill (no depth, bid/ask, liquidity, guaranteed live status, halt/circuit checks or exchange execution). Missing, demo, daily or stale quotes cannot fill provider-mode orders. All paper fills receive 0.05% adverse slippage per side and the illustrative Phase 3 delivery charge schedule (0.1% STT per side, exchange 0.00297%, SEBI 0.0001%, GST 18% on exchange/regulatory service charges, buy stamp 0.015%, sell DP ₹15.34, zero brokerage). These are configurable research assumptions in earlier backtester, fixed defaults in Phase 6, not current verified broker charges; no date-dependent fees or income-tax reserve in the paper account. Use contract-note fees for real records.

The server prevents overspending and overselling with a SQLite immediate write transaction. Request IDs prevent duplicate ledger writes; a reused ID with changed fields is rejected (including changed quote reference). Record hypothetical valuation marks manually, separately from market data; marks expire after 24 hours, no automatic use of demo/actual market prices for paper valuation. Open-position equity and unrealized P&L withheld without all marks. Cash balance and realized results are derived from saved integer-paise transactions. Today’s realized P&L, sale-level profitable fraction, cash after each fill, and FIFO realized P&L shown; these are simulated, not measured AI accuracy. Realized loss warning compares to 2% of starting virtual capital; does not count unrealized daily changes or enforce a daily lock. Overall starting-equity drawdown warning is not peak-to-trough drawdown. No portfolio equity history, dividends, tax reconciliation, order book, limit-order matching, automatic stop execution or direct linking of Phase 4 signals to this account. Phase 4’s separate scorecard still tracks historical and forward barrier outcomes. Journal reflections attach to a selected paper execution and persist. No reset button; use a separate disposable DATA_DIR to start a new practice account.

## 3. Watchlist and alerts

Save or remove symbols and research notes. A real observed mark is shown if eligible, otherwise unavailable. Set one-shot threshold crossing (above/below). Alerts are supported for tracked stocks only; requires two distinct, increasing-timestamp provider observations from the same source; first sets baseline. A source switch resets baseline. A daily or demo quote never triggers an alert. No exact 15-minute/live claim, crossings between samples can be missed; this is not tick streaming. Alerts fire once, persist and appear in the Phase 5 notification centre; cancel before firing if desired. Crash between recording alert and notification is recoverable through deterministic notice key on next check. Manual Check configured quotes now runs a check. Optional automatic checks:

```env
ENABLE_PRICE_ALERT_SCHEDULER=true
PRICE_ALERT_SECONDS=120
```

Server must remain running. Existing quote cache (≥30 seconds) and provider quotas apply. Phase 5 external dispatch stays disabled unless explicitly enabled; then new price notices can also go through configured Telegram, email or WhatsApp, subject to existing opt-in/credentials and 30-minute delivery eligibility. No messages sent during tests. Single worker recommended. Notification sender may accept rather than actually deliver. See PHASE5.md.

## 4. Learn

12 original lessons, each with a server-graded quiz and persisted completion after correct answer; 23 searchable glossary definitions. Topics: shares/exchanges, demat, candles, indicators, risk, fundamentals, diversification, SIP, returns, Indian costs/tax concepts, scams and paper trading/AI confidence. No real or hypothetical accuracy portrayed as guaranteed. Existing indicator tooltips retained. Quiz completion is single-owner local progress, not a professional credential.

## 5. Local security, storage and testing

All Phase 6 endpoints use the existing private/admin token gate. For local loopback only you may leave token unset; configure `ADMIN_TOKEN` for private network use, enter it in each new screen's password field. `PUBLIC_DEPLOYMENT=true` without token disables private APIs. Do not expose the service to the internet until Phase 7. No individual user accounts or tenant isolation, portfolio database is not encrypted at rest (OS file permissions only; credential vault remains encrypted), no backup UI, no automated corporate actions. Store data folder securely and back up while server stopped; restore only to trusted deployment. No API keys sent to browser. No new paid dependencies.

Run `python -m pip install -r requirements-dev.txt -r requirements-ml.txt` then `python -m pytest -q backend/tests`. Optional browser smoke: install playwright, `python -m playwright install chromium`, start server with fresh disposable DATA_DIR and all providers disabled; `python backend/tests/browser_portfolio.py`. It writes practice trades and progress, so never use on your actual ledger. Authoring environment blocked Chromium navigation (`ERR_BLOCKED_BY_ADMINISTRATOR`); no browser end-to-end result asserted. External data connections and prediction performance remain unverified.

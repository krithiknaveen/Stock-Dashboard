# Market Compass — 0.7.0 release candidate

A local-first Indian retail market research and simulation dashboard. **Release 0.7.0** retains Phases 1–6 and adds invite-only accounts, per-account storage, optional PostgreSQL sessions and Redis rate limits, staged model maintenance, and deployment configurations. **Read [PHASE7.md](PHASE7.md) first** for current setup, account migration, security limitations and deployment. Earlier sections below document prior phases; the Phase 7 guide supersedes token-only public hosting instructions. No genuine market evaluation report or verified deployment URL is bundled. No automatic broker order execution.

## New in Phase 3: model evaluation

Read [PHASE3.md](PHASE3.md) for the complete training instructions, cost/tax model, report interpretation and limitations. Install `requirements-ml.txt` for training; the web server does not need ML dependencies to read reports.

## New in Phase 2: stock research

1. Start the server as described below, then choose **Stock research** in the sidebar. Try `INFY.NS`, `TCS.NS`, or `RELIANCE.NS`. Global search and stock-mover links also open stock research.
2. Choose a chart interval or range. The chart shows the **last available bar close**, not an executable live quote. Zoom with buttons or scroll, drag to pan, hover to inspect OHLCV, or focus the chart and use arrow keys and +/−. Toggle price overlays; RSI and MACD appear underneath. Volume is shown beneath candles.
3. Read the rule-based summary and indicator tooltips. Check company accounts, ownership, analyst estimates, news, and corporate actions where available. Click **Load peers** to request up to three same-sector catalog companies. Missing values are dashes.
4. For real public data, install `requirements-public.txt`, set `ENABLE_PUBLIC_DATA=true` and restart. Enter an exact NSE (`.NS`) or BSE (`.BO`, often numeric scrip code) ticker. The bare symbol defaults to NSE. The demo supports the tracked NSE catalog only. Search suggestions are local catalog entries, not a full exchange instrument master.

### Phase 2 provenance and limits

- Synthetic price paths are deterministic, fixed to historical fictional dates through December 2024; daily ranges share a path, and the weekly demo aggregates it. Intraday examples are separate simulations, not resamples of that path or Phase 1 example quotes. Synthetic history is not market data and must never enter a real backtest. Demo company accounts, headlines and estimates are deliberately absent.
- Public history is requested with `auto_adjust=False`, `actions=True`; provider split conventions remain, dividends are not reinvested, and the latest bar may be incomplete. This is not a point-in-time, corporate-action-verified training dataset. No guaranteed delay or real-time label. In research public mode, a provider error returns a visible error rather than substituting synthetic data. Overview keeps its separately labeled Phase 1 behavior.
- 1m uses 5 days of available provider history; 5m/15m/1h use about one month; Daily, 1M, 3M, 6M and 1Y use up to two years of daily history with respectively 250, 22, 66, 132 and 252 visible bars; 5Y uses up to 260 weekly bars. Approximate trading-bar ranges are not exact calendar spans. Short listings and provider limits can reduce history. Indicators use the earlier available bars for warm-up; period values always mean bars, not days. Session VWAP starts at the first available intraday bar and resets by IST date; missing initial session data can make it partial. Missing volumes invalidate subsequent VWAP within that session. Support/resistance are rolling 20-bar extrema, not predicted levels.
- Public fundamentals are current provider snapshots, not publication-timestamped filings. ROCE uses annual EBIT / average (assets minus current liabilities) across matching annual endpoints for non-financial companies; unavailable if inputs missing. Debt/equity is normalized to a ratio, yields and ownership to percentage points. Analyst targets are third-party estimates; no freshness guarantee. Promoter holdings are not inferred from insider holdings. Full exchange shareholding patterns, validated promoter holdings, full corporate-action coverage, full universe search, broker historical candles, tick streaming and FinBERT sentiment are not included in this phase.
- The public Yahoo integration was checked against the upstream documentation (https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html and https://ranaroussi.github.io/yfinance/reference/api/yfinance.Ticker.html), but live requests were not verified here. History is cached 5 minutes and profile 1 hour in a bounded per-process cache. These are cache TTLs, not provider latency. The synchronous optional provider can be slow, and company profiles have no enforced overall deadline; a production-grade queue/timeouts are future work. Peer retrieval is intentionally on demand.
- No AI forecast, investment rating, model accuracy or trading signal is generated. The beginner summary describes observed indicators and ratio meanings; it does not assign a misleading company health score.

### New API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/research/search?q=infosys` | Catalog name/symbol search |
| `GET /api/research/history/INFY.NS?frame=1Y` | OHLCV, aligned indicators, notes, provenance and actions |
| `GET /api/research/profile/INFY.NS` | Fundamentals, quarterly income statement, company headlines and ownership/analyst snapshot |
| `GET /api/research/peers/INFY.NS` | On-demand limited peer comparison |

## 1. Start on Windows (no API keys required)

1. Install Python 3.12 or 3.13 from https://www.python.org/downloads/ (select **Add Python to PATH**). Extract the ZIP into a normal folder.
2. Open PowerShell or Command Prompt in the extracted `market-compass` folder (the folder containing `requirements.txt`). Run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

If you installed Python 3.13 instead, replace `-3.12` with `-3.13`. For Command Prompt, use `copy .env.example .env` in place of `Copy-Item`. You do not need to activate the virtual environment, install Node.js, sign in, or buy API access.

3. Open **http://127.0.0.1:8000** in your browser. Keep the terminal running. Ctrl+C stops the server.
4. To check the backend, open http://127.0.0.1:8000/api/health. If port 8000 is busy, use `--port 8001` and open that port instead. Do not double-click `index.html` because the API is served by FastAPI.

### macOS/Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### Docker alternative

Install Docker Desktop, copy `.env.example` to `.env`, then run `docker compose up --build`. Browse to http://localhost:8000. A named volume persists the encrypted credential database and its local key. `docker compose down` stops it; `docker compose down -v` deletes the persisted data. The image requires network access at build time. Docker is not available in the authoring environment, so this configuration is supplied but not executed there.

## 2. Connect data sources

The initial default is intentionally offline demo data. **Every demo price and sparkline is fictional**, not a historical or current market price. This mode never requires a network request to a quote provider.

### Public-data mode without keys

Install `requirements-public.txt` instead of `requirements.txt` (or install it into the existing virtual environment), change `ENABLE_PUBLIC_DATA=true` in `.env`, restart the backend. The optional Yahoo Finance adapter downloads approximately one month of daily bars, caches results for 15 minutes and shows latest available close with the bar's session date. The **cache duration is not the exchange delay**. A daily bar can be incomplete during a session or stale; splits can distort unadjusted changes; this adapter is not a licensed guaranteed real-time feed. Missing instruments are individually marked demo. Public-data calls require internet access and Yahoo/provider terms must permit your use. No live public request was verified in the authoring environment.

### Broker and global providers

In **API settings**, enter credentials, click Save, then Test connection. The server never returns saved credential values. Broker access tokens can expire and must be renewed using the provider's official login flow; this release does not collect broker passwords or automate login. For convenience you can instead put values in `.env` and restart. Saved nonempty values override environment credentials. Clear saved removes database values only, not `.env` values. Treat the database, key and .env as secrets.

| Provider | Phase 1 support |
|---|---|
| Zerodha Kite Connect | Quote adapter for mapped Indian indices and sample NSE equities; API key + access token |
| Upstox | Quote adapter for mapped indices; access token |
| Twelve Data | Batched forex/crypto quotes, subject to supported symbols and plan |
| Alpha Vantage, Finnhub | Connection tests only; not used in overview |
| NewsAPI, GNews, FRED | Connection tests only; integration planned |
| OpenAI, Anthropic | Models-list connection test only; no LLM calls for explanations |
| Angel One, Dhan, Polygon/Massive, Trading Economics, Reddit, X | Explicit planned placeholders; disabled in UI |
| RBI DBIE, World Bank, NSE/BSE data services, RSS | Later data adapters, no connection or feed in this release |

Connection test checks expected response content, not a certification of quote freshness or exchange entitlements. The UI displays **Provider snapshot**, not Live, until a real-time entitlement and timestamp can be verified. It never labels an unverified feed as Delayed (15 min). Priority is Zerodha > Upstox > Twelve Data > optional public daily data > fictional demo. A provider may return only a subset; instrument mappings must be validated against the official instrument master before production use. Global indices, commodities and US yield currently use public daily bars if enabled; otherwise they are synthetic.

## 3. How to read the overview

- Indices: NIFTY 50 and SENSEX are baskets of shares, not individual stocks. India VIX indicates expected volatility, not whether the market will rise.
- Percentage change: `(latest / previous close - 1) × 100`. A missing previous close yields no change, not zero. For public daily bars this is change from the preceding available daily close; a partial bar may be present.
- Market breadth: advances, declines, unchanged in a **small tracked stock sample**, not the full market. Non-demo aggregates exclude fictional quotes and select the largest comparable provider/session bucket. This is not point-in-time full-market breadth.
- Heatmap: equal-weight mean percentage change of tracked stocks in each displayed sector. Not a sector-index return. Sample size is shown.
- Movers: positive and negative moves in the comparable sample; most active is ranked by reported volume only, when provided. Not exchange-wide top lists.
- USD/INR: rupees per dollar; global prices use native units and are not silently converted into INR. US 10Y yield change is relative percent change, not basis points.
- FII/DII, GIFT Nifty, 52-week highs/lows and exchange-wide breadth are explicitly unavailable until a verified feed exists.
- NSE status: ordinary equity schedule in IST, with the original published 2026 holiday calendar. Special sessions, circuit halts, later holiday changes and outages are not detected. For a future year the schedule is marked unverified; maintain the official holiday calendar before trading. Use `NSE_EXTRA_HOLIDAYS` for known additional closed days.
- Ctrl+K opens instrument search. This phase searches the bundled catalog only. Stock details come in Phase 2. Beginner mode hides source timestamp details that Pro mode reveals; all data-quality labels remain visible. Theme preference is stored locally, not API keys.

## 4. Architecture

```text
Browser (HTML + CSS + ES modules; zero build dependencies)
  | same-origin REST and WebSocket snapshots
FastAPI (async) -- short shared in-process snapshot cache
  |-- catalog + IST session schedule
  |-- broker/global quote adapters (httpx)
  |-- optional yfinance daily bars (worker thread, longer cache)
  |-- explicit fictional demo fallback
  |-- SQLite credential vault (Fernet encrypted values)
```

Frontend framework decision: Next.js was suggested, not mandatory. The authoring package registry was unreachable, so this release uses standard browser modules with a single origin and no JavaScript dependency installation. Migration to Next.js/TypeScript/Tailwind can be considered after confirmation. No React, shadcn, Redis, Celery or PostgreSQL in Phase 1. The WebSocket is a cached snapshot broadcast (30-second messages, typically 60-second source refresh), **not a broker tick stream**. No actual trade execution.

```text
market-compass/
  frontend/                HTML, CSS, JS
  backend/app/
    main.py                REST, WebSocket, snapshot aggregation, access guards
    catalog.py             Instrument catalog and symbol mapping
    calendar.py            NSE 2026 session calendar
    providers.py           Normalization, demo generator, external adapters
    settings.py            Credential vault and provider registry
  backend/tests/           Unit/integration and optional browser smoke tests
  .env.example             Configuration templates
  requirements*.txt        Python dependencies
  Dockerfile / compose.yaml
  README.md / PHASES.md / TEST_REPORT.md
```

API endpoints: `/api/health`, `/api/session`, `/api/overview`, `/api/settings`, `/api/settings/{provider}` (PUT), `/api/settings/{provider}/test` (POST), `/ws/market`. The API schema is at `/api/openapi.json`; interactive Swagger UI may be blocked by the restrictive content-security policy because its default assets use a CDN. The dashboard itself does not rely on a CDN.

## 5. Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q backend/tests
node --check frontend/app.js  # optional, only if Node is installed
```

Browser smoke test (optional): start a fresh demo-mode server, `python -m pip install playwright`, then `python -m playwright install chromium` and `python backend/tests/browser_smoke.py`. Set `SMOKE_URL` if the server is on a non-default port and `CHROMIUM_PATH` if using an installed Chromium executable. The script checks desktop/mobile, controls, search and settings. The authoring environment blocked Chromium loopback navigation; the browser test has not passed there. See TEST_REPORT.md.

## 6. Deployment and security boundaries

Phase 2 is suitable for a private local prototype, not an audited public multi-user production service. Keep the default loopback binding. Do not expose market data to the public without checking redistribution rights. For a private remote deployment use TLS and network/account-level access controls in addition to `PUBLIC_DEPLOYMENT=true`, a strong `ADMIN_TOKEN`, and a persistent data volume. Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Set `VAULT_KEY` **before** creating any saved credentials; do not rotate it without a migration. In a local install the generated Fernet key resides beside the encrypted database: encryption protects a database-only copy, not full server compromise. Back up both securely. No credentials in git or browser storage. Use a single server worker because cache and rate limit state are in-process. Public quote access is intentionally unauthenticated in this version; place the entire app behind private access before deploying it with licensed broker credentials. Optional login, per-user data isolation, distributed limits, audit logging, secret manager integration and threat model review are planned.

- **Render:** create a private-access web service from a private Git repository using Docker, add environment variables and persistent disk mounted at `/app/data`, set the port to 8000, check `/api/health`, ensure TLS and an access gateway. Without a persistent disk credential changes are not durable. WebSocket endpoint must be reachable. This is guidance, not a deployed service.
- **AWS:** run the container on an EC2 private host or ECS with a persistent volume, private network, HTTPS reverse proxy/ALB, access gateway and secrets manager. Do not directly expose port 8000. Configure trusted reverse proxy/host behavior and test same-origin checks. Production infra provisioning is Phase 7.
- **Vercel:** The current release is a long-running FastAPI process with WebSockets and writable state; deploying the whole service as stateless Vercel functions is not appropriate. Phase 7 can deploy the frontend to Vercel and the backend to Render/AWS with an authenticated HTTPS/WSS API and configured CORS or same-origin reverse proxy. Do not simply publish the frontend alone; it would not have a backend.

Official reference links: NSE calendar https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf ; NSE market timings https://www.nseindia.in/resources/exchange-communication-holidays ; NSE data policy https://www.nseindia.in/static/market-data/nse-data-policy ; Kite quotes https://kite.trade/docs/connect/v3/market-quotes/ ; Upstox quotes https://upstox.com/developer/api-documentation/get-full-market-quote/ ; Twelve Data https://twelvedata.com/docs . External provider docs and terms may change.

**Disclaimer:** Educational tool, not investment advice. Markets are risky; you can lose money. Past performance does not guarantee future results. Not SEBI-registered advice. Consult a SEBI-registered advisor.

### Phase 2 test commands

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Optional browser smoke: install `playwright`, run `python -m playwright install chromium`, start the local demo server in another terminal, then run `python backend/tests/browser_research.py` from the project root. The original `browser_smoke.py` covers Phase 1.

# Phase 5 — News, economic events and alerts (v0.5.0)

This is a private, local-first research release. It preserves Phases 1–4. No live market validation, sentiment accuracy, articles, calendar dates or market predictions are bundled. All test fixtures remain only in test code. No trade execution.

## Start on Windows

Extract the ZIP, open the market-compass folder in PowerShell, and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

If upgrading, keep the existing `.env` and `data/` folder; add only new configuration keys from `.env.example`. Never put real credentials in source control or a shared ZIP. For the UI only, `requirements-public.txt` suffices; installing ML dependencies is necessary for training and certain advisor registry views. Open http://127.0.0.1:8000. Choose **News & events** or **Notifications**. In offline defaults, the news page starts empty and the advisor withholds paper candidates. No scheduled network requests or external messages occur by default; a manual refresh explicitly queries configured providers. Settings connection tests are explicit network actions.

## Connect news providers

Set `ENABLE_NEWS_RSS=true` in `.env` for the Economic Times markets and Federal Reserve press release RSS adapters. Review each provider's terms before enabling; ET RSS is for individual/personal use, not public redistribution. Restart. Click **Refresh sources**. For other news, enter API keys in the encrypted API settings page or locally in `.env`. Configure NewsAPI, GNews or Finnhub as desired. Provider plans may impose delays, quota, historical restrictions, licensing or no access. Free RSS is not a guaranteed live feed. A connection test on a quote or headline endpoint does not prove news entitlements. Only headlines, links, publisher, timestamps, tags and model outputs are stored; no full articles or scraping. URLs must be HTTP(S), XML parsing rejects entities, responses are capped at 2 MB, requests have timeouts and do not follow redirects. Article timestamps must have explicit timezone; future-dated and missing-time items are excluded. Cross-source URL/title deduplication is exact, not semantic; near-duplicates may remain. Cached headlines survive failures and show cached/stale labels. Refresh replaces each source's current snapshot, not an exhaustive news archive. Disabled feeds are marked and excluded from risk checks after refresh.

Documentation sources: https://economictimes.indiatimes.com/rss.cms ; https://www.federalreserve.gov/feeds/feeds.htm ; https://newsapi.org/docs/endpoints/everything ; https://docs.gnews.io/endpoints/search-endpoint ; https://finnhub.io/docs/api/market-news .

## FinBERT (optional, CPU)

Install `requirements-news.txt` in the same venv. Download the official checkpoint separately on a network-enabled machine. Review the checkpoint license (noncommercial/share-alike conditions) and model/data terms; do not assume commercial redistribution rights. No model weights are shipped.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-news.txt
.\.venv\Scripts\hf.exe download ProsusAI/finbert --include "*.json" "vocab.txt" "model.safetensors" --local-dir data/finbert
```

If `hf.exe` is missing, install a current compatible `huggingface_hub` package or download the files from the model repository manually. Verify the official repository revision and safetensors checksum; record them with any evaluation. Configure:

```dotenv
ENABLE_FINBERT=true
FINBERT_MODEL_PATH=data/finbert
```

Restart and refresh. The adapter loads only local files, disallows remote custom code and requires safetensors. The three softmax scores must be valid and sum to one; headline sentiment is the argmax, and signed score is P(positive) − P(negative). These are uncalibrated model outputs, not confidence in a price direction. English headlines only are intended; no translation/language detection. The UI leaves unavailable scores blank. Cached results may persist after configuration changes; clear the intelligence snapshot DB (back up notifications and stop app first) when switching checkpoints, or use a new data directory. Actual weights and inference were not available here; tests check the score schema and failure handling, not model quality. No labeled local accuracy evaluation or sentiment-to-price backtest has been run. Sentiment is not an input to the existing price ensemble. Source: https://huggingface.co/ProsusAI/finbert .

## Calendar and intelligence

Add `FRED_API_KEY` for US release dates and `TRADING_ECONOMICS_KEY` for India/US macro events (subscription dependent). Calendar fetches are cached for six hours; default horizon 30 days, up to 500 displayed rows. Source-provided dates are displayed; naive timestamps are not assigned a timezone, so confirm times on the official link. Actual, forecast and previous values are shown only when supplied. Calendar coverage is not exhaustive; dedicated automatic earnings/IPO dates are pending. Use the empty `calendar.example.csv` to manually add verified RBI, budget, IPO, earnings or other official dates: fill date (YYYY-MM-DD), title, country, source_url, publisher, category and importance (1–3). Then:

```powershell
.\.venv\Scripts\python.exe -m backend.app.calendar_import calendar.example.csv --reviewed
```

Imports replace the previous operator calendar. The flag is your attestation, not independent verification. Links and dates are user supplied; the UI marks them unverified. Imported high-attention entries can block the advisor and trigger reminders but do not clear provider-coverage checks. Official links to RBI, Fed, MOSPI, SEBI and NSE are shown even if feeds fail. Docs: https://fred.stlouisfed.org/docs/api/fred/releases_dates.html ; https://docs.tradingeconomics.com/economic_calendar/country/ .

Keyword rules identify explicit aliases from the tracked company catalog, potentially relevant sectors, monetary policy, geopolitical, commodity, macro and corporate themes. Sector association is a conditional economic explanation, not proof of exposure or an impact forecast. High attention is a heuristic label, not a learned severity estimate. No causal market-impact model has been validated.

## Risk gate

The advisor API suppresses candidate display and the `ml.advisor plan` CLI suppresses new plans if the event gate blocks. Direct low-level `write_plan` remains a replay/test helper and must not be called as a production signal API. The descriptive intraday scanner remains non-actionable. The gate requires a successful India and global source retrieval within 30 minutes, with a headline no older than 24 hours for each. It requires a Trading Economics calendar retrieved within 24 hours with both India and US rows. Any high-attention headline within 6 hours or high-attention calendar entry dated today (IST) blocks the entire advisor. Rule coverage can be incomplete, false positives are expected, and date-only comparisons may miss local-date differences. This does not certify live exchange status, circuit limits or news coverage; passing the gate is not investment advice. Existing model, freshness and risk checks still apply. Plan settlement is not blocked by news. No automatic execution.

## Scheduled jobs

```dotenv
ENABLE_NEWS_SCHEDULER=true
NEWS_REFRESH_SECONDS=900
```

Restart. A single lifespan task refreshes immediately and then waits the configured interval (bounded to 5–60 minutes). It polls configured sources, updates sentiment if enabled, updates risk notices, creates high-attention calendar reminders and recent paper-plan expiry notices, then dispatches eligible alerts. Manual refresh is rate-limited and concurrent calls share a lock. This is a single-worker local scheduler, not a distributed job queue; use one Uvicorn worker, no autoreload for continuous operation. The process must stay running. Retraining, real-time price alerts, live inference and portfolio settlement schedules remain pending. No job runs when the local computer is shut down. News APIs may have request quotas; choose interval accordingly.

## External alerts: explicit opt-in

All channels are OFF by default. Only configure recipients who consent to receiving these messages. Set global `ENABLE_EXTERNAL_ALERTS=true` and the individual channel's enable switch (e.g. `ENABLE_TELEGRAM_ALERTS=true`). Do not enable for public deployment. Alert content includes recent high-attention headline, calendar notice, daily risk notice or recent plan-expiry warning. The notification center saves notices even if outbound delivery is disabled. No trading orders. Delivery history records accepted/failed_or_unknown/attempting; accepted is not a read receipt. There is no automatic retry for ambiguous delivery, protecting against duplicates. A notice/channel pair is atomically claimed before sending; crash can leave an attempting state. Only notices from past 30 minutes, latest 20 at a time. Alert delivery may incur provider charges. No bulk messaging or webhooks.

- Telegram: create bot with BotFather, start the chat, obtain bot token and numeric chat ID. Save `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`; test checks getChat, not message delivery. Enable `ENABLE_TELEGRAM_ALERTS`. Docs https://core.telegram.org/bots/api .
- Email: use SMTP host, TLS port 587 (STARTTLS) or 465, SMTP user, app password, from and to fields. Tests authenticate only; no email sent by test button. `ENABLE_EMAIL_ALERTS=true`. Custom SMTP hosts are deliberately disabled when PUBLIC_DEPLOYMENT=true; local deployment only. Use app password, not personal login password.
- WhatsApp: Meta Cloud API, business phone ID, valid access token, opted-in international recipient digits, approved template with exactly one body text parameter, language, and supported graph API version (e.g. as stated in your Meta account). Save `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_TO`, `WHATSAPP_TEMPLATE`, `WHATSAPP_LANGUAGE`, `WHATSAPP_GRAPH_VERSION`; then `ENABLE_WHATSAPP_ALERTS=true`. Test reads phone ID, not template permission or delivery. Meta may reject a template or recipient; fees apply. Docs https://www.postman.com/meta/whatsapp-business-platform/request/o65u5m5/send-message-template-text .

API keys saved via UI use inherited Fernet vault; `.env` values are plaintext local fallback. Protect data directory and key; separate key custody before any public deployment. Admin token required when configured. No login or per-user isolation yet.

## Docker

Existing Compose runs local only on port 8000. `INSTALL_ML=true` and `INSTALL_NEWS=true` optionally install heavy dependencies at build; these are build args passed from `.env`. Docker build was not executed here. Download the checkpoint separately into the persistent `/app/data/finbert` volume (or mount a private model directory), then set `FINBERT_MODEL_PATH=/app/data/finbert`. Run `docker compose up --build`. The scheduler operates only while the container runs.

## API

- GET `/api/intelligence`: source health, articles, calendar, risk gate, official links.
- POST `/api/intelligence/refresh`: refresh configured feeds (admin protected, manual 60s limit).
- GET `/api/intelligence/notifications`: last 100 notices and delivery attempts.
- POST `/api/intelligence/notifications/{id}/read`: persist read state.
- POST `/api/intelligence/test/{channel}`: credential check without sending.
- Existing `/api/settings` supports all new channels and Trading Economics. No secret values are returned.

## Testing

Run `python -m pip install -r requirements-dev.txt` plus ML requirements, then `python -m pytest -q backend/tests`. `TEST_REPORT.md` records actual run. The new browser interface passed syntax and HTTP HTML checks, not a browser end-to-end test. No verified live provider payload or notification delivery, no actual FinBERT checkpoint inference, no actual market-data model validation, no public deployment. The dashboard is a local research release, not production-grade. Phase 6 will add portfolio, watchlists/price alerts, paper cash ledger and a learning module; Phase 7 addresses secure public deployment and operational verification.

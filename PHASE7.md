# Market Compass 0.7.0 — Phase 7 release candidate

This package retains every Phase 1–6 module and adds invite-only accounts, per-account storage, database/cache integration hooks, a staged model maintenance workflow, a deployment generator, and a CI verification workflow. **It is a local-first release candidate, not a certified production financial product or a live deployment.** No real-market accuracy or provider success is bundled. No automatic real trades exist.

## 1. Start locally (Windows)

Extract the ZIP, open the `market-compass` folder in PowerShell and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Visit http://127.0.0.1:8000. Offline mode shows clearly fictional prices, real-holdings valuations remain unavailable without eligible observations, and the advisor abstains. No paid key is necessary to use Learn or manual paper trading. Do not expose the unauthenticated local server to your network or the Internet.

Optional market data: install `requirements-public.txt`, set `ENABLE_PUBLIC_DATA=true` in `.env`, restart. Optional ML: install `requirements-ml.txt`. Optional FinBERT: see PHASE5.md. See each previous phase guide for usage.

If upgrading, stop the existing server, make a protected backup of the entire existing `data` folder and `.env`, then merge the new variables rather than overwriting credentials. Use the same persistent storage location. Do not put these in a Git repository or upload them to Vercel.

## 2. Enable local accounts

Set in `.env`:

```dotenv
ENABLE_ACCOUNTS=true
PUBLIC_DEPLOYMENT=false
```

With the server stopped, create each account using the operator CLI. There is no public registration, password-reset or Google OAuth flow in this release. Passwords are entered without echo, must be 12–128 characters, and are scrypt-hashed with random salts.

```powershell
.\.venv\Scripts\python.exe -m backend.app.manage create-user you@example.com
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open the dashboard and sign in. The session is an opaque random cookie (`HttpOnly`, `SameSite=Strict`, 12-hour expiry, `Secure` for public hosting). Server stores a token hash, not the cookie. Logout revokes the token. Sessions are checked on authenticated APIs and WebSocket updates. Account Settings includes separate notification opt-ins. A server operator must also enable corresponding schedulers/channels. External alert recipients must explicitly consent; custom SMTP is disabled in account mode/public deployments to reduce SSRF exposure.

Account IDs are random, server-selected, never taken from a client path. Each user's vault, real holdings, paper account, watchlist, notifications, learned lessons and saved paper plans are in `data/users/<uid>/`. The account vault never falls back to operator API keys in the environment. Shared data comprises the public-data research cache, operator model registry, evaluation report and drift reports; these are intended as shared, nonpersonal research. No end user can upload arbitrary model files. The operator has filesystem access to all accounts. Keep the service as a single process and single replica. Account folders are not copied into a static host.

**Migration:** old unauthenticated single-owner data is not automatically associated with a newly created user. The app no longer reads old personal ledgers/plans when accounts are enabled. To migrate, export/re-import verified transactions (CSV template), or have an operator make a backup and perform a controlled offline move into the correct account directory; preserve vault key material if moving an old credential DB. Never move one owner's data into another user's directory. The source includes no automatic migration utility.

## 3. PostgreSQL and Redis (optional)

Install `requirements-production.txt` if using managed databases. Set `DATABASE_URL` to a PostgreSQL DSN and `REDIS_URL` to a Redis DSN. With both set, auth users, password hashes, sessions and alert preferences are persisted in PostgreSQL; Redis enforces atomic time-bucket rate limits. No configured service is silently replaced by an in-process alternative at startup. The ready endpoint (`/api/ready`, authenticated in account mode) checks the database and Redis.

**Scope:** personal transaction/notification/vault SQLite databases, market snapshot cache and model files have *not* been migrated to PostgreSQL or Redis. They require a durable private filesystem. This design does not support multiple application replicas. Database connection pooling, encrypted portfolio columns, Redis market-data caching, SQL migrations, worker coordination, MFA and password recovery remain production work.

To exercise both services on a machine with Docker Desktop, use local `compose.production.yaml`. Create URL-safe (letters/digits) random passwords, add `POSTGRES_PASSWORD` and `REDIS_PASSWORD` to `.env`, and keep `PUBLIC_DEPLOYMENT=false` for loopback testing. Never commit `.env`.

```powershell
docker compose -f compose.production.yaml up --build -d
docker compose -f compose.production.yaml exec dashboard python -m backend.app.manage create-user you@example.com
```

Open http://127.0.0.1:8000 and verify `/api/ready` after login. Use a protected backup of the filesystem volume and PostgreSQL. Redis holds rate counters only. Docker and the actual PostgreSQL/Redis services were not available in the authoring runtime. The optional integration test and GitHub Actions service configuration are included, not represented as passed.

## 4. Model evaluation and maintenance

See PHASE3.md and PHASE4.md for the full research methodology, costs, leakage controls and limits. The engine is long-only daily swing research, not an intraday or long-horizon model. It uses OHLCV-derived features; full point-in-time fundamentals, news/FinBERT, options, corporate-action adjustment and macro features are still outstanding. Reported splits reject a training interval; dividends and revised historical records require review. The official session calendar bundled covers 2026 only. Future years fail closed until a verified update is installed.

Train on a genuine historical dataset with legitimate usage rights and independently review provenance, complete sessions, corporate actions, benchmark alignment and model results. Do not use `--reviewed` on a fixture or unreviewed feed. Do not optimize thresholds on the final test sample; use an untouched prospective period. Examples below are demonstration symbols, not investment recommendations:

```powershell
.\.venv\Scripts\python.exe -m ml.advisor train --symbol SBIN.NS --start 2020-01-01 --end 2026-11-27
```

For a user-provided reviewed dataset use `--stock-csv` and `--nifty-csv` (daily date,open,high,low,close,volume). Yahoo data and CSV sources are labelled unverified by the application; reviewer attestations are not independent proof. The server displays actual report values only after a completed non-fixture run. Synthetic reports remain isolated. No historical financial report is included in the release.

A scheduled operator process can produce a drift diagnostic and train a *staged* model version (not automatically activated):

```powershell
.\.venv\Scripts\python.exe -m ml.maintenance --symbols SBIN.NS,INFY.NS --start 2020-01-01 --stage --interval-hours 168
```

Remove `--stage` for diagnostics only; omit `--interval-hours` for a single run. This process needs the same persistent `DATA_DIR`, ML dependencies and network access. Use only one maintenance process at a time. The stage registry is `data/maintenance/staging/registry`; the active registry is unchanged. Inspect the staged OOS metrics and data, then separately run the reviewed training command (manual activation; no automatic promotion). The drift dashboard reads `data/maintenance/<symbol>.json`. PSI compares up to 252 older reference feature observations with the latest 30 observations in nonoverlapping date windows; it reports the number of recent rows after training. It is a distribution diagnostic, not a prospective accuracy score. PSI >=0.25 is a heuristic warning; fewer than 100 reference or 30 recent rows yields insufficient evidence. Set `REQUIRE_DRIFT_CHECK=true` to block candidate publication if a version-matched diagnostic is missing, stale (>48 hours), insufficient or flagged. Run diagnostics daily when that gate is enabled. Training weekly with daily checks can use a separate scheduled invocation (ensure no concurrent writes per symbol). Drift does not establish predictive validity.

For authenticated per-user plan and settlement operations, a trusted server operator must supply `--account-email`:

```powershell
.\.venv\Scripts\python.exe -m ml.advisor plan --symbol SBIN.NS --start 2020-01-01 --end 2026-11-28 --account-email you@example.com --reviewed
.\.venv\Scripts\python.exe -m ml.advisor settle --symbol SBIN.NS --start 2020-01-01 --end 2026-11-28 --account-email you@example.com --reviewed
```

Use appropriate completed-session dates, not necessarily the example dates. Account-specific news risk controls must clear; old/stale plans remain in the private scorecard. No automatic inference/portfolio execution in this release. No investment signal is forced. Daily/weekly jobs require a running server or scheduler.

## 5. Hosting — backend first, then Vercel

Vercel is suitable for the static frontend. Do not run this app's SQLite files, persistent model registry or training scheduler in an ephemeral function filesystem. A persistent Python web service is needed first. Render can run Docker services with a persistent disk on paid plans; its disk limits that service to one instance. Read https://render.com/docs/disks and https://render.com/docs/docker and check the current pricing before provisioning. Do not buy resources unless authorized.

1. Create a private source repository from this folder, respecting `.gitignore`. Do not commit any secrets, personal records or training files containing restricted data.
2. Create a Render Docker web service from the repository using `Dockerfile.production`, attach a **persistent** disk at `/app/data` (must be writable by uid 10001), and use one instance. Set health check `/api/health`; configure the provider's secrets UI. Confirm logs show startup complete, and storage survives a restart. If using another Docker host, use an equivalent persistent mount. The app respects `$PORT`.
3. Set `PUBLIC_DEPLOYMENT=true`, `ENABLE_ACCOUNTS=true`, `DATA_DIR=/app/data`, `PUBLIC_ORIGIN=https://<your-final-frontend-domain>` and a valid persistent Fernet key (`VAULT_KEY`). Generate the key privately with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Do not regenerate it on each deploy. Keep it in the secret manager; protect backups. Set `DATABASE_URL` and `REDIS_URL` for private managed services with TLS as appropriate. Configure network access control. Enable only licensed provider feeds. Restrict or disable custom-host outbound services. Public startup fails if required auth/key/HTTPS-origin configuration is missing. The private single-owner mode is for loopback only.
4. Run the account CLI in a secure server shell with the same environment and storage. Verify `/api/health` over HTTPS returns `0.7.0`. Create a disposable test account, not a real-money account. On direct backend-only hosting use its exact HTTPS origin as `PUBLIC_ORIGIN`.
5. Prepare static frontend files for Vercel. From project root on your own workstation:

```powershell
.\.venv\Scripts\python.exe deploy/prepare_vercel.py https://YOUR-ACTUAL-BACKEND-HOST
cd vercel-site
npx vercel
```

The generator requires the actual HTTPS origin and creates `vercel.json` external API rewrites; it copies static frontend assets only. No keys or user data are placed in the Vercel directory. Choose the intended Vercel team/project, Framework Preset Other, no build command, root output. Set the exact resulting HTTPS frontend origin in backend `PUBLIC_ORIGIN`, restart the backend, and test preview login before promoting. See https://vercel.com/docs/routing/rewrites. Use the selected deployment's exact origin for mutations. The generated Vercel site disables the direct WebSocket and polls cached REST quotes, avoiding reliance on proxy WebSocket support. The native backend-hosted UI retains WebSockets. No wildcard CORS; browser requests remain same-origin through the proxy. Validate `Set-Cookie` and `Cache-Control: no-store` end-to-end; never cache authenticated API payloads at the CDN.
6. After verification, deploy the intended production project, update `PUBLIC_ORIGIN` to the production domain, and verify again. Use `npx vercel inspect <actual-url>` and visit the real app. Ensure no preview deployment is publicly accessible to unauthorized users. Production release requires successful browser tests, dependency review, backup restore test, database/Redis integration tests, real provider entitlements, risk/model review and a security review.

**Deployment outcome in this delivery:** Vercel team discovery succeeded, but no persistent Python backend connection was provisioned. No Vercel frontend was published against a nonexistent backend. There is no verified public URL. Install/connect Render in ChatGPT or provision an actual backend using the instructions above. Do not interpret example hostnames as working URLs.

## 6. Verification commands

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r requirements-ml.txt
.\.venv\Scripts\python.exe -m pytest -q backend/tests
```

Optional real database integration: install `requirements-production.txt`, set `TEST_DATABASE_URL` and `TEST_REDIS_URL` to **disposable test** instances, run `python -m pytest -q backend/tests/test_infrastructure.py`. The test creates an account and exercises preferences, session persistence and Redis limits. Never point this at production. CI is defined in `.github/workflows/verify.yml`; it has not been executed remotely here.

Browser tests: `pip install playwright`, `python -m playwright install chromium`; run a disposable authenticated service with `SMOKE_URL`, `SMOKE_EMAIL`, `SMOKE_PASSWORD`, then `python backend/tests/browser_phase7.py`. It records a watchlist item, checks the mobile viewport and logs out. Browser navigation in this environment is blocked by administrator policy, so no end-to-end browser pass is claimed. API tests and an actual local HTTP health check were performed independently.

## 7. Operational security and unresolved work

- Invite-only login, scrypt, hashed expiring tokens, explicit origin checks, TLS-required public config, security response headers, sanitized Pydantic input errors, and per-account directory selection are implemented. Local token-based mode is backward compatible. Do not treat these as a penetration-test or compliance certification.
- API credential vault uses Fernet. Ledger and notification contents are still stored in SQLite; use encrypted disk/storage, access restrictions, backups and retention controls. Multi-tenant SaaS-grade isolation, password recovery, MFA, audit event logging and full encrypted portfolio migration are not implemented. Keep deployments private and limited to trusted accounts until independently reviewed.
- API provider keys and recipient credentials belong in the authenticated Settings page or private server env for legacy local use. Shared operator env credentials are not automatically used by authenticated users. Provider connection tests only confirm expected endpoint responses, not rights to redistribute data or execution freshness. API adapters have partial provider coverage; see previous guides. Real network DNS probes failed locally, so no actual news, broker data, sentiment inference, or outbound alert success is claimed.
- No real market evaluation: network DNS failed and Yahoo adapter is not installed in this runtime. Real market accuracy, 70–75% target, calibration, and financial results are not established. Synthetic tests validate software only. The initial UI displays Not evaluated. No auto-order route exists.
- No actual PostgreSQL/Redis/Docker execution or cloud deployment in this environment. Production requirements still include complete data migration, scaled workers, provider entitlements and exchange calendar updates, actual forward model evaluation, complete UI/accessibility and mobile testing, and independent security/compliance review.

Educational research and simulation only. Not SEBI-registered investment advice. Markets involve risk, and past performance does not guarantee future results.

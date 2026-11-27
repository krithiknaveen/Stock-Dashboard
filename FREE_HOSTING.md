# Market Compass v0.7.0 — free-hosting candidate

This is a separately tested patch to the Phase 7 archive. This is NOT a verified deployed production release. It is intended for a low-traffic personal research preview. Existing data is not automatically migrated.

## What changed

- PostgreSQL-native accounts and sessions remain unchanged. Portfolio, credential, intelligence, and quiz SQLite stores can use encrypted PostgreSQL snapshots via `DURABLE_SQLITE=true`. Transactions take a PostgreSQL advisory transaction lock for the individual logical database, restore its authenticated ciphertext into an in-memory SQLite connection, run the SQLite unit of work, and atomically persist changed snapshots. The snapshot is bound to its store identity. A missing or wrong key, invalid snapshot, existing local database, unavailable database, or oversize snapshot fails rather than falling back silently. Maximum raw size is 8 MiB per logical SQLite database; encrypted size and PostgreSQL storage quotas still apply. Snapshot-per-transaction is not intended for high traffic and has not had independent security review. Live PostgreSQL application integration is unverified.
- Invite-only account bootstrap via password hash: no Render shell required; existing accounts are not overwritten.
- Free hosting flags require authenticated public mode and durable DB. The Render Blueprint creates only a free Python web service; it does not create a paid disk, workers, Redis or a second PostgreSQL instance. Use the existing Neon Free project. No actual deployment occurred. Redis is optional; in-process rate limits reset after restart and are not production-grade.
- Models, training data, AI plan files, and file-based model reports are not migrated to PostgreSQL. Heavy ML and FinBERT dependencies are omitted from the hosted requirements; AI predictions remain unavailable. Run training locally. News and alert schedulers are disabled by default; no always-on service or reliable background alerts on Render Free. Public data adapter optional; demo is clearly labeled. No real market performance has been established.

## Upload source (Windows)

Extract this archive. Open PowerShell inside the `market-compass` folder, not its parent. Use your own GitHub login (Git Credential Manager should open a sign-in prompt). The existing Stock-Dashboard repository was empty when checked. If it now has commits, do not force-push; clone and review before copying these files.

```powershell
git init
git add .
git status --short
git commit -m "Market Compass free hosting candidate"
git branch -M main
git remote add origin https://github.com/krithiknaveen/Stock-Dashboard.git
git push -u origin main
```

Never commit `.env`, credential values, actual personal data, model outputs or private SQLite databases. The target repository was public; choose private if you don't want the source public. Verify files at the repo root (`backend`, `frontend`, `requirements-hosted.txt`, `render.yaml`).

## Configure hosting

1. In Neon Console, open existing `market-compass` project and copy the connection string for `market_compass` database with SSL required; put it ONLY into Render's private `DATABASE_URL` environment variable. Do not paste it into chat. Use a least-privilege application role where practical.
2. Generate account setup values locally by running `py -3.12 deploy/create_hosted_secrets.py`. Enter your own password privately. Store generated `VAULT_KEY`, `BOOTSTRAP_EMAIL`, `BOOTSTRAP_SALT`, `BOOTSTRAP_HASH` as private Render environment values. Securely back up the VAULT_KEY and database; do not rotate it without a migration. The bootstrap variables can be removed after first verified login, without changing the key.
3. Check your Render/Vercel/Neon free quotas and enforce a zero spend limit or no payment method where available. Render Free is a preview tier; it can sleep, suspend on quota exhaustion and restrict outbound traffic. Do not create paid resources. Validate `render.yaml` with `render blueprints validate render.yaml` if CLI v2.7+ is available (not available in this environment). Create a Blueprint at https://dashboard.render.com/blueprint/new?repo=https://github.com/krithiknaveen/Stock-Dashboard and review the free plan before applying. Or create a Free Python web service manually from the repo using the same config. Set PUBLIC_ORIGIN initially to the actual backend HTTPS origin if you will access the backend UI directly; configure exact Vercel origin before using the frontend. The app fails startup if PUBLIC_ORIGIN/VAULT_KEY/DATABASE_URL are missing. No placeholder URLs should be used for real login. The actual assigned Render URL is available in the service dashboard. Review logs and health at its `/api/health` endpoint.
4. Once backend health passes, generate Vercel frontend locally: `py -3.12 deploy/prepare_vercel.py https://YOUR-REAL-RENDER-HOST` using the actual backend URL. `cd vercel-site`; `npx vercel` using Hobby. Set the backend PUBLIC_ORIGIN to the actual HTTPS Vercel domain, redeploy, test login and private storage via Vercel before production promotion. Vercel rewrite configuration does not copy secrets. Avoid using protected preview URLs as stable origins. The backend UI can be used by itself with its own origin until the frontend is ready.
5. Verify unauthorized `/api/portfolio` (or other protected API) rejects access, login using your own credentials, record an explicitly hypothetical paper trade, confirm it persists after a backend restart, and confirm logout revokes session. Do not enter real financial information until these hosted checks pass. Browser/HTTPS/real provider/Neon snapshot path remain unverified. Actual Neon free plan and SQL query were checked via its connector, not by this Python application's driver.

## Verification in this archive

See FREE_HOSTING_TEST_OUTPUT.txt: 83 passed, 1 skipped, 18 warnings. The new four tests use an in-memory mock of the remote snapshot storage; this is not evidence that PostgreSQL advisory locks or transport have been tested live. Phase 7 documentation remains for the original release; this guide supersedes its storage instructions for the free hosting candidate. Render YAML was locally parsed but not Render-validated. No verified public application URL exists. No paid resources provisioned.

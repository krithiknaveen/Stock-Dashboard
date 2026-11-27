# Phase 3 — training and model performance (0.3.0)

## Quick start (Windows)

From the extracted `market-compass` folder, Python 3.12 recommended:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m ml.train --symbol SBIN.NS --start 2020-01-01 --end 2026-11-27
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Preserve an existing `.env` and data directory. Open http://127.0.0.1:8000 and choose **Model performance**. Training is a separate CLI process, not a web request. The end date is exclusive, so use a date after the last *completed* session you intend to include. Yahoo Finance requires internet, is unofficial, may revise data or restrict access, and may not license public redistribution. No API key required for this adapter. A provider failure exits without publishing a new report. An existing successful report is not overwritten on failure; inspect its timestamp. No training data is downloaded on server startup. Phase 1/2 overview's ENABLE_PUBLIC_DATA flag is independent of the CLI.

The existing Docker Compose starts the web UI only. For local training on the host and a Docker UI, copy the generated report into the container's `/app/data` directory via `docker compose cp data/model_report.json dashboard:/app/data/model_report.json` (ensure readable by UID 10001). For a server, train in a separate worker with persistent storage; deploy the read-only frontend/backend via existing README instructions. No deployment was executed.

## Real historical CSV option

```powershell
.\.venv\Scripts\python.exe -m ml.train --symbol SBIN.NS --stock-csv stock.csv --nifty-csv nifty.csv --threshold 0.65 --horizon 5 --capital 1000000
```

Both CSVs need `date,open,high,low,close,volume`, daily ascending unique exchange-session dates, numeric finite positive OHLC, nonnegative volume. Benchmark must cover all stock sessions (use zero volume for a price index if no volume is published). Stock CSV must be from a licensed source and a split/bonus-free interval; use genuine historical execution prices, not a dividend-adjusted series. The importer cannot authenticate the source or detect all corporate actions, missing sessions, currency, ticker mistakes or revised historical data. Verify these before running. The provider adapter rejects reported splits in the requested period; a split-free CSV interval is the user's responsibility. Dividends are not included in returns. No simulated fallback. Reports label CSV and provider data unverified. Only one symbol is modeled per run; no claim of market-wide performance.

`--fixture` runs seeded synthetic OHLCV solely to check software, writes `data/fixture_report.json` by default, and cannot publish to `model_report.json`. The performance endpoint also rejects synthetic report source labels. No synthetic report or example performance values are bundled. This is not tamper-proof attestation of user CSV provenance.

## Quantitative design

- Twelve causal features from completed daily candles: returns, moving-average distance, volatility, smoothed RSI, intrabar range, volume ratio, same-session NIFTY returns/volatility and relative return. No current fundamental or news snapshots joined into historical rows. Features use past and current close; next-session open is execution, not an input. The target is `close[t+horizon]/open[t+1]-1 > 0`. Zero returns are non-up.
- Expanding fit windows, 100-row held-out calibration and nonoverlapping 63-row OOS prediction windows by default. A training label must finish strictly before the calibration start and a calibration label strictly before test start. Model hyperparameters and threshold grid are fixed in code, not tuned on OOS results. Later folds may use older test observations only after their labels become available, as in chronological retraining. The complete OOS stream is not a permanently untouched final holdout; do not tune using it and claim independent validation.
- XGBoost, LightGBM, a small CPU PyTorch LSTM with causal 12-feature-row windows; StandardScaler trained only on fit rows. Regularized logistic stacking on calibration rows provides probability estimates. Ridge regression on calibration base outputs estimates gross forward return. Probabilities are empirically evaluated, not guaranteed calibrated. Fixed hyperparameters; no Optuna, FinBERT or deep transformer yet. SHAP explains XGBoost log-odds only, not the entire ensemble or causal importance.
- Metrics: accuracy, precision, recall, Brier, log loss, training-majority baseline and individual model metrics; calibration bins and exploratory probability threshold/coverage table. Predicted up probability is not the probability of hitting a target. Wilson interval in JSON is descriptive only because overlapping forward returns are dependent. A separate future holdout and block-bootstrap uncertainty are needed before selecting a policy. 70–75% is an objective, not a result or guarantee.
- Every OOS decision has a dated probability, estimated/realized gross return, fold, component predictions and SHAP factors. The strategy buys next open with adverse slippage, integer shares, available cash only, one position at a time, and exits at close after the horizon (minimum 2 sessions). No leverage, shorting, intraday or order execution. No stop/target logic yet. The scorecard shows skipped/closed signals, not actual live trade outcomes. Each executed trade has fees and tax reserve. Equity marks open positions at close without hypothetical exit fees until liquidation. Sharpe uses daily equity changes and zero risk-free rate; max drawdown includes initial capital. NIFTY comparison uses gross price index, same execution dates, initial benchmark open, no dividends, fund expenses or taxes; it is not an investable after-tax benchmark.

## Cost and tax scenario

Defaults are configurable via `--cost-config costs.example.json`. These are a current-style illustrative NSE delivery scenario applied uniformly to historical dates, not historical statutory schedules or a tax return. Buy/sell STT 0.1%; exchange charge 0.00297%; SEBI fee 0.0001%; GST 18% on brokerage/exchange/SEBI; buy stamp duty 0.015%; sell DP ₹15.34; zero brokerage by default (configurable rate and cap); 5 bps adverse slippage each side. Tax reserve: 20% STCG, 12.5% LTCG with illustrative ₹1.25 lakh exemption, plus 4% cess. All simulated holdings are 2–20 sessions and thus only STCG reserve is actually applied. LTCG helper is provided but not used for these trades. No annual netting or loss carryforward, surcharge, other holdings or investor-specific exemptions. STT added back to estimated taxable gain. Pre-July-2024 tax rates and historical broker charges are not modeled. This is conservative in some respects, but not necessarily an upper bound on actual liability. Consult a qualified tax professional.

Sources reviewed 2026-11-27: https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies ; https://zerodha.com/charges ; https://www.incometax.gov.in/iec/foportal/help/individual/return-applicable-1 ; https://www.incometax.gov.in/iec/foportal/help/all-topics/income-tax-return/itr-2-faq (see holding period FAQ at https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/itr-2-faq). Verify current rates and broker contract notes before relying on any figures.

## Reproducibility and retraining

Run the same CLI on new completed data manually or via an external scheduler. It records run timestamp, model version, package versions, SHA-256 hashes, normalized CSV inputs in a run-specific snapshot directory, fold dates, OOS predictions, calibration, fees, trade ledger, threshold sensitivity and equity curve. To replay, use the snapshot CSVs and matching parameters, versions and cost config. Training uses fixed fold seeds; numerical differences across platforms are possible. The latest report is atomically replaced; archive the report manually if needed. This version does not persist deployable trained weights, run automated retraining, monitor drift automatically, or provide live inference. Those are prerequisites for Phase 4, not completed features.

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests
.\.venv\Scripts\python.exe -m ml.train --fixture --epochs 1
```

The dashboard never shows a default accuracy number. It reports not evaluated when no report exists. It displays historical metrics only after a non-fixture run and explicitly labels provenance unverified. The full report is available at `/api/performance` and on disk. For a public deployment, protect report access and review data licenses; this is a local-first prototype.

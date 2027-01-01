# BNPL Credit Scoring

> **Demo only.** Customer histories are made up, no credit bureau is contacted and no money
> moves. Do not use it to approve or decline real people, or enter real customers' phone numbers.

A buy now, pay later decisioning prototype that lets a merchant send a checkout application to an API and receive a decision with an explanation and, where applicable, a limit and repayment schedule.

<table>
  <tr>
    <td width="50%"><img src="docs/images/approved.jpg" alt="Phone showing a purchase of ₹2,400 approved with a credit score of 835, payment due in 15 days and a ₹9,600 credit limit. Demo app with sample data."></td>
    <td width="50%"><img src="docs/images/insights-and-repayments.jpg" alt="Two phones. One shows Insights with a chart of approved and declined checks per day. The other shows Repayments with overdue, on track and paid off plans. Both carry a demo notice."></td>
  </tr>
  <tr>
    <td>An approved checkout: score, repayment date and credit limit</td>
    <td>Insights and repayments</td>
  </tr>
  <tr>
    <td><img src="docs/images/declined.jpg" alt="Close-up of a declined ₹2,400 purchase. The score is 607, below the 620 needed, because of high credit utilization and one missed payment."></td>
    <td><img src="docs/images/score-factors.jpg" alt="Close-up of What moved the score: credit utilization cost 68 points and a missed payment cost 54."></td>
  </tr>
  <tr>
    <td>A decline, with the reason</td>
    <td>What moved the score</td>
  </tr>
</table>

All customers and figures shown are made-up sample data. See the [release notes](CHANGELOG.md) for what changed in version 2.0.0.

## How it works

FastAPI validates the checkout request and builds the model inputs. The feature layer uses Redis when configured. The model estimates risk, and a separate decision layer applies approval and offer rules. Every decision is stored with its reasons, and an approved offer can be turned into a repayment plan that is tracked until it is paid. The dashboard covers checkout, decision history, repayments, insights and model quality, and the load harness records observed latency.

The separation between features, model scoring and decision policy makes it possible to inspect or change one stage independently. The bundled workflow is intended for development and demonstration. The model is trained on real US borrowers, but customer histories in the app are generated, and local benchmark results describe the demonstration configuration.

## Quick start

Needs Python 3 and Node.js 20.19+ or 22.12+.

```bash
./start.sh --demo     # then open http://localhost:8000
```

This installs dependencies, downloads the training data and trains the model on first run, builds the dashboard and
serves everything from one port. `--demo` fills an empty history with made-up activity;
leave it out to start blank. The steps below do the same things one at a time.

## Layout

| Path | What it is |
|---|---|
| `start.sh` | Sets up and runs everything |
| `backend/app/main.py` | FastAPI app: scoring, history, loans and analytics endpoints; serves the built dashboard |
| `backend/app/scoring.py` | Model inference and per-factor score explanations |
| `backend/app/store.py` | SQLite storage for decisions, loans and instalments, plus analytics queries |
| `backend/app/seed.py` | Demo data: `python -m backend.app.seed` |
| `backend/app/features.py` | Feature engineering layer (deterministic per-phone profiles) |
| `backend/app/cache.py` | Redis cache (connection-pooled) with in-memory fallback |
| `backend/app/decision.py` | Decision engine: score, limit, policy checks, dated repayment plan, reasons |
| `backend/app/metrics.py` | Latency percentiles |
| `ml/train.py` | Training pipeline: cleaning, feature engineering, imbalance handling, tuning, CV, model comparison |
| `ml/fetch_data.py` | Downloads the training data |
| `ml/artifacts/` | `model.joblib` + `metrics.json` (consumed by the API) |
| `benchmarks/loadtest.py` | Async load test reporting avg/p50/p95/p99 |
| `frontend/` | React (Vite + recharts) dashboard |
| `tests/` | API and decision tests |
| `docs/images/` | Screenshots used in this README |
| `CHANGELOG.md` | Release notes |

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### 1. Dataset

```bash
./.venv/bin/python ml/fetch_data.py
```

Saves the Kaggle **Give Me Some Credit** training data (150,000 US borrowers) to
`ml/data/cs-training.csv`. Kaggle needs an account, so the script uses
[OpenML's public copy](https://www.openml.org/d/46929) and checks its checksum. You can
also place [Kaggle's own `cs-training.csv`](https://www.kaggle.com/c/GiveMeSomeCredit/data)
there yourself. Without the file, `train.py` falls back to a synthetic dataset so
everything still runs, but the resulting model is worse.

### 2. Train

```bash
./.venv/bin/python ml/train.py
```

Compares tuned Logistic Regression vs Gradient Boosting (3-fold stratified CV,
randomized search, balanced class weights) and exports the winner. Gradient boosting
is constrained so that more missed payments or higher utilization never lower the
predicted risk, and more income never raises it.

Results on 29,879 real borrowers held out from training:

| Model | AUC |
|---|---|
| Previous model, trained on synthetic data | 0.824 |
| Current model, trained on real data | 0.860 |

The 0.648 previously reported was measured on synthetic data, so it is not comparable.

### 3. Redis (optional)

```bash
brew install redis && brew services start redis
```

The API auto-detects Redis at `localhost:6379`; without it, it degrades to an
in-process cache (check `/health` → `cache_backend`).

### 4. Run the API

```bash
./.venv/bin/uvicorn backend.app.main:app --port 8000
```

```bash
curl -X POST localhost:8000/score -H 'Content-Type: application/json' \
  -d '{"phone_number":"9876543210","purchase_amount":2500}'
```

### 5. Dashboard

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

For development with hot reload. `npm run build` instead makes the API serve the
dashboard itself (restart the API after the first build).

### 6. Tests

```bash
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/python -m pytest
```

### 7. Benchmark

Each request is stored as a decision, so point the API at a throwaway database
(`BNPL_DB_PATH=/tmp/bench.db`) first.

```bash
./.venv/bin/python benchmarks/loadtest.py --requests 3000 --concurrency 20
```

Results on a 4-core Linux machine, with one Uvicorn worker and the load test on the same
machine. The target is p99 under 100 ms.

| Profile cache | p50 | p99 | Throughput |
|---|---|---|---|
| In-memory (5 runs) | 31-33 ms | 59-63 ms | 565-612 req/s |
| Redis (3 runs) | 39 ms | 50-51 ms | about 510 req/s |

With the in-memory cache, the server spends about 1 ms on each check; the rest is waiting
in line behind other requests. More simultaneous requests therefore mean longer waits: with
the in-memory cache, p99 was 96-101 ms at `--concurrency 30` and over the target at 40.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `BNPL_API_KEY` | unset | When set, every endpoint except `/health` needs it in `X-API-Key`; the dashboard asks for it |
| `BNPL_DB_PATH` | `data/bnpl.db` | SQLite file |
| `REDIS_URL` | `redis://localhost:6379/0` | Profile cache |
| `BNPL_CORS_ORIGINS` | unset | Comma-separated extra origins; localhost is always allowed |

Set `BNPL_API_KEY` before exposing the API beyond your own machine. It is one shared key,
not per-user accounts.

## API

Interactive docs are at `/docs`.

| Endpoint | Purpose |
|---|---|
| `POST /score` | Credit decision: score, limit, dated repayment plan, policy checks, score factors |
| `GET /decisions` | History. `q` = full phone number or last 4 digits, `status` = approved / declined |
| `GET /decisions/{id}` | One decision in full |
| `POST /decisions/{id}/accept` | Start the repayment plan for an approved offer (valid 24 hours) |
| `GET /loans`, `GET /loans/{id}` | Repayment plans. `status` = active / overdue / paid |
| `POST /loans/{id}/installments/{seq}/pay` | Record an instalment as paid, in order |
| `GET /policy` | Approval thresholds |
| `GET /health` | Liveness + cache backend + model name |
| `GET /admin/stats` | Traffic, approval rates, averages, decline reasons (`days` = 1 to 90) |
| `GET /admin/distribution` | Score histogram, risk categories, approval split (`days` as above) |
| `GET /admin/model` | ROC curve, AUC/precision/recall/F1, confusion matrix, feature importance |
| `GET /admin/performance` | avg/p50/p95/p99 latency, cache hit ratio, req/s since start |

## Notes

- Predicted probabilities are prior-corrected at serve time to undo the
  balanced-class-weight inflation before mapping to a 300–900 score.
- The score follows the odds of default: 620 is a 20% chance (`CUTOFF_DEFAULT_RISK` in
  `decision.py`) and every 50 points up halves the odds.
- Incomes are in rupees but the training data is in 2011 US dollars, so they are divided
  by 15 before scoring, which lines up the typical customer in each. This is an
  assumption to replace once there is local repayment data.
- Customer behavioural features are synthetic but deterministic per phone
  number. No bureau is contacted, and no money moves: "paid" is a record only.
- Decision policy: score ≥ 620, nothing overdue, device risk ≤ 0.6, amount ≤ available
  limit, amount ≤ 50% of monthly income. Limits are capped at ₹10,000, and what a
  customer still owes comes off their available limit.
- Score factors show how the score would differ if one input were typical, changed one
  at a time, so they do not add up to the score.
- Phone numbers are not stored. Rows keep the last four digits and an unsalted hash,
  which groups a customer's activity but is not strong anonymisation.

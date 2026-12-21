# BNPL Credit Scoring

A buy now, pay later decisioning prototype that lets a merchant send a checkout application to an API and receive a decision with an explanation and, where applicable, a limit and repayment schedule.

## How it works

FastAPI validates the checkout request and builds the model inputs. The feature layer uses Redis when configured. The model estimates risk, and a separate decision layer applies approval and offer rules. The dashboard exercises the API and the load harness records observed latency.

The separation between features, model scoring and decision policy makes it possible to inspect or change one stage independently. The bundled workflow is intended for development and demonstration. Synthetic-data and local benchmark results describe the demonstration configuration.

## Layout

| Path | What it is |
|---|---|
| `backend/app/main.py` | FastAPI app — `/score` hot path + `/admin/*` analytics endpoints |
| `backend/app/features.py` | Feature engineering layer (deterministic per-phone profiles) |
| `backend/app/cache.py` | Redis cache (connection-pooled) with in-memory fallback |
| `backend/app/decision.py` | Decision engine: score, limit, repayment plan, reasons |
| `backend/app/metrics.py` | Latency percentiles, approval counters, score histogram |
| `ml/train.py` | Training pipeline: cleaning, feature engineering, imbalance handling, tuning, CV, model comparison |
| `ml/artifacts/` | `model.joblib` + `metrics.json` (consumed by the API) |
| `benchmarks/loadtest.py` | Async load test reporting avg/p50/p95/p99 |
| `frontend/` | React (Vite + recharts) admin dashboard |

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### 1. Dataset (optional but recommended)

Download the Kaggle **Give Me Some Credit** dataset (requires a Kaggle account):
https://www.kaggle.com/c/GiveMeSomeCredit/data — place `cs-training.csv` at
`ml/data/cs-training.csv`. Without it, `train.py` falls back to a synthetic
GMSC-like dataset so everything still runs (expect AUC ~0.65 synthetic vs
~0.86 on the real data).

### 2. Train

```bash
./.venv/bin/python ml/train.py
```

Compares tuned Logistic Regression vs Gradient Boosting (3-fold stratified CV,
randomized search, balanced class weights) and exports the winner.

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

### 6. Benchmark

```bash
./.venv/bin/python benchmarks/loadtest.py --requests 3000 --concurrency 20
```

The project’s previously recorded local benchmark used an M-series Mac, a single Uvicorn worker and an in-memory cache:
p50 ≈ 36ms · p95 ≈ 44ms · p99 ≈ 53ms end-to-end at ~540 req/s — passing both
the <100ms target and the <80ms stretch goal. Server-side processing is ~1-2ms
per request; the rest is client-side queueing at high concurrency.

## API

| Endpoint | Purpose |
|---|---|
| `POST /score` | Credit decision (decision, score, limit, repayment plan, confidence, reason) |
| `GET /health` | Liveness + cache backend + model name |
| `GET /admin/stats` | Traffic, approval/decline rates, averages, daily traffic |
| `GET /admin/model` | ROC curve, AUC/precision/recall/F1, confusion matrix, feature importance |
| `GET /admin/distribution` | Score histogram, risk categories, approval split |
| `GET /admin/performance` | avg/p50/p95/p99 latency, cache hit ratio, req/s |

## Notes

- Predicted probabilities are prior-corrected at serve time to undo the
  balanced-class-weight inflation before mapping to a 300–900 score.
- Customer behavioural features are synthetic but deterministic per phone
  number, so repeat lookups are cache-coherent.
- Decision policy: score ≥ 620, amount ≤ limit, amount ≤ 50% of monthly
  income, device risk ≤ 0.6; limits capped at ₹10,000 (LazyPay-style).

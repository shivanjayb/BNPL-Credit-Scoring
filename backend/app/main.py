"""BNPL real-time credit scoring API.

POST /score takes {phone_number, purchase_amount} and returns an approval
decision. Hot path: cache lookup -> feature build -> model inference ->
decision, all in-process, targeting p99 < 100ms.
"""

from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from .cache import FeatureCache
from .decision import decide
from .features import build_customer_profile, contextual_features, to_model_vector
from .metrics import Metrics

ARTIFACT_DIR = Path(__file__).resolve().parents[2] / "ml" / "artifacts"

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_path = ARTIFACT_DIR / "model.joblib"
    if not model_path.exists():
        raise RuntimeError("Model artifact missing - run: python ml/train.py")
    model = joblib.load(model_path)
    metrics_json = json.loads((ARTIFACT_DIR / "metrics.json").read_text())
    cache = FeatureCache()
    await cache.connect()
    # warm up: first sklearn predict allocates lazily and would spike p99
    model.predict_proba(np.zeros((1, len(metrics_json["features"]))))
    # both models train with balanced class weights, which inflates predicted
    # default probabilities by the reweighting factor; undo it at serve time
    dr = metrics_json["default_rate"]
    state.update(model=model, model_metrics=metrics_json, cache=cache,
                 metrics=Metrics(), imbalance_ratio=(1 - dr) / dr)
    print(f"[startup] model={metrics_json['production_model']} "
          f"cache_backend={cache.backend}")
    yield
    await cache.close()


app = FastAPI(title="BNPL Credit Scoring API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


class ScoreRequest(BaseModel):
    phone_number: str = Field(min_length=10, max_length=15)
    purchase_amount: float = Field(gt=0, le=1_000_000)

    @field_validator("phone_number")
    @classmethod
    def digits_only(cls, v: str) -> str:
        cleaned = v.lstrip("+").replace(" ", "").replace("-", "")
        if not cleaned.isdigit():
            raise ValueError("phone_number must contain only digits")
        return cleaned


class RepaymentPlan(BaseModel):
    type: str
    installments: int
    installment_amount: float
    interest_rate_pct: float


class ScoreResponse(BaseModel):
    decision: str
    approved: bool
    credit_score: int
    max_credit_limit: float
    suggested_repayment_plan: RepaymentPlan | None
    confidence: float
    reason: str
    cache_hit: bool
    latency_ms: float


@app.post("/score", response_model=ScoreResponse)
async def score(req: ScoreRequest) -> ScoreResponse:
    t0 = time.perf_counter()
    cache: FeatureCache = state["cache"]
    key = f"features:{req.phone_number}"

    profile = await cache.get(key)
    cache_hit = profile is not None
    if profile is None:
        profile = build_customer_profile(req.phone_number)
        await cache.set(key, profile)

    ctx = contextual_features(req.purchase_amount, profile)
    vector = np.asarray([to_model_vector(profile, ctx)])
    p_raw = float(state["model"].predict_proba(vector)[0, 1])
    k = state["imbalance_ratio"]
    p_default = p_raw / (p_raw + k * (1 - p_raw))
    result = decide(p_default, req.purchase_amount, profile, ctx)

    latency_ms = (time.perf_counter() - t0) * 1000
    state["metrics"].record(latency_ms, result["approved"],
                            result["credit_score"], result["max_credit_limit"])
    return ScoreResponse(
        decision="APPROVED" if result["approved"] else "DECLINED",
        approved=result["approved"],
        credit_score=result["credit_score"],
        max_credit_limit=result["max_credit_limit"],
        suggested_repayment_plan=result["suggested_repayment_plan"],
        confidence=result["confidence"],
        reason=result["reason"],
        cache_hit=cache_hit,
        latency_ms=round(latency_ms, 2),
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "cache_backend": state["cache"].backend,
            "model": state["model_metrics"]["production_model"]}


@app.get("/admin/stats")
async def admin_stats() -> dict:
    return state["metrics"].summary()


@app.get("/admin/model")
async def admin_model() -> dict:
    return state["model_metrics"]


@app.get("/admin/distribution")
async def admin_distribution() -> dict:
    return state["metrics"].distribution()


@app.get("/admin/performance")
async def admin_performance() -> dict:
    cache: FeatureCache = state["cache"]
    return {
        **state["metrics"].latency_summary(),
        "cache_backend": cache.backend,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
        "cache_hit_ratio": round(cache.hit_ratio, 4),
    }

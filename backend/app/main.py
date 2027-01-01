"""BNPL real-time credit scoring API.

POST /score takes {phone_number, purchase_amount} and returns an approval
decision. Hot path: cache lookup -> feature build -> model inference ->
decision -> one local SQLite insert, targeting p99 < 100ms.

Approved decisions can be accepted, which creates a loan whose instalments are
tracked until paid and count against the customer's limit.
"""

from __future__ import annotations

import gc
import hmac
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import decision as policy
from .cache import FeatureCache
from .features import build_customer_profile, hash_phone, normalize_phone
from .metrics import Metrics
from .scoring import Scorer
from .store import OFFER_VALID_HOURS, Conflict, Store, now_ist

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "bnpl.db"
FRONTEND_DIST = ROOT / "frontend" / "dist"

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    scorer = Scorer()
    store = Store(os.environ.get("BNPL_DB_PATH", DEFAULT_DB))
    cache = FeatureCache(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    await cache.connect()
    state.update(scorer=scorer, store=store, cache=cache, metrics=Metrics())
    print(f"[startup] model={scorer.model_metrics['production_model']} "
          f"cache_backend={cache.backend} "
          f"access_key={'required' if os.environ.get('BNPL_API_KEY') else 'off'}")
    # The model and libraries stay loaded for good. Keep the garbage collector from
    # rescanning them, which pauses every waiting request for about 60 ms.
    gc.collect()
    gc.freeze()
    yield
    gc.unfreeze()
    await cache.close()
    store.close()


def require_key(x_api_key: str | None = Header(default=None)) -> None:
    """Enforced only when BNPL_API_KEY is set, so local use needs no setup."""
    expected = os.environ.get("BNPL_API_KEY")
    if expected and not hmac.compare_digest((x_api_key or "").encode(), expected.encode()):
        raise HTTPException(401, "Missing or incorrect access key.")


app = FastAPI(title="BNPL Credit Scoring API (demo)", version="2.0.0", lifespan=lifespan)
_origins = [o.strip() for o in os.environ.get("BNPL_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=_origins,
    # the Vite dev server runs on whichever local port is free
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_methods=["*"], allow_headers=["*"],
)
secured = [Depends(require_key)]


class ScoreRequest(BaseModel):
    phone_number: str = Field(max_length=25)
    purchase_amount: float = Field(gt=0, le=1_000_000)

    @field_validator("phone_number")
    @classmethod
    def clean_phone(cls, v: str) -> str:
        return normalize_phone(v)

    @field_validator("purchase_amount")
    @classmethod
    def whole_paise(cls, v: float) -> float:
        v = round(v, 2)
        if v < 1:
            raise ValueError("purchase_amount must be at least 1")
        return v


class Installment(BaseModel):
    seq: int
    amount: float
    due_date: str


class RepaymentPlan(BaseModel):
    type: str
    installments: int
    installment_amount: float
    interest_rate_pct: float
    total_payable: float
    schedule: list[Installment]


class ScoreResponse(BaseModel):
    id: str
    created_at: str
    decision: str
    approved: bool
    credit_score: int
    max_credit_limit: float
    available_limit: float
    purchase_amount: float
    phone_last4: str
    suggested_repayment_plan: RepaymentPlan | None
    confidence: float
    default_probability: float
    decline_code: str | None
    reason: str
    checks: list[dict]
    factors: list[dict]
    profile: dict
    loan_id: str | None = None
    cache_hit: bool
    latency_ms: float


@app.post("/score", response_model=ScoreResponse, dependencies=secured)
async def score(req: ScoreRequest) -> dict:
    t0 = time.perf_counter()
    cache: FeatureCache = state["cache"]
    store: Store = state["store"]
    key = f"features:{hash_phone(req.phone_number)}"

    profile = await cache.get(key)
    cache_hit = profile is not None
    if profile is None:
        profile = build_customer_profile(req.phone_number)
        await cache.set(key, profile)

    now = now_ist()
    result = state["scorer"].score(store, profile, req.phone_number[-4:],
                                   req.purchase_amount, now)
    decision_id = store.add_decision(result, now)

    latency_ms = (time.perf_counter() - t0) * 1000
    state["metrics"].record(latency_ms)
    return {
        **result, "id": decision_id, "created_at": now.isoformat(timespec="seconds"),
        "decision": "APPROVED" if result["approved"] else "DECLINED",
        "cache_hit": cache_hit, "latency_ms": round(latency_ms, 2),
    }


@app.get("/decisions", dependencies=secured)
async def list_decisions(
    q: str = Query("", max_length=25, description="Full phone number or its last 4 digits"),
    status: Literal["approved", "declined"] | None = None,
    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
) -> dict:
    phone_hash = last4 = None
    if q.strip():
        if len(q.strip()) == 4:
            last4 = q.strip()
        else:
            try:
                phone_hash = hash_phone(normalize_phone(q))
            except ValueError as e:
                raise HTTPException(
                    422, "Search by a full phone number or its last 4 digits.") from e
    return state["store"].list_decisions(
        phone_hash=phone_hash, last4=last4,
        approved=None if status is None else status == "approved",
        limit=limit, offset=offset)


@app.get("/decisions/{decision_id}", dependencies=secured)
async def get_decision(decision_id: str) -> dict:
    found = state["store"].get_decision(decision_id)
    if found is None:
        raise HTTPException(404, "Decision not found.")
    return found


@app.post("/decisions/{decision_id}/accept", status_code=201, dependencies=secured)
async def accept_offer(decision_id: str) -> dict:
    try:
        loan = state["store"].accept_offer(decision_id, now_ist())
    except Conflict as e:
        raise HTTPException(409, str(e)) from e
    if loan is None:
        raise HTTPException(404, "Decision not found.")
    return loan


@app.get("/loans", dependencies=secured)
async def list_loans(
    status: Literal["active", "overdue", "paid"] | None = None,
    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
) -> dict:
    return state["store"].list_loans(status=status, today=now_ist().date(),
                                     limit=limit, offset=offset)


@app.get("/loans/{loan_id}", dependencies=secured)
async def get_loan(loan_id: str) -> dict:
    loan = state["store"].get_loan(loan_id, now_ist().date())
    if loan is None:
        raise HTTPException(404, "Loan not found.")
    return loan


@app.post("/loans/{loan_id}/installments/{seq}/pay", dependencies=secured)
async def pay_installment(loan_id: str, seq: int) -> dict:
    try:
        loan = state["store"].pay_installment(loan_id, seq, now_ist())
    except Conflict as e:
        raise HTTPException(409, str(e)) from e
    if loan is None:
        raise HTTPException(404, "Instalment not found.")
    return loan


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "cache_backend": state["cache"].backend,
            "model": state["scorer"].model_metrics["production_model"]}


@app.get("/policy", dependencies=secured)
async def get_policy() -> dict:
    return {
        "score_cutoff": policy.APPROVAL_SCORE_CUTOFF,
        "max_limit": policy.MAX_LIMIT,
        "max_amount_to_income": policy.MAX_AMOUNT_TO_INCOME,
        "max_device_risk": policy.MAX_DEVICE_RISK,
        "offer_valid_hours": OFFER_VALID_HOURS,
    }


Days = Query(None, ge=1, le=90, description="Only the last N days, today included")


@app.get("/admin/stats", dependencies=secured)
async def admin_stats(days: int | None = Days) -> dict:
    return {"uptime_seconds": state["metrics"].latency_summary()["uptime_seconds"],
            **state["store"].summary(days, now_ist().date())}


@app.get("/admin/model", dependencies=secured)
async def admin_model() -> dict:
    return state["scorer"].model_metrics


@app.get("/admin/distribution", dependencies=secured)
async def admin_distribution(days: int | None = Days) -> dict:
    return state["store"].distribution(days, now_ist().date())


@app.get("/admin/performance", dependencies=secured)
async def admin_performance() -> dict:
    cache: FeatureCache = state["cache"]
    return {
        **state["metrics"].latency_summary(),
        "cache_backend": cache.backend,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
        "cache_hit_ratio": round(cache.hit_ratio, 4),
    }


# Serve the built dashboard from the same process when it exists. Mounted last
# so API routes win.
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="dashboard")

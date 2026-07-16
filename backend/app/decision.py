"""Decision engine: model probability -> credit decision.

Converts default probability to a 300-900 credit score, applies approval
policy, sizes the credit limit (capped at Rs.10,000 like LazyPay), and picks
a repayment plan.
"""

from __future__ import annotations

MAX_LIMIT = 10_000.0
APPROVAL_SCORE_CUTOFF = 620


def probability_to_score(p_default: float) -> int:
    """Map default probability to a 300-900 bureau-style score."""
    return int(round(900 - 600 * min(max(p_default, 0.0), 1.0)))


def credit_limit(score: int, profile: dict) -> float:
    if score < APPROVAL_SCORE_CUTOFF:
        return 0.0
    base = MAX_LIMIT * (score - APPROVAL_SCORE_CUTOFF) / (900 - APPROVAL_SCORE_CUTOFF)
    income_cap = profile["monthly_income"] * 0.30
    tenure_boost = 1.0 + min(profile["past_transaction_count"], 50) / 200
    limit = min(MAX_LIMIT, base * tenure_boost, income_cap)
    return float(round(max(limit, 500.0) / 100) * 100)  # round to Rs.100


def repayment_plan(amount: float, score: int) -> dict:
    if score >= 780:
        return {"type": "pay_in_15_days", "installments": 1,
                "installment_amount": round(amount, 2), "interest_rate_pct": 0.0}
    if score >= 700:
        return {"type": "pay_in_3", "installments": 3,
                "installment_amount": round(amount / 3, 2), "interest_rate_pct": 0.0}
    return {"type": "emi_3_months", "installments": 3,
            "installment_amount": round(amount * 1.015 / 3, 2),
            "interest_rate_pct": 1.5}


def decision_reason(approved: bool, score: int, limit: float,
                    amount: float, profile: dict, ctx: dict) -> str:
    if approved:
        drivers = []
        if profile["repayment_on_time_ratio"] >= 0.9:
            drivers.append("strong repayment history")
        if profile["past_transaction_count"] >= 20:
            drivers.append("established transaction history")
        if profile["credit_utilization"] <= 0.4:
            drivers.append("low credit utilization")
        return "Approved: " + (", ".join(drivers) if drivers
                               else "acceptable overall risk profile")
    if score < APPROVAL_SCORE_CUTOFF:
        causes = []
        if profile["missed_payments"] >= 2:
            causes.append(f"{profile['missed_payments']} missed payments")
        if profile["credit_utilization"] > 0.7:
            causes.append("high credit utilization")
        if profile["device_fingerprint_risk"] > 0.5:
            causes.append("device risk signals")
        return ("Declined: credit score below cutoff"
                + (f" ({', '.join(causes)})" if causes else ""))
    if amount > limit:
        return (f"Declined: purchase amount Rs.{amount:,.0f} exceeds "
                f"approved limit Rs.{limit:,.0f}")
    if ctx["amount_to_income_ratio"] > 0.5:
        return "Declined: purchase too large relative to income"
    return "Declined: policy rules"


def decide(p_default: float, amount: float, profile: dict, ctx: dict) -> dict:
    score = probability_to_score(p_default)
    limit = credit_limit(score, profile)
    approved = (
        score >= APPROVAL_SCORE_CUTOFF
        and amount <= limit
        and ctx["amount_to_income_ratio"] <= 0.5
        and profile["device_fingerprint_risk"] <= 0.6
    )
    if score >= APPROVAL_SCORE_CUTOFF and profile["device_fingerprint_risk"] > 0.6:
        reason = "Declined: device fingerprint flagged as high risk"
    else:
        reason = decision_reason(approved, score, limit, amount, profile, ctx)
    # confidence: distance of probability from the implicit decision boundary
    confidence = round(min(1.0, abs(p_default - (900 - APPROVAL_SCORE_CUTOFF) / 600) * 2
                           + 0.5), 3)
    return {
        "approved": approved,
        "credit_score": score,
        "max_credit_limit": limit,
        "suggested_repayment_plan": repayment_plan(amount, score) if approved else None,
        "confidence": confidence,
        "reason": reason,
    }

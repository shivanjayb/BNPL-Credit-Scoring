"""Decision engine: model probability -> credit decision.

Converts default probability to a 300-900 credit score, sizes the credit limit
(capped at Rs.10,000), runs the approval policy as a list of named checks, and
picks a repayment plan with a dated schedule.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

MAX_LIMIT = 10_000.0
APPROVAL_SCORE_CUTOFF = 620
# The highest chance of default that still scores the cutoff. Lower is stricter.
CUTOFF_DEFAULT_RISK = 0.20
POINTS_TO_HALVE_ODDS = 50
MAX_AMOUNT_TO_INCOME = 0.5
MAX_DEVICE_RISK = 0.6

PLANS = {
    "pay_in_15_days": {"due_days": [15], "interest_rate_pct": 0.0},
    "pay_in_3": {"due_days": [30, 60, 90], "interest_rate_pct": 0.0},
    "emi_3_months": {"due_days": [30, 60, 90], "interest_rate_pct": 1.5},
}


def rupees(v: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    s = str(int(round(v)))
    if len(s) <= 3:
        return f"₹{s}"
    head, tail = s[:-3], s[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return f"₹{','.join(parts)},{tail}"


def probability_to_score(p_default: float) -> int:
    """Map default probability to a 300-900 bureau-style score.

    Works on the odds of default, as bureau scores do: every 50 points up halves
    them. Most customers have a low chance of default, so a straight-line mapping
    would crowd nearly everyone into the top of the range.
    """
    def log_odds(p: float) -> float:
        return math.log(p / (1 - p))

    p = min(max(p_default, 1e-6), 1 - 1e-6)
    halvings = (log_odds(CUTOFF_DEFAULT_RISK) - log_odds(p)) / math.log(2)
    score = APPROVAL_SCORE_CUTOFF + POINTS_TO_HALVE_ODDS * halvings
    return int(round(min(max(score, 300), 900)))


def credit_limit(score: int, profile: dict) -> float:
    if score < APPROVAL_SCORE_CUTOFF:
        return 0.0
    base = MAX_LIMIT * (score - APPROVAL_SCORE_CUTOFF) / (900 - APPROVAL_SCORE_CUTOFF)
    income_cap = profile["monthly_income"] * 0.30
    tenure_boost = 1.0 + min(profile["past_transaction_count"], 50) / 200
    limit = min(MAX_LIMIT, base * tenure_boost, income_cap)
    return float(round(max(limit, 500.0) / 100) * 100)  # round to Rs.100


def plan_type_for(score: int) -> str:
    if score >= 780:
        return "pay_in_15_days"
    if score >= 700:
        return "pay_in_3"
    return "emi_3_months"


def repayment_plan(amount: float, plan_type: str, start: date) -> dict:
    """Split the amount into dated instalments that sum exactly to the total."""
    plan = PLANS[plan_type]
    n = len(plan["due_days"])
    total_paise = round(amount * (100 + plan["interest_rate_pct"]))
    each = total_paise // n
    # earlier instalments absorb the odd paise so the sum is exact
    parts = [each + (1 if i < total_paise - each * n else 0) for i in range(n)]
    return {
        "type": plan_type,
        "installments": n,
        "installment_amount": parts[0] / 100,
        "interest_rate_pct": plan["interest_rate_pct"],
        "total_payable": total_paise / 100,
        "schedule": [
            {"seq": i + 1, "amount": p / 100,
             "due_date": (start + timedelta(days=d)).isoformat()}
            for i, (p, d) in enumerate(zip(parts, plan["due_days"]))
        ],
    }


def policy_checks(score: int, available: float, amount: float, profile: dict,
                  ctx: dict, has_overdue: bool) -> list[dict]:
    """Every rule an application must pass, in the order they are reported."""
    ratio = ctx["amount_to_income_ratio"]
    risk = profile["device_fingerprint_risk"]
    return [
        {"code": "score", "label": "Credit score",
         "passed": score >= APPROVAL_SCORE_CUTOFF,
         "actual": str(score), "required": f"{APPROVAL_SCORE_CUTOFF} or more"},
        {"code": "overdue", "label": "Overdue repayments",
         "passed": not has_overdue,
         "actual": "Has overdue" if has_overdue else "None",
         "required": "None"},
        {"code": "device", "label": "Device risk",
         "passed": risk <= MAX_DEVICE_RISK,
         "actual": f"{risk:.2f}", "required": f"{MAX_DEVICE_RISK:.2f} or less"},
        {"code": "limit", "label": "Purchase within available limit",
         "passed": amount <= available,
         "actual": rupees(amount), "required": f"{rupees(available)} or less" if available else "Available credit"},
        {"code": "income", "label": "Purchase as share of monthly income",
         "passed": ratio <= MAX_AMOUNT_TO_INCOME,
         "actual": f"{ratio:.0%}", "required": f"{MAX_AMOUNT_TO_INCOME:.0%} or less"},
    ]


# (wording when below typical, wording when above typical)
FACTOR_WORDS = {
    "credit_utilization": ("low credit utilization", "high credit utilization"),
    "monthly_income": ("lower monthly income", "higher monthly income"),
    "open_credit_lines": ("few open credit lines", "many open credit lines"),
    "dependents": ("fewer dependents", "more dependents"),
    "age": ("younger age", "older age"),
    "amount_to_income_ratio": ("a small purchase for their income",
                               "a large purchase for their income"),
}


# Only these read as a sensible reason to approve; the full list is in `factors`.
CREDIT_BEHAVIOUR = {"missed_payments", "credit_utilization", "monthly_income"}


def _factor_phrase(f: dict) -> str:
    if f["code"] == "missed_payments":
        n = f["value"]
        return f"{n or 'no'} missed payment{'' if n == 1 else 's'}"
    return FACTOR_WORDS[f["code"]][f["value"] > f["typical"]]


def _factor_names(factors: list[dict], sign: int, codes: set[str] | None = None) -> str:
    """The up-to-two strongest score factors pulling in one direction."""
    top = sorted((f for f in factors if f["impact"] * sign >= 5
                  and (codes is None or f["code"] in codes)),
                 key=lambda f: -abs(f["impact"]))[:2]
    return " and ".join(_factor_phrase(f) for f in top)


def decision_reason(failed: str | None, limit: float, available: float,
                    amount: float, factors: list[dict]) -> str:
    if failed is None:
        helped = _factor_names(factors, 1, CREDIT_BEHAVIOUR)
        return ("Approved: all checks passed"
                + (f", helped by {helped}" if helped else ""))
    if failed == "score":
        hurt = _factor_names(factors, -1)
        return ("Declined: credit score below cutoff"
                + (f", mainly because of {hurt}" if hurt else ""))
    if failed == "overdue":
        return "Declined: customer has an overdue repayment"
    if failed == "device":
        return "Declined: device fingerprint flagged as high risk"
    if failed == "limit":
        if available < limit:
            return (f"Declined: {rupees(amount)} is more than the {rupees(available)} "
                    f"still available from a {rupees(limit)} limit")
        return (f"Declined: {rupees(amount)} is more than the "
                f"{rupees(limit)} credit limit")
    return "Declined: purchase too large relative to income"


def decide(p_default: float, amount: float, profile: dict, ctx: dict, *,
           factors: list[dict], outstanding: float, has_overdue: bool,
           today: date) -> dict:
    score = probability_to_score(p_default)
    limit = credit_limit(score, profile)
    available = round(max(0.0, limit - outstanding), 2)
    checks = policy_checks(score, available, amount, profile, ctx, has_overdue)
    failed = next((c["code"] for c in checks if not c["passed"]), None)
    approved = failed is None
    # confidence: distance from the cutoff, reaching 1 at 200 points either side
    confidence = round(min(1.0, abs(score - APPROVAL_SCORE_CUTOFF) / 400 + 0.5), 3)
    return {
        "approved": approved,
        "credit_score": score,
        "max_credit_limit": limit,
        "available_limit": available,
        "suggested_repayment_plan": (
            repayment_plan(amount, plan_type_for(score), today) if approved else None),
        "confidence": confidence,
        "decline_code": failed,
        "reason": decision_reason(failed, limit, available, amount, factors),
        "checks": checks,
    }

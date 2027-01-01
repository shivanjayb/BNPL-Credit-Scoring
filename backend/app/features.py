"""Feature engineering layer.

In production this would hit a feature store / bureau APIs. Here, customer
behavioural features are generated deterministically from the phone number
(same phone -> same customer profile across calls), then mapped onto the
feature vector the trained GMSC model expects.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone, timedelta

# The model learned from US borrowers, with income in dollars a month. This puts the
# typical customer here (about Rs.80,000) at the typical income there (about $5,400);
# unconverted rupees would make everyone look rich and income would stop mattering.
RUPEES_PER_MODEL_DOLLAR = 15

IST = timezone(timedelta(hours=5, minutes=30))

MODEL_FEATURES = [
    "RevolvingUtilizationOfUnsecuredLines",
    "age",
    "NumberOfTime30-59DaysPastDueNotWorse",
    "DebtRatio",
    "MonthlyIncome",
    "NumberOfOpenCreditLinesAndLoans",
    "NumberOfTimes90DaysLate",
    "NumberRealEstateLoansOrLines",
    "NumberOfTime60-89DaysPastDueNotWorse",
    "NumberOfDependents",
    "IncomeMissing",
    "TotalPastDue",
    "HasPastDue",
    "LogIncome",
    "IncomePerDependent",
    "CreditLinesPerAge",
    "MonthlyDebt",
]


def normalize_phone(raw: str) -> str:
    """Digits only, with India's +91 / 0 prefix dropped.

    "+91 98765 43210", "09876543210" and "9876543210" are the same customer.
    """
    digits = re.sub(r"[\s\-()]", "", raw).removeprefix("+")
    if not (digits.isascii() and digits.isdigit()):
        raise ValueError("phone_number must contain only digits")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not 10 <= len(digits) <= 15:
        raise ValueError("phone_number must have 10 to 15 digits")
    return digits


def hash_phone(phone: str) -> str:
    return hashlib.sha256(phone.encode()).hexdigest()[:16]


def _hash_floats(seed: str, n: int) -> list[float]:
    """Deterministic uniforms in [0,1) derived from a seed string."""
    out: list[float] = []
    i = 0
    while len(out) < n:
        digest = hashlib.sha256(f"{seed}:{i}".encode()).digest()
        for j in range(0, 32, 4):
            out.append(int.from_bytes(digest[j:j + 4], "big") / 2**32)
        i += 1
    return out[:n]


def build_customer_profile(phone: str) -> dict:
    """Synthetic behavioural profile, stable per phone number."""
    u = _hash_floats(phone, 12)
    txn_count = int(u[0] * 120)                       # past BNPL/UPI transactions
    avg_order_value = round(200 + u[1] ** 2 * 9800, 2)
    on_time_ratio = round(min(1.0, 0.55 + u[2] * 0.5), 3)
    missed_payments = int((1 - on_time_ratio) * 10 * u[3])
    device_risk = round(u[4] * 0.35 + (0.4 if u[5] > 0.93 else 0.0), 3)
    age = 21 + int(u[6] * 39)
    monthly_income = round(12_000 + u[7] ** 1.5 * 188_000, 2)
    utilization = round(min(1.0, u[8] * 0.9 + missed_payments * 0.05), 3)
    open_credit_lines = int(1 + u[9] * 12)
    dependents = int(u[10] * 4)
    account_age_days = int(30 + u[11] * 1400)
    return {
        "phone_hash": hash_phone(phone),
        "past_transaction_count": txn_count,
        "avg_order_value": avg_order_value,
        "repayment_on_time_ratio": on_time_ratio,
        "missed_payments": missed_payments,
        "device_fingerprint_risk": device_risk,
        "age": age,
        "monthly_income": monthly_income,
        "credit_utilization": utilization,
        "open_credit_lines": open_credit_lines,
        "dependents": dependents,
        "account_age_days": account_age_days,
    }


def contextual_features(purchase_amount: float, profile: dict, now: datetime) -> dict:
    """Request-time behavioural signals."""
    hour = now.hour
    return {
        "hour_of_day": hour,
        "is_late_night": int(hour < 6 or hour >= 23),  # mild fraud signal
        "amount_to_income_ratio": round(
            purchase_amount / max(profile["monthly_income"], 1.0), 4
        ),
        "amount_vs_avg_order": round(
            purchase_amount / max(profile["avg_order_value"], 1.0), 3
        ),
    }


def to_model_vector(profile: dict, ctx: dict) -> list[float]:
    """Map behavioural profile onto the GMSC feature schema the model expects.

    Order must match MODEL_FEATURES / the training FEATURES list.
    """
    income = profile["monthly_income"] / RUPEES_PER_MODEL_DOLLAR
    util = profile["credit_utilization"]
    missed = profile["missed_payments"]
    late_30 = min(missed, 4)
    late_60 = max(0, min(missed - 2, 3))
    late_90 = max(0, missed - 4)
    debt_ratio = min(3.0, util * 0.6 + ctx["amount_to_income_ratio"])
    open_lines = profile["open_credit_lines"]
    deps = profile["dependents"]
    age = profile["age"]
    total_past_due = late_30 + late_60 + late_90
    return [
        util,
        float(age),
        float(late_30),
        debt_ratio,
        income,
        float(open_lines),
        float(late_90),
        0.0,                      # NumberRealEstateLoansOrLines (unknown for BNPL)
        float(late_60),
        float(deps),
        0.0,                      # IncomeMissing
        float(total_past_due),
        float(total_past_due > 0),
        math.log1p(income),
        income / (deps + 1),
        open_lines / age,
        debt_ratio * income,
    ]

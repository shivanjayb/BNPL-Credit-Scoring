from datetime import date

import pytest

from backend.app.decision import (
    APPROVAL_SCORE_CUTOFF,
    CUTOFF_DEFAULT_RISK,
    probability_to_score,
    repayment_plan,
    rupees,
)
from backend.app.features import build_customer_profile, to_model_vector
from backend.app.scoring import Scorer


@pytest.mark.parametrize("amount", [100, 1000, 99.99, 1234.57, 10_000])
@pytest.mark.parametrize("plan", ["pay_in_15_days", "pay_in_3", "emi_3_months"])
def test_schedule_sums_to_total(amount, plan):
    p = repayment_plan(amount, plan, date(2026, 1, 1))
    assert round(sum(s["amount"] for s in p["schedule"]), 2) == p["total_payable"]
    assert p["total_payable"] == pytest.approx(
        amount * (1.015 if plan == "emi_3_months" else 1), abs=0.01)


def test_due_dates():
    p = repayment_plan(900, "pay_in_3", date(2026, 1, 1))
    assert [s["due_date"] for s in p["schedule"]] == ["2026-01-31", "2026-03-02", "2026-04-01"]


@pytest.mark.parametrize("v,out", [(0, "₹0"), (999, "₹999"), (2500, "₹2,500"),
                                   (1234567, "₹12,34,567")])
def test_rupees(v, out):
    assert rupees(v) == out


def test_score_scale():
    assert probability_to_score(CUTOFF_DEFAULT_RISK) == APPROVAL_SCORE_CUTOFF
    assert probability_to_score(0) == 900 and probability_to_score(1) == 300
    scores = [probability_to_score(p / 100) for p in range(101)]
    assert scores == sorted(scores, reverse=True)


def test_worse_history_never_scores_better():
    scorer = Scorer()
    ctx = {"amount_to_income_ratio": 0.05}
    base = {**build_customer_profile("9876543210"), "missed_payments": 0,
            "credit_utilization": 0.3, "monthly_income": 80_000}

    def risks(field, values):
        return list(scorer.predict([to_model_vector({**base, field: v}, ctx) for v in values]))

    missed = risks("missed_payments", range(6))
    assert missed == sorted(missed) and missed[-1] > missed[0]
    income = risks("monthly_income", [15_000, 40_000, 80_000, 200_000])
    assert income[0] > income[-1]

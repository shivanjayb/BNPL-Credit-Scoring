from datetime import date

import pytest

from backend.app.decision import repayment_plan, rupees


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

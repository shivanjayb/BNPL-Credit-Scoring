"""Fill an empty database with demo activity.

Usage: python -m backend.app.seed [--customers 140] [--days 45]

Applications go through the real model, policy and storage code; only the
customers, amounts and dates are made up. Refuses to touch a database that
already has decisions.
"""

from __future__ import annotations

import argparse
import os
import random
from datetime import datetime, timedelta

from .features import build_customer_profile
from .main import DEFAULT_DB
from .scoring import Scorer
from .store import Conflict, Store, now_ist


def seed(store: Store, scorer: Scorer, customers: int, days: int,
         now: datetime) -> tuple[int, int]:
    rng = random.Random(7)
    phones = [f"9{rng.randint(10**8, 10**9 - 1)}" for _ in range(customers)]
    # some customers always pay on time, some let instalments slip
    late_payers = {p for p in phones if rng.random() < 0.12}
    n_decisions = n_loans = 0
    open_loans: list[tuple[str, dict]] = []

    for back in range(days - 1, -1, -1):
        day = now - timedelta(days=back)
        for phone, loan in open_loans:
            for i in loan["installments"]:
                if (i["status"] != "paid" and i["due_date"] <= day.date().isoformat()
                        and phone not in late_payers):
                    store.pay_installment(loan["id"], i["seq"], day)
                    i["status"] = "paid"
        weekend = 1.5 if day.weekday() >= 5 else 1.0
        for _ in range(int(rng.randint(5, 14) * weekend)):
            # spread over the shopping day, but never in the future
            at = min(day.replace(hour=rng.randint(9, 22), minute=rng.randint(0, 59)), now)
            phone = rng.choice(phones)
            amount = float(round(rng.lognormvariate(8.0, 0.75) / 10) * 10 or 100)
            d = scorer.score(store, build_customer_profile(phone), phone[-4:], amount, at)
            decision_id = store.add_decision(d, at)
            n_decisions += 1
            if d["approved"] and rng.random() < 0.75:
                try:
                    open_loans.append((phone, store.accept_offer(decision_id, at)))
                    n_loans += 1
                except Conflict:
                    pass
    return n_decisions, n_loans


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--customers", type=int, default=140)
    ap.add_argument("--days", type=int, default=45)
    args = ap.parse_args()
    path = os.environ.get("BNPL_DB_PATH", DEFAULT_DB)
    store = Store(path)
    if store.summary(None, now_ist().date())["total_requests"]:
        raise SystemExit(f"{path} already has decisions. Delete it first to reseed.")
    decisions, loans = seed(store, Scorer(), args.customers, args.days, now_ist())
    print(f"Added {decisions} demo decisions and {loans} loans to {path}")


if __name__ == "__main__":
    main()

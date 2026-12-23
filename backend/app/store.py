"""SQLite storage for decisions, loans and instalments.

Phone numbers are never written: rows carry a hash (to group a customer's
activity) and the last four digits (so staff can recognise an entry).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from .decision import repayment_plan
from .features import IST

OFFER_VALID_HOURS = 24

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    day TEXT NOT NULL,
    phone_hash TEXT NOT NULL,
    phone_last4 TEXT NOT NULL,
    amount REAL NOT NULL,
    approved INTEGER NOT NULL,
    decline_code TEXT,
    score INTEGER NOT NULL,
    max_limit REAL NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_created ON decisions(created_at);
CREATE INDEX IF NOT EXISTS decisions_phone ON decisions(phone_hash);
CREATE INDEX IF NOT EXISTS decisions_last4 ON decisions(phone_last4);
CREATE TABLE IF NOT EXISTS loans (
    id TEXT PRIMARY KEY,
    decision_id TEXT NOT NULL UNIQUE REFERENCES decisions(id),
    created_at TEXT NOT NULL,
    phone_hash TEXT NOT NULL,
    phone_last4 TEXT NOT NULL,
    principal REAL NOT NULL,
    total REAL NOT NULL,
    plan_type TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS loans_phone ON loans(phone_hash);
CREATE TABLE IF NOT EXISTS installments (
    loan_id TEXT NOT NULL REFERENCES loans(id),
    seq INTEGER NOT NULL,
    amount REAL NOT NULL,
    due_date TEXT NOT NULL,
    paid_at TEXT,
    PRIMARY KEY (loan_id, seq)
);
"""

# One row per loan with its derived repayment state. :today is the IST date.
LOAN_VIEW = """
SELECT l.*,
       SUM(CASE WHEN i.paid_at IS NULL THEN i.amount ELSE 0 END) AS outstanding,
       MIN(CASE WHEN i.paid_at IS NULL THEN i.due_date END) AS next_due,
       CASE WHEN SUM(i.paid_at IS NULL) = 0 THEN 'paid'
            WHEN SUM(i.paid_at IS NULL AND i.due_date < :today) > 0 THEN 'overdue'
            ELSE 'active' END AS status
FROM loans l JOIN installments i ON i.loan_id = l.id
GROUP BY l.id
"""


class Conflict(Exception):
    """The request is valid but the record's current state rules it out."""


class Store:
    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5,
                                  check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    # --- decisions ---------------------------------------------------------

    def add_decision(self, d: dict, now: datetime) -> str:
        decision_id = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (decision_id, now.isoformat(timespec="seconds"), now.date().isoformat(),
             d["profile"]["phone_hash"], d["phone_last4"], d["purchase_amount"],
             int(d["approved"]), d["decline_code"], d["credit_score"],
             d["max_credit_limit"], json.dumps(d)))
        return decision_id

    @staticmethod
    def _decision_row(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "created_at": row["created_at"],
            "phone_last4": row["phone_last4"], "purchase_amount": row["amount"],
            "approved": bool(row["approved"]), "decline_code": row["decline_code"],
            "credit_score": row["score"], "max_credit_limit": row["max_limit"],
            "loan_id": row["loan_id"],
        }

    def list_decisions(self, *, phone_hash: str | None, last4: str | None,
                       approved: bool | None, limit: int, offset: int) -> dict:
        where, args = ["1=1"], []
        for clause, value in (("d.phone_hash = ?", phone_hash),
                              ("d.phone_last4 = ?", last4),
                              ("d.approved = ?", approved)):
            if value is not None:
                where.append(clause)
                args.append(value)
        cond = " AND ".join(where)
        total = self.db.execute(
            f"SELECT COUNT(*) FROM decisions d WHERE {cond}", args).fetchone()[0]
        rows = self.db.execute(
            f"SELECT d.*, l.id AS loan_id FROM decisions d "
            f"LEFT JOIN loans l ON l.decision_id = d.id WHERE {cond} "
            f"ORDER BY d.created_at DESC, d.rowid DESC LIMIT ? OFFSET ?",
            (*args, limit, offset)).fetchall()
        return {"total": total, "items": [self._decision_row(r) for r in rows]}

    def get_decision(self, decision_id: str) -> dict | None:
        row = self.db.execute(
            "SELECT d.*, l.id AS loan_id FROM decisions d "
            "LEFT JOIN loans l ON l.decision_id = d.id WHERE d.id = ?",
            (decision_id,)).fetchone()
        if row is None:
            return None
        return {**json.loads(row["detail"]), **self._decision_row(row)}

    # --- loans -------------------------------------------------------------

    def exposure(self, phone_hash: str, today: date) -> tuple[float, bool]:
        """What a customer still owes, and whether any of it is overdue."""
        row = self.db.execute(
            "SELECT COALESCE(SUM(i.amount), 0), COALESCE(SUM(i.due_date < ?), 0) "
            "FROM loans l JOIN installments i ON i.loan_id = l.id "
            "WHERE l.phone_hash = ? AND i.paid_at IS NULL",
            (today.isoformat(), phone_hash)).fetchone()
        return round(row[0], 2), row[1] > 0

    def accept_offer(self, decision_id: str, now: datetime) -> dict | None:
        """Turn an approved decision into a loan. None if it does not exist."""
        with self.transaction():
            d = self.get_decision(decision_id)
            if d is None:
                return None
            if d["loan_id"]:
                raise Conflict("This offer has already been accepted.")
            if not d["approved"]:
                raise Conflict("This application was declined, so there is no offer to accept.")
            age = now - datetime.fromisoformat(d["created_at"])
            if age > timedelta(hours=OFFER_VALID_HOURS):
                raise Conflict("This offer has expired. Run a new check.")
            # the customer may have taken another loan since this offer was made
            phone_hash = d["profile"]["phone_hash"]
            outstanding, overdue = self.exposure(phone_hash, now.date())
            if overdue or d["purchase_amount"] > d["max_credit_limit"] - outstanding:
                raise Conflict("The customer's available limit has changed since "
                               "this offer. Run a new check.")
            plan = repayment_plan(d["purchase_amount"],
                                  d["suggested_repayment_plan"]["type"], now.date())
            loan_id = uuid.uuid4().hex[:12]
            self.db.execute(
                "INSERT INTO loans VALUES (?,?,?,?,?,?,?,?)",
                (loan_id, decision_id, now.isoformat(timespec="seconds"), phone_hash,
                 d["phone_last4"], d["purchase_amount"], plan["total_payable"],
                 plan["type"]))
            self.db.executemany(
                "INSERT INTO installments VALUES (?,?,?,?,NULL)",
                [(loan_id, s["seq"], s["amount"], s["due_date"])
                 for s in plan["schedule"]])
        return self.get_loan(loan_id, now.date())

    def pay_installment(self, loan_id: str, seq: int, now: datetime) -> dict | None:
        """Record one instalment as paid. Instalments are paid in order."""
        with self.transaction():
            rows = self.db.execute(
                "SELECT seq, paid_at FROM installments WHERE loan_id = ? ORDER BY seq",
                (loan_id,)).fetchall()
            target = next((r for r in rows if r["seq"] == seq), None)
            if target is None:
                return None
            if target["paid_at"]:
                raise Conflict("This instalment is already paid.")
            if any(r["seq"] < seq and not r["paid_at"] for r in rows):
                raise Conflict("Record the earlier instalment first.")
            self.db.execute(
                "UPDATE installments SET paid_at = ? WHERE loan_id = ? AND seq = ?",
                (now.isoformat(timespec="seconds"), loan_id, seq))
        return self.get_loan(loan_id, now.date())

    def _loan_rows(self, rows: list[sqlite3.Row], today: date) -> list[dict]:
        loans = {r["id"]: {
            "id": r["id"], "decision_id": r["decision_id"],
            "created_at": r["created_at"], "phone_last4": r["phone_last4"],
            "principal": r["principal"], "total": r["total"],
            "plan_type": r["plan_type"], "outstanding": round(r["outstanding"], 2),
            "next_due": r["next_due"], "status": r["status"], "installments": [],
        } for r in rows}
        marks = ",".join("?" * len(loans))
        for i in self.db.execute(
                f"SELECT * FROM installments WHERE loan_id IN ({marks}) ORDER BY seq",
                list(loans)):
            status = ("paid" if i["paid_at"] else
                      "overdue" if i["due_date"] < today.isoformat() else "due")
            loans[i["loan_id"]]["installments"].append({
                "seq": i["seq"], "amount": i["amount"], "due_date": i["due_date"],
                "paid_at": i["paid_at"], "status": status})
        return list(loans.values())

    def get_loan(self, loan_id: str, today: date) -> dict | None:
        rows = self.db.execute(
            f"SELECT * FROM ({LOAN_VIEW}) WHERE id = :id",
            {"today": today.isoformat(), "id": loan_id}).fetchall()
        return self._loan_rows(rows, today)[0] if rows else None

    def list_loans(self, *, status: str | None, today: date,
                   limit: int, offset: int) -> dict:
        args = {"today": today.isoformat(), "status": status,
                "limit": limit, "offset": offset}
        totals = {r["status"]: r for r in self.db.execute(
            f"SELECT status, COUNT(*) AS n, SUM(outstanding) AS outstanding "
            f"FROM ({LOAN_VIEW}) GROUP BY status", args)}
        counts = {s: totals[s]["n"] if s in totals else 0
                  for s in ("active", "overdue", "paid")}
        rows = self.db.execute(
            f"SELECT * FROM ({LOAN_VIEW}) WHERE :status IS NULL OR status = :status "
            "ORDER BY next_due IS NULL, next_due, created_at DESC "
            "LIMIT :limit OFFSET :offset", args).fetchall()
        overdue_amount = self.db.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM installments "
            "WHERE paid_at IS NULL AND due_date < :today", args).fetchone()[0]
        collected = self.db.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM installments "
            "WHERE paid_at IS NOT NULL").fetchone()[0]
        return {
            "total": counts[status] if status else sum(counts.values()),
            "counts": counts,
            "outstanding": round(sum(r["outstanding"] for r in totals.values()), 2),
            "overdue": round(overdue_amount, 2),
            "collected": round(collected, 2),
            "items": self._loan_rows(rows, today),
        }

    # --- analytics ---------------------------------------------------------

    def summary(self, days: int | None, today: date) -> dict:
        since = self._since(days, today)
        r = self.db.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(approved), 0) ok, AVG(score) score, "
            "AVG(CASE WHEN max_limit > 0 THEN max_limit END) lim, MIN(day) first "
            "FROM decisions WHERE day >= ?", (since,)).fetchone()
        n, ok = r["n"], r["ok"]
        daily = {d["day"]: d for d in self.db.execute(
            "SELECT day, COUNT(*) n, SUM(approved) ok FROM decisions "
            "WHERE day >= ? GROUP BY day", (since,))}
        # include quiet days, otherwise the chart hides gaps in traffic
        traffic = []
        if n:
            day = date.fromisoformat(since if days else r["first"])
            day = max(day, today - timedelta(days=89))
            while day <= today:
                d = daily.get(day.isoformat())
                traffic.append({"date": day.isoformat(),
                                "requests": d["n"] if d else 0,
                                "approved": d["ok"] if d else 0,
                                "declined": d["n"] - d["ok"] if d else 0})
                day += timedelta(days=1)
        reasons = [{"code": x["decline_code"], "count": x["n"]}
                   for x in self.db.execute(
                       "SELECT decline_code, COUNT(*) n FROM decisions "
                       "WHERE approved = 0 AND day >= ? "
                       "GROUP BY decline_code ORDER BY n DESC", (since,))]
        return {
            "total_requests": n, "approved": ok, "declined": n - ok,
            "approval_rate": round(ok / n, 4) if n else 0.0,
            "decline_rate": round((n - ok) / n, 4) if n else 0.0,
            "avg_credit_score": round(r["score"] or 0.0, 1),
            "avg_credit_limit": round(r["lim"] or 0.0, 0),
            "daily_traffic": traffic, "decline_reasons": reasons,
        }

    def distribution(self, days: int | None, today: date) -> dict:
        buckets = {b: 0 for b in range(300, 900, 50)}
        risk = {"high_risk_below_620": 0, "medium_620_719": 0,
                "low_720_789": 0, "prime_790_plus": 0}
        approved = declined = 0
        for r in self.db.execute(
                "SELECT score, COUNT(*) n, SUM(approved) ok FROM decisions "
                "WHERE day >= ? GROUP BY score", (self._since(days, today),)):
            score, n = r["score"], r["n"]
            buckets[min(score // 50 * 50, 850)] += n  # 900 belongs to 850-900
            approved += r["ok"]
            declined += n - r["ok"]
            key = ("high_risk_below_620" if score < 620 else
                   "medium_620_719" if score < 720 else
                   "low_720_789" if score < 790 else "prime_790_plus")
            risk[key] += n
        return {
            "histogram": [{"bucket": f"{b}-{900 if b == 850 else b + 49}",
                           "from": b, "count": c} for b, c in buckets.items()],
            "risk_categories": risk,
            "approval": {"approved": approved, "declined": declined},
        }

    @staticmethod
    def _since(days: int | None, today: date) -> str:
        return (today - timedelta(days=days - 1)).isoformat() if days else "0000-01-01"


def now_ist() -> datetime:
    return datetime.now(IST)

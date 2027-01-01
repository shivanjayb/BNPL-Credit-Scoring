"""End-to-end API tests against a temporary database and the in-memory cache."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.store import now_ist


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BNPL_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")  # nothing listens here
    monkeypatch.delenv("BNPL_API_KEY", raising=False)
    with TestClient(main.app) as c:
        yield c


def check(client, phone, amount=100):
    r = client.post("/score", json={"phone_number": phone, "purchase_amount": amount})
    assert r.status_code == 200, r.text
    return r.json()


def find_customer(client, wanted):
    for i in range(400):
        phone = f"98000{i:05d}"
        d = check(client, phone)
        if wanted(d):
            return phone, d
    raise AssertionError("no matching customer")


def approved_customer(client):
    return find_customer(client, lambda d: d["approved"] and d["max_credit_limit"] >= 2000)


def travel(monkeypatch, **delta):
    later = now_ist() + timedelta(**delta)
    monkeypatch.setattr(main, "now_ist", lambda: later)


def test_score_is_stored_and_explained(client):
    d = check(client, "9876543210", 2500)
    saved = client.get(f"/decisions/{d['id']}").json()
    assert saved["credit_score"] == d["credit_score"]
    assert saved["checks"] == d["checks"]
    assert d["approved"] == all(c["passed"] for c in d["checks"])
    assert {f["code"] for f in d["factors"]} >= {"missed_payments", "monthly_income"}


def test_full_phone_number_is_never_stored(client):
    check(client, "9876543210")
    dump = "\n".join(main.state["store"].db.iterdump())
    assert "9876543210" not in dump and "3210" in dump


@pytest.mark.parametrize("other", ["+91 98765 43210", "09876543210", "98765-43210"])
def test_phone_formats_are_one_customer(client, other):
    a, b = check(client, "9876543210"), check(client, other)
    assert a["profile"] == b["profile"] and b["cache_hit"]


@pytest.mark.parametrize("body", [
    {"phone_number": "12345", "purchase_amount": 100},
    {"phone_number": "98765abcde", "purchase_amount": 100},
    {"phone_number": "9 8 7 6 5 4 3", "purchase_amount": 100},
    {"phone_number": "9876543210", "purchase_amount": 0},
    {"phone_number": "9876543210", "purchase_amount": 0.001},
    {"phone_number": "9876543210", "purchase_amount": 2_000_000},
])
def test_bad_input_rejected(client, body):
    assert client.post("/score", json=body).status_code == 422


def test_accept_then_repay(client):
    phone, d = approved_customer(client)
    loan = client.post(f"/decisions/{d['id']}/accept").json()
    assert loan["status"] == "active" and loan["outstanding"] == loan["total"]
    assert client.post(f"/decisions/{d['id']}/accept").status_code == 409

    # what is owed comes off the available limit
    again = check(client, phone)
    assert again["available_limit"] == pytest.approx(
        again["max_credit_limit"] - loan["outstanding"])

    n = len(loan["installments"])
    if n > 1:
        assert client.post(f"/loans/{loan['id']}/installments/{n}/pay").status_code == 409
    for i in range(1, n + 1):
        r = client.post(f"/loans/{loan['id']}/installments/{i}/pay")
        assert r.status_code == 200
    assert r.json()["status"] == "paid"
    assert client.post(f"/loans/{loan['id']}/installments/1/pay").status_code == 409
    after = check(client, phone)
    assert after["available_limit"] == after["max_credit_limit"]


def test_cannot_accept_declined_or_unknown(client):
    d = check(client, "9876543210", 900_000)
    assert not d["approved"] and d["suggested_repayment_plan"] is None
    assert client.post(f"/decisions/{d['id']}/accept").status_code == 409
    assert client.post("/decisions/nope/accept").status_code == 404


def test_two_offers_cannot_exceed_one_limit(client):
    phone, d = approved_customer(client)
    amount = d["max_credit_limit"]
    a, b = check(client, phone, amount), check(client, phone, amount)
    if not a["approved"]:
        pytest.skip("score moved with amount")
    assert client.post(f"/decisions/{a['id']}/accept").status_code == 201
    assert client.post(f"/decisions/{b['id']}/accept").status_code == 409


def test_offer_expires(client, monkeypatch):
    _, d = approved_customer(client)
    travel(monkeypatch, hours=25)
    assert client.post(f"/decisions/{d['id']}/accept").status_code == 409


def test_overdue_blocks_new_credit(client, monkeypatch):
    phone, d = approved_customer(client)
    loan = client.post(f"/decisions/{d['id']}/accept").json()
    travel(monkeypatch, days=120)
    assert client.get(f"/loans/{loan['id']}").json()["status"] == "overdue"
    listing = client.get("/loans?status=overdue").json()
    assert listing["total"] == 1 and listing["overdue"] == loan["total"]
    blocked = check(client, phone)
    assert blocked["decline_code"] == "overdue"
    for i in loan["installments"]:
        client.post(f"/loans/{loan['id']}/installments/{i['seq']}/pay")
    assert check(client, phone)["approved"]


def test_search_and_filter(client):
    check(client, "9876543210"), check(client, "9876500000", 900_000)
    assert client.get("/decisions?q=3210").json()["total"] == 1
    assert client.get("/decisions", params={"q": "+91 9876543210"}).json()["total"] == 1
    assert client.get("/decisions?q=98").status_code == 422
    declined = client.get("/decisions?status=declined").json()["items"]
    assert declined and not any(d["approved"] for d in declined)
    page = client.get("/decisions?limit=1&offset=1").json()
    assert page["total"] == 2 and len(page["items"]) == 1


def test_stats_agree_with_decisions(client):
    for i in range(30):
        check(client, f"97000{i:05d}", 3000)
    s = client.get("/admin/stats?days=7").json()
    dist = client.get("/admin/distribution").json()
    assert s["total_requests"] == 30 == s["approved"] + s["declined"]
    assert len(s["daily_traffic"]) == 7
    assert sum(r["count"] for r in s["decline_reasons"]) == s["declined"]
    assert sum(b["count"] for b in dist["histogram"]) == 30
    assert sum(dist["risk_categories"].values()) == 30


def test_access_key(client, monkeypatch):
    monkeypatch.setenv("BNPL_API_KEY", "secret")
    assert client.get("/health").status_code == 200
    for path in ("/decisions", "/loans", "/policy", "/admin/stats", "/admin/model",
                 "/admin/distribution", "/admin/performance"):
        assert client.get(path).status_code == 401, path
    assert client.post("/score", json={}).status_code == 401
    assert client.get("/loans", headers={"X-API-Key": "secret"}).status_code == 200


def test_history_survives_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("BNPL_DB_PATH", str(tmp_path / "keep.db"))
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    with TestClient(main.app) as c:
        check(c, "9876543210")
    with TestClient(main.app) as c:
        assert c.get("/admin/stats").json()["total_requests"] == 1

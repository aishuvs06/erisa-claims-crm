from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditEvent, Claim, Payment

from .conftest import claims_csv, payments_csv


def queue(client, view="today", **params):
    page = client.get("/api/claims", params={"view": view, "limit": 200, **params}).json()
    return [c["claim_number"] for c in page["items"]]


def change(client, claim, to, **extra):
    body = {"from_status": claim.status, "to_status": to, **extra}
    return client.post(f"/api/claims/{claim.id}/status", json=body)


# --- signing in ---------------------------------------------------------------------


def test_everything_needs_a_sign_in(db):
    stranger = TestClient(app, headers={"X-Requested-With": "claims-crm"})
    for path in ("claims", "claims/1", "options", "imports", "payments/unmatched", "dashboard"):
        assert stranger.get(f"/api/{path}").status_code == 401
    for path in ("claims/1/status", "claims/1/activities", "claims/1/summary", "imports",
                 "dashboard/narrative", "payments/1/match"):  # fmt: skip
        assert stranger.post(f"/api/{path}", json={}).status_code in (401, 422)


def test_requests_from_other_sites_are_refused(client):
    refused = client.post("/api/dashboard/narrative", headers={"X-Requested-With": ""})
    assert refused.status_code == 403


def test_sign_out_ends_the_session(client):
    token = client.cookies["session"]
    client.delete("/api/session")
    client.cookies.set("session", token)
    assert client.get("/api/session").status_code == 401


def test_idle_sessions_end(client, set_time):
    set_time(2026, 12, 10, 20)
    assert client.get("/api/session").status_code == 401


def test_guessing_passwords_is_slowed_down(db):
    guesser = TestClient(app, headers={"X-Requested-With": "claims-crm"})
    body = {"username": "ana", "password": "nope"}
    tries = [guesser.post("/api/session", json=body).status_code for _ in range(9)]
    assert tries == [401] * 8 + [429]


# --- the work list ------------------------------------------------------------------


def test_order_is_deadline_then_money_owed(client, load):
    load(
        claims=claims_csv(
            {"claim_number": "SMALL", "status": "Appealed", "expected_amount": "50"},
            {"claim_number": "BIG", "status": "In Review", "expected_amount": "9000"},
            {"claim_number": "PARTPAID", "status": "Appealed", "expected_amount": "9500"},
            {"claim_number": "LATER", "denial_received_date": "2026-09-10"},
            {"claim_number": "SOONLOW", "denial_received_date": "2026-09-06",
             "expected_amount": "10"},
            {"claim_number": "SOONHIGH", "denial_received_date": "2026-09-06",
             "expected_amount": "20"},
            {"claim_number": "NODATE", "denial_date": "", "denial_received_date": "",
             "next_follow_up": "2027-01-15"},
            {"claim_number": "NOTYET", "status": "Appealed", "next_follow_up": "2026-12-11"},
            {"claim_number": "TOOLATE", "denial_date": "2026-05-01",
             "denial_received_date": "2026-05-05", "date_of_service": "2026-04-01"},
            {"claim_number": "CLOSED", "status": "Denied - Final"},
        ),
        payments=payments_csv("H01,PARTPAID,2026-11-01,9000,P1"),
    )  # fmt: skip
    assert queue(client) == [
        "NODATE", "SOONHIGH", "SOONLOW", "LATER", "BIG", "PARTPAID", "SMALL",
    ]  # fmt: skip
    assert queue(client, "expired") == ["TOOLATE"]


def test_last_day_to_file_still_counts(client, load, set_time):
    load(claims=claims_csv({"denial_date": "2026-06-01", "denial_received_date": "2026-06-13"}))
    assert queue(client) == ["100"]  # June 13 + 180 days = December 10, today
    set_time(2026, 12, 11)
    client.post("/api/session", json={"username": "ana", "password": "correct horse battery"})
    assert (queue(client), queue(client, "expired")) == ([], ["100"])


def test_close_deadline_shows_even_if_the_follow_up_is_later(client, load):
    load(claims=claims_csv({"denial_date": "2026-06-20", "denial_received_date": "2026-06-25",
                            "next_follow_up": "2026-12-30"}))  # fmt: skip
    assert queue(client) == ["100"]


def test_search_and_filters(client, sample):
    assert queue(client, "all", search="0001895285") == ["1895285"]
    assert queue(client, "all", search="pt-20261") == ["1895285"]
    assert len(queue(client, "all", search="7837256")) == 2
    assert queue(client, "all", search="%") == []
    assert len(queue(client, "all", hospital_id="H05")) == 5


def test_mine(client, load, find):
    load(claims=claims_csv({}, {"claim_number": "200"}))
    me = client.get("/api/session").json()["id"]
    client.patch(f"/api/claims/{find('H01', '200').id}", json={"assignee_id": me})
    assert queue(client, whose="mine") == ["200"]
    assert queue(client, whose="unassigned") == ["100"]


# --- statuses -----------------------------------------------------------------------


def test_the_whole_life_of_a_claim(client, load, find):
    load(claims=claims_csv({}))
    assert change(client, find("H01", "100"), "In Review").status_code == 422  # no appeal yet
    done = change(client, find("H01", "100"), "Appealed", appeal_filed_date="2026-12-09")
    assert done.json()["appeal_filed_date"] == "2026-12-09"
    assert change(client, find("H01", "100"), "Paid").status_code == 422  # no money yet
    assert change(client, find("H01", "100"), "Denied - Final").status_code == 422  # why?
    assert change(client, find("H01", "100"), "Denied - Final", reason="Lost").status_code == 200
    assert change(client, find("H01", "100"), "In Review", reason="  ").status_code == 422
    done = change(client, find("H01", "100"), "In Review", reason="New records found")
    last = done.json()["status_changes"][-1]
    assert (last["reason"], last["changed_by"]) == ("New records found", "Ana Lyst")


def test_two_people_changing_one_claim(client, load, find):
    load(claims=claims_csv({}))
    claim = find("H01", "100")
    body = {"from_status": "New", "to_status": "Appealed"}
    assert client.post(f"/api/claims/{claim.id}/status", json=body).status_code == 200
    assert client.post(f"/api/claims/{claim.id}/status", json=body).status_code == 409


def test_our_later_change_beats_an_older_file(client, load, find, set_time):
    load(claims=claims_csv({}))
    change(client, find("H01", "100"), "Appealed")
    load(claims=claims_csv({"created_at": "2026-12-09T09:00", "status": "New",
                            "expected_amount": "1500"}))  # fmt: skip
    claim = find("H01", "100")
    assert (claim.status, claim.expected_cents) == ("Appealed", 150000)


def test_received_date_from_the_letter_is_kept(client, load, find):
    load(claims=claims_csv({"denial_received_date": "1900-01-01"}))
    url = f"/api/claims/{find('H01', '100').id}"
    assert client.patch(url, json={"denial_received_date": "2026-08-01"}).status_code == 422
    fixed = client.patch(url, json={"denial_received_date": "2026-09-20"}).json()
    assert (fixed["appeal_deadline"], fixed["flags"]) == ("2027-03-19", [])
    load(claims=claims_csv({"created_at": "2026-12-01T09:00"}))
    assert find("H01", "100").denial_received_date == date(2026, 9, 20)


# --- entries ------------------------------------------------------------------------


def test_logging_and_correcting_work(client, sign_in, load, find):
    load(claims=claims_csv({"status": "Appealed"}))
    url = f"/api/claims/{find('H01', '100').id}/activities"
    entry = {"type": "Call", "activity_date": "2026-12-10", "note": "Called."}
    late = {**entry, "activity_date": "2026-12-11"}
    assert client.post(url, json=late).status_code == 422
    claim = client.post(url, json={**entry, "next_follow_up": "2026-12-20"}).json()
    assert claim["next_follow_up"] == "2026-12-20"
    assert queue(client) == []  # worked, so it leaves today's list

    entry_url = f"/api/activities/{claim['activities'][0]['id']}"
    fixed = {**entry, "note": "Called twice."}
    assert sign_in("ben").put(entry_url, json=fixed).status_code == 403
    saved = client.put(entry_url, json=fixed).json()["activities"][0]
    assert (saved["note"], saved["revisions"][0]["note"]) == ("Called twice.", "Called.")


# --- money --------------------------------------------------------------------------


def test_dashboard_matches_the_files(client, sample):
    data = client.get("/api/dashboard").json()
    assert data["all_time_cents"] == 10478269  # every payment once, without the unmatched one
    assert (data["unmatched_count"], data["unmatched_cents"]) == (1, 150000)
    assert data["this_month_cents"] == 0
    assert data["last_month_cents"] == 10478269 - 570450  # one payment came in October
    for group in ("by_month", "by_hospital", "by_payer"):
        assert sum(item["cents"] for item in data[group]) == data["all_time_cents"]
    month = client.get("/api/dashboard", params={"period": "last_month"}).json()
    assert sum(item["cents"] for item in month["by_payer"]) == data["last_month_cents"]


def test_matching_a_payment_by_hand(client, db, sample, find):
    waiting = client.get("/api/payments/unmatched").json()[0]
    assert len(waiting["candidates"]) == 2
    target = find("H01", "7837256")
    body = {"claim_id": target.id, "reason": "Payer confirmed the hospital"}
    url = f"/api/payments/{waiting['id']}/match"
    assert client.post(url, json=body).status_code == 204
    assert client.post(url, json=body).status_code == 409
    assert db.scalar(select(Payment.id).where(Payment.claim_id.is_(None))) is None


# --- uploads and records ------------------------------------------------------------


def test_upload(client, db):
    files = [("files", ("a.csv", claims_csv({}), "text/csv"))]
    done = client.post("/api/imports", files=files)
    assert done.status_code == 201
    assert done.json()["files"][0]["counts"] == {"added": 1}
    bad = client.post("/api/imports", files=[*files, ("files", ("b.csv", "x,y\n1,2"))])
    assert bad.status_code == 422
    assert len(client.get("/api/imports").json()) == 1


def test_opening_a_claim_is_recorded(client, db, load):
    load(claims=claims_csv({}))
    claim = db.scalar(select(Claim))
    client.get(f"/api/claims/{claim.id}")
    client.get(f"/api/claims/{claim.id}")
    seen = db.scalars(select(AuditEvent).where(AuditEvent.action == "claim_viewed")).all()
    assert [e.entity_id for e in seen] == [str(claim.id)]


@pytest.mark.parametrize("path", ["/healthz", "/api/nothing"])
def test_plain_paths(client, path):
    assert client.get(path).status_code == (200 if path == "/healthz" else 404)

from datetime import date

import pytest
from sqlalchemy import func, select

from app.importer.files import UnreadableFile, read_file
from app.models import Activity, Claim, ClaimVersion, Payment, StatusChange
from app.services.claims import paid_totals

from .conftest import DATA, activities_csv, claims_csv, payments_csv


def paid(db, claim):
    return paid_totals(db, [claim.id]).get(claim.id, 0)


def codes(batch):
    return [issue.code for issue in batch.issues]


# --- the sample ---------------------------------------------------------------------


def test_sample_counts(db, sample):
    assert db.scalar(select(func.count()).select_from(Claim)) == 63
    assert db.scalar(select(func.count()).select_from(Payment)) == 14
    assert db.scalar(select(func.count()).select_from(Activity)) == 135


def test_newest_version_wins_whatever_the_row_order(sample, find):
    assert find("H02", "1895285").expected_cents == 658813  # the newer row comes first
    assert find("H02", "1895285").status == "Appealed"
    assert find("H07", "437517A").status == "Denied - Final"


def test_same_number_at_two_hospitals_is_two_claims(db, sample, find):
    assert paid(db, find("H01", "7837256")) == 166066
    assert paid(db, find("H04", "7837256")) == 278055  # sent three times, counted once


def test_equal_amounts_with_different_references_both_count(db, sample, find):
    claim = find("H06", "1930029")
    assert paid(db, claim) == claim.expected_cents == 1442126
    assert claim.status == "Paid"


def test_status_follows_the_money(sample, find):
    assert find("H01", "7657979").status == "Paid"  # file said Appealed, money is all in
    assert find("H08", "3550469").status == "In Review"  # file said Paid, no money came
    assert find("H05", "3601158").status == "New"  # part paid; the promised $5,000 is not money


def test_payment_with_no_claim_waits(db, sample):
    waiting = db.scalars(select(Payment).where(Payment.claim_id.is_(None))).all()
    assert [(p.hospital_id, p.claim_number, p.amount_cents) for p in waiting] == [
        ("H02", "7837256", 150000)
    ]


def test_stand_in_dates_give_an_estimated_deadline(sample, find):
    claim = find("H03", "8074056")  # received 01/01/1900
    assert claim.denial_received_date is None
    assert (claim.appeal_deadline, claim.deadline_basis) == (date(2027, 5, 8), "denial")


def test_payer_names_are_merged(db, sample, find):
    assert find("H07", "1714707").payer.name == "Summit Benefits Group"
    assert find("H02", "8629464").payer is None


def test_importing_the_sample_again_changes_nothing(db, sample, load):
    def snapshot():
        return [
            db.scalar(select(func.count()).select_from(m))
            for m in (Claim, ClaimVersion, Payment, Activity, StatusChange)
        ]

    before = snapshot()
    again = load(**{p.stem: p.read_text() for p in DATA.glob("*.csv")})
    assert snapshot() == before
    assert not any("added" in f["counts"] or "updated" in f["counts"] for f in again.files)


# --- files we haven't seen ----------------------------------------------------------


def test_older_file_arriving_later_is_ignored(load, find):
    load(claims=claims_csv({"created_at": "2026-10-01T09:00", "expected_amount": "900"}))
    batch = load(claims=claims_csv({"created_at": "2026-09-01T09:00", "expected_amount": "1"}))
    assert find("H01", "100").expected_cents == 90000
    assert "older_than_ours" in codes(batch)


def test_newer_file_updates_but_blanks_do_not_erase(load, find):
    load(claims=claims_csv({}))
    load(claims=claims_csv({"created_at": "10/01/2026 08:00", "payer_name": " ",
                            "expected_amount": "$1,250.00", "status": "appealed"}))  # fmt: skip
    claim = find("H01", "100")
    assert (claim.expected_cents, claim.payer.name, claim.status) == (
        125000, "Acme Health", "Appealed",
    )  # fmt: skip


def test_payment_first_claim_later(db, load, find):
    load(payments=payments_csv("H01,0100,2026-11-01,1000.00,P1"))
    load(claims=claims_csv({}))
    claim = find("H01", "100")
    assert (paid(db, claim), claim.status) == (100000, "Paid")


def test_money_taken_back_reopens_the_claim(load, find):
    load(claims=claims_csv({}), payments=payments_csv("H01,100,2026-11-01,1000,P1"))
    assert find("H01", "100").status == "Paid"
    load(payments=payments_csv("H01,100,2026-11-20,(400.00),P2"))
    assert find("H01", "100").status == "In Review"


def test_one_reference_can_pay_two_claims(db, load, find):
    load(
        claims=claims_csv({}, {"claim_number": "200"}),
        payments=payments_csv("H01,100,2026-11-01,10,P1", "H01,200,2026-11-01,20,P1"),
    )
    assert (paid(db, find("H01", "100")), paid(db, find("H01", "200"))) == (1000, 2000)


def test_same_reference_different_amount_is_flagged_not_added(db, load, find):
    batch = load(
        claims=claims_csv({}),
        payments=payments_csv("H01,100,2026-11-01,10,P1", "H01,100,2026-11-01,15,p1 "),
    )
    assert paid(db, find("H01", "100")) == 1000
    assert "payment_conflict" in codes(batch)


def test_bad_rows_are_reported_and_the_rest_goes_in(db, load, find):
    batch = load(
        claims=claims_csv({}, {"claim_number": ""}, {"claim_number": "300", "status": "Pending"},
                          {"claim_number": "400", "billed_amount": "lots"}),
        payments=payments_csv("H01,100,2026-11-01,oops,P1", "H01,100,2027-05-01,10,P2",
                              "H01,100,2026-11-01,10,P3", "H01,100,2026-11-01,1,000.00,P4"),
    )  # fmt: skip
    assert db.scalar(select(func.count()).select_from(Claim)) == 3
    assert find("H01", "300").status == "New"
    assert paid(db, find("H01", "100")) == 1000
    assert {"missing_id", "unreadable_value", "unreadable_payment", "future_payment",
            "wrong_columns"} <= set(codes(batch))  # fmt: skip


def test_unknown_hospital_is_kept_and_named_later(load, find):
    batch = load(claims=claims_csv({"account_id": "h99"}))
    assert "unknown_hospital" in codes(batch)
    load(accounts="account_id,hospital_name,city,state\nH99,New Hospital,Waco,TX")
    assert find("H99", "100").hospital.name == "New Hospital"


def test_file_does_not_reopen_a_closed_claim(load, find):
    load(claims=claims_csv({"status": "Denied - Final"}))
    batch = load(claims=claims_csv({"status": "In Review", "created_at": "2026-11-01T09:00"}))
    assert find("H01", "100").status == "Denied - Final"
    assert "status_kept" in codes(batch)


def test_files_are_told_apart_by_their_columns(load, find):
    source = read_file("whatever.csv", b"\xef\xbb\xbf" + claims_csv({}).encode())
    assert (source.kind, len(source.rows)) == ("claims", 1)
    with pytest.raises(UnreadableFile):
        read_file("x.csv", b"a,b\n1,2")
    with pytest.raises(UnreadableFile):
        read_file("x.xlsx", b"PK\x03\x04\x00\x00")


def test_corrected_entry_is_not_added_again(db, load, client, find):
    body = activities_csv('H01,100,2026-10-01,Call,K. Nguyen,"Emailed, then called"')
    load(claims=claims_csv({}), activities=body)
    entry = db.scalar(select(Activity))
    client.put(f"/api/activities/{entry.id}",
               json={"type": "Email", "activity_date": "2026-10-01", "note": "Fixed"})  # fmt: skip
    load(activities=body)
    db.expire_all()
    assert [a.note for a in db.scalars(select(Activity))] == ["Fixed"]

"""Load a batch of hospital files.

The whole batch is one transaction. A bad row is reported and skipped; it never stops
the rest. Importing the same file twice changes nothing.

Files are handled in a fixed order (accounts, claims, payments, activities) whatever
order they were uploaded in. Claim statuses are checked against the money last, once
every payment is in.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import to_office_time, today
from ..models import (
    Activity,
    Claim,
    ClaimVersion,
    Hospital,
    ImportBatch,
    ImportIssue,
    Payer,
    Payment,
    User,
)
from ..rules import CLOSED_STATUSES, Status
from ..services.claims import (
    paid_totals,
    record_status,
    refresh_deadline,
    settle_status_with_money,
)
from . import parsing
from .files import SourceFile

ORDER = ("accounts", "claims", "payments", "activities")
Row = dict[str, str]


def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def import_files(db: Session, files: list[SourceFile], user: User) -> ImportBatch:
    batch = ImportBatch(imported_by_id=user.id, files=[])
    db.add(batch)
    db.flush()
    Importer(db, batch).run(files)
    return batch


class Importer:
    def __init__(self, db: Session, batch: ImportBatch):
        self.db = db
        self.batch = batch
        self.file = ""
        self.row: int | None = None
        self.counts: Counter[str] = Counter()
        self.hospitals = {h.id: h for h in db.scalars(select(Hospital))}
        self.payers = {p.key: p for p in db.scalars(select(Payer))}
        self.claims: dict[tuple[str, str], Claim] = {}
        self.loaded_hospitals: set[str] = set()
        # What we already have for those hospitals, so rows need no query of their own.
        self.version_hashes: set[tuple[int, str]] = set()
        self.payments: dict[str, Payment] = {}  # by dedupe_key
        self.activity_hashes: set[str] = set()
        self.touched: set[int] = set()  # claims whose status must be checked against money
        self.said_paid: dict[int, tuple[str, int | None]] = {}  # claim id -> file, row

    # --- running the batch ---------------------------------------------------------

    def run(self, files: list[SourceFile]) -> None:
        handlers: dict[str, Callable[[list[tuple[int, Row]]], None]] = {
            "accounts": self.load_accounts,
            "claims": self.load_claims,
            "payments": self.load_payments,
            "activities": self.load_activities,
        }
        report = []
        for source in sorted(files, key=lambda f: ORDER.index(f.kind)):
            self.file, self.counts = source.name, Counter()
            self.load_claims_of({parsing.account_id(r["account_id"]) for _, r in source.rows})
            for line in source.broken_rows:
                self.row = line
                self.skip("wrong_columns", "This row has the wrong number of columns.")
            handlers[source.kind](source.rows)
            report.append(
                {
                    "name": source.name,
                    "kind": source.kind,
                    "rows": len(source.rows) + len(source.broken_rows),
                    "counts": dict(self.counts),
                }
            )
        self.batch.files = report
        self.db.flush()
        self.attach_waiting_rows()
        self.check_statuses()
        self.db.flush()

    def issue(self, severity: str, code: str, message: str, claim: Claim | None = None) -> None:
        self.db.add(
            ImportIssue(
                batch_id=self.batch.id,
                severity=severity,
                code=code,
                file=self.file,
                row=self.row,
                message=message,
                claim_id=claim.id if claim else None,
            )
        )

    def skip(self, code: str, message: str) -> None:
        self.counts["skipped"] += 1
        self.issue("error", code, f"{message} The row was not imported.")

    def read(self, row: Row, column: str, parser: Callable, claim: Claim | None = None):
        """Parse an optional cell. If it can't be read, report it and carry on without it."""
        try:
            return parser(row[column])
        except ValueError as error:
            self.issue("review", "unreadable_value", f"{column}: {error}. Left blank.", claim)
            return None

    # --- lookups -------------------------------------------------------------------

    def load_claims_of(self, hospital_ids: set[str | None]) -> None:
        """Load what we have for the hospitals in this file, not whole tables."""
        wanted = {h for h in hospital_ids if h} - self.loaded_hospitals
        if wanted:
            for claim in self.db.scalars(select(Claim).where(Claim.hospital_id.in_(wanted))):
                self.claims[(claim.hospital_id, claim.claim_number)] = claim
            versions = (
                select(ClaimVersion.claim_id, ClaimVersion.content_hash)
                .join(Claim, ClaimVersion.claim_id == Claim.id)
                .where(Claim.hospital_id.in_(wanted))
            )
            self.version_hashes |= {(row[0], row[1]) for row in self.db.execute(versions)}
            for payment in self.db.scalars(select(Payment).where(Payment.hospital_id.in_(wanted))):
                self.payments[payment.dedupe_key] = payment
            hashes = select(Activity.source_hash).where(
                Activity.hospital_id.in_(wanted), Activity.source_hash.is_not(None)
            )
            self.activity_hashes |= set(self.db.scalars(hashes))
            self.loaded_hospitals |= wanted

    def hospital(self, hospital_id: str) -> Hospital:
        """An unknown hospital gets a stand-in, so its deadlines still reach the queue."""
        if hospital_id not in self.hospitals:
            hospital = Hospital(id=hospital_id, name=f"Unknown hospital ({hospital_id})")
            self.db.add(hospital)
            self.db.flush()
            self.hospitals[hospital_id] = hospital
            self.issue(
                "review",
                "unknown_hospital",
                f"{hospital_id} is not in any accounts file yet. Its rows were kept; "
                "import the accounts file to give it a name.",
            )
        return self.hospitals[hospital_id]

    def payer(self, value: str | None) -> Payer | None:
        name = parsing.text(value)
        if not name:
            return None
        key = name.lower()
        if key not in self.payers:
            payer = Payer(key=key, name=name.title() if name.isupper() else name)
            self.db.add(payer)
            self.db.flush()
            self.payers[key] = payer
        payer = self.payers[key]
        if payer.name == key.title() and not name.isupper():
            payer.name = name  # prefer the hospital's own capitals once we see them
        return payer

    def ids(self, row: Row) -> tuple[str, str] | None:
        hospital_id = parsing.account_id(row["account_id"])
        number = parsing.claim_number(row["claim_number"])
        if not hospital_id or not number:
            self.skip("missing_id", "The hospital or the claim number is missing.")
            return None
        return hospital_id, number

    # --- accounts ------------------------------------------------------------------

    def load_accounts(self, rows: list[tuple[int, Row]]) -> None:
        for self.row, row in rows:
            hospital_id = parsing.account_id(row["account_id"])
            name = parsing.text(row["hospital_name"])
            if not hospital_id or not name:
                self.skip("missing_id", "The hospital's ID or name is missing.")
                continue
            values = {
                "name": name,
                "city": parsing.text(row.get("city")),
                "state": parsing.text(row.get("state")),
            }
            hospital = self.hospitals.get(hospital_id)
            if not hospital:
                hospital = Hospital(id=hospital_id, **values)
                self.db.add(hospital)
                self.hospitals[hospital_id] = hospital
                self.counts["added"] += 1
            elif all(getattr(hospital, k) == v for k, v in values.items()):
                self.counts["unchanged"] += 1
            else:
                for key, value in values.items():
                    setattr(hospital, key, value)
                self.counts["updated"] += 1
        self.db.flush()

    # --- claims --------------------------------------------------------------------

    def load_claims(self, rows: list[tuple[int, Row]]) -> None:
        # Pick the newest version of each claim inside the file first. Rows are not in
        # date order, so "the last one wins" would be wrong.
        versions: dict[tuple[str, str], list[tuple[datetime | None, int, Row]]] = {}
        for self.row, row in rows:
            ids = self.ids(row)
            if not ids:
                continue
            made = self.read(row, "created_at", parsing.moment)
            if made and made.date() > today():
                self.issue(
                    "review", "future_created_at",
                    f"Claim {ids[1]} says it was created in the future ({made:%b %d, %Y}). "
                    "We treated its date as unknown.",
                )  # fmt: skip
                made = None
            versions.setdefault(ids, []).append((made, self.row, row))

        # Create the new claims together, so their ids come from one flush.
        new = versions.keys() - self.claims.keys()
        for ids, found in versions.items():
            if ids in new:
                self.row = found[0][1]
                self.hospital(ids[0])
                claim = Claim(hospital_id=ids[0], claim_number=ids[1], status=Status.NEW)
                self.db.add(claim)
                self.claims[ids] = claim
        self.db.flush()

        for (hospital_id, number), found in versions.items():
            found.sort(key=lambda v: (v[0] or datetime.min, v[1]))
            made, self.row, row = found[-1]
            claim = self.claims[(hospital_id, number)]
            is_new = (hospital_id, number) in new
            if len(found) > 1:
                self.issue(
                    "info", "several_versions",
                    f"Claim {number} is in this file {len(found)} times. We used the newest "
                    f"version (row {self.row}).", claim,
                )  # fmt: skip
                self.counts["older versions"] += len(found) - 1

            seen = [self.keep_version(claim, m, r) for m, _, r in found]
            older = not is_new and (made or datetime.min) < (
                claim.source_created_at or datetime.min
            )
            if not seen[-1]:
                self.counts["unchanged"] += 1
            elif older:
                self.counts["older versions"] += 1
                self.issue(
                    "info", "older_than_ours",
                    f"Claim {number}: this version is not newer than the one we have, "
                    "so nothing was changed.", claim,
                )  # fmt: skip
            else:
                self.apply_version(claim, row, made, is_new)
                self.counts["added" if is_new else "updated"] += 1

    def keep_version(self, claim: Claim, made: datetime | None, row: Row) -> bool:
        """Store what the hospital sent. False when we already had this exact version."""
        cleaned = {k: parsing.text(v) for k, v in row.items() if k not in ("claim_number",)}
        content_hash = _digest(sorted(cleaned.items(), key=lambda item: item[0]))
        if (claim.id, content_hash) in self.version_hashes:
            return False
        self.version_hashes.add((claim.id, content_hash))
        self.db.add(
            ClaimVersion(
                claim_id=claim.id,
                batch_id=self.batch.id,
                source_created_at=made,
                content_hash=content_hash,
                raw=row,
            )
        )
        return True

    def apply_version(self, claim: Claim, row: Row, made: datetime | None, is_new: bool) -> None:
        number = claim.claim_number
        if made is None:
            self.issue(
                "review", "no_created_at",
                f"Claim {number} has no usable created date, so we can't tell how recent it is.",
                claim,
            )  # fmt: skip

        payer = self.payer(row["payer_name"])
        incoming = {
            "patient_ref": parsing.text(row["patient_ref"]),
            "payer_id": payer.id if payer else None,
            "denial_reason": parsing.text(row["denial_reason"]),
            "date_of_service": self.real_date(claim, row, "date_of_service"),
            "denial_date": self.real_date(claim, row, "denial_date"),
            "billed_cents": self.amount(claim, row, "billed_amount"),
            "expected_cents": self.amount(claim, row, "expected_amount"),
        }
        received = self.real_date(claim, row, "denial_received_date")
        if not claim.received_date_confirmed:
            incoming["denial_received_date"] = received
        # A blank in a newer file means "not sent", not "erase what we know".
        for column, value in incoming.items():
            if value is not None:
                setattr(claim, column, value)

        if not claim.payer_id:
            self.issue("review", "payer_missing", f"Claim {number} has no payer.", claim)
        if not claim.expected_cents:
            self.issue("review", "expected_missing", f"Claim {number} has no expected amount.",
                       claim)  # fmt: skip
        if claim.date_of_service and claim.denial_date:
            if claim.date_of_service > claim.denial_date:
                self.issue(
                    "review", "dates_conflict",
                    f"Claim {number}: the date of service ({claim.date_of_service:%b %d, %Y}) is "
                    f"after the denial date ({claim.denial_date:%b %d, %Y}). One is wrong.", claim,
                )  # fmt: skip

        refresh_deadline(claim)
        if claim.deadline_basis != "received":
            self.issue(
                "review", "received_date_missing",
                f"Claim {number} has no real date for when the denial letter arrived"
                + (", so its deadline is counted from the date on the letter."
                   if claim.deadline_basis == "denial" else ", and no denial date either."),
                claim,
            )  # fmt: skip

        self.apply_follow_up(claim, row, made)
        self.apply_status(claim, row, made, is_new)
        claim.source_created_at = made or claim.source_created_at
        self.touched.add(claim.id)

    def real_date(self, claim: Claim, row: Row, column: str) -> date | None:
        value = self.read(row, column, parsing.day, claim)
        if parsing.is_placeholder(value):
            self.issue(
                "review", "placeholder_date",
                f"Claim {claim.claim_number}: {column} is {value.isoformat()}, a stand-in for "
                "“unknown”. Treated as missing.", claim,
            )  # fmt: skip
            return None
        if value and value > today():
            self.issue(
                "review", "future_date",
                f"Claim {claim.claim_number}: {column} is in the future "
                f"({value.isoformat()}). Treated as missing.", claim,
            )  # fmt: skip
            return None
        return value

    def amount(self, claim: Claim, row: Row, column: str) -> int | None:
        value = self.read(row, column, parsing.money, claim)
        if value is not None and value < 0:
            self.issue("review", "negative_amount",
                       f"Claim {claim.claim_number}: {column} is negative. Left blank.",
                       claim)  # fmt: skip
            return None
        return value

    def person_was_later(self, set_at: datetime | None, made: datetime | None) -> bool:
        """Did one of our people change this after the hospital created this version?"""
        return set_at is not None and (made is None or to_office_time(set_at) > made)

    def apply_follow_up(self, claim: Claim, row: Row, made: datetime | None) -> None:
        value = self.read(row, "next_follow_up", parsing.day, claim)
        if parsing.is_placeholder(value):
            value = None
        if not self.person_was_later(claim.follow_up_set_at, made):
            claim.next_follow_up = value

    def apply_status(self, claim: Claim, row: Row, made: datetime | None, is_new: bool) -> None:
        number = claim.claim_number
        status = self.read(row, "status", parsing.status, claim)
        reason = f"First received in {self.file}"

        if status == Status.PAID:
            # The file saying so is not money. check_statuses() decides once payments are in.
            self.said_paid[claim.id] = (self.file, self.row)
            status = Status.IN_REVIEW if is_new else None
            reason = f"{self.file} says Paid, but only money received makes a claim Paid"
        if is_new:
            record_status(
                self.db, claim, status or Status.NEW, source="file",
                reason=reason, first=True,
            )  # fmt: skip
            return
        if status is None or status == claim.status:
            return
        if self.person_was_later(claim.status_set_at, made):
            why = "an analyst changed it after this version was created"
        elif claim.status in CLOSED_STATUSES:
            why = "only a person can reopen a closed claim"
        elif status == Status.NEW and claim.appeal_filed_date:
            why = "we have an appeal on record"
        else:
            record_status(self.db, claim, status, source="file",
                          reason=f"Newer version in {self.file}")  # fmt: skip
            return
        self.issue(
            "review", "status_kept",
            f"Claim {number}: the file says {status}, but we kept {claim.status} because {why}.",
            claim,
        )  # fmt: skip

    # --- payments ------------------------------------------------------------------

    def load_payments(self, rows: list[tuple[int, Row]]) -> None:
        for self.row, row in rows:
            ids = self.ids(row)
            if not ids:
                continue
            hospital_id, number = ids
            try:
                amount = parsing.money(row["amount"])
                paid_on = parsing.day(row["payment_date"])
            except ValueError as error:
                self.skip("unreadable_payment", f"Payment for claim {number}: {error}.")
                continue
            if not amount or not paid_on or parsing.is_placeholder(paid_on):
                self.skip("incomplete_payment",
                          f"Payment for claim {number} has no real amount or date.")  # fmt: skip
                continue
            if paid_on > today():
                self.skip("future_payment",
                          f"Payment for claim {number} is dated {paid_on:%b %d, %Y}. "
                          "Money that hasn't arrived doesn't count.")  # fmt: skip
                continue

            reference = parsing.text(row["reference"])
            reference = reference.upper() if reference else None
            # A payment is one reference on one claim. Two equal amounts with different
            # references are two payments; one reference sent twice is one payment.
            key = f"{hospital_id}|{number}|{reference or f'none:{paid_on}:{amount}'}"
            known = self.payments.get(key)
            if known:
                self.counts["duplicates"] += 1
                if (known.amount_cents, known.payment_date) != (amount, paid_on):
                    self.issue(
                        "review", "payment_conflict",
                        f"Payment {reference} for claim {number} was sent again with a different "
                        "amount or date. We kept the first one; check which is right.",
                        self.claims.get(ids),
                    )  # fmt: skip
                elif known.batch_id == self.batch.id:
                    self.issue("info", "duplicate_payment",
                               f"Payment {reference or 'with no reference'} for claim {number} is "
                               "listed more than once. Counted once.",
                               self.claims.get(ids))  # fmt: skip
                continue

            self.hospital(hospital_id)
            self.payments[key] = Payment(
                hospital_id=hospital_id, claim_number=number, payment_date=paid_on,
                amount_cents=amount, reference=reference, dedupe_key=key,
                batch_id=self.batch.id,
            )  # fmt: skip
            self.db.add(self.payments[key])
            self.counts["added"] += 1
            if not reference:
                self.issue("review", "no_reference",
                           f"Payment for claim {number} has no reference, so a repeat would be "
                           "hard to spot.", self.claims.get(ids))  # fmt: skip
            if amount < 0:
                self.issue("info", "reversal",
                           f"Claim {number} has a negative payment: the payer took money back.",
                           self.claims.get(ids))  # fmt: skip
            if ids not in self.claims:
                self.no_claim("payment", hospital_id, number)

    def no_claim(self, what: str, hospital_id: str, number: str) -> None:
        others = self.db.scalars(
            select(Hospital.name)
            .join(Claim, Claim.hospital_id == Hospital.id)
            .where(Claim.claim_number == number, Claim.hospital_id != hospital_id)
        ).all()
        message = f"No claim {number} at {self.hospitals[hospital_id].name}, so this {what} "
        message += "is waiting for one."
        if others:
            message += f" {' and '.join(others)} use the same number, but we did not guess."
        self.issue("review", f"{what}_without_claim", message)

    # --- activities ----------------------------------------------------------------

    def load_activities(self, rows: list[tuple[int, Row]]) -> None:
        mislabeled = 0
        for self.row, row in rows:
            ids = self.ids(row)
            if not ids:
                continue
            hospital_id, number = ids
            note = (row["note"] or "").strip()
            try:
                happened = parsing.day(row["activity_date"])
            except ValueError as error:
                self.skip("unreadable_activity", f"Entry for claim {number}: {error}.")
                continue
            if not note or not happened or parsing.is_placeholder(happened):
                self.skip("incomplete_activity",
                          f"Entry for claim {number} has no note or no real date.")  # fmt: skip
                continue
            if happened > today():
                self.skip("future_activity",
                          f"Entry for claim {number} is dated in the future "
                          f"({happened:%b %d, %Y}).")  # fmt: skip
                continue
            kind = self.read(row, "type", parsing.activity_type) or "Note"
            author = parsing.text(row["author"]) or "Unknown"

            source_hash = _digest(hospital_id, number, happened, kind, author, note)
            if source_hash in self.activity_hashes:
                self.counts["duplicates"] += 1
                continue
            self.hospital(hospital_id)
            self.db.add(
                Activity(
                    hospital_id=hospital_id, claim_number=number, type=kind,
                    activity_date=happened, note=note, author_name=author,
                    source_hash=source_hash, batch_id=self.batch.id,
                )
            )  # fmt: skip
            self.activity_hashes.add(source_hash)
            self.counts["added"] += 1
            starts = note.lower()
            if (kind == "Call" and starts.startswith("emailed")) or (
                kind == "Note" and starts.startswith(("called", "left voicemail"))
            ):
                mislabeled += 1
            if ids not in self.claims:
                self.no_claim("activity", hospital_id, number)
        if mislabeled:
            self.row = None
            self.issue("info", "type_mismatch",
                       f"{mislabeled} entries have a type that doesn't fit their note, such as a "
                       "Call that says “Emailed…”. We kept them as written; an analyst can "
                       "correct them.")  # fmt: skip

    # --- finishing up --------------------------------------------------------------

    def attach_waiting_rows(self) -> None:
        """Link payments and entries to their claims, including ones from earlier weeks."""
        for model in (Payment, Activity):
            waiting = self.db.execute(
                select(model, Claim.id)
                .join(
                    Claim,
                    (Claim.hospital_id == model.hospital_id)
                    & (Claim.claim_number == model.claim_number),
                )
                .where(model.claim_id.is_(None))
            ).all()
            for item, claim_id in waiting:
                item.claim_id = claim_id
                if model is Payment:
                    self.touched.add(claim_id)
        self.db.flush()

    def check_statuses(self) -> None:
        paid = paid_totals(self.db, self.touched)
        for claim in self.claims_by_id(self.touched):
            settle_status_with_money(self.db, claim, paid.get(claim.id, 0))
            if claim.id in self.said_paid and claim.status != Status.PAID:
                self.file, self.row = self.said_paid[claim.id]
                self.issue(
                    "review", "paid_without_money",
                    f"Claim {claim.claim_number}: the file says Paid, but the payments we have "
                    f"don't cover it. We kept it at {claim.status} so someone follows up.", claim,
                )  # fmt: skip

    def claims_by_id(self, ids: set[int]) -> list[Claim]:
        found, ordered = [], sorted(ids)
        for start in range(0, len(ordered), 500):  # stay under SQLite's variable limit
            chunk = ordered[start : start + 500]
            found += self.db.scalars(select(Claim).where(Claim.id.in_(chunk)))
        return found

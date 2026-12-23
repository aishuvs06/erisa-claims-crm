"""The business rules, as plain functions with no database or web code."""

from datetime import date, timedelta
from enum import StrEnum

APPEAL_WINDOW_DAYS = 180
DEADLINE_WARNING_DAYS = 30


class Status(StrEnum):
    NEW = "New"
    APPEALED = "Appealed"
    IN_REVIEW = "In Review"
    PAID = "Paid"
    DENIED_FINAL = "Denied - Final"


OPEN_STATUSES = (Status.NEW, Status.APPEALED, Status.IN_REVIEW)
CLOSED_STATUSES = (Status.PAID, Status.DENIED_FINAL)

# New can only leave through Appealed or a final denial: moving it straight to
# In Review would hide the filing deadline without an appeal on record.
NEXT_STATUSES: dict[Status, tuple[Status, ...]] = {
    Status.NEW: (Status.APPEALED, Status.PAID, Status.DENIED_FINAL),
    Status.APPEALED: (Status.IN_REVIEW, Status.PAID, Status.DENIED_FINAL, Status.NEW),
    Status.IN_REVIEW: (Status.APPEALED, Status.PAID, Status.DENIED_FINAL, Status.NEW),
    Status.PAID: (Status.IN_REVIEW, Status.APPEALED, Status.NEW),
    Status.DENIED_FINAL: (Status.IN_REVIEW, Status.APPEALED, Status.NEW),
}


def reason_required(current: Status, new: Status) -> bool:
    """Closing for good, reopening, and stepping back to New all need a reason."""
    return current in CLOSED_STATUSES or new in (Status.DENIED_FINAL, Status.NEW)


def is_fully_paid(expected_cents: int | None, paid_cents: int) -> bool:
    """Paid means the money arrived. With no expected amount, any money counts."""
    return paid_cents > 0 and paid_cents >= (expected_cents or 0)


def balance(expected_cents: int | None, paid_cents: int) -> int:
    return max((expected_cents or 0) - paid_cents, 0)


def appeal_deadline(received: date | None, denied: date | None) -> tuple[date | None, str]:
    """The last day to file, and which date it was counted from.

    With no received date we count from the date on the letter. A letter cannot arrive
    before it was written, so that estimate can be early but never late.
    """
    if received:
        return received + timedelta(days=APPEAL_WINDOW_DAYS), "received"
    if denied:
        return denied + timedelta(days=APPEAL_WINDOW_DAYS), "denial"
    return None, "unknown"


def claim_flags(claim, paid_cents: int, today: date) -> list[dict[str, str]]:
    """Problems an analyst should know about, in words they can act on.

    Worked out from the claim as it is now, so a flag goes away once it is fixed.
    """
    flags = []

    def flag(code: str, message: str) -> None:
        flags.append({"code": code, "message": message})

    if claim.deadline_basis == "denial":
        flag(
            "deadline_estimated",
            "We don't know when the denial letter arrived. The deadline is counted from the "
            "date on the letter, so the real one may be later. Enter the date once you find it.",
        )
    elif claim.deadline_basis == "unknown":
        flag(
            "deadline_unknown",
            "There is no usable denial date, so we can't work out the appeal deadline. "
            "Find the letter and enter the date it arrived.",
        )
    if claim.date_of_service and claim.denial_date and claim.date_of_service > claim.denial_date:
        flag(
            "dates_conflict",
            "The date of service is after the denial date, so one of them is wrong. "
            "Check the denial letter before you rely on this deadline.",
        )
    if (
        claim.denial_received_date
        and claim.denial_date
        and claim.denial_received_date < claim.denial_date
    ):
        flag(
            "received_before_denied",
            "The letter is recorded as arriving before it was written. Check the letter.",
        )
    if claim.payer_id is None:
        flag("payer_missing", "The hospital did not say who the payer is.")
    if not claim.expected_cents:
        flag("expected_missing", "There is no expected amount, so we can't tell what is owed.")
    elif paid_cents > claim.expected_cents:
        flag("overpaid", "Payments add up to more than the expected amount.")
    if claim.status == Status.DENIED_FINAL and paid_cents > 0:
        flag("paid_after_denial", "This claim is closed as a final denial but has payments.")
    if claim.status == Status.NEW and claim.appeal_deadline and claim.appeal_deadline < today:
        flag("deadline_passed", "The appeal deadline has passed and no appeal is on record.")
    return flags

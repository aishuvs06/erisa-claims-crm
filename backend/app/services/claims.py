"""Reading and changing claims. Routers and the importer both go through here."""

from collections.abc import Iterable
from datetime import date, timedelta

from sqlalchemy import Select, and_, case, false, func, or_, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from ..clock import utcnow
from ..models import Claim, Hospital, Payer, Payment, StatusChange, User
from ..rules import (
    CLOSED_STATUSES,
    DEADLINE_WARNING_DAYS,
    NEXT_STATUSES,
    OPEN_STATUSES,
    Status,
    appeal_deadline,
    is_fully_paid,
    reason_required,
)


class RuleBroken(Exception):
    """The change is not allowed. The message is shown to the analyst."""


# --- money --------------------------------------------------------------------------


def paid_totals(db: Session, claim_ids: Iterable[int]) -> dict[int, int]:
    totals: dict[int, int] = {}
    ids = list(claim_ids)
    for start in range(0, len(ids), 500):  # stay under SQLite's variable limit
        rows = db.execute(
            select(Payment.claim_id, func.sum(Payment.amount_cents))
            .where(Payment.claim_id.in_(ids[start : start + 500]))
            .group_by(Payment.claim_id)
        )
        totals.update((claim_id, total) for claim_id, total in rows)
    return totals


# --- changing a claim ---------------------------------------------------------------


def refresh_deadline(claim: Claim) -> None:
    claim.appeal_deadline, claim.deadline_basis = appeal_deadline(
        claim.denial_received_date, claim.denial_date
    )


def record_status(
    db: Session,
    claim: Claim,
    status: Status,
    *,
    source: str,
    reason: str | None = None,
    user: User | None = None,
) -> None:
    """The only place a status is written, so every change leaves a history entry."""
    previous = db.scalar(select(StatusChange.id).where(StatusChange.claim_id == claim.id).limit(1))
    db.add(
        StatusChange(
            claim_id=claim.id,
            from_status=claim.status if previous else None,
            to_status=status,
            reason=reason,
            source=source,
            changed_by_id=user.id if user else None,
        )
    )
    claim.status = status
    db.flush()


def settle_status_with_money(db: Session, claim: Claim, paid_cents: int) -> None:
    """Called when payments or the expected amount change: the money decides Paid."""
    paid_up = is_fully_paid(claim.expected_cents, paid_cents)
    if paid_up and claim.expected_cents and claim.status in OPEN_STATUSES:
        record_status(db, claim, Status.PAID, source="system",
                      reason="Payments received cover the expected amount")  # fmt: skip
    elif claim.status == Status.PAID and not paid_up:
        record_status(db, claim, Status.IN_REVIEW, source="system",
                      reason="Payments received no longer cover the expected amount")  # fmt: skip


def change_status(
    db: Session,
    claim: Claim,
    new: Status,
    *,
    user: User,
    reason: str | None,
    appeal_filed_date: date | None,
    today: date,
) -> None:
    current = Status(claim.status)
    if new not in NEXT_STATUSES[current]:
        raise RuleBroken(f"A claim can't go from {current} to {new}.")
    if reason_required(current, new) and not reason:
        raise RuleBroken("Say why, so the next person understands this change.")
    if new == Status.PAID:
        paid = paid_totals(db, [claim.id]).get(claim.id, 0)
        if not is_fully_paid(claim.expected_cents, paid):
            raise RuleBroken(
                "The payments we've received don't cover the expected amount, so this claim "
                "isn't paid yet. It turns to Paid by itself when the money is imported."
            )
    if new == Status.APPEALED:
        filed = appeal_filed_date or claim.appeal_filed_date or today
        if filed > today:
            raise RuleBroken("The appeal date can't be in the future.")
        if claim.denial_date and filed < claim.denial_date:
            raise RuleBroken("The appeal can't be filed before the claim was denied.")
        claim.appeal_filed_date = filed
    if new == Status.NEW:
        claim.appeal_filed_date = None  # the deadline counts again
    record_status(db, claim, new, source="user", reason=reason, user=user)
    claim.status_set_at = utcnow()


# --- finding claims -----------------------------------------------------------------


def _paid_per_claim():
    return (
        select(Payment.claim_id, func.sum(Payment.amount_cents).label("paid"))
        .where(Payment.claim_id.is_not(None))
        .group_by(Payment.claim_id)
        .subquery()
    )


def claims_query(
    view: str,
    today: date,
    *,
    search: str | None = None,
    hospital_id: str | None = None,
    payer_id: int | None = None,
    status: Status | None = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
) -> Select:
    """Rows of (Claim, paid cents), in the order they should be worked.

    Deadlines first: claims with no appeal on record, soonest deadline on top. A claim
    whose deadline we can't work out comes before them all, because it may be the most
    urgent. After that, the most money still owed.
    """
    paid_table = _paid_per_claim()
    paid = func.coalesce(paid_table.c.paid, 0)
    owed = func.coalesce(Claim.expected_cents, 0) - paid

    is_open = Claim.status.in_(OPEN_STATUSES)
    unfiled = Claim.status == Status.NEW
    expired = and_(unfiled, func.coalesce(Claim.appeal_deadline < today, False))
    deadline_close = and_(
        unfiled,
        or_(
            Claim.appeal_deadline.is_(None),
            Claim.appeal_deadline <= today + timedelta(days=DEADLINE_WARNING_DAYS),
        ),
    )
    follow_up_due = or_(Claim.next_follow_up.is_(None), Claim.next_follow_up <= today)

    query = (
        select(Claim, paid.label("paid"))
        .join(Claim.hospital)
        .outerjoin(Claim.payer)
        .outerjoin(paid_table, paid_table.c.claim_id == Claim.id)
        .options(
            contains_eager(Claim.hospital),
            contains_eager(Claim.payer),
            selectinload(Claim.assignee),
        )
    )
    if view == "today":
        query = query.where(is_open, ~expired, or_(follow_up_due, deadline_close))
    elif view == "expired":
        query = query.where(expired)
    elif view == "open":
        query = query.where(is_open)
    elif view == "closed":
        query = query.where(Claim.status.in_(CLOSED_STATUSES))

    if search:
        term = search.strip()
        number = term.replace(" ", "").upper().lstrip("0")
        query = query.where(
            or_(
                Claim.claim_number.startswith(number, autoescape=True) if number else false(),
                Claim.patient_ref.icontains(term, autoescape=True),
                Hospital.name.icontains(term, autoescape=True),
                Payer.name.icontains(term, autoescape=True),
            )
        )
    if hospital_id:
        query = query.where(Claim.hospital_id == hospital_id)
    if payer_id:
        query = query.where(Claim.payer_id == payer_id)
    if status:
        query = query.where(Claim.status == status)
    if assignee_id:
        query = query.where(Claim.assignee_id == assignee_id)
    if unassigned:
        query = query.where(Claim.assignee_id.is_(None))

    group = case(
        (expired, 2),  # too late to file: below work that can still be saved
        (and_(unfiled, Claim.appeal_deadline.is_(None)), 0),
        (is_open, 1),
        else_=3,
    )
    deadline = case((unfiled, Claim.appeal_deadline), else_=None)
    return query.order_by(group, deadline.is_(None), deadline, owed.desc(), Claim.id)

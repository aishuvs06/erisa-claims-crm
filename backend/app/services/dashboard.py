"""Money recovered. Only payments that arrived and are matched to a claim count."""

from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models import Claim, Hospital, Payer, Payment
from ..rules import OPEN_STATUSES, Status

UNKNOWN_PAYER = "Unknown payer"


def month_start(day: date, back: int = 0) -> date:
    index = day.year * 12 + day.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def period_range(period: str, today: date) -> tuple[date | None, date | None]:
    """Start (included) and end (not included). None means no limit."""
    if period == "this_month":
        return month_start(today), None
    if period == "last_month":
        return month_start(today, 1), month_start(today)
    if period == "last_12_months":
        return month_start(today, 11), None
    return None, None


def _in_range(query, start: date | None, end: date | None):
    if start:
        query = query.where(Payment.payment_date >= start)
    if end:
        query = query.where(Payment.payment_date < end)
    return query


def _total(db: Session, start: date | None, end: date | None) -> int:
    query = select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
        Payment.claim_id.is_not(None)
    )
    return db.scalar(_in_range(query, start, end))


def dashboard(db: Session, period: str, today: date) -> dict:
    start, end = period_range(period, today)

    def breakdown(label, *joins):
        total = func.sum(Payment.amount_cents)
        query = select(label, total).select_from(Payment).join(Claim, Payment.claim_id == Claim.id)
        for target, condition in joins:
            query = query.outerjoin(target, condition)
        query = _in_range(query, start, end).group_by(label).order_by(total.desc())
        return [{"name": name, "cents": cents} for name, cents in db.execute(query)]

    # Hospital comes from the claim, so a payment matched by hand counts for the right one.
    by_hospital = breakdown(Hospital.name, (Hospital, Claim.hospital_id == Hospital.id))
    by_payer = breakdown(
        func.coalesce(Payer.name, UNKNOWN_PAYER), (Payer, Claim.payer_id == Payer.id)
    )

    months = [month_start(today, back) for back in range(11, -1, -1)]
    month = func.strftime("%Y-%m", Payment.payment_date)
    if db.get_bind().dialect.name != "sqlite":
        month = func.to_char(Payment.payment_date, "YYYY-MM")
    by_month = dict(
        db.execute(
            select(month, func.sum(Payment.amount_cents))
            .where(Payment.claim_id.is_not(None), Payment.payment_date >= months[0])
            .group_by(month)
        ).all()
    )

    paid = (
        select(Payment.claim_id, func.sum(Payment.amount_cents).label("paid"))
        .where(Payment.claim_id.is_not(None))
        .group_by(Payment.claim_id)
        .subquery()
    )
    left = func.coalesce(Claim.expected_cents, 0) - func.coalesce(paid.c.paid, 0)
    is_open = Claim.status.in_(OPEN_STATUSES)
    expired = (Claim.status == Status.NEW) & func.coalesce(Claim.appeal_deadline < today, False)
    owed, lost, open_claims = db.execute(
        select(
            func.coalesce(func.sum(case((is_open & ~expired & (left > 0), left), else_=0)), 0),
            func.coalesce(func.sum(case((expired & (left > 0), left), else_=0)), 0),
            func.coalesce(func.sum(case((is_open, 1), else_=0)), 0),
        )
        .select_from(Claim)
        .outerjoin(paid, paid.c.claim_id == Claim.id)
    ).one()

    waiting_count, waiting_cents = db.execute(
        select(func.count(), func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            Payment.claim_id.is_(None)
        )
    ).one()

    return {
        "today": today,
        "period": period,
        "period_cents": _total(db, start, end),
        "this_month_cents": _total(db, month_start(today), None),
        "last_month_cents": _total(db, month_start(today, 1), month_start(today)),
        "all_time_cents": _total(db, None, None),
        "still_owed_cents": owed,
        "past_deadline_cents": lost,
        "open_claims": open_claims,
        "by_month": [{"month": m, "cents": by_month.get(f"{m:%Y-%m}", 0)} for m in months],
        "by_hospital": by_hospital,
        "by_payer": by_payer,
        "unmatched_count": waiting_count,
        "unmatched_cents": waiting_cents,
    }

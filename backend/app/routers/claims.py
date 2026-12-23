from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import today as office_today
from ..clock import utcnow
from ..db import get_db
from ..models import (
    Activity,
    ActivityRevision,
    AuditEvent,
    Claim,
    ClaimVersion,
    Payer,
    Payment,
    StatusChange,
    User,
)
from ..rules import NEXT_STATUSES, OPEN_STATUSES, Status, balance, claim_flags, reason_required
from ..schemas import (
    ActivityIn,
    AiOut,
    ClaimDetail,
    ClaimEdit,
    ClaimPage,
    ClaimRow,
    NewActivity,
    StatusEdit,
)
from ..security import audit, current_user
from ..services import ai
from ..services.claims import (
    RuleBroken,
    change_status,
    claims_query,
    refresh_deadline,
)

# On the router, so a stranger gets 401 before any claim is looked up.
router = APIRouter(prefix="/api", tags=["claims"], dependencies=[Depends(current_user)])
View = Literal["today", "expired", "open", "closed", "all"]


def find_claim(claim_id: int, db: Session = Depends(get_db)) -> Claim:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(404, "We can't find that claim.")
    return claim


# --- shaping ------------------------------------------------------------------------


def as_row(claim: Claim, paid: int, today: date) -> ClaimRow:
    unfiled = claim.status == Status.NEW and claim.appeal_deadline
    return ClaimRow.model_validate(
        {
            "id": claim.id,
            "claim_number": claim.claim_number,
            "hospital": claim.hospital,
            "patient_ref": claim.patient_ref,
            "payer": claim.payer,
            "status": claim.status,
            "denial_reason": claim.denial_reason,
            "appeal_deadline": claim.appeal_deadline,
            "deadline_basis": claim.deadline_basis,
            "days_left": (claim.appeal_deadline - today).days if unfiled else None,
            "next_follow_up": claim.next_follow_up,
            "expected_cents": claim.expected_cents,
            "paid_cents": paid,
            "balance_cents": balance(claim.expected_cents, paid),
            "assignee": claim.assignee,
            "flags": claim_flags(claim, paid, today),
        },
        from_attributes=True,
    )


def can_edit(activity: Activity, user: User) -> bool:
    """Your own entries, plus imported ones, whose authors have no account here."""
    return activity.author_id in (None, user.id)


def claim_history(db: Session, claim: Claim):
    payments = db.scalars(
        select(Payment).where(Payment.claim_id == claim.id).order_by(Payment.payment_date)
    ).all()
    activities = db.scalars(
        select(Activity)
        .where(Activity.claim_id == claim.id)
        .order_by(Activity.activity_date.desc(), Activity.id.desc())
    ).all()
    changes = db.scalars(
        select(StatusChange).where(StatusChange.claim_id == claim.id).order_by(StatusChange.id)
    ).all()
    return payments, activities, changes


def as_detail(db: Session, claim: Claim, user: User) -> dict:
    today = office_today()
    payments, activities, changes = claim_history(db, claim)
    row = as_row(claim, sum(p.amount_cents for p in payments), today)
    summary = ai.latest(db, "claim", claim.id)
    current = Status(claim.status)
    return {
        **row.model_dump(),
        "date_of_service": claim.date_of_service,
        "billed_cents": claim.billed_cents,
        "denial_date": claim.denial_date,
        "denial_received_date": claim.denial_received_date,
        "appeal_filed_date": claim.appeal_filed_date,
        "source_created_at": claim.source_created_at,
        "versions_received": db.scalar(
            select(func.count()).select_from(ClaimVersion).where(ClaimVersion.claim_id == claim.id)
        ),
        "next_statuses": [
            {"status": s, "reason_required": reason_required(current, s)}
            for s in NEXT_STATUSES[current]
        ],
        "payments": payments,
        "activities": [
            {
                "id": a.id,
                "type": a.type,
                "activity_date": a.activity_date,
                "note": a.note,
                "author": a.author_name,
                "imported": a.author_id is None,
                "can_edit": can_edit(a, user),
                "created_at": a.created_at,
                "revisions": [
                    {
                        "type": r.type,
                        "activity_date": r.activity_date,
                        "note": r.note,
                        "edited_by": r.edited_by.full_name,
                        "edited_at": r.edited_at,
                    }
                    for r in a.revisions
                ],
            }
            for a in activities
        ],
        "status_changes": [
            {
                "id": c.id,
                "from_status": c.from_status,
                "to_status": c.to_status,
                "reason": c.reason,
                "source": c.source,
                "changed_by": c.changed_by.full_name if c.changed_by else None,
                "changed_at": c.changed_at,
            }
            for c in changes
        ],
        "summary": summary
        and ai.as_out(
            summary, ai.claim_prompt(claim, payments, activities, changes, today).input_hash
        ),
    }


# --- reading ------------------------------------------------------------------------


@router.get("/claims", response_model=ClaimPage)
def list_claims(
    view: View = "today",
    search: Annotated[str | None, Query(max_length=100)] = None,
    hospital_id: str | None = None,
    payer_id: int | None = None,
    status: Status | None = None,
    whose: Literal["everyone", "mine", "unassigned"] = "everyone",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    today = office_today()

    def build(name: str):
        return claims_query(
            name,
            today,
            search=search,
            hospital_id=hospital_id,
            payer_id=payer_id,
            status=status,
            assignee_id=user.id if whose == "mine" else None,
            unassigned=whose == "unassigned",
        )

    def count(name: str) -> int:
        inner = build(name).with_only_columns(Claim.id).order_by(None).subquery()
        return db.scalar(select(func.count()).select_from(inner))

    counts = {name: count(name) for name in {"today", "expired", view}}
    rows = db.execute(build(view).limit(limit).offset(offset)).all()
    return {
        "items": [as_row(claim, paid, today) for claim, paid in rows],
        "total": counts[view],
        "counts": counts,
    }


@router.get("/claims/{claim_id}", response_model=ClaimDetail)
def get_claim(
    claim: Claim = Depends(find_claim),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # One "viewed" record per person, claim and hour is enough to answer "who looked?".
    recent = db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "claim_viewed",
            AuditEvent.entity_id == str(claim.id),
            AuditEvent.user_id == user.id,
            AuditEvent.at > utcnow() - timedelta(hours=1),
        )
    )  # fmt: skip
    if not recent:
        audit(db, user, "claim_viewed", claim.id)
        db.commit()
    return as_detail(db, claim, user)


# --- changing -----------------------------------------------------------------------


@router.patch("/claims/{claim_id}", response_model=ClaimDetail)
def edit_claim(
    body: ClaimEdit,
    claim: Claim = Depends(find_claim),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    changes = body.model_dump(exclude_unset=True)
    today = office_today()
    if "next_follow_up" in changes:
        set_follow_up(claim, body.next_follow_up, today)
    if "assignee_id" in changes:
        if body.assignee_id is not None and not db.get(User, body.assignee_id):
            raise HTTPException(422, "That person doesn't have an account.")
        claim.assignee_id = body.assignee_id
    if "denial_received_date" in changes:
        received = body.denial_received_date
        if received is None:
            raise HTTPException(422, "Enter the date the letter arrived.")
        if received > today:
            raise HTTPException(422, "The letter can't have arrived in the future.")
        if claim.denial_date and received < claim.denial_date:
            raise HTTPException(
                422, "The letter can't have arrived before the denial date written on it."
            )
        claim.denial_received_date = received
        claim.received_date_confirmed = True
        refresh_deadline(claim)
    if "payer_id" in changes:
        if body.payer_id is None or not db.get(Payer, body.payer_id):
            raise HTTPException(422, "Choose a payer from the list.")
        claim.payer_id = body.payer_id
    audit(db, user, "claim_edited", claim.id, **body.model_dump(exclude_unset=True, mode="json"))
    db.commit()
    db.refresh(claim)
    return as_detail(db, claim, user)


def set_follow_up(claim: Claim, value: date | None, today: date) -> None:
    if value and claim.status not in OPEN_STATUSES:
        raise HTTPException(422, "This claim is closed. Reopen it to set a follow-up.")
    if value and value < today:
        raise HTTPException(422, "Pick today or a later date for the next follow-up.")
    claim.next_follow_up = value
    claim.follow_up_set_at = utcnow()


@router.post("/claims/{claim_id}/status", response_model=ClaimDetail)
def set_status(
    body: StatusEdit,
    claim: Claim = Depends(find_claim),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if claim.status != body.from_status:
        raise HTTPException(
            409, f"Someone already changed this claim to {claim.status}. Check it and try again."
        )
    try:
        change_status(
            db,
            claim,
            body.to_status,
            user=user,
            reason=body.reason or None,
            appeal_filed_date=body.appeal_filed_date,
            today=office_today(),
        )
    except RuleBroken as error:
        raise HTTPException(422, str(error)) from error
    audit(db, user, "status_changed", claim.id, to=body.to_status)
    db.commit()
    return as_detail(db, claim, user)


def check_activity_date(value: date) -> None:
    if value > office_today():
        raise HTTPException(422, "The date can't be in the future.")


@router.post("/claims/{claim_id}/activities", response_model=ClaimDetail, status_code=201)
def add_activity(
    body: NewActivity,
    claim: Claim = Depends(find_claim),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    check_activity_date(body.activity_date)
    if body.next_follow_up:
        set_follow_up(claim, body.next_follow_up, office_today())
    activity = Activity(
        hospital_id=claim.hospital_id,
        claim_number=claim.claim_number,
        claim_id=claim.id,
        type=body.type,
        activity_date=body.activity_date,
        note=body.note,
        author_name=user.full_name,
        author_id=user.id,
    )
    db.add(activity)
    db.flush()
    audit(db, user, "activity_added", claim.id, activity_id=activity.id)
    db.commit()
    return as_detail(db, claim, user)


@router.put("/activities/{activity_id}", response_model=ClaimDetail)
def correct_activity(
    activity_id: int,
    body: ActivityIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    activity = db.get(Activity, activity_id)
    if not activity or not activity.claim_id:
        raise HTTPException(404, "We can't find that entry.")
    if not can_edit(activity, user):
        raise HTTPException(403, f"Only {activity.author_name} can correct this entry.")
    check_activity_date(body.activity_date)
    claim = db.get(Claim, activity.claim_id)
    before = {"type": activity.type, "activity_date": activity.activity_date, "note": activity.note}
    if before != body.model_dump():
        activity.revisions.append(ActivityRevision(**before, edited_by_id=user.id))
        activity.type = body.type
        activity.activity_date = body.activity_date
        activity.note = body.note
        audit(db, user, "activity_corrected", claim.id, activity_id=activity.id)
        db.commit()
    return as_detail(db, claim, user)


@router.post("/claims/{claim_id}/summary", response_model=AiOut)
def write_summary(
    claim: Claim = Depends(find_claim),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prompt = ai.claim_prompt(claim, *claim_history(db, claim), office_today())
    try:
        return ai.write_and_save(db, "claim", claim.id, prompt, user)
    except ai.AiUnavailable as error:
        raise HTTPException(503, str(error)) from error

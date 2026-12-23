from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..importer.files import UnreadableFile, read_file
from ..importer.service import import_files
from ..models import Claim, ImportBatch, Payment, User
from ..rules import balance
from ..schemas import ImportDetail, ImportRow, MatchPayment, WaitingPayment
from ..security import audit, current_user
from ..services.claims import paid_totals, settle_status_with_money

router = APIRouter(prefix="/api", tags=["imports"])


def as_row(batch: ImportBatch) -> dict:
    return {
        "id": batch.id,
        "created_at": batch.created_at,
        "imported_by": batch.imported_by.full_name,
        "files": batch.files,
        "issue_counts": Counter(issue.severity for issue in batch.issues),
    }


@router.post("/imports", response_model=ImportDetail, status_code=201)
def import_batch(
    files: list[UploadFile],
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    limit = settings.max_upload_mb * 1024 * 1024
    sources = []
    for upload in files:
        name = (upload.filename or "file")[:200]
        content = upload.file.read(limit + 1)
        if len(content) > limit:
            raise HTTPException(413, f"{name} is larger than {settings.max_upload_mb} MB.")
        try:
            sources.append(read_file(name, content))
        except UnreadableFile as error:
            raise HTTPException(422, f"{error} Nothing was imported.") from error
    batch = import_files(db, sources, user)
    audit(db, user, "files_imported", batch.id, files=[s.name for s in sources])
    db.commit()
    return {**as_row(batch), "issues": batch.issues}


@router.get("/imports", response_model=list[ImportRow], dependencies=[Depends(current_user)])
def list_imports(limit: Annotated[int, Query(ge=1, le=100)] = 20, db: Session = Depends(get_db)):
    batches = db.scalars(select(ImportBatch).order_by(ImportBatch.id.desc()).limit(limit))
    return [as_row(batch) for batch in batches]


@router.get(
    "/imports/{batch_id}", response_model=ImportDetail, dependencies=[Depends(current_user)]
)
def get_import(batch_id: int, db: Session = Depends(get_db)):
    batch = db.get(ImportBatch, batch_id)
    if not batch:
        raise HTTPException(404, "We can't find that import.")
    return {**as_row(batch), "issues": batch.issues}


@router.get(
    "/payments/unmatched",
    response_model=list[WaitingPayment],
    dependencies=[Depends(current_user)],
)
def unmatched_payments(db: Session = Depends(get_db)):
    """Payments waiting for a claim, with claims elsewhere that share the number."""
    result = []
    for payment in db.scalars(
        select(Payment).where(Payment.claim_id.is_(None)).order_by(Payment.payment_date).limit(200)
    ):
        claims = db.scalars(select(Claim).where(Claim.claim_number == payment.claim_number)).all()
        paid = paid_totals(db, [c.id for c in claims])
        result.append(
            {
                "id": payment.id,
                "payment_date": payment.payment_date,
                "amount_cents": payment.amount_cents,
                "reference": payment.reference,
                "hospital": payment.hospital,
                "claim_number": payment.claim_number,
                "candidates": [
                    {
                        "claim_id": c.id,
                        "claim_number": c.claim_number,
                        "hospital": c.hospital.name,
                        "balance_cents": balance(c.expected_cents, paid.get(c.id, 0)),
                    }
                    for c in claims
                ],
            }
        )
    return result


@router.post("/payments/{payment_id}/match", status_code=204)
def match_payment(
    payment_id: int,
    body: MatchPayment,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    payment, claim = db.get(Payment, payment_id), db.get(Claim, body.claim_id)
    if not payment or not claim:
        raise HTTPException(404, "We can't find that payment or claim.")
    if payment.claim_id:
        raise HTTPException(409, "Someone already matched this payment.")
    payment.claim_id = claim.id
    db.flush()
    settle_status_with_money(db, claim, paid_totals(db, [claim.id])[claim.id])
    audit(db, user, "payment_matched", claim.id, payment_id=payment.id, reason=body.reason)
    db.commit()

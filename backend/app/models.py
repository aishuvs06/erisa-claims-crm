from datetime import date, datetime

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .clock import utcnow
from .db import Base

# Money is stored as whole cents: SQLite has no decimal type and floats lose pennies.


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)


class UserSession(Base):
    """Server-side sessions, so signing out really ends one. Only a hash is stored."""

    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship()


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # account_id in the files
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(20))


class Payer(Base):
    __tablename__ = "payers"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # lower case, for matching
    name: Mapped[str] = mapped_column(String(200))


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        # Two hospitals can use the same claim number for different patients.
        UniqueConstraint("hospital_id", "claim_number"),
        Index("ix_claims_queue", "status", "appeal_deadline"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    claim_number: Mapped[str] = mapped_column(String(60), index=True)
    patient_ref: Mapped[str | None] = mapped_column(String(60), index=True)
    payer_id: Mapped[int | None] = mapped_column(ForeignKey("payers.id"), index=True)
    date_of_service: Mapped[date | None]
    billed_cents: Mapped[int | None]
    expected_cents: Mapped[int | None]
    denial_date: Mapped[date | None]
    denial_received_date: Mapped[date | None]
    # A person read the letter and entered the date: files no longer change it.
    received_date_confirmed: Mapped[bool] = mapped_column(default=False)
    denial_reason: Mapped[str | None] = mapped_column(String(200))

    status: Mapped[str] = mapped_column(String(20))
    status_set_at: Mapped[datetime | None]  # last time a person changed it (UTC)
    appeal_filed_date: Mapped[date | None]
    # Derived from the dates above by rules.appeal_deadline; stored so it can be indexed.
    appeal_deadline: Mapped[date | None]
    deadline_basis: Mapped[str] = mapped_column(String(10), default="unknown")
    next_follow_up: Mapped[date | None]
    follow_up_set_at: Mapped[datetime | None]
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)

    source_created_at: Mapped[datetime | None]  # created_at of the version we trust
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    hospital: Mapped[Hospital] = relationship()
    payer: Mapped[Payer | None] = relationship()
    assignee: Mapped[User | None] = relationship()


class ClaimVersion(Base):
    """Every distinct version a hospital sent, including the ones we did not use."""

    __tablename__ = "claim_versions"
    __table_args__ = (UniqueConstraint("claim_id", "content_hash"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    source_created_at: Mapped[datetime | None]
    content_hash: Mapped[str] = mapped_column(String(64))
    raw: Mapped[dict] = mapped_column(JSON)


class StatusChange(Base):
    __tablename__ = "status_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10))  # user | file | system
    changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)
    changed_by: Mapped[User | None] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    # hospital_id + claim_number are what the file said; claim_id is the claim we matched.
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    claim_number: Mapped[str] = mapped_column(String(60))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id"), index=True)
    payment_date: Mapped[date] = mapped_column(index=True)
    amount_cents: Mapped[int]
    reference: Mapped[str | None] = mapped_column(String(80))
    dedupe_key: Mapped[str] = mapped_column(String(255), unique=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    hospital: Mapped[Hospital] = relationship()


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    claim_number: Mapped[str] = mapped_column(String(60))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id"), index=True)
    type: Mapped[str] = mapped_column(String(10))
    activity_date: Mapped[date]
    note: Mapped[str] = mapped_column(Text)
    author_name: Mapped[str] = mapped_column(String(120))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # null: imported
    # Hash of the row as first imported. It never changes, so a corrected entry is
    # still recognized when the hospital sends the same file again.
    source_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    revisions: Mapped[list["ActivityRevision"]] = relationship(
        order_by="ActivityRevision.id", lazy="selectin"
    )


class ActivityRevision(Base):
    """What an entry said before someone corrected it."""

    __tablename__ = "activity_revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"), index=True)
    type: Mapped[str] = mapped_column(String(10))
    activity_date: Mapped[date]
    note: Mapped[str] = mapped_column(Text)
    edited_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    edited_at: Mapped[datetime] = mapped_column(default=utcnow)
    edited_by: Mapped[User] = relationship()


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    imported_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    files: Mapped[list] = mapped_column(JSON)  # per file: name, kind and row counts
    imported_by: Mapped[User] = relationship()
    issues: Mapped[list["ImportIssue"]] = relationship(order_by="ImportIssue.id")


class ImportIssue(Base):
    __tablename__ = "import_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"), index=True)
    severity: Mapped[str] = mapped_column(String(10))  # error | review | info
    code: Mapped[str] = mapped_column(String(40))
    file: Mapped[str] = mapped_column(String(200))
    row: Mapped[int | None]
    message: Mapped[str] = mapped_column(Text)
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id"))


class AiText(Base):
    __tablename__ = "ai_texts"
    __table_args__ = (Index("ix_ai_texts_lookup", "kind", "claim_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # claim | dashboard
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id"))
    input_hash: Mapped[str] = mapped_column(String(64))  # to tell when it is out of date
    text: Mapped[str] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON)
    model: Mapped[str] = mapped_column(String(120))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditEvent(Base):
    """Who did what, including who opened which claim. Never holds patient details."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_lookup", "action", "entity_id", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(80))
    detail: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(default=utcnow)

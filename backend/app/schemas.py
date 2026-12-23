from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints

from .rules import Status

# Stored as naive UTC; sent with a Z so browsers show local time.
UtcDatetime = Annotated[
    datetime, PlainSerializer(lambda v: v.isoformat(timespec="seconds") + "Z", return_type=str)
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
ActivityType = Literal["Call", "Email", "Chat", "Note"]


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Named(Model):
    id: int
    name: str


class HospitalOut(Model):
    id: str
    name: str


class UserOut(Model):
    id: int
    username: str
    full_name: str


class SignIn(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


class Options(BaseModel):
    """What the filters and forms can offer."""

    hospitals: list[HospitalOut]
    payers: list[Named]
    users: list[UserOut]
    statuses: list[Status]
    today: date  # the office's day, which can differ from the browser's


class Flag(BaseModel):
    code: str
    message: str


class ClaimRow(BaseModel):
    id: int
    claim_number: str
    hospital: HospitalOut
    patient_ref: str | None
    payer: Named | None
    status: Status
    denial_reason: str | None
    appeal_deadline: date | None
    deadline_basis: Literal["received", "denial", "unknown"]
    # Days left to file. Null when an appeal is on record, the claim is closed, or unknown.
    days_left: int | None
    next_follow_up: date | None
    expected_cents: int | None
    paid_cents: int
    balance_cents: int
    assignee: UserOut | None
    flags: list[Flag]


class ClaimPage(BaseModel):
    items: list[ClaimRow]
    total: int
    counts: dict[str, int]


class PaymentOut(Model):
    id: int
    payment_date: date
    amount_cents: int
    reference: str | None


class RevisionOut(BaseModel):
    type: ActivityType
    activity_date: date
    note: str
    edited_by: str
    edited_at: UtcDatetime


class ActivityOut(BaseModel):
    id: int
    type: ActivityType
    activity_date: date
    note: str
    author: str
    imported: bool
    can_edit: bool
    created_at: UtcDatetime
    revisions: list[RevisionOut]


class StatusChangeOut(BaseModel):
    id: int
    from_status: Status | None
    to_status: Status
    reason: str | None
    source: Literal["user", "file", "system"]
    changed_by: str | None
    changed_at: UtcDatetime


class NextStatus(BaseModel):
    status: Status
    reason_required: bool


class AiOut(BaseModel):
    text: str
    warnings: list[str]
    model: str
    created_at: UtcDatetime
    out_of_date: bool


class ClaimDetail(ClaimRow):
    date_of_service: date | None
    billed_cents: int | None
    denial_date: date | None
    denial_received_date: date | None
    appeal_filed_date: date | None
    source_created_at: datetime | None
    versions_received: int
    next_statuses: list[NextStatus]
    payments: list[PaymentOut]
    activities: list[ActivityOut]
    status_changes: list[StatusChangeOut]
    summary: AiOut | None


class ClaimEdit(BaseModel):
    """Only the fields that are sent are changed."""

    next_follow_up: date | None = None
    assignee_id: int | None = None
    denial_received_date: date | None = None
    payer_id: int | None = None


class StatusEdit(BaseModel):
    from_status: Status  # what the analyst was looking at
    to_status: Status
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    appeal_filed_date: date | None = None


class ActivityIn(BaseModel):
    type: ActivityType
    activity_date: date
    note: Text


class NewActivity(ActivityIn):
    next_follow_up: date | None = None


class ImportFileOut(BaseModel):
    name: str
    kind: str
    rows: int
    counts: dict[str, int]


class IssueOut(Model):
    id: int
    severity: Literal["error", "review", "info"]
    code: str
    file: str
    row: int | None
    message: str
    claim_id: int | None


class ImportRow(BaseModel):
    id: int
    created_at: UtcDatetime
    imported_by: str
    files: list[ImportFileOut]
    issue_counts: dict[str, int]


class ImportDetail(ImportRow):
    issues: list[IssueOut]


class WaitingPayment(PaymentOut):
    hospital: HospitalOut
    claim_number: str
    candidates: list["Candidate"]


class Candidate(BaseModel):
    claim_id: int
    claim_number: str
    hospital: str
    balance_cents: int


class MatchPayment(BaseModel):
    claim_id: int
    reason: Text


class NamedAmount(BaseModel):
    name: str
    cents: int


class MonthAmount(BaseModel):
    month: date
    cents: int


Period = Literal["this_month", "last_month", "last_12_months", "all_time"]


class DashboardOut(BaseModel):
    today: date
    period: Period
    period_cents: int
    this_month_cents: int
    last_month_cents: int
    all_time_cents: int
    still_owed_cents: int
    past_deadline_cents: int
    open_claims: int
    by_month: list[MonthAmount]
    by_hospital: list[NamedAmount]
    by_payer: list[NamedAmount]
    unmatched_count: int
    unmatched_cents: int

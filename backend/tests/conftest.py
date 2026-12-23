from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import clock
from app.db import Base, get_db, make_engine
from app.importer.files import read_file
from app.importer.service import import_files
from app.main import app
from app.models import Claim, User
from app.security import passwords

DATA = Path(__file__).resolve().parents[2] / "data"
PASSWORD = "correct horse battery"
HASH = passwords.hash(PASSWORD)

CLAIM_COLUMNS = (
    "account_id,claim_number,patient_ref,payer_name,date_of_service,billed_amount,"
    "expected_amount,denial_date,denial_received_date,denial_reason,status,next_follow_up,"
    "created_at"
)


@pytest.fixture(autouse=True)
def set_time(monkeypatch):
    """Noon in Plano on December 10, 2026, unless a test moves it."""

    def move(year, month, day, hour=18):
        now = datetime(year, month, day, hour, tzinfo=UTC)
        monkeypatch.setattr(clock, "_system_time", lambda: now)

    move(2026, 12, 10)
    return move


@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    with factory() as session:
        session.add(User(username="ana", full_name="Ana Lyst", password_hash=HASH))
        session.add(User(username="ben", full_name="Ben Other", password_hash=HASH))
        session.commit()
        yield session
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def sign_in(db):
    def make(username="ana"):
        client = TestClient(app, headers={"X-Requested-With": "claims-crm"})
        body = {"username": username, "password": PASSWORD}
        assert client.post("/api/session", json=body).status_code == 200
        return client

    return make


@pytest.fixture
def client(sign_in):
    return sign_in()


@pytest.fixture
def load(db):
    """Import files given as name=text and return the batch."""

    def run(**files):
        user = db.scalar(select(User))
        batch = import_files(
            db, [read_file(f"{name}.csv", body.encode()) for name, body in files.items()], user
        )
        db.commit()
        return batch

    return run


@pytest.fixture
def sample(load):
    return load(**{p.stem: p.read_text() for p in DATA.glob("*.csv")})


@pytest.fixture
def find(db):
    def one(hospital, number) -> Claim:
        db.expire_all()
        return db.scalar(
            select(Claim).where(Claim.hospital_id == hospital, Claim.claim_number == number)
        )

    return one


def claims_csv(*rows: dict) -> str:
    """A claims file. Anything a row leaves out gets an ordinary value."""
    usual = {
        "account_id": "H01", "claim_number": "100", "patient_ref": "PT-1",
        "payer_name": "Acme Health", "date_of_service": "2026-08-01", "billed_amount": "2000",
        "expected_amount": "1000.00", "denial_date": "2026-09-01",
        "denial_received_date": "2026-09-05", "denial_reason": "Coding", "status": "New",
        "next_follow_up": "2026-12-01", "created_at": "2026-09-06T09:00",
    }  # fmt: skip
    columns = CLAIM_COLUMNS.split(",")
    lines = []
    for row in rows:
        values = usual | row
        lines.append(",".join(f'"{values[column]}"' for column in columns))
    return "\n".join([CLAIM_COLUMNS, *lines])


def payments_csv(*rows: str) -> str:
    return "\n".join(["account_id,claim_number,payment_date,amount,reference", *rows])


def activities_csv(*rows: str) -> str:
    return "\n".join(["account_id,claim_number,activity_date,type,author,note", *rows])

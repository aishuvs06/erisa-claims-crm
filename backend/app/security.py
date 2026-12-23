import hashlib
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .clock import utcnow
from .config import settings
from .db import get_db
from .models import AuditEvent, User, UserSession

COOKIE = "session"
MAX_FAILURES, FAILURE_WINDOW = 8, timedelta(minutes=15)

passwords = PasswordHash.recommended()  # Argon2id
# Checked when the username doesn't exist, so both cases take the same time.
_DUMMY_HASH = passwords.hash(secrets.token_hex(16))


def audit(db: Session, user: User | None, action: str, entity_id: object = None, **detail) -> None:
    db.add(
        AuditEvent(
            user_id=user.id if user else None,
            action=action,
            entity_id=str(entity_id)[:80] if entity_id is not None else None,
            detail=detail or None,
        )
    )


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(db: Session, username: str, password: str, response: Response) -> User:
    username = username.strip().lower()
    failures = db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "sign_in_failed",
            AuditEvent.entity_id == username[:80],
            AuditEvent.at > utcnow() - FAILURE_WINDOW,
        )
    )  # fmt: skip
    if failures >= MAX_FAILURES:
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    user = db.scalar(select(User).where(User.username == username, User.is_active))
    valid = passwords.verify(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid:
        audit(db, None, "sign_in_failed", username)
        db.commit()
        raise HTTPException(401, "That username and password don't match.")
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=_hash(token),
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=settings.session_hours),
        )
    )
    audit(db, user, "signed_in")
    db.commit()
    response.set_cookie(
        COOKIE, token, max_age=settings.session_hours * 3600,
        httponly=True, samesite="strict", secure=settings.cookie_secure,
    )  # fmt: skip
    return user


def sign_out(db: Session, request: Request, response: Response) -> None:
    session = db.get(UserSession, _hash(request.cookies.get(COOKIE, "")))
    if session:
        audit(db, session.user, "signed_out")
        db.delete(session)
        db.commit()
    response.delete_cookie(COOKIE)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    session = db.get(UserSession, _hash(request.cookies.get(COOKIE, "")))
    now = utcnow()
    idle = timedelta(minutes=settings.session_idle_minutes)
    if (
        not session
        or session.expires_at < now
        or session.last_seen_at + idle < now
        or not session.user.is_active
    ):
        raise HTTPException(401, "Please sign in.")
    if now - session.last_seen_at > timedelta(minutes=1):  # avoid a write per request
        session.last_seen_at = now
        db.commit()
    request.state.user_id = session.user_id
    return session.user

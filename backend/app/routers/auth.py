from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import security
from ..clock import today
from ..db import get_db
from ..models import Hospital, Payer, User
from ..rules import Status
from ..schemas import Options, SignIn, UserOut

router = APIRouter(prefix="/api", tags=["session"])


@router.post("/session", response_model=UserOut)
def sign_in(body: SignIn, response: Response, db: Session = Depends(get_db)):
    return security.sign_in(db, body.username, body.password, response)


@router.delete("/session", status_code=204)
def sign_out(request: Request, response: Response, db: Session = Depends(get_db)):
    security.sign_out(db, request, response)


@router.get("/session", response_model=UserOut)
def who_am_i(user: User = Depends(security.current_user)):
    return user


@router.get("/options", response_model=Options, dependencies=[Depends(security.current_user)])
def options(db: Session = Depends(get_db)):
    return {
        "hospitals": db.scalars(select(Hospital).order_by(Hospital.name)).all(),
        "payers": db.scalars(select(Payer).order_by(Payer.name)).all(),
        "users": db.scalars(select(User).where(User.is_active).order_by(User.full_name)).all(),
        "statuses": list(Status),
        "today": today(),
    }

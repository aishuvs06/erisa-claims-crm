from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..clock import today
from ..db import get_db
from ..models import User
from ..schemas import AiOut, DashboardOut, Period
from ..security import current_user
from ..services import ai
from ..services.dashboard import dashboard

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut, dependencies=[Depends(current_user)])
def get_dashboard(period: Period = "all_time", db: Session = Depends(get_db)):
    return dashboard(db, period, today())


@router.get("/narrative", response_model=AiOut | None, dependencies=[Depends(current_user)])
def get_narrative(period: Period = "all_time", db: Session = Depends(get_db)):
    saved = ai.latest(db, "dashboard", None)
    if not saved:
        return None
    return ai.as_out(saved, ai.dashboard_prompt(dashboard(db, period, today())).input_hash)


@router.post("/narrative", response_model=AiOut)
def write_narrative(
    period: Period = "all_time",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prompt = ai.dashboard_prompt(dashboard(db, period, today()))
    try:
        return ai.write_and_save(db, "dashboard", None, prompt, user)
    except ai.AiUnavailable as error:
        raise HTTPException(503, str(error)) from error

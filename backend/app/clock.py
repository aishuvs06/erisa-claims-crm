"""One place for "now", so rules agree on the day and tests can pin it.

Event timestamps are stored as naive UTC. Business dates are days in the office's
time zone. Hospital files carry no time zone, so we read them as office time too.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from .config import settings


def _system_time() -> datetime:
    return datetime.now(UTC)  # tests replace this


def utcnow() -> datetime:
    return _system_time().replace(tzinfo=None)


def to_office_time(moment: datetime) -> datetime:
    zone = ZoneInfo(settings.app_timezone)
    return moment.replace(tzinfo=UTC).astimezone(zone).replace(tzinfo=None)


def today() -> date:
    return to_office_time(utcnow()).date()

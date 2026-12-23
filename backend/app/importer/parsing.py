"""Turn messy text from hospital files into clean values.

Each function returns None for "nothing there" and raises ValueError for "there is
something here but I can't read it", so callers can report the two differently.
"""

import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from ..clock import to_office_time
from ..rules import Status

# Some systems write a stand-in date (1900-01-01, 1999-01-01) when they have none.
EARLIEST_REAL_DATE = date(2010, 1, 1)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%Y/%m/%d",
    "%Y%m%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
)
TIME_FORMATS = ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p")

EMPTY_WORDS = {"", "n/a", "na", "null", "none", "nan", "-", "--"}

STATUS_BY_LETTERS = {re.sub(r"[^a-z]", "", s.lower()): s for s in Status}


def text(value: str | None) -> str | None:
    """Trim, collapse inner whitespace, and treat blanks and N/A as missing."""
    cleaned = " ".join((value or "").replace("\ufeff", "").split())
    return None if cleaned.lower() in EMPTY_WORDS else cleaned


def account_id(value: str | None) -> str | None:
    cleaned = text(value)
    return cleaned.upper() if cleaned else None


def claim_number(value: str | None) -> str | None:
    """'  001895285' and '1895285' are one claim, and so are '437517a' and '437517A'."""
    cleaned = text(value)
    if not cleaned:
        return None
    return cleaned.replace(" ", "").upper().lstrip("0") or "0"


def money(value: str | None) -> int | None:
    """Whole cents. Accepts $, thousands commas, and (12.00) or -12.00 for negatives."""
    cleaned = text(value)
    if not cleaned:
        return None
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    digits = cleaned.strip("()").replace("$", "").replace(",", "").replace(" ", "")
    if not re.fullmatch(r"[+-]?\d*\.?\d+|[+-]?\d+\.", digits):
        raise ValueError(f"can't read the amount “{cleaned}”")
    try:
        cents = Decimal(digits) * 100
    except InvalidOperation as error:
        raise ValueError(f"can't read the amount “{cleaned}”") from error
    if cents != cents.to_integral_value():
        raise ValueError(f"the amount “{cleaned}” has fractions of a cent")
    return -int(cents) if negative else int(cents)


def day(value: str | None) -> date | None:
    """Slash dates are read as month/day/year: every hospital we serve is in the US."""
    cleaned = text(value)
    if not cleaned:
        return None
    candidate = re.split(r"T|\s+(?=\d{1,2}:)", cleaned)[0]
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(candidate, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"can't read the date “{cleaned}”")


def is_placeholder(value: date | None) -> bool:
    return value is not None and value < EARLIEST_REAL_DATE


def moment(value: str | None) -> datetime | None:
    """A date with an optional time, as naive office time."""
    cleaned = text(value)
    if not cleaned:
        return None
    try:
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo:
            return to_office_time(parsed.astimezone(UTC).replace(tzinfo=None))
        return parsed
    except ValueError:
        pass
    parts = re.split(r"T|\s+(?=\d{1,2}:)", cleaned, maxsplit=1)
    start = datetime.combine(day(parts[0]), datetime.min.time())
    if len(parts) == 1:
        return start
    for pattern in TIME_FORMATS:
        try:
            clock = datetime.strptime(parts[1].upper(), pattern).time()
            return datetime.combine(start.date(), clock)
        except ValueError:
            continue
    raise ValueError(f"can't read the time “{cleaned}”")


def status(value: str | None) -> Status | None:
    cleaned = text(value)
    if not cleaned:
        return None
    found = STATUS_BY_LETTERS.get(re.sub(r"[^a-z]", "", cleaned.lower()))
    if not found:
        raise ValueError(f"“{cleaned}” is not a status we use")
    return found


def activity_type(value: str | None) -> str | None:
    cleaned = text(value)
    if not cleaned:
        return None
    name = cleaned.replace("-", "").capitalize()
    if name not in ("Call", "Email", "Chat", "Note"):
        raise ValueError(f"“{cleaned}” is not a kind of entry we use")
    return name

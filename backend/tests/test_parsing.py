from datetime import date, datetime

import pytest

from app.importer import parsing


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1895285", "1895285"), ("  001895285", "1895285"), ("437517a", "437517A"),
     ("000", "0"), ("", None), ("N/A", None)],
)  # fmt: skip
def test_claim_number(raw, expected):
    assert parsing.claim_number(raw) == expected


@pytest.mark.parametrize(
    ("raw", "cents"),
    [("1660.66", 166066), ("$3,200.00", 320000), (" $ 5 ", 500), ("(12.50)", -1250),
     ("-12.5", -1250), ("0.29", 29), ("", None)],
)  # fmt: skip
def test_money(raw, cents):
    assert parsing.money(raw) == cents


@pytest.mark.parametrize("raw", ["abc", "1.234,56", "12.345", "$", "1e5"])
def test_money_it_cannot_read(raw):
    with pytest.raises(ValueError):
        parsing.money(raw)


@pytest.mark.parametrize(
    "raw", ["2026-09-05", "09/05/2026", "9/5/2026", "9/5/26", "2026-09-05T10:00",
            "09/05/2026 10:00", "Sep 5, 2026"]
)  # fmt: skip
def test_dates(raw):
    assert parsing.day(raw) == date(2026, 9, 5)


def test_a_date_that_does_not_exist():
    with pytest.raises(ValueError):
        parsing.day("02/30/2026")


def test_moments():
    assert parsing.moment("2026-09-18T12:43") == datetime(2026, 9, 18, 12, 43)
    assert parsing.moment("09/18/2026 1:05 PM") == datetime(2026, 9, 18, 13, 5)
    assert parsing.moment("2026-09-18T12:43:00Z") == datetime(2026, 9, 18, 7, 43)


def test_status_spelling():
    assert parsing.status("denied-final") == "Denied - Final"
    assert parsing.status(" IN REVIEW ") == "In Review"
    with pytest.raises(ValueError):
        parsing.status("Pending")

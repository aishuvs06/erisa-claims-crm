"""Read an uploaded CSV and work out which of the four files it is."""

import csv
import io
from dataclasses import dataclass

REQUIRED_COLUMNS = {
    "accounts": {"account_id", "hospital_name"},
    "claims": {
        "account_id", "claim_number", "patient_ref", "payer_name", "date_of_service",
        "billed_amount", "expected_amount", "denial_date", "denial_received_date",
        "denial_reason", "status", "next_follow_up", "created_at",
    },
    "payments": {"account_id", "claim_number", "payment_date", "amount", "reference"},
    "activities": {"account_id", "claim_number", "activity_date", "type", "author", "note"},
}  # fmt: skip


class UnreadableFile(Exception):
    """The whole file can't be used. The message is shown to the analyst."""


@dataclass
class SourceFile:
    name: str
    kind: str
    rows: list[tuple[int, dict[str, str]]]  # (line in the file, values by column)
    broken_rows: list[int]  # rows with too many or too few cells


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")  # Excel on Windows


def read_file(name: str, content: bytes) -> SourceFile:
    if b"\x00" in content[:1000]:
        raise UnreadableFile(f"{name} is not a CSV file. Export it as CSV and try again.")
    reader = csv.reader(io.StringIO(_decode(content), newline=""))
    try:
        header = [cell.strip().lower().replace(" ", "_") for cell in next(reader, [])]
        kind = next(
            (kind for kind, columns in REQUIRED_COLUMNS.items() if columns <= set(header)), None
        )
        if not kind:
            raise UnreadableFile(
                f"{name} doesn't have the columns of an accounts, claims, payments or "
                "activities file. Check that the first row holds the column names."
            )
        rows, broken = [], []
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if len(cells) != len(header):
                broken.append(reader.line_num)
            else:
                rows.append((reader.line_num, dict(zip(header, cells, strict=True))))
    except csv.Error as error:
        raise UnreadableFile(f"{name} could not be read as CSV ({error}).") from error
    return SourceFile(name, kind, rows, broken)

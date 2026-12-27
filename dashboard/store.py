import csv
import hashlib
import io
import os
import sqlite3
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from utils.config import OUTPUT_DATE_FORMAT

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    transaction_date TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    description TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    duplicate_candidate INTEGER NOT NULL DEFAULT 0,
    source_file TEXT NOT NULL,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS transactions_date_idx
    ON transactions(transaction_date);
CREATE INDEX IF NOT EXISTS transactions_fingerprint_idx
    ON transactions(fingerprint);

CREATE TABLE IF NOT EXISTS budget_defaults (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    salary_one_minor INTEGER NOT NULL DEFAULT 0,
    salary_two_minor INTEGER NOT NULL DEFAULT 0,
    mortgage_minor INTEGER NOT NULL DEFAULT 0,
    forecast_minor INTEGER NOT NULL DEFAULT 321400
);

CREATE TABLE IF NOT EXISTS year_settings (
    year INTEGER PRIMARY KEY,
    opening_balance_minor INTEGER NOT NULL DEFAULT 0,
    forecast_minor INTEGER
);

CREATE TABLE IF NOT EXISTS monthly_budgets (
    year INTEGER NOT NULL,
    month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    salary_one_minor INTEGER,
    salary_two_minor INTEGER,
    mortgage_minor INTEGER,
    forecast_minor INTEGER,
    PRIMARY KEY (year, month)
);
"""

_NORMALIZED_DATE_FORMAT = "%Y-%m-%d"


class ImportSummary(NamedTuple):
    imported_count: int
    duplicate_candidate_count: int


class TransactionRow(NamedTuple):
    transaction_date: str
    category: str
    priority: str
    amount_minor: int
    description: str
    duplicate_candidate: bool


class MonthlyBudget(NamedTuple):
    salary_one_minor: int
    salary_two_minor: int
    mortgage_minor: int
    forecast_minor: int
    opening_balance_minor: int


def connect(database_path: str) -> sqlite3.Connection:
    """Open the local database and ensure its schema exists."""
    parent = os.path.dirname(os.path.abspath(database_path))
    os.makedirs(parent, exist_ok=True)
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.execute("INSERT OR IGNORE INTO budget_defaults (id) VALUES (1)")
    connection.commit()
    return connection


def parse_amount(value: str) -> int:
    """Parse a converter amount into integer grosz without float rounding."""
    normalized = value.strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError("Invalid amount {!r}.".format(value)) from error
    if not amount.is_finite():
        raise ValueError("Invalid amount {!r}.".format(value))
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _parse_rows(content: str) -> List[Tuple[str, str, str, int, str, str]]:
    reader = csv.reader(io.StringIO(content), delimiter="\t")
    parsed_rows = []
    for line_number, row in enumerate(reader, start=1):
        if not row:
            continue
        if len(row) != 5:
            raise ValueError(
                "Expected five tab-separated columns on line {}; found {}.".format(
                    line_number, len(row)
                )
            )
        try:
            transaction_date = datetime.strptime(
                row[0].strip(), OUTPUT_DATE_FORMAT
            ).strftime(_NORMALIZED_DATE_FORMAT)
        except ValueError as error:
            raise ValueError(
                "Invalid date on line {}: {!r}.".format(line_number, row[0])
            ) from error

        category, priority, description = (
            " ".join(value.split()) for value in (row[1], row[2], row[4])
        )
        amount_minor = parse_amount(row[3])
        fingerprint_source = "\0".join(
            (
                transaction_date,
                category,
                priority,
                str(amount_minor),
                description,
            )
        )
        fingerprint = hashlib.sha256(fingerprint_source.encode("utf-8")).hexdigest()
        parsed_rows.append(
            (
                transaction_date,
                category,
                priority,
                amount_minor,
                description,
                fingerprint,
            )
        )
    if not parsed_rows:
        raise ValueError("The normalized CSV has no transaction rows.")
    return parsed_rows


def import_normalized_csv(
    database_path: str, content: str, source_name: str
) -> ImportSummary:
    """Import a tab-separated converter output without silently deduplicating."""
    parsed_rows = _parse_rows(content)
    fingerprints = [row[5] for row in parsed_rows]
    batch_counts = Counter(fingerprints)
    connection = connect(database_path)
    try:
        with connection:
            existing_counts: Dict[str, int] = {}
            for fingerprint in batch_counts:
                record = connection.execute(
                    "SELECT COUNT(*) AS count FROM transactions WHERE fingerprint = ?",
                    (fingerprint,),
                ).fetchone()
                existing_counts[fingerprint] = record["count"]

            existing_fingerprints = [
                fingerprint for fingerprint, count in existing_counts.items() if count
            ]
            if existing_fingerprints:
                placeholders = ",".join("?" for _ in existing_fingerprints)
                connection.execute(
                    "UPDATE transactions SET duplicate_candidate = 1 "
                    "WHERE fingerprint IN ({})".format(placeholders),
                    existing_fingerprints,
                )

            candidate_count = 0
            for row in parsed_rows:
                (
                    transaction_date,
                    category,
                    priority,
                    amount,
                    description,
                    fingerprint,
                ) = row
                is_candidate = (
                    existing_counts[fingerprint] > 0 or batch_counts[fingerprint] > 1
                )
                candidate_count += int(is_candidate)
                connection.execute(
                    """
                    INSERT INTO transactions (
                        transaction_date, category, priority, amount_minor,
                        description, fingerprint, duplicate_candidate, source_file
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        transaction_date,
                        category,
                        priority,
                        amount,
                        description,
                        fingerprint,
                        int(is_candidate),
                        os.path.basename(source_name),
                    ),
                )
        return ImportSummary(len(parsed_rows), candidate_count)
    finally:
        connection.close()


def list_transactions(
    database_path: str, year: int, month: Optional[int] = None
) -> List[TransactionRow]:
    """Return transactions for a year, optionally narrowed to a month."""
    if month is None:
        lower = "{}-01-01".format(year)
        upper = "{}-01-01".format(year + 1)
        parameters: Sequence[object] = (lower, upper)
    else:
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12.")
        lower = "{:04d}-{:02d}-01".format(year, month)
        upper_date = datetime(year + (month == 12), month % 12 + 1, 1)
        upper = upper_date.strftime(_NORMALIZED_DATE_FORMAT)
        parameters = (lower, upper)

    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT transaction_date, category, priority, amount_minor,
                   description, duplicate_candidate
            FROM transactions
            WHERE transaction_date >= ? AND transaction_date < ?
            ORDER BY transaction_date, id
            """,
            parameters,
        ).fetchall()
    finally:
        connection.close()
    return [
        TransactionRow(
            row["transaction_date"],
            row["category"],
            row["priority"],
            row["amount_minor"],
            row["description"],
            bool(row["duplicate_candidate"]),
        )
        for row in rows
    ]


def list_transaction_years(database_path: str) -> List[int]:
    """Return years that have imported transactions."""
    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT DISTINCT CAST(substr(transaction_date, 1, 4) AS INTEGER) AS year
            FROM transactions
            ORDER BY year
            """
        ).fetchall()
    finally:
        connection.close()
    return [row["year"] for row in rows]

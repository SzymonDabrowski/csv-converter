import csv
import hashlib
import io
import os
import sqlite3
import uuid
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from category import Category
from priority import Priority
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
    original_fingerprint TEXT,
    duplicate_candidate INTEGER NOT NULL DEFAULT 0,
    source_file TEXT NOT NULL,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS transactions_date_idx
    ON transactions(transaction_date);
CREATE INDEX IF NOT EXISTS transactions_fingerprint_idx
    ON transactions(fingerprint);

CREATE TABLE IF NOT EXISTS removed_duplicate_transactions (
    id TEXT PRIMARY KEY,
    removal_id TEXT NOT NULL,
    transaction_date TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    description TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    original_fingerprint TEXT,
    source_file TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    removed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS removed_duplicate_transactions_removal_idx
    ON removed_duplicate_transactions(removal_id);

CREATE TABLE IF NOT EXISTS duplicate_recovery_revision (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    revision INTEGER NOT NULL
);
INSERT OR IGNORE INTO duplicate_recovery_revision (id, revision) VALUES (1, 0);

-- A deleted row's SQLite ID can be reused by a later transaction.
CREATE TRIGGER IF NOT EXISTS transaction_deletion_revision
AFTER DELETE ON transactions
BEGIN
    UPDATE duplicate_recovery_revision SET revision = revision + 1 WHERE id = 1;
END;

CREATE TABLE IF NOT EXISTS ambiguous_transactions (
    id TEXT PRIMARY KEY,
    transaction_date TEXT NOT NULL,
    provisional_category TEXT NOT NULL,
    provisional_priority TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    description TEXT NOT NULL,
    source_file TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'classified', 'ignored')),
    resolved_category TEXT,
    resolved_priority TEXT,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ambiguous_status_date_idx
    ON ambiguous_transactions(status, transaction_date);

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

CREATE TABLE IF NOT EXISTS completed_periods (
    year INTEGER NOT NULL,
    month INTEGER NOT NULL CHECK (month BETWEEN 0 AND 12),
    PRIMARY KEY (year, month)
);
"""

_NORMALIZED_DATE_FORMAT = "%Y-%m-%d"


class ImportSummary(NamedTuple):
    imported_count: int
    duplicate_candidate_count: int


class ConverterImportSummary(NamedTuple):
    imported_count: int
    duplicate_candidate_count: int
    pending_ambiguous_count: int
    ignored_count: int


class ClearImportedDataSummary(NamedTuple):
    transaction_count: int
    ambiguous_count: int


class AmbiguousRow(NamedTuple):
    id: str
    transaction_date: str
    provisional_category: str
    provisional_priority: str
    amount_minor: int
    description: str
    source_file: str


class TransactionRow(NamedTuple):
    id: int
    transaction_date: str
    category: str
    priority: str
    amount_minor: int
    description: str
    duplicate_candidate: bool
    fingerprint: str = ""


class DuplicateTransaction(NamedTuple):
    id: int
    transaction_date: str
    category: str
    priority: str
    amount_minor: int
    description: str
    source_file: str
    imported_at: str


class DuplicateGroup(NamedTuple):
    fingerprint: str
    transactions: List[DuplicateTransaction]
    recovery_revision: int


class RemovedDuplicateTransaction(NamedTuple):
    id: str
    transaction_date: str
    category: str
    priority: str
    amount_minor: int
    description: str
    source_file: str
    imported_at: str


class RemovedDuplicateGroup(NamedTuple):
    id: str
    removed_at: str
    transactions: List[RemovedDuplicateTransaction]


class DuplicateReviewConflict(ValueError):
    pass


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
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        for table in ("transactions", "removed_duplicate_transactions"):
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info({})".format(table))
            }
            if "original_fingerprint" not in columns:
                connection.execute(
                    "ALTER TABLE {} ADD COLUMN original_fingerprint TEXT".format(table)
                )
                connection.execute(
                    "UPDATE {} SET original_fingerprint = fingerprint "
                    "WHERE source_file != 'Manual entry'".format(table)
                )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS transactions_original_fingerprint_idx "
            "ON transactions(original_fingerprint)"
        )
        connection.execute("INSERT OR IGNORE INTO budget_defaults (id) VALUES (1)")
    return connection


class CompletedPeriodError(ValueError):
    pass


def completed_periods(database_path: str, year: int) -> Set[int]:
    connection = connect(database_path)
    try:
        return {
            row["month"]
            for row in connection.execute(
                "SELECT month FROM completed_periods WHERE year = ?", (year,)
            )
        }
    finally:
        connection.close()


def completed_period_years(database_path: str) -> Set[int]:
    connection = connect(database_path)
    try:
        return {
            row["year"]
            for row in connection.execute("SELECT DISTINCT year FROM completed_periods")
        }
    finally:
        connection.close()


def require_open_period(connection: sqlite3.Connection, year: int, month: int) -> None:
    locked = connection.execute(
        "SELECT month FROM completed_periods WHERE year = ? AND month IN (0, ?)",
        (year, month),
    ).fetchall()
    if locked:
        if any(row["month"] == 0 for row in locked):
            raise CompletedPeriodError(
                "Year {} is complete and read-only. Reopen it first.".format(year)
            )
        raise CompletedPeriodError(
            "{:04d}-{:02d} is complete and read-only. Reopen it first.".format(
                year, month
            )
        )


def require_open_dates(connection: sqlite3.Connection, dates: Sequence[str]) -> None:
    for year, month in sorted({(int(value[:4]), int(value[5:7])) for value in dates}):
        require_open_period(connection, year, month)


def set_period_complete(
    database_path: str, year: int, month: Optional[int], complete: bool
) -> None:
    if not 1900 <= year <= 9998 or (month is not None and not 1 <= month <= 12):
        raise ValueError("Choose a valid year and month.")
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if month is not None:
                require_open_period_for_year(connection, year)
            if complete:
                connection.execute(
                    "INSERT OR IGNORE INTO completed_periods (year, month) VALUES (?, ?)",
                    (year, month or 0),
                )
            else:
                connection.execute(
                    "DELETE FROM completed_periods WHERE year = ? AND month = ?",
                    (year, month or 0),
                )
    finally:
        connection.close()


def require_open_period_for_year(connection: sqlite3.Connection, year: int) -> None:
    require_open_period(connection, year, 0)


def _require_open_matches(
    connection: sqlite3.Connection, fingerprints: Sequence[Optional[str]]
) -> None:
    for fingerprint in set(fingerprints):
        if fingerprint:
            rows = connection.execute(
                "SELECT transaction_date FROM transactions "
                "WHERE fingerprint = ? OR original_fingerprint = ?",
                (fingerprint, fingerprint),
            )
            require_open_dates(connection, [row["transaction_date"] for row in rows])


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


def _fingerprint(
    transaction_date: str,
    category: str,
    priority: str,
    amount_minor: int,
    description: str,
) -> str:
    fingerprint_source = "\0".join(
        (
            transaction_date,
            category,
            priority,
            str(amount_minor),
            description,
        )
    )
    return hashlib.sha256(fingerprint_source.encode("utf-8")).hexdigest()


def _parse_rows(
    content: str, allow_empty: bool = False
) -> List[Tuple[str, str, str, int, str, str]]:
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
        fingerprint = _fingerprint(
            transaction_date, category, priority, amount_minor, description
        )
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
    if not parsed_rows and not allow_empty:
        raise ValueError("The normalized CSV has no transaction rows.")
    return parsed_rows


def _parse_ambiguous_rows(
    content: str, source_name: str
) -> List[Tuple[str, str, str, int, str, str]]:
    reader = csv.reader(io.StringIO(content), delimiter="\t")
    parsed_rows = []
    for line_number, row in enumerate(reader, start=1):
        if not row:
            continue
        if len(row) != 5:
            raise ValueError(
                "Expected five tab-separated columns in ambiguous output on "
                "line {}; found {}.".format(line_number, len(row))
            )
        try:
            transaction_date = datetime.strptime(
                row[0].strip(), OUTPUT_DATE_FORMAT
            ).strftime(_NORMALIZED_DATE_FORMAT)
        except ValueError as error:
            raise ValueError(
                "Invalid date in ambiguous output on line {}: {!r}.".format(
                    line_number, row[0]
                )
            ) from error
        category, priority, description = (
            " ".join(value.split()) for value in (row[1], row[2], row[4])
        )
        parsed_rows.append(
            (
                transaction_date,
                category,
                priority,
                parse_amount(row[3]),
                description,
                os.path.basename(source_name),
            )
        )
    return parsed_rows


def _count_output_rows(content: str, output_name: str) -> int:
    count = 0
    for line_number, row in enumerate(
        csv.reader(io.StringIO(content), delimiter="\t"), start=1
    ):
        if not row:
            continue
        if len(row) != 5:
            raise ValueError(
                "Expected five tab-separated columns in {} on line {}; found {}.".format(
                    output_name, line_number, len(row)
                )
            )
        count += 1
    return count


def _import_regular_rows(
    connection: sqlite3.Connection,
    parsed_rows: Sequence[Tuple[str, str, str, int, str, str]],
    source_name: str,
) -> Tuple[int, int]:
    require_open_dates(connection, [row[0] for row in parsed_rows])
    fingerprints = [row[5] for row in parsed_rows]
    _require_open_matches(connection, fingerprints)
    batch_counts = Counter(fingerprints)
    existing_counts: Dict[str, int] = {}
    for fingerprint in batch_counts:
        record = connection.execute(
            "SELECT COUNT(*) AS count FROM transactions "
            "WHERE fingerprint = ? OR original_fingerprint = ?",
            (fingerprint, fingerprint),
        ).fetchone()
        existing_counts[fingerprint] = record["count"]

    existing_fingerprints = [
        fingerprint for fingerprint, count in existing_counts.items() if count
    ]
    if existing_fingerprints:
        connection.executemany(
            "UPDATE transactions SET duplicate_candidate = 1 "
            "WHERE fingerprint = ? OR original_fingerprint = ?",
            ((fingerprint, fingerprint) for fingerprint in existing_fingerprints),
        )

    candidate_count = 0
    for row in parsed_rows:
        transaction_date, category, priority, amount, description, fingerprint = row
        is_candidate = existing_counts[fingerprint] > 0 or batch_counts[fingerprint] > 1
        candidate_count += int(is_candidate)
        connection.execute(
            """
            INSERT INTO transactions (
                transaction_date, category, priority, amount_minor,
                description, fingerprint, original_fingerprint,
                duplicate_candidate, source_file
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                transaction_date,
                category,
                priority,
                amount,
                description,
                fingerprint,
                fingerprint,
                int(is_candidate),
                source_name,
            ),
        )
    return len(parsed_rows), candidate_count


def import_normalized_csv(
    database_path: str, content: str, source_name: str
) -> ImportSummary:
    """Import a tab-separated converter output without silently deduplicating."""
    parsed_rows = _parse_rows(content)
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            imported_count, candidate_count = _import_regular_rows(
                connection, parsed_rows, os.path.basename(source_name)
            )
        return ImportSummary(imported_count, candidate_count)
    finally:
        connection.close()


def import_converter_outputs(
    database_path: str,
    combined_content: str,
    ambiguous_content: str,
    ignored_content: str,
    source_names: Sequence[str],
) -> ConverterImportSummary:
    """Import regular rows, queue ambiguous rows, and omit ignored rows."""
    source_name = ", ".join(os.path.basename(name) for name in source_names)
    regular_rows = _parse_rows(combined_content, allow_empty=True)
    ambiguous_rows = _parse_ambiguous_rows(ambiguous_content, source_name)
    ignored_count = _count_output_rows(ignored_content, "ignored output")
    if not regular_rows and not ambiguous_rows and not ignored_count:
        raise ValueError("The converter did not produce any transaction rows.")

    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            require_open_dates(connection, [row[0] for row in ambiguous_rows])
            imported_count, duplicate_count = _import_regular_rows(
                connection, regular_rows, source_name
            )
            for (
                transaction_date,
                category,
                priority,
                amount,
                description,
                source,
            ) in ambiguous_rows:
                connection.execute(
                    """
                    INSERT INTO ambiguous_transactions (
                        id, transaction_date, provisional_category,
                        provisional_priority, amount_minor, description, source_file
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uuid.uuid4().hex,
                        transaction_date,
                        category,
                        priority,
                        amount,
                        description,
                        source,
                    ),
                )
        return ConverterImportSummary(
            imported_count, duplicate_count, len(ambiguous_rows), ignored_count
        )
    finally:
        connection.close()


def clear_imported_data(database_path: str) -> ClearImportedDataSummary:
    """Delete imported transactions and ambiguity history, preserving all budgets."""
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            dates = connection.execute(
                "SELECT transaction_date FROM transactions "
                "UNION SELECT transaction_date FROM ambiguous_transactions"
            ).fetchall()
            require_open_dates(connection, [row["transaction_date"] for row in dates])
            transaction_count = connection.execute(
                "SELECT COUNT(*) AS count FROM transactions"
            ).fetchone()["count"]
            ambiguous_count = connection.execute(
                "SELECT COUNT(*) AS count FROM ambiguous_transactions"
            ).fetchone()["count"]
            connection.execute("DELETE FROM transactions")
            connection.execute("DELETE FROM ambiguous_transactions")
        return ClearImportedDataSummary(transaction_count, ambiguous_count)
    finally:
        connection.close()


def list_pending_ambiguous(database_path: str) -> List[AmbiguousRow]:
    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT id, transaction_date, provisional_category,
                   provisional_priority, amount_minor, description, source_file
            FROM ambiguous_transactions
            WHERE status = 'pending'
            ORDER BY transaction_date, imported_at, id
            """
        ).fetchall()
    finally:
        connection.close()
    return [AmbiguousRow(*tuple(row)) for row in rows]


def _review_category_options(connection: sqlite3.Connection) -> Set[str]:
    categories = {
        item.value
        for item in Category
        if item not in (Category.NONE, Category.AMBIGUOUS, Category.IGNORED)
        and isinstance(item.value, str)
    }
    rows = connection.execute("SELECT DISTINCT category FROM transactions").fetchall()
    categories.update(row["category"] for row in rows if row["category"])
    return categories


def list_review_categories(database_path: str) -> List[str]:
    connection = connect(database_path)
    try:
        categories = _review_category_options(connection)
    finally:
        connection.close()
    return sorted(categories, key=str.casefold)


def list_review_priorities() -> List[str]:
    return [item.value for item in Priority if isinstance(item.value, str)]


def _resolve_ambiguous_in_connection(
    connection: sqlite3.Connection,
    ambiguous_id: str,
    action: str,
    category: Optional[str] = None,
    priority: Optional[str] = None,
    allowed_categories: Optional[Set[str]] = None,
) -> bool:
    if action not in ("classify", "ignore"):
        raise ValueError("Choose whether to classify or ignore the ambiguous row.")

    row = connection.execute(
        "SELECT * FROM ambiguous_transactions " "WHERE id = ? AND status = 'pending'",
        (ambiguous_id,),
    ).fetchone()
    if row is None:
        return False

    require_open_dates(connection, [row["transaction_date"]])
    if action == "ignore":
        connection.execute(
            "UPDATE ambiguous_transactions SET status = 'ignored' WHERE id = ?",
            (ambiguous_id,),
        )
        return True

    if allowed_categories is None:
        allowed_categories = _review_category_options(connection)
    if category not in allowed_categories:
        raise ValueError("Choose a valid transaction category.")
    if priority not in list_review_priorities():
        raise ValueError("Choose a valid transaction priority.")

    fingerprint = _fingerprint(
        row["transaction_date"],
        category,
        priority,
        row["amount_minor"],
        row["description"],
    )
    _require_open_matches(connection, [fingerprint])
    existing_count = connection.execute(
        "SELECT COUNT(*) AS count FROM transactions "
        "WHERE fingerprint = ? OR original_fingerprint = ?",
        (fingerprint, fingerprint),
    ).fetchone()["count"]
    if existing_count:
        connection.execute(
            "UPDATE transactions SET duplicate_candidate = 1 "
            "WHERE fingerprint = ? OR original_fingerprint = ?",
            (fingerprint, fingerprint),
        )
    connection.execute(
        """
        INSERT INTO transactions (
            transaction_date, category, priority, amount_minor,
            description, fingerprint, original_fingerprint, duplicate_candidate, source_file
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["transaction_date"],
            category,
            priority,
            row["amount_minor"],
            row["description"],
            fingerprint,
            fingerprint,
            int(existing_count > 0),
            row["source_file"],
        ),
    )
    connection.execute(
        """
        UPDATE ambiguous_transactions
        SET status = 'classified', resolved_category = ?,
            resolved_priority = ?
        WHERE id = ?
        """,
        (category, priority, ambiguous_id),
    )
    return True


def resolve_ambiguous(
    database_path: str,
    ambiguous_id: str,
    action: str,
    category: Optional[str] = None,
    priority: Optional[str] = None,
) -> bool:
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            return _resolve_ambiguous_in_connection(
                connection, ambiguous_id, action, category, priority
            )
    finally:
        connection.close()


def resolve_ambiguous_bulk(
    database_path: str,
    decisions: Sequence[Tuple[str, str, Optional[str], Optional[str]]],
) -> List[str]:
    if not decisions:
        raise ValueError("Select at least one ambiguous transaction.")

    ambiguous_ids = [decision[0] for decision in decisions]
    if len(set(ambiguous_ids)) != len(ambiguous_ids):
        raise ValueError("A transaction can only be selected once.")

    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            allowed_categories = None
            resolved_ids = []
            for ambiguous_id, action, category, transaction_priority in decisions:
                if action == "classify" and allowed_categories is None:
                    allowed_categories = _review_category_options(connection)
                resolved = _resolve_ambiguous_in_connection(
                    connection,
                    ambiguous_id,
                    action,
                    category,
                    transaction_priority,
                    allowed_categories,
                )
                if not resolved:
                    raise ValueError(
                        "A selected transaction is no longer pending review."
                    )
                resolved_ids.append(ambiguous_id)
            return resolved_ids
    finally:
        connection.close()


def resolve_duplicate_candidate(
    database_path: str, transaction_id: int, action: str
) -> bool:
    if action not in ("keep", "remove"):
        raise ValueError("Choose whether to keep or remove the possible duplicate.")

    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT fingerprint, transaction_date FROM transactions
                WHERE id = ? AND duplicate_candidate = 1
                """,
                (transaction_id,),
            ).fetchone()
            if row is None:
                return False
            require_open_dates(connection, [row["transaction_date"]])

            if action == "keep":
                connection.execute(
                    "UPDATE transactions SET duplicate_candidate = 0 WHERE id = ?",
                    (transaction_id,),
                )
                return True

            former_group = next(
                group
                for group in _duplicate_components(connection)
                if any(item["id"] == transaction_id for item in group)
            )
            require_open_dates(
                connection, [item["transaction_date"] for item in former_group]
            )
            _archive_duplicate_transactions(connection, [transaction_id])
            connection.execute(
                "DELETE FROM transactions WHERE id = ?",
                (transaction_id,),
            )
            _clear_isolated_candidates(
                connection, {item["id"] for item in former_group}
            )
            return True
    finally:
        connection.close()


def _archive_duplicate_transactions(
    connection: sqlite3.Connection, transaction_ids: Sequence[int]
) -> None:
    if not transaction_ids:
        return
    removal_id = uuid.uuid4().hex
    connection.executemany(
        """
        INSERT INTO removed_duplicate_transactions (
            id, removal_id, transaction_date, category, priority, amount_minor,
            description, fingerprint, original_fingerprint, source_file, imported_at
        )
        SELECT ?, ?, transaction_date, category, priority, amount_minor,
               description, fingerprint, original_fingerprint, source_file, imported_at
        FROM transactions WHERE id = ?
        """,
        ((uuid.uuid4().hex, removal_id, item) for item in transaction_ids),
    )


def list_removed_duplicates(database_path: str) -> List[RemovedDuplicateGroup]:
    """Return recoverable duplicate removals, grouped by the decision that removed them."""
    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT id, removal_id, transaction_date, category, priority, amount_minor,
                   description, source_file, imported_at, removed_at
            FROM removed_duplicate_transactions
            ORDER BY removed_at DESC, removal_id, id
            """
        ).fetchall()
    finally:
        connection.close()
    groups: Dict[str, RemovedDuplicateGroup] = {}
    for row in rows:
        removal_id = row["removal_id"]
        if removal_id not in groups:
            groups[removal_id] = RemovedDuplicateGroup(
                removal_id, row["removed_at"], []
            )
        groups[removal_id].transactions.append(
            RemovedDuplicateTransaction(
                row["id"],
                row["transaction_date"],
                row["category"],
                row["priority"],
                row["amount_minor"],
                row["description"],
                row["source_file"],
                row["imported_at"],
            )
        )
    return list(groups.values())


def resolve_removed_duplicates(
    database_path: str,
    removal_id: str,
    transaction_id: Optional[str],
    action: str,
    delete_confirmed: bool,
) -> int:
    """Restore or permanently delete one item or the remaining items in a removal."""
    if action not in ("restore", "delete"):
        raise ValueError("Choose whether to restore or permanently delete.")
    if not removal_id or transaction_id == "":
        raise ValueError("Choose a valid removed transaction or group.")
    if action == "delete" and not delete_confirmed:
        raise ValueError("Confirm permanent deletion before deleting.")

    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            query = "SELECT * FROM removed_duplicate_transactions WHERE removal_id = ?"
            parameters = [removal_id]
            if transaction_id is not None:
                query += " AND id = ?"
                parameters.append(transaction_id)
            rows = connection.execute(query, parameters).fetchall()
            if not rows:
                raise DuplicateReviewConflict(
                    "These removed transactions are no longer available. Reload the page."
                )
            require_open_dates(connection, [row["transaction_date"] for row in rows])
            if action == "restore":
                for row in rows:
                    _require_open_matches(
                        connection, [row["fingerprint"], row["original_fingerprint"]]
                    )
                    connection.execute(
                        """
                        INSERT INTO transactions (
                            transaction_date, category, priority, amount_minor,
                            description, fingerprint, original_fingerprint, duplicate_candidate,
                            source_file, imported_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            row["transaction_date"],
                            row["category"],
                            row["priority"],
                            row["amount_minor"],
                            row["description"],
                            row["fingerprint"],
                            row["original_fingerprint"],
                            row["source_file"],
                            row["imported_at"],
                        ),
                    )
                    connection.execute(
                        "UPDATE transactions SET duplicate_candidate = 1 "
                        "WHERE fingerprint IN (?, ?) OR original_fingerprint IN (?, ?)",
                        (row["fingerprint"], row["original_fingerprint"]) * 2,
                    )
                connection.execute(
                    "UPDATE duplicate_recovery_revision SET revision = revision + 1 "
                    "WHERE id = 1"
                )
            connection.executemany(
                "DELETE FROM removed_duplicate_transactions WHERE id = ?",
                ((row["id"],) for row in rows),
            )
            return len(rows)
    finally:
        connection.close()


def _duplicate_components(connection: sqlite3.Connection) -> List[List[sqlite3.Row]]:
    rows = connection.execute(
        "SELECT id, transaction_date, category, priority, amount_minor, "
        "description, source_file, imported_at, fingerprint, original_fingerprint, "
        "duplicate_candidate FROM transactions ORDER BY transaction_date, id"
    ).fetchall()
    parents = list(range(len(rows)))

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    fingerprints: Dict[str, int] = {}
    for index, row in enumerate(rows):
        for fingerprint in (row["fingerprint"], row["original_fingerprint"]):
            if not fingerprint:
                continue
            if fingerprint in fingerprints:
                parents[root(index)] = root(fingerprints[fingerprint])
            else:
                fingerprints[fingerprint] = index
    groups: Dict[int, List[sqlite3.Row]] = {}
    for index, row in enumerate(rows):
        groups.setdefault(root(index), []).append(row)
    return list(groups.values())


def _clear_isolated_candidates(
    connection: sqlite3.Connection, affected: Set[int]
) -> None:
    for group in _duplicate_components(connection):
        if len(group) == 1 and group[0]["id"] in affected:
            connection.execute(
                "UPDATE transactions SET duplicate_candidate = 0 WHERE id = ?",
                (group[0]["id"],),
            )


def list_duplicate_groups(
    database_path: str, year: int, month: Optional[int] = None
) -> List[DuplicateGroup]:
    """Return all members of matching groups with at least one pending candidate."""
    lower, upper = _transaction_date_bounds(year, month)
    connection = connect(database_path)
    try:
        groups = _duplicate_components(connection)
        revision = connection.execute(
            "SELECT revision FROM duplicate_recovery_revision WHERE id = 1"
        ).fetchone()["revision"]
    finally:
        connection.close()

    return [
        DuplicateGroup(
            group[0]["fingerprint"],
            [
                DuplicateTransaction(
                    row["id"],
                    row["transaction_date"],
                    row["category"],
                    row["priority"],
                    row["amount_minor"],
                    row["description"],
                    row["source_file"],
                    row["imported_at"],
                )
                for row in group
            ],
            revision,
        )
        for group in groups
        if any(row["duplicate_candidate"] for row in group)
        and any(lower <= row["transaction_date"] < upper for row in group)
    ]


def resolve_duplicate_group(
    database_path: str,
    fingerprint: str,
    member_ids: Sequence[int],
    keep_ids: Sequence[int],
    remove_confirmed: bool,
    recovery_revision: int,
) -> None:
    """Apply one complete comparison atomically, rejecting outdated snapshots."""
    members = set(member_ids)
    kept = set(keep_ids)
    if (
        not members
        or len(members) != len(member_ids)
        or len(kept) != len(keep_ids)
        or not kept.issubset(members)
        or any(
            not isinstance(item, int) or item < 1 or item > 9223372036854775807
            for item in member_ids
        )
    ):
        raise ValueError("Invalid duplicate transaction selection.")

    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current_revision = connection.execute(
                "SELECT revision FROM duplicate_recovery_revision WHERE id = 1"
            ).fetchone()["revision"]
            if recovery_revision != current_revision:
                raise DuplicateReviewConflict(
                    "This duplicate group has changed. Reload the page before reviewing it."
                )
            group = next(
                (
                    group
                    for group in _duplicate_components(connection)
                    if any(row["id"] == member_ids[0] for row in group)
                ),
                None,
            )
            if group is None or group[0]["fingerprint"] != fingerprint:
                raise DuplicateReviewConflict(
                    "This duplicate group has changed. Reload the page before reviewing it."
                )
            if {row["id"] for row in group} != members or not any(
                row["duplicate_candidate"] for row in group
            ):
                raise DuplicateReviewConflict(
                    "This duplicate group has changed. Reload the page before reviewing it."
                )
            require_open_dates(connection, [row["transaction_date"] for row in group])
            removed = members - kept
            if removed and not remove_confirmed:
                raise ValueError("Confirm removal before deleting transactions.")
            _archive_duplicate_transactions(connection, sorted(removed))
            connection.executemany(
                "DELETE FROM transactions WHERE id = ?",
                ((item,) for item in removed),
            )
            connection.executemany(
                "UPDATE transactions SET duplicate_candidate = 0 WHERE id = ?",
                ((item,) for item in kept),
            )
    finally:
        connection.close()


def add_manual_transaction(
    database_path: str,
    transaction_date: str,
    category: str,
    priority: str,
    amount_minor: int,
    description: str,
) -> None:
    """Add one user-entered transaction and flag matching fingerprints."""
    add_manual_transactions(
        database_path,
        [(transaction_date, category, priority, amount_minor, description)],
    )


def add_manual_transactions(
    database_path: str, entries: Sequence[Tuple[str, str, str, int, str]]
) -> None:
    """Add user-entered transactions; save none if any entry is invalid."""
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for number, entry in enumerate(entries, 1):
                try:
                    _insert_manual_transaction(connection, *entry)
                except ValueError as error:
                    if len(entries) == 1:
                        raise
                    raise ValueError("Row {}: {}".format(number, error)) from error
    finally:
        connection.close()


def _validate_transaction(
    connection: sqlite3.Connection,
    transaction_date: str,
    category: str,
    priority: str,
    amount_minor: int,
    description: str,
) -> Tuple[str, str, str]:
    try:
        date_value = datetime.strptime(transaction_date, _NORMALIZED_DATE_FORMAT)
        parsed_date = date_value.strftime(_NORMALIZED_DATE_FORMAT)
    except ValueError as error:
        raise ValueError("Enter a valid transaction date.") from error
    if parsed_date != transaction_date or not 1900 <= date_value.year <= 9998:
        raise ValueError("Enter a valid transaction date.")

    category = " ".join(category.split())
    priority = " ".join(priority.split())
    description = " ".join(description.split())
    if not description:
        raise ValueError("Description is required.")

    if category not in _review_category_options(connection):
        raise ValueError("Choose a valid transaction category.")
    if priority not in list_review_priorities():
        raise ValueError("Choose a valid transaction priority.")
    if not -(2**63) <= amount_minor < 2**63:
        raise ValueError("Amount is too large.")
    return category, priority, description


def _insert_manual_transaction(
    connection: sqlite3.Connection,
    transaction_date: str,
    category: str,
    priority: str,
    amount_minor: int,
    description: str,
) -> None:
    category, priority, description = _validate_transaction(
        connection, transaction_date, category, priority, amount_minor, description
    )
    require_open_dates(connection, [transaction_date])

    fingerprint = _fingerprint(
        transaction_date, category, priority, amount_minor, description
    )
    _require_open_matches(connection, [fingerprint])
    existing_count = connection.execute(
        "SELECT COUNT(*) AS count FROM transactions "
        "WHERE fingerprint = ? OR original_fingerprint = ?",
        (fingerprint, fingerprint),
    ).fetchone()["count"]
    if existing_count:
        connection.execute(
            "UPDATE transactions SET duplicate_candidate = 1 "
            "WHERE fingerprint = ? OR original_fingerprint = ?",
            (fingerprint, fingerprint),
        )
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
            amount_minor,
            description,
            fingerprint,
            int(existing_count > 0),
            "Manual entry",
        ),
    )


def update_transaction(
    database_path: str,
    transaction_id: int,
    expected_fingerprint: str,
    transaction_date: str,
    category: str,
    priority: str,
    amount_minor: int,
    description: str,
) -> None:
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT fingerprint, transaction_date FROM transactions WHERE id = ?",
                (transaction_id,),
            ).fetchone()
            if row is None or row["fingerprint"] != expected_fingerprint:
                raise DuplicateReviewConflict(
                    "This transaction has changed or was removed. Reload the page."
                )
            category, priority, description = _validate_transaction(
                connection,
                transaction_date,
                category,
                priority,
                amount_minor,
                description,
            )
            require_open_dates(connection, [row["transaction_date"], transaction_date])
            fingerprint = _fingerprint(
                transaction_date, category, priority, amount_minor, description
            )
            if fingerprint == row["fingerprint"]:
                return
            former_group = next(
                group
                for group in _duplicate_components(connection)
                if any(item["id"] == transaction_id for item in group)
            )
            require_open_dates(
                connection, [item["transaction_date"] for item in former_group]
            )
            _require_open_matches(connection, [fingerprint])
            connection.execute(
                "UPDATE transactions SET transaction_date = ?, category = ?, priority = ?, "
                "amount_minor = ?, description = ?, fingerprint = ? WHERE id = ?",
                (
                    transaction_date,
                    category,
                    priority,
                    amount_minor,
                    description,
                    fingerprint,
                    transaction_id,
                ),
            )
            matches = connection.execute(
                "SELECT id FROM transactions WHERE id != ? "
                "AND (fingerprint = ? OR original_fingerprint = ?)",
                (transaction_id, fingerprint, fingerprint),
            ).fetchall()
            if matches:
                ids = [transaction_id] + [item["id"] for item in matches]
                connection.executemany(
                    "UPDATE transactions SET duplicate_candidate = 1 WHERE id = ?",
                    ((item,) for item in ids),
                )
            _clear_isolated_candidates(
                connection, {item["id"] for item in former_group}
            )
            connection.execute(
                "UPDATE duplicate_recovery_revision SET revision = revision + 1 WHERE id = 1"
            )
    finally:
        connection.close()


def delete_transaction(
    database_path: str, transaction_id: int, expected_fingerprint: str
) -> None:
    """Permanently delete a transaction and update its duplicate group."""
    delete_transactions(database_path, [(transaction_id, expected_fingerprint)])


def delete_transactions(
    database_path: str,
    expected: Sequence[Tuple[int, str]],
    expected_revision: Optional[int] = None,
) -> None:
    """Permanently delete selected transactions atomically."""
    if not expected or any(
        not isinstance(item, (list, tuple))
        or len(item) != 2
        or type(item[0]) is not int
        or not 1 <= item[0] <= 9223372036854775807
        or not isinstance(item[1], str)
        or not item[1]
        for item in expected
    ):
        raise ValueError("Select valid transactions to delete.")
    selected = dict(expected)
    if len(selected) != len(expected):
        raise ValueError("Select each transaction only once.")
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if (
                expected_revision is not None
                and expected_revision
                != connection.execute(
                    "SELECT revision FROM duplicate_recovery_revision WHERE id = 1"
                ).fetchone()["revision"]
            ):
                raise DuplicateReviewConflict(
                    "Transactions have changed or were removed. Reload the page."
                )
            groups = _duplicate_components(connection)
            affected = [
                group
                for group in groups
                if any(item["id"] in selected for item in group)
            ]
            selected_rows = {
                item["id"]: item["fingerprint"]
                for group in affected
                for item in group
                if item["id"] in selected
            }
            if selected_rows != selected:
                raise DuplicateReviewConflict(
                    "A selected transaction has changed or was removed. Reload the page."
                )
            require_open_dates(
                connection,
                [item["transaction_date"] for group in affected for item in group],
            )
            connection.executemany(
                "DELETE FROM transactions WHERE id = ?", ((item,) for item in selected)
            )
            _clear_isolated_candidates(
                connection, {item["id"] for group in affected for item in group}
            )
            connection.execute(
                "UPDATE duplicate_recovery_revision SET revision = revision + 1 WHERE id = 1"
            )
    finally:
        connection.close()


def duplicate_recovery_revision(database_path: str) -> int:
    connection = connect(database_path)
    try:
        return connection.execute(
            "SELECT revision FROM duplicate_recovery_revision WHERE id = 1"
        ).fetchone()["revision"]
    finally:
        connection.close()


def _transaction_date_bounds(year: int, month: Optional[int]) -> Tuple[str, str]:
    if month is None:
        return "{}-01-01".format(year), "{}-01-01".format(year + 1)
    if month < 1 or month > 12:
        raise ValueError("Month must be between 1 and 12.")
    lower = "{:04d}-{:02d}-01".format(year, month)
    upper_date = datetime(year + (month == 12), month % 12 + 1, 1)
    return lower, upper_date.strftime(_NORMALIZED_DATE_FORMAT)


def list_transactions(
    database_path: str, year: int, month: Optional[int] = None
) -> List[TransactionRow]:
    """Return transactions for a year, optionally narrowed to a month."""
    parameters = _transaction_date_bounds(year, month)
    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT id, transaction_date, category, priority, amount_minor,
                   description, duplicate_candidate, fingerprint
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
            row["id"],
            row["transaction_date"],
            row["category"],
            row["priority"],
            row["amount_minor"],
            row["description"],
            bool(row["duplicate_candidate"]),
            row["fingerprint"],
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


def count_imported_transactions(database_path: str, year: int) -> int:
    connection = connect(database_path)
    try:
        return connection.execute(
            """
            SELECT COUNT(*) AS count FROM transactions
            WHERE transaction_date >= ? AND transaction_date < ?
              AND source_file != 'Manual entry'
            """,
            ("{:04d}-01-01".format(year), "{:04d}-01-01".format(year + 1)),
        ).fetchone()["count"]
    finally:
        connection.close()

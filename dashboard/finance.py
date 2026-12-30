import sqlite3
import unicodedata
from datetime import date
from typing import Dict, List, NamedTuple, Optional, Sequence

from dashboard.store import (
    MonthlyBudget,
    TransactionRow,
    connect,
    list_transactions,
    require_open_period,
    require_open_period_for_year,
)


class MonthlySummary(NamedTuple):
    month: int
    income_minor: int
    mortgage_minor: int
    budget_minor: int
    spending_minor: int
    balance_minor: int
    annual_total_minor: int
    transaction_count: int
    is_forecast: bool
    # Running total if each month after the baseline saved exactly its forecast.
    forecast_total_minor: int = 0
    in_progress: bool = False


class MonthDetails(NamedTuple):
    summary: MonthlySummary
    transactions: List[TransactionRow]
    spending_by_category: Dict[str, int]
    spending_by_priority: Dict[str, int]


class YearSettings(NamedTuple):
    opening_balance_minor: int
    forecast_minor: int


class MonthlyOverrides(NamedTuple):
    month: int
    salary_one_minor: Optional[int]
    salary_two_minor: Optional[int]
    mortgage_minor: Optional[int]
    forecast_minor: Optional[int]


class SpendingMatrixRow(NamedTuple):
    category: str
    amounts_by_priority: Dict[str, int]
    total_minor: int


class SpendingMatrix(NamedTuple):
    priorities: List[str]
    rows: List[SpendingMatrixRow]
    totals_by_priority: Dict[str, int]
    total_minor: int


PRIORITY_ORDER = (
    "Essential",
    "Have to have",
    "Nice to have",
    "Shouldn't have",
)


def build_spending_matrix(
    transactions: Sequence[TransactionRow],
) -> SpendingMatrix:
    """Aggregate spending by category and priority, retaining row/column totals."""
    priorities = list(PRIORITY_ORDER)
    extra_priorities = sorted(
        {
            transaction.priority
            for transaction in transactions
            if transaction.priority not in PRIORITY_ORDER
        },
        key=str.casefold,
    )
    priorities.extend(extra_priorities)
    totals: Dict[str, Dict[str, int]] = {}

    for transaction in transactions:
        category_totals = totals.setdefault(
            transaction.category, {priority: 0 for priority in priorities}
        )
        category_totals[transaction.priority] += transaction.amount_minor

    def category_sort_key(category: str) -> str:
        normalized = category.replace("ł", "l").replace("Ł", "L")
        return (
            unicodedata.normalize("NFKD", normalized)
            .encode("ascii", "ignore")
            .decode("ascii")
            .casefold()
        )

    rows = []
    totals_by_priority = {priority: 0 for priority in priorities}
    for category in sorted(totals, key=category_sort_key):
        amounts = totals[category]
        category_total = sum(amounts.values())
        rows.append(SpendingMatrixRow(category, amounts, category_total))
        for priority, amount in amounts.items():
            totals_by_priority[priority] += amount

    return SpendingMatrix(
        priorities,
        rows,
        totals_by_priority,
        sum(totals_by_priority.values()),
    )


def _read_budget_defaults(connection: sqlite3.Connection) -> sqlite3.Row:
    return connection.execute(
        """
        SELECT salary_one_minor, salary_two_minor, mortgage_minor, forecast_minor
        FROM budget_defaults
        WHERE id = 1
        """
    ).fetchone()


def get_year_settings(database_path: str, year: int) -> YearSettings:
    connection = connect(database_path)
    try:
        settings = connection.execute(
            """
            SELECT opening_balance_minor, forecast_minor
            FROM year_settings WHERE year = ?
            """,
            (year,),
        ).fetchone()
        defaults = _read_budget_defaults(connection)
        return YearSettings(
            settings["opening_balance_minor"] if settings else 0,
            (
                settings["forecast_minor"]
                if settings and settings["forecast_minor"] is not None
                else defaults["forecast_minor"]
            ),
        )
    finally:
        connection.close()


def save_year_settings(
    database_path: str,
    year: int,
    opening_balance_minor: int,
    forecast_minor: int,
) -> None:
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            require_open_period_for_year(connection, year)
            connection.execute(
                """
                INSERT INTO year_settings (year, opening_balance_minor, forecast_minor)
                VALUES (?, ?, ?)
                ON CONFLICT(year) DO UPDATE SET
                    opening_balance_minor = excluded.opening_balance_minor,
                    forecast_minor = excluded.forecast_minor
                """,
                (year, opening_balance_minor, forecast_minor),
            )
    finally:
        connection.close()


def save_budget_defaults(
    database_path: str,
    salary_one_minor: int,
    salary_two_minor: int,
    mortgage_minor: int,
    forecast_minor: int,
) -> None:
    connection = connect(database_path)
    try:
        with connection:
            connection.execute(
                """
                UPDATE budget_defaults
                SET salary_one_minor = ?, salary_two_minor = ?,
                    mortgage_minor = ?, forecast_minor = ?
                WHERE id = 1
                """,
                (
                    salary_one_minor,
                    salary_two_minor,
                    mortgage_minor,
                    forecast_minor,
                ),
            )
    finally:
        connection.close()


def get_effective_budget(database_path: str, year: int, month: int) -> MonthlyBudget:
    if month < 1 or month > 12:
        raise ValueError("Month must be between 1 and 12.")

    connection = connect(database_path)
    try:
        defaults = _read_budget_defaults(connection)
        year_settings = connection.execute(
            "SELECT opening_balance_minor, forecast_minor FROM year_settings WHERE year = ?",
            (year,),
        ).fetchone()
        overrides = connection.execute(
            """
            SELECT salary_one_minor, salary_two_minor, mortgage_minor, forecast_minor
            FROM monthly_budgets WHERE year = ? AND month = ?
            """,
            (year, month),
        ).fetchone()

        yearly_forecast = (
            year_settings["forecast_minor"]
            if year_settings and year_settings["forecast_minor"] is not None
            else defaults["forecast_minor"]
        )
        return MonthlyBudget(
            overrides["salary_one_minor"]
            if overrides and overrides["salary_one_minor"] is not None
            else defaults["salary_one_minor"],
            overrides["salary_two_minor"]
            if overrides and overrides["salary_two_minor"] is not None
            else defaults["salary_two_minor"],
            overrides["mortgage_minor"]
            if overrides and overrides["mortgage_minor"] is not None
            else defaults["mortgage_minor"],
            overrides["forecast_minor"]
            if overrides and overrides["forecast_minor"] is not None
            else yearly_forecast,
            year_settings["opening_balance_minor"] if year_settings else 0,
        )
    finally:
        connection.close()


def save_monthly_overrides(
    database_path: str,
    year: int,
    month: int,
    salary_one_minor: Optional[int],
    salary_two_minor: Optional[int],
    mortgage_minor: Optional[int],
    forecast_minor: Optional[int],
) -> None:
    save_year_monthly_overrides(
        database_path,
        year,
        [
            MonthlyOverrides(
                month,
                salary_one_minor,
                salary_two_minor,
                mortgage_minor,
                forecast_minor,
            )
        ],
    )


def save_year_monthly_overrides(
    database_path: str, year: int, overrides: Sequence[MonthlyOverrides]
) -> None:
    if any(item.month < 1 or item.month > 12 for item in overrides):
        raise ValueError("Month must be between 1 and 12.")
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for item in overrides:
                require_open_period(connection, year, item.month)
            connection.executemany(
                """
                INSERT INTO monthly_budgets (
                    year, month, salary_one_minor, salary_two_minor,
                    mortgage_minor, forecast_minor
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(year, month) DO UPDATE SET
                    salary_one_minor = excluded.salary_one_minor,
                    salary_two_minor = excluded.salary_two_minor,
                    mortgage_minor = excluded.mortgage_minor,
                    forecast_minor = excluded.forecast_minor
                """,
                [(year,) + tuple(item) for item in overrides],
            )
    finally:
        connection.close()


def save_monthly_income_overrides(
    database_path: str,
    year: int,
    month: int,
    salary_one_minor: Optional[int],
    salary_two_minor: Optional[int],
    mortgage_minor: Optional[int],
) -> None:
    if month < 1 or month > 12:
        raise ValueError("Month must be between 1 and 12.")
    connection = connect(database_path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            require_open_period(connection, year, month)
            connection.execute(
                """
                INSERT INTO monthly_budgets (
                    year, month, salary_one_minor, salary_two_minor, mortgage_minor
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(year, month) DO UPDATE SET
                    salary_one_minor = excluded.salary_one_minor,
                    salary_two_minor = excluded.salary_two_minor,
                    mortgage_minor = excluded.mortgage_minor
                """,
                (year, month, salary_one_minor, salary_two_minor, mortgage_minor),
            )
    finally:
        connection.close()


def _aggregate(
    transactions: Sequence[TransactionRow], attribute: str
) -> Dict[str, int]:
    totals: Dict[str, int] = {}
    for transaction in transactions:
        key = getattr(transaction, attribute)
        totals[key] = totals.get(key, 0) + transaction.amount_minor
    return totals


def calculate_month(
    month: int,
    budget: MonthlyBudget,
    transactions: Sequence[TransactionRow],
    annual_total_minor: int,
    is_forecast: bool,
) -> MonthDetails:
    income = budget.salary_one_minor + budget.salary_two_minor
    monthly_budget = income - budget.mortgage_minor
    # The forecast is expected savings, so forecast spending is what is left over.
    spending = (
        monthly_budget - budget.forecast_minor
        if is_forecast
        else sum(transaction.amount_minor for transaction in transactions)
    )
    summary = MonthlySummary(
        month,
        income,
        budget.mortgage_minor,
        monthly_budget,
        spending,
        monthly_budget - spending,
        annual_total_minor,
        len(transactions),
        is_forecast,
    )
    return MonthDetails(
        summary,
        list(transactions),
        _aggregate(transactions, "category"),
        _aggregate(transactions, "priority"),
    )


def calculate_year(
    database_path: str,
    year: int,
    today: Optional[date] = None,
) -> List[MonthDetails]:
    """Calculate month balances and the running annual total.

    The current month uses actual transactions and is marked as in progress;
    later months are forecast. The forecast total is the plan: the opening amount
    plus each month's savings forecast, ignoring transactions.
    """
    today = today or date.today()
    annual_total = get_year_settings(database_path, year).opening_balance_minor
    forecast_total = annual_total
    summaries = []

    for month in range(1, 13):
        budget = get_effective_budget(database_path, year, month)
        transactions = list_transactions(database_path, year, month)
        details = calculate_month(
            month,
            budget,
            transactions,
            0,
            is_forecast=(year, month) > (today.year, today.month),
        )
        annual_total += details.summary.balance_minor
        forecast_total += budget.forecast_minor
        summary = details.summary._replace(
            annual_total_minor=annual_total,
            forecast_total_minor=forecast_total,
            in_progress=(year, month) == (today.year, today.month),
        )
        summaries.append(details._replace(summary=summary))

    return summaries

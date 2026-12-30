import os
import re
import secrets
from datetime import date, datetime
from decimal import InvalidOperation
from itertools import zip_longest
from typing import Dict, List, Optional, Union

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.datastructures import MultiDict

from dashboard.finance import (
    MonthlyOverrides,
    build_spending_matrix,
    calculate_year,
    get_effective_budget,
    get_year_settings,
    save_budget_defaults,
    save_monthly_income_overrides,
    save_monthly_overrides,
    save_year_monthly_overrides,
    save_year_settings,
)
from dashboard.importer import OriginalImportError, import_original_files
from dashboard.store import (
    DuplicateReviewConflict,
    add_manual_transactions,
    clear_imported_data,
    completed_periods,
    completed_period_years,
    count_imported_transactions,
    delete_transaction,
    delete_transactions,
    duplicate_recovery_revision,
    list_duplicate_groups,
    list_pending_ambiguous,
    list_removed_duplicates,
    list_transaction_years,
    list_review_categories,
    list_review_priorities,
    list_transactions,
    parse_amount,
    resolve_ambiguous,
    resolve_ambiguous_bulk,
    resolve_duplicate_candidate,
    resolve_duplicate_group,
    resolve_removed_duplicates,
    set_period_complete,
    update_transaction,
)

MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
CHART_COLORS = (
    "#4778df",
    "#e94b3c",
    "#f3bd32",
    "#2e9c57",
    "#ff6d2d",
    "#53b5c3",
    "#b79bda",
    "#e27d9a",
    "#f19a38",
    "#6fbf91",
    "#40a6a6",
    "#91a9d8",
    "#bb7b42",
)
SALARY_LABELS = ("Dorotka", "Szymon")
MORTGAGE_LABEL = "Mortgage"
TRANSACTION_QUERY_FIELDS = (
    "filter_description",
    "amount_min",
    "amount_max",
    "date_from",
    "date_to",
    "sort_by",
    "sort_order",
)
TRANSACTION_MULTI_QUERY_FIELDS = ("filter_category", "filter_priority")


def _format_minor(value: int) -> str:
    sign = "-" if value < 0 else ""
    whole, fraction = divmod(abs(value), 100)
    whole_text = "{:,}".format(whole).replace(",", " ")
    return "{}{},{:02d} zł".format(sign, whole_text, fraction)


def _round_step(desired_step: int) -> int:
    magnitude = 10 ** (len(str(desired_step)) - 1)
    return next(
        step
        for step in (
            magnitude,
            2 * magnitude,
            5 * magnitude // 2,
            5 * magnitude,
            10 * magnitude,
        )
        if step >= desired_step
    )


def _chart_ticks(maximum: int) -> list:
    """Round y-axis values from zero up to the tallest bar of a 150px plot."""
    step = _round_step(max(100, -(-maximum // 4)))
    return [
        {
            "label": _format_minor(value).replace(",00 ", " "),
            "offset": value * 150 / maximum if maximum else 0,
        }
        for value in range(0, maximum + 1, step)
    ]


def _format_input(value: int) -> str:
    sign = "-" if value < 0 else ""
    whole, fraction = divmod(abs(value), 100)
    return "{}{}.{:02d}".format(sign, whole, fraction)


def _parse_required_amount(form: Dict[str, str], field: str, label: str) -> int:
    value = form.get(field, "").strip()
    if not value:
        raise ValueError("{} is required.".format(label))
    amount = parse_amount(value)
    if amount < 0:
        raise ValueError("{} cannot be negative.".format(label))
    return amount


def _parse_optional_amount(form: Dict[str, str], field: str) -> Optional[int]:
    value = form.get(field, "").strip()
    if not value:
        return None
    try:
        amount = parse_amount(value)
    except (InvalidOperation, OverflowError) as error:
        raise ValueError("Monthly override amount is too large.") from error
    if amount < 0:
        raise ValueError("Monthly overrides cannot be negative.")
    if amount > 9223372036854775807:
        raise ValueError("Monthly override amount is too large.")
    return amount


def _parse_year(value: str) -> int:
    try:
        year = int(value)
    except ValueError as error:
        raise ValueError("Enter a valid year.") from error
    if year < 1900 or year > 9998:
        raise ValueError("Year must be between 1900 and 9998.")
    return year


def _parse_month(value: str) -> int:
    try:
        month = int(value)
    except ValueError as error:
        raise ValueError("Enter a valid month.") from error
    if month < 1 or month > 12:
        raise ValueError("Month must be between 1 and 12.")
    return month


def _parse_page_number(value: str, label: str) -> int:
    try:
        page = int(value)
    except ValueError as error:
        raise ValueError("Enter a valid {}.".format(label)) from error
    if page < 1:
        raise ValueError("{} must be at least 1.".format(label.capitalize()))
    return page


def _parse_filter_date(value: str) -> date:
    try:
        result = datetime.strptime(value, "%d.%m.%Y").date()
    except ValueError as error:
        raise ValueError(
            "Enter valid transaction filter dates in dd.mm.yyyy format."
        ) from error
    if "{:02d}.{:02d}.{:04d}".format(result.day, result.month, result.year) != value:
        raise ValueError("Enter valid transaction filter dates in dd.mm.yyyy format.")
    return result


def _format_difference(value: int) -> str:
    return ("+" if value > 0 else "") + _format_minor(value)


def _polyline(points: list) -> str:
    return " ".join("{:.1f},{:.1f}".format(point["x"], point["y"]) for point in points)


def _savings_chart(
    year_details: list, compare: bool, selected_month: Optional[int] = None
) -> dict:
    """Lay out cumulative savings, optionally against the plan."""
    values = [details.summary.annual_total_minor for details in year_details]
    if compare:
        values += [details.summary.forecast_total_minor for details in year_details]
    minimum_value = min(values)
    maximum_value = max(values)
    value_range = maximum_value - minimum_value
    if not value_range:
        padding = max(1, abs(minimum_value) // 100)
        minimum_value -= padding
        maximum_value += padding
        value_range = maximum_value - minimum_value
    tick_step = _round_step((value_range + 1) // 2)
    minimum_tick = minimum_value // tick_step * tick_step
    maximum_tick = -(-maximum_value // tick_step) * tick_step
    padding = max(1, tick_step // 20)
    minimum_balance = minimum_tick - padding
    maximum_balance = maximum_tick + padding
    plot_top = 18
    plot_bottom = 188
    plot_left = max(
        70,
        7 * max(len(_format_minor(value)) for value in (minimum_tick, maximum_tick))
        + 10,
    )
    plot_right = 884
    band_width = (plot_right - plot_left) / (len(year_details) - 1)

    def y_position(value: int) -> float:
        return plot_top + (maximum_balance - value) * (plot_bottom - plot_top) / (
            maximum_balance - minimum_balance
        )

    points = []
    forecast_total_points = []
    for index, details in enumerate(year_details):
        summary = details.summary
        month = MONTH_NAMES[index][:3]
        x = plot_left + (plot_right - plot_left) * index / (len(year_details) - 1)
        balance = summary.annual_total_minor
        if compare:
            lines = [
                MONTH_NAMES[index],
                "{}: {}".format(
                    "Projected" if summary.is_forecast else "Actual",
                    _format_minor(balance),
                ),
                "Plan: {}".format(_format_minor(summary.forecast_total_minor)),
            ]
            if not summary.is_forecast:
                lines.append(
                    "Difference: {}".format(
                        _format_difference(balance - summary.forecast_total_minor)
                    )
                )
            label = "\n".join(lines)
            forecast_total_points.append(
                {
                    "x": x,
                    "y": y_position(summary.forecast_total_minor),
                    "label": label,
                }
            )
        else:
            label = "{}\n{}: {}".format(
                MONTH_NAMES[index],
                "Forecast" if summary.is_forecast else "Savings",
                _format_minor(balance),
            )
        points.append(
            {
                "month": month,
                "label": label,
                "x": x,
                "y": y_position(balance),
                "forecast": summary.is_forecast,
                "selected": summary.month == selected_month,
            }
        )

    actual_points = [point for point in points if not point["forecast"]]
    forecast_points = [point for point in points if point["forecast"]]
    if actual_points and forecast_points:
        forecast_points.insert(0, actual_points[-1])
    return {
        "compare": compare,
        "plot_left": plot_left,
        "band_width": band_width,
        "view_width": 900 + band_width / 2,
        "scale_ticks": [
            {"value": value, "y": y_position(value)}
            for value in range(maximum_tick, minimum_tick - 1, -tick_step)
        ],
        "zero_y": (y_position(0) if minimum_balance <= 0 <= maximum_balance else None),
        "points": points,
        "actual_line": _polyline(actual_points),
        "forecast_line": _polyline(forecast_points),
        "forecast_total_points": forecast_total_points,
        "forecast_total_line": _polyline(forecast_total_points),
    }


def create_app(database_path: Optional[str] = None) -> Flask:
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    app.config["DATABASE_PATH"] = database_path or os.path.abspath(
        "bank_dashboard.sqlite3"
    )
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
    app.jinja_env.globals["format_minor"] = _format_minor
    app.jinja_env.globals["format_difference"] = _format_difference
    app.jinja_env.globals["format_input"] = _format_input
    app.jinja_env.globals["month_names"] = MONTH_NAMES
    app.jinja_env.globals["chart_colors"] = CHART_COLORS

    @app.get("/")
    def index():
        available_years = sorted(
            set(list_transaction_years(app.config["DATABASE_PATH"]))
            | completed_period_years(app.config["DATABASE_PATH"])
            | {date.today().year, 2026}
        )
        requested_year = request.args.get("year")
        try:
            year = (
                _parse_year(requested_year)
                if requested_year
                else (max(available_years) if available_years else date.today().year)
            )
        except ValueError:
            abort(400, description="Choose a valid year.")
        if year not in available_years:
            available_years.append(year)
            available_years.sort()

        requested_month = request.args.get("month")
        try:
            month = _parse_month(requested_month) if requested_month else None
        except ValueError:
            abort(400, description="Choose a month between 1 and 12.")

        try:
            page = _parse_page_number(request.args.get("page", "1"), "page")
            page_size = int(request.args.get("per_page", "25"))
        except ValueError:
            abort(400, description="Choose a valid transaction page and page size.")
        if page_size not in (25, 50, 100, 250):
            abort(400, description="Choose 25, 50, 100, or 250 transactions per page.")

        database_path = app.config["DATABASE_PATH"]
        completed = completed_periods(database_path, year)
        # Capture the revision before reading transactions so concurrent deletions
        # invalidate the selection rather than allowing a reused ID.
        transaction_revision = duplicate_recovery_revision(database_path)
        year_details = calculate_year(database_path, year)
        year_transactions = list_transactions(database_path, year)
        pending_ambiguous = list_pending_ambiguous(database_path)
        month_details = year_details[month - 1] if month else None

        if month_details:
            transactions = month_details.transactions
            selected_spending = month_details.summary.spending_minor
            selected_forecast = month_details.summary.is_forecast
            selected_balance = month_details.summary.balance_minor
            selected_budget = get_effective_budget(database_path, year, month)
            selected_title = MONTH_NAMES[month - 1]
        else:
            transactions = year_transactions
            selected_spending = sum(
                details.summary.spending_minor for details in year_details
            )
            selected_forecast = any(
                details.summary.is_forecast for details in year_details
            )
            selected_balance = year_details[-1].summary.annual_total_minor
            selected_budget = None
            selected_title = "Full year"

        transaction_filters = {
            field: (
                request.args.get(field, "")
                if field in ("amount_min", "amount_max")
                else request.args.get(field, "").strip()
            )
            for field in TRANSACTION_QUERY_FIELDS
        }
        selected_categories = list(
            dict.fromkeys(
                value.strip()
                for value in request.args.getlist("filter_category")
                if value.strip()
            )
        )
        selected_priorities = list(
            dict.fromkeys(
                value.strip()
                for value in request.args.getlist("filter_priority")
                if value.strip()
            )
        )
        transaction_filters["sort_by"] = transaction_filters["sort_by"] or "date"
        transaction_filters["sort_order"] = transaction_filters["sort_order"] or "asc"
        if transaction_filters["sort_by"] not in (
            "date",
            "amount",
        ) or transaction_filters["sort_order"] not in ("asc", "desc"):
            abort(400, description="Choose a valid transaction sort order.")
        for field in ("amount_min", "amount_max"):
            value = transaction_filters[field]
            if value and not re.fullmatch(r"-?[0-9]+(?:[.,][0-9]{1,2})?", value):
                abort(
                    400,
                    description="Enter valid minimum and maximum amounts with at most two decimal places.",
                )
            transaction_filters[field] = value.replace(".", ",")
        try:
            amount_min = (
                parse_amount(transaction_filters["amount_min"])
                if transaction_filters["amount_min"]
                else None
            )
            amount_max = (
                parse_amount(transaction_filters["amount_max"])
                if transaction_filters["amount_max"]
                else None
            )
        except (ValueError, InvalidOperation):
            abort(400, description="Enter valid minimum and maximum amounts.")
        if (
            amount_min is not None
            and amount_max is not None
            and amount_min > amount_max
        ):
            abort(400, description="Minimum amount cannot exceed maximum amount.")
        try:
            date_from = (
                _parse_filter_date(transaction_filters["date_from"])
                if transaction_filters["date_from"]
                else None
            )
            date_to = (
                _parse_filter_date(transaction_filters["date_to"])
                if transaction_filters["date_to"]
                else None
            )
        except ValueError as error:
            abort(400, description=str(error))
        if date_from is not None and date_to is not None and date_from > date_to:
            abort(400, description="Start date cannot be after end date.")

        lower_date = date_from.isoformat() if date_from else ""
        upper_date = date_to.isoformat() if date_to else ""
        filtered_transactions = [
            item
            for item in transactions
            if (
                (not selected_categories or item.category in selected_categories)
                and (not selected_priorities or item.priority in selected_priorities)
                and transaction_filters["filter_description"].casefold()
                in item.description.casefold()
                and (amount_min is None or item.amount_minor >= amount_min)
                and (amount_max is None or item.amount_minor <= amount_max)
                and (not lower_date or item.transaction_date >= lower_date)
                and (not upper_date or item.transaction_date <= upper_date)
            )
        ]
        if transaction_filters["sort_by"] == "amount":
            filtered_transactions.sort(
                key=lambda item: (item.amount_minor, item.id),
                reverse=transaction_filters["sort_order"] == "desc",
            )
        else:
            filtered_transactions.sort(
                key=lambda item: (item.transaction_date, item.id),
                reverse=transaction_filters["sort_order"] == "desc",
            )
        transaction_query: Dict[str, Union[str, List[str]]] = {
            field: value for field, value in transaction_filters.items() if value
        }
        if selected_categories:
            transaction_query["filter_category"] = selected_categories
        if selected_priorities:
            transaction_query["filter_priority"] = selected_priorities
        transaction_count = len(transactions)
        filtered_transaction_count = len(filtered_transactions)
        transaction_page_count = max(
            1, (filtered_transaction_count + page_size - 1) // page_size
        )
        page = min(page, transaction_page_count)
        transaction_start = (page - 1) * page_size
        transaction_end = min(transaction_start + page_size, filtered_transaction_count)
        display_transactions = filtered_transactions[transaction_start:transaction_end]
        transaction_default_date = "{:04d}-{:02d}-01".format(year, month or 1)

        connection_defaults = _get_shared_defaults(database_path)
        year_settings = get_year_settings(database_path, year)
        year_overrides = _get_year_month_overrides(database_path, year)
        override_values = year_overrides[month] if month else None
        spending_matrix = build_spending_matrix(transactions)
        chart_categories = list_review_categories(database_path)
        matrix_rows = {row.category: row for row in spending_matrix.rows}
        transaction_categories = {item.category for item in transactions}
        chart_category_data = [
            {
                "category": category,
                "color": CHART_COLORS[index % len(CHART_COLORS)],
                "empty": category not in transaction_categories,
                "amounts_by_priority": (
                    matrix_rows[category].amounts_by_priority
                    if category in matrix_rows
                    else {priority: 0 for priority in spending_matrix.priorities}
                ),
                "total_minor": (
                    matrix_rows[category].total_minor if category in matrix_rows else 0
                ),
            }
            for index, category in enumerate(chart_categories)
        ]
        category_colors = {
            category["category"]: category["color"] for category in chart_category_data
        }
        spending_table_rows = (
            chart_category_data
            if month
            else [
                {
                    "category": row.category,
                    "color": category_colors[row.category],
                    "empty": False,
                    "amounts_by_priority": row.amounts_by_priority,
                    "total_minor": row.total_minor,
                }
                for row in spending_matrix.rows
            ]
        )
        priority_chart_data = []
        for priority in spending_matrix.priorities:
            positive_segments = []
            negative_segments = []
            for category in chart_category_data:
                row = matrix_rows.get(category["category"])
                amount = row.amounts_by_priority[priority] if row else 0
                if amount > 0:
                    positive_segments.append(
                        {
                            "category": category["category"],
                            "amount": amount,
                            "color": category["color"],
                        }
                    )
                elif amount < 0:
                    negative_segments.append(
                        {
                            "category": category["category"],
                            "amount": amount,
                            "color": category["color"],
                        }
                    )
            priority_chart_data.append(
                {
                    "priority": priority,
                    "total": spending_matrix.totals_by_priority[priority],
                    "positive_segments": positive_segments,
                    "negative_segments": negative_segments,
                    "positive_total": sum(
                        segment["amount"] for segment in positive_segments
                    ),
                    "negative_total": sum(
                        -segment["amount"] for segment in negative_segments
                    ),
                }
            )
        maximum_negative = max(
            (group["negative_total"] for group in priority_chart_data), default=0
        )
        maximum_positive = max(
            (group["positive_total"] for group in priority_chart_data), default=0
        )
        maximum_chart_range = maximum_negative + maximum_positive
        chart_zero_position = (
            round(maximum_negative * 100 / maximum_chart_range, 2)
            if maximum_chart_range
            else 0
        )
        spending_chart = []
        for group in priority_chart_data:
            positive_total = group["positive_total"]
            negative_total = group["negative_total"]
            for segment in group["positive_segments"]:
                segment["width"] = round(segment["amount"] * 100 / positive_total, 2)
            for segment in group["negative_segments"]:
                segment["width"] = round(-segment["amount"] * 100 / negative_total, 2)
            spending_chart.append(
                {
                    "priority": group["priority"],
                    "total": group["total"],
                    "positive_width": (
                        round(positive_total * 100 / maximum_chart_range, 2)
                        if maximum_chart_range
                        else 0
                    ),
                    "negative_width": (
                        round(negative_total * 100 / maximum_chart_range, 2)
                        if maximum_chart_range
                        else 0
                    ),
                    "positive_segments": group["positive_segments"],
                    "negative_segments": group["negative_segments"],
                }
            )
        has_negative_chart_values = any(
            group["negative_total"] > 0 for group in priority_chart_data
        )

        savings_charts = [
            _savings_chart(year_details, compare, selected_month=month)
            for compare in (False, True)
        ]
        can_compare_savings = any(
            details.summary.annual_total_minor != details.summary.forecast_total_minor
            for details in year_details
        )
        savings_standing = None
        if month_details:
            gap = (
                month_details.summary.annual_total_minor
                - month_details.summary.forecast_total_minor
            )
            savings_standing = "{}: {}{}".format(
                selected_title,
                "projected " if month_details.summary.is_forecast else "",
                (
                    "{} {} plan".format(
                        _format_minor(abs(gap)), "ahead of" if gap > 0 else "behind"
                    )
                    if gap
                    else "on plan"
                ),
            )

        if selected_budget:
            summary_salary_one = selected_budget.salary_one_minor
            summary_salary_two = selected_budget.salary_two_minor
            summary_mortgage = selected_budget.mortgage_minor
        else:
            summary_salary_one = connection_defaults["salary_one_minor"]
            summary_salary_two = connection_defaults["salary_two_minor"]
            summary_mortgage = connection_defaults["mortgage_minor"]
        summary_budget = summary_salary_one + summary_salary_two - summary_mortgage

        chart_maximum = max(
            [0]
            + [details.summary.spending_minor for details in year_details]
            + [
                sum(max(0, amount) for amount in details.spending_by_priority.values())
                for details in year_details
            ]
        )
        chart_ticks = _chart_ticks(chart_maximum)
        chart_priority_colors = ("#2f9466", "#4385bc", "#d4a72c", "#b7463c")
        chart_priority_legend = [
            {
                "name": priority,
                "color": chart_priority_colors[index % len(chart_priority_colors)],
            }
            for index, priority in enumerate(spending_matrix.priorities)
        ]
        chart = [
            {
                "month": MONTH_NAMES[details.summary.month - 1][:3],
                "value": details.summary.spending_minor,
                "height": (
                    max(2, details.summary.spending_minor * 150 // chart_maximum)
                    if chart_maximum > 0
                    else 2
                ),
                "positive_height": (
                    max(
                        2,
                        sum(
                            max(0, amount)
                            for amount in details.spending_by_priority.values()
                        )
                        * 150
                        // chart_maximum,
                    )
                    if chart_maximum > 0
                    else 2
                ),
                "forecast": details.summary.is_forecast,
                "priorities": [
                    {
                        "name": priority,
                        "amount": details.spending_by_priority.get(priority, 0),
                        "height": (
                            max(
                                2,
                                details.spending_by_priority[priority]
                                * 150
                                // chart_maximum,
                            )
                            if chart_maximum > 0
                            and details.spending_by_priority.get(priority, 0) > 0
                            else 0
                        ),
                        "color": chart_priority_legend[index]["color"],
                    }
                    for index, priority in enumerate(spending_matrix.priorities)
                ],
            }
            for details in year_details
        ]
        return render_template(
            "dashboard.html",
            year=year,
            month=month,
            completed=completed,
            period_locked=0 in completed or (month is not None and month in completed),
            available_years=available_years,
            pending_ambiguous=pending_ambiguous,
            review_categories=list_review_categories(database_path),
            review_priorities=list_review_priorities(),
            spending_matrix=spending_matrix,
            spending_table_rows=spending_table_rows,
            spending_chart=spending_chart,
            has_negative_chart_values=has_negative_chart_values,
            chart_ticks=chart_ticks,
            chart_zero_position=chart_zero_position,
            chart_categories=chart_category_data,
            savings_charts=savings_charts,
            can_compare_savings=can_compare_savings,
            savings_standing=savings_standing,
            summary_salary_one=summary_salary_one,
            summary_salary_two=summary_salary_two,
            summary_mortgage=summary_mortgage,
            summary_budget=summary_budget,
            salary_labels=SALARY_LABELS,
            mortgage_label=MORTGAGE_LABEL,
            year_details=year_details,
            transaction_count=transaction_count,
            filtered_transaction_count=filtered_transaction_count,
            transaction_filters=transaction_filters,
            transaction_query=transaction_query,
            clear_sort_url=url_for(
                "index",
                year=year,
                month=month,
                per_page=page_size,
                page=1,
                **{
                    field: value
                    for field, value in transaction_query.items()
                    if field not in ("sort_by", "sort_order")
                },
            ),
            selected_categories=selected_categories,
            selected_priorities=selected_priorities,
            transaction_filters_active=bool(selected_categories or selected_priorities)
            or any(
                transaction_filters[field]
                for field in TRANSACTION_QUERY_FIELDS
                if field not in ("sort_by", "sort_order")
            ),
            transaction_sort_active=(
                transaction_filters["sort_by"] != "date"
                or transaction_filters["sort_order"] != "asc"
            ),
            transaction_categories=sorted(
                {item.category for item in transactions}, key=str.casefold
            ),
            transaction_priorities=sorted(
                {item.priority for item in transactions}, key=str.casefold
            ),
            transactions=display_transactions,
            transaction_selection_snapshot={
                "revision": str(transaction_revision),
                "transactions": [
                    [str(item.id), item.fingerprint] for item in filtered_transactions
                ],
            },
            transaction_page=page,
            transaction_page_count=transaction_page_count,
            transaction_page_size=page_size,
            transaction_page_sizes=(25, 50, 100, 250),
            transaction_start=transaction_start,
            transaction_end=transaction_end,
            transaction_default_date=transaction_default_date,
            duplicate_groups=list_duplicate_groups(database_path, year, month),
            removed_duplicate_groups=list_removed_duplicates(database_path),
            imported_transaction_count=count_imported_transactions(database_path, year),
            year_income=sum(
                details.summary.budget_minor + details.summary.mortgage_minor
                for details in year_details
            ),
            duplicate_candidate_count=sum(
                transaction.duplicate_candidate for transaction in transactions
            ),
            year_spending=selected_spending,
            year_balance=selected_balance,
            chart_priority_legend=chart_priority_legend,
            is_forecast=selected_forecast,
            selected_budget=selected_budget,
            selected_title=selected_title,
            chart=chart,
            defaults=connection_defaults,
            year_settings=year_settings,
            overrides=override_values,
            year_overrides=year_overrides,
        )

    @app.post("/period/complete")
    def update_period_completion():
        try:
            year = _parse_year(request.form.get("year", ""))
            month_value = request.form.get("month", "").strip()
            month = _parse_month(month_value) if month_value else None
            action = request.form.get("action", "")
            if action not in ("complete", "reopen"):
                raise ValueError("Choose whether to complete or reopen this period.")
            if action == "reopen" and request.form.get("confirm") != "yes":
                raise ValueError("Confirm that you want to reopen this period.")
            set_period_complete(
                app.config["DATABASE_PATH"], year, month, action == "complete"
            )
            flash(
                "Period marked complete."
                if action == "complete"
                else "Period reopened.",
                "success",
            )
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/import")
    def import_original_csv():
        uploaded_files = [
            item for item in request.files.getlist("files") if item and item.filename
        ]
        if not uploaded_files:
            flash("Choose at least one original bank CSV export.", "error")
            return redirect(url_for("index"))
        try:
            source_files = [
                (item.filename, item.stream.read()) for item in uploaded_files
            ]
            result = import_original_files(app.config["DATABASE_PATH"], source_files)
        except (OriginalImportError, ValueError) as error:
            flash(str(error), "error")
            return redirect(url_for("index"))

        flash(
            "Processed {} original file(s): imported {} transaction(s), queued "
            "{} ambiguous row(s), excluded {} ignored row(s), and flagged {} "
            "possible duplicate(s).".format(
                len(source_files),
                result.imported_count,
                result.pending_ambiguous_count,
                result.ignored_count,
                result.duplicate_candidate_count,
            ),
            "success",
        )
        return redirect(url_for("index"))

    @app.post("/data/clear")
    def clear_data():
        if request.form.get("confirm") != "yes":
            flash(
                "Check the confirmation box before clearing imported data.",
                "error",
            )
            return redirect(url_for("index"))

        try:
            result = clear_imported_data(app.config["DATABASE_PATH"])
        except ValueError as error:
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))
        flash(
            "Cleared {} transaction(s), including manual entries, and {} ambiguous review row(s). "
            "Budget settings were kept. Recoverable duplicate removals were kept.".format(
                result.transaction_count, result.ambiguous_count
            ),
            "success",
        )
        return redirect(url_for("index"))

    @app.post("/transactions/add")
    def add_transaction():
        is_async = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        rows = list(
            zip_longest(
                *(
                    request.form.getlist(name)
                    for name in (
                        "transaction_date",
                        "category",
                        "priority",
                        "amount",
                        "description",
                    )
                ),
                fillvalue="",
            )
        ) or [("",) * 5]
        try:
            entries = []
            dates = []
            for number, row in enumerate(rows, 1):
                date_value, category, priority, amount_value, description = row
                date_value = date_value.strip()
                amount_value = amount_value.strip()
                try:
                    try:
                        parsed_date = datetime.strptime(date_value, "%Y-%m-%d")
                    except ValueError as error:
                        raise ValueError("Enter a valid transaction date.") from error
                    if parsed_date.strftime("%Y-%m-%d") != date_value:
                        raise ValueError("Enter a valid transaction date.")
                    if not amount_value:
                        raise ValueError("Amount is required.")
                    amount_minor = parse_amount(amount_value)
                except ValueError as error:
                    if len(rows) == 1:
                        raise
                    raise ValueError("Row {}: {}".format(number, error)) from error
                dates.append(parsed_date)
                entries.append(
                    (date_value, category, priority, amount_minor, description)
                )
            add_manual_transactions(app.config["DATABASE_PATH"], entries)
        except ValueError as error:
            if is_async:
                return jsonify(error=str(error)), 400
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))

        message = (
            "Transaction added."
            if len(entries) == 1
            else "{} transactions added.".format(len(entries))
        )
        if is_async:
            return jsonify(message=message)
        flash(message, "success")
        years = {date.year for date in dates}
        if len(years) > 1:
            return redirect(_dashboard_url(request.form))
        months = {date.month for date in dates}
        return redirect(
            url_for(
                "index",
                year=years.pop(),
                month=months.pop() if len(months) == 1 else None,
            )
        )

    @app.post("/transactions/<int:transaction_id>/edit")
    def edit_transaction(transaction_id: int):
        is_async = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        try:
            amount = request.form.get("amount", "").strip()
            if not re.fullmatch(r"-?[0-9]+(?:[.,][0-9]{1,2})?", amount):
                raise ValueError("Enter an amount with at most two decimal places.")
            if len(amount) > 21:
                raise ValueError("Amount is too large.")
            update_transaction(
                app.config["DATABASE_PATH"],
                transaction_id,
                request.form.get("fingerprint", ""),
                request.form.get("transaction_date", "").strip(),
                request.form.get("category", ""),
                request.form.get("priority", ""),
                parse_amount(amount),
                request.form.get("description", ""),
            )
        except ValueError as error:
            if is_async:
                return jsonify(error=str(error)), (
                    409 if isinstance(error, DuplicateReviewConflict) else 400
                )
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))
        if is_async:
            return jsonify(status="saved")
        flash("Transaction updated.", "success")
        return redirect(_dashboard_url(request.form))

    @app.post("/transactions/<int:transaction_id>/delete")
    def remove_transaction(transaction_id: int):
        is_async = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        try:
            if request.form.get("confirm") != "yes":
                raise ValueError("Confirm permanent deletion before deleting.")
            delete_transaction(
                app.config["DATABASE_PATH"],
                transaction_id,
                request.form.get("fingerprint", ""),
            )
        except ValueError as error:
            if is_async:
                return jsonify(error=str(error)), (
                    409 if isinstance(error, DuplicateReviewConflict) else 400
                )
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))
        if is_async:
            return jsonify(status="deleted")
        flash("Transaction permanently deleted.", "success")
        return redirect(_dashboard_url(request.form))

    @app.post("/transactions/delete-bulk")
    def remove_transactions_bulk():
        payload = request.get_json(silent=True)
        try:
            if not isinstance(payload, dict) or payload.get("confirm") is not True:
                raise ValueError("Confirm permanent deletion before deleting.")
            selected = payload.get("transactions")
            revision = payload.get("revision")
            if not isinstance(revision, str) or not re.fullmatch(
                r"[0-9]{1,19}", revision
            ):
                raise ValueError("Invalid transaction selection revision.")
            if not isinstance(selected, list) or any(
                not isinstance(item, list)
                or len(item) != 2
                or not isinstance(item[0], str)
                or not re.fullmatch(r"[1-9][0-9]{0,18}", item[0])
                or not isinstance(item[1], str)
                for item in selected
            ):
                raise ValueError("Select valid transactions to delete.")
            delete_transactions(
                app.config["DATABASE_PATH"],
                [(int(item[0]), item[1]) for item in selected],
                int(revision),
            )
        except ValueError as error:
            return jsonify(error="No transactions deleted. {}".format(error)), (
                409 if isinstance(error, DuplicateReviewConflict) else 400
            )
        return jsonify(deleted=len(selected))

    @app.post("/ambiguous/bulk")
    def review_ambiguous_bulk():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Provide a bulk ambiguous-transaction decision."), 400

        action = payload.get("action")
        selections = payload.get("decisions")
        if action not in ("classify", "ignore"):
            return (
                jsonify(error="Choose whether to accept or ignore the selected rows."),
                400,
            )
        if not isinstance(selections, list) or not selections:
            return jsonify(error="Select at least one ambiguous transaction."), 400

        decisions = []
        for selection in selections:
            if not isinstance(selection, dict):
                return jsonify(error="Invalid ambiguous-transaction selection."), 400
            ambiguous_id = selection.get("id")
            if not isinstance(ambiguous_id, str) or not ambiguous_id:
                return jsonify(error="Invalid ambiguous-transaction selection."), 400

            category = selection.get("category")
            transaction_priority = selection.get("priority")
            if action == "classify" and (
                not isinstance(category, str)
                or not category
                or not isinstance(transaction_priority, str)
                or not transaction_priority
            ):
                return (
                    jsonify(
                        error="Choose a category and priority for each accepted row."
                    ),
                    400,
                )
            decisions.append((ambiguous_id, action, category, transaction_priority))

        try:
            resolved_ids = resolve_ambiguous_bulk(
                app.config["DATABASE_PATH"], decisions
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(status=action, resolved_ids=resolved_ids)

    @app.post("/ambiguous/<ambiguous_id>")
    def review_ambiguous(ambiguous_id: str):
        action = request.form.get("action", "")
        is_async_review = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        is_async_ignore = action == "ignore" and is_async_review
        try:
            resolved = resolve_ambiguous(
                app.config["DATABASE_PATH"],
                ambiguous_id,
                action,
                request.form.get("category"),
                request.form.get("priority"),
            )
            if not resolved:
                if is_async_ignore:
                    return (
                        jsonify(
                            error="This ambiguous transaction was already reviewed."
                        ),
                        409,
                    )
                flash("This ambiguous transaction was already reviewed.", "error")
            elif action == "ignore":
                if is_async_ignore:
                    return jsonify(status="ignored")
                flash("Ambiguous transaction marked ignored.", "success")
            elif not is_async_review:
                flash("Ambiguous transaction classified and added.", "success")
        except ValueError as error:
            if is_async_ignore:
                return jsonify(error=str(error)), 400
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/transactions/<int:transaction_id>/duplicate")
    def review_duplicate(transaction_id: int):
        action = request.form.get("action", "")
        is_async_review = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        if action == "remove" and request.form.get("remove_confirmed") != "yes":
            message = "Confirm removal before deleting this transaction."
            if is_async_review:
                return jsonify(error=message), 400
            flash(message, "error")
            return redirect(_dashboard_url(request.form))

        try:
            resolved = resolve_duplicate_candidate(
                app.config["DATABASE_PATH"], transaction_id, action
            )
        except ValueError as error:
            if is_async_review:
                return jsonify(error=str(error)), 400
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))

        if not resolved:
            message = "This transaction is no longer marked as a possible duplicate."
            if is_async_review:
                return jsonify(error=message), 409
            flash(message, "error")
        elif action == "keep":
            if is_async_review:
                return jsonify(status="kept")
            flash("Possible duplicate kept as a separate transaction.", "success")
        elif not is_async_review:
            flash("Possible duplicate transaction removed.", "success")
        return redirect(_dashboard_url(request.form))

    @app.post("/transactions/duplicates/review")
    def review_duplicate_group():
        is_async_review = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        try:
            try:
                member_ids = [int(value) for value in request.form.getlist("member_id")]
                keep_ids = [int(value) for value in request.form.getlist("keep_id")]
                recovery_revision = int(request.form.get("recovery_revision", ""))
            except ValueError as error:
                raise ValueError("Invalid duplicate transaction selection.") from error
            resolve_duplicate_group(
                app.config["DATABASE_PATH"],
                request.form.get("fingerprint", ""),
                member_ids,
                keep_ids,
                request.form.get("remove_confirmed") == "yes",
                recovery_revision,
            )
        except ValueError as error:
            if is_async_review:
                return jsonify(error=str(error)), (
                    409 if isinstance(error, DuplicateReviewConflict) else 400
                )
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form))

        if is_async_review:
            return jsonify(status="reviewed")
        flash("Duplicate group reviewed.", "success")
        return redirect(_dashboard_url(request.form))

    @app.post("/data/recovery/<removal_id>")
    def review_removed_duplicates(removal_id: str):
        action = request.form.get("action", "")
        is_async_review = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        transaction_id = request.form.get("transaction_id")
        try:
            count = resolve_removed_duplicates(
                app.config["DATABASE_PATH"],
                removal_id,
                transaction_id,
                action,
                request.form.get("delete_confirmed") == "yes",
            )
        except ValueError as error:
            if is_async_review:
                return jsonify(error=str(error)), (
                    409 if isinstance(error, DuplicateReviewConflict) else 400
                )
            flash(str(error), "error")
            return redirect(_dashboard_url(request.form) + "#data-recovery")

        message = "{} transaction(s) {}.".format(
            count, "restored" if action == "restore" else "permanently deleted"
        )
        if is_async_review:
            return jsonify(message=message)
        flash(message, "success")
        return redirect(_dashboard_url(request.form) + "#data-recovery")

    @app.post("/budget/defaults")
    def update_defaults():
        try:
            save_budget_defaults(
                app.config["DATABASE_PATH"],
                _parse_required_amount(request.form, "salary_one", "Salary one"),
                _parse_required_amount(request.form, "salary_two", "Salary two"),
                _parse_required_amount(request.form, "mortgage", "Mortgage"),
                _parse_required_amount(
                    request.form, "forecast", "Yearly monthly savings forecast"
                ),
            )
            flash("Shared monthly budget defaults saved.", "success")
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/budget/year")
    def update_year_settings():
        try:
            year = _parse_year(request.form.get("year", ""))
            opening_value = request.form.get("opening_balance", "").strip()
            opening = parse_amount(opening_value) if opening_value else 0
            forecast = _parse_required_amount(
                request.form, "forecast", "Yearly monthly savings forecast"
            )
            save_year_settings(app.config["DATABASE_PATH"], year, opening, forecast)
            flash("Opening balance and this year's forecast saved.", "success")
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/budget/month")
    def update_month_overrides():
        try:
            year = _parse_year(request.form.get("year", ""))
            month = _parse_month(request.form.get("month", ""))
            save_monthly_overrides(
                app.config["DATABASE_PATH"],
                year,
                month,
                _parse_optional_amount(request.form, "salary_one"),
                _parse_optional_amount(request.form, "salary_two"),
                _parse_optional_amount(request.form, "mortgage"),
                _parse_optional_amount(request.form, "forecast"),
            )
            flash(
                "Monthly overrides saved. Leave fields blank to use shared "
                "or yearly defaults.",
                "success",
            )
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/budget/month/income")
    def update_month_income():
        try:
            year = _parse_year(request.form.get("year", ""))
            month = _parse_month(request.form.get("month", ""))
            if any(
                len(request.form.getlist(name)) != 1
                for name in ("salary_one", "salary_two", "mortgage")
            ):
                raise ValueError("All income and mortgage fields must be provided.")
            save_monthly_income_overrides(
                app.config["DATABASE_PATH"],
                year,
                month,
                _parse_optional_amount(request.form, "salary_one"),
                _parse_optional_amount(request.form, "salary_two"),
                _parse_optional_amount(request.form, "mortgage"),
            )
            flash("Monthly income and mortgage saved.", "success")
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.post("/budget/months")
    def update_year_month_overrides():
        try:
            year = _parse_year(request.form.get("year", ""))
            fields = ("salary_one", "salary_two", "mortgage", "forecast")
            overrides = []
            for month in range(1, 13):
                names = ["{}_{}".format(field, month) for field in fields]
                if all(not request.form.getlist(name) for name in names):
                    continue
                if any(len(request.form.getlist(name)) != 1 for name in names):
                    raise ValueError("All monthly override fields must be provided.")
                overrides.append(
                    MonthlyOverrides(
                        month,
                        _parse_optional_amount(request.form, names[0]),
                        _parse_optional_amount(request.form, names[1]),
                        _parse_optional_amount(request.form, names[2]),
                        _parse_optional_amount(request.form, names[3]),
                    )
                )
            if not overrides:
                raise ValueError("Choose at least one open month to update.")
            save_year_monthly_overrides(app.config["DATABASE_PATH"], year, overrides)
            flash("Monthly overrides saved.", "success")
        except ValueError as error:
            flash(str(error), "error")
        return redirect(_dashboard_url(request.form))

    @app.errorhandler(413)
    def file_too_large(_error):
        flash("The file is larger than the 10 MB import limit.", "error")
        return redirect(url_for("index"))

    return app


def _get_shared_defaults(database_path: str) -> Dict[str, int]:
    from dashboard.store import connect

    connection = connect(database_path)
    try:
        row = connection.execute(
            """
            SELECT salary_one_minor, salary_two_minor, mortgage_minor, forecast_minor
            FROM budget_defaults WHERE id = 1
            """
        ).fetchone()
        return dict(row)
    finally:
        connection.close()


def _get_year_month_overrides(
    database_path: str, year: int
) -> Dict[int, Dict[str, Optional[int]]]:
    overrides: Dict[int, Dict[str, Optional[int]]] = {
        month: {
            "salary_one_minor": None,
            "salary_two_minor": None,
            "mortgage_minor": None,
            "forecast_minor": None,
        }
        for month in range(1, 13)
    }

    from dashboard.store import connect

    connection = connect(database_path)
    try:
        rows = connection.execute(
            """
            SELECT month, salary_one_minor, salary_two_minor, mortgage_minor, forecast_minor
            FROM monthly_budgets WHERE year = ?
            """,
            (year,),
        ).fetchall()
        for row in rows:
            overrides[row["month"]] = {
                key: row[key]
                for key in (
                    "salary_one_minor",
                    "salary_two_minor",
                    "mortgage_minor",
                    "forecast_minor",
                )
            }
        return overrides
    finally:
        connection.close()


def _dashboard_url(form: MultiDict) -> str:
    try:
        year = _parse_year(form.get("year", str(date.today().year)))
    except ValueError:
        year = date.today().year
    month_value = form.get("month", "").strip()
    if month_value:
        try:
            month = _parse_month(month_value)
        except ValueError:
            month = None
    else:
        month = None
    values: Dict[str, Union[int, str, List[str]]] = {"year": year}
    if month is not None:
        values["month"] = month
    try:
        page = _parse_page_number(form.get("page", "1"), "page")
        page_size = int(form.get("per_page", "25"))
    except ValueError:
        page, page_size = 1, 25
    if page_size in (25, 50, 100, 250):
        values["page"] = page
        values["per_page"] = page_size
    for field in TRANSACTION_QUERY_FIELDS:
        value = form.get(field, "").strip()
        if value:
            values[field] = value
    for field in TRANSACTION_MULTI_QUERY_FIELDS:
        selections = [value.strip() for value in form.getlist(field) if value.strip()]
        if selections:
            values[field] = selections
    return url_for("index", **values)

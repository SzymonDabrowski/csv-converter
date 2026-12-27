import os
import secrets
from datetime import date
from typing import Dict, Optional

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from dashboard.finance import (
    calculate_year,
    get_effective_budget,
    get_year_settings,
    save_budget_defaults,
    save_monthly_overrides,
    save_year_settings,
)
from dashboard.store import (
    import_normalized_csv,
    list_transaction_years,
    list_transactions,
    parse_amount,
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


def _format_minor(value: int) -> str:
    sign = "-" if value < 0 else ""
    whole, fraction = divmod(abs(value), 100)
    whole_text = "{:,}".format(whole).replace(",", " ")
    return "{}{},{:02d} zł".format(sign, whole_text, fraction)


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
    amount = parse_amount(value)
    if amount < 0:
        raise ValueError("Monthly overrides cannot be negative.")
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


def create_app(database_path: Optional[str] = None) -> Flask:
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    app.config["DATABASE_PATH"] = database_path or os.path.abspath(
        "bank_dashboard.sqlite3"
    )
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
    app.jinja_env.globals["format_minor"] = _format_minor
    app.jinja_env.globals["format_input"] = _format_input
    app.jinja_env.globals["month_names"] = MONTH_NAMES

    @app.get("/")
    def index():
        available_years = sorted(
            set(list_transaction_years(app.config["DATABASE_PATH"]))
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

        database_path = app.config["DATABASE_PATH"]
        year_details = calculate_year(database_path, year)
        year_transactions = list_transactions(database_path, year)
        month_details = year_details[month - 1] if month else None

        if month_details:
            transactions = month_details.transactions
            category_totals = month_details.spending_by_category
            priority_totals = month_details.spending_by_priority
            selected_spending = month_details.summary.spending_minor
            selected_forecast = month_details.summary.is_forecast
            selected_balance = month_details.summary.balance_minor
            selected_budget = get_effective_budget(database_path, year, month)
            selected_title = MONTH_NAMES[month - 1]
        else:
            transactions = year_transactions
            category_totals: Dict[str, int] = {}
            priority_totals: Dict[str, int] = {}
            for transaction in year_transactions:
                category_totals[transaction.category] = (
                    category_totals.get(transaction.category, 0)
                    + transaction.amount_minor
                )
                priority_totals[transaction.priority] = (
                    priority_totals.get(transaction.priority, 0)
                    + transaction.amount_minor
                )
            selected_spending = sum(
                details.summary.spending_minor for details in year_details
            )
            selected_forecast = any(
                details.summary.is_forecast for details in year_details
            )
            selected_balance = year_details[-1].summary.annual_total_minor
            selected_budget = None
            selected_title = "Full year"

        connection_defaults = _get_shared_defaults(database_path)
        year_settings = get_year_settings(database_path, year)
        override_values = _get_month_overrides(database_path, year, month)
        chart_maximum = max(
            (details.summary.spending_minor for details in year_details), default=0
        )
        chart = [
            {
                "month": MONTH_NAMES[details.summary.month - 1][:3],
                "value": details.summary.spending_minor,
                "height": (
                    max(2, details.summary.spending_minor * 150 // chart_maximum)
                    if chart_maximum > 0
                    else 2
                ),
                "forecast": details.summary.is_forecast,
            }
            for details in year_details
        ]
        category_scale = max(
            (amount for _, amount in category_totals.items()), default=1
        )
        priority_scale = max(
            (amount for _, amount in priority_totals.items()), default=1
        )
        return render_template(
            "dashboard.html",
            year=year,
            month=month,
            available_years=available_years,
            transactions=transactions,
            category_totals=sorted(
                category_totals.items(), key=lambda item: (-item[1], item[0])
            ),
            priority_totals=sorted(
                priority_totals.items(), key=lambda item: (-item[1], item[0])
            ),
            category_scale=category_scale,
            priority_scale=priority_scale,
            year_details=year_details,
            year_spending=selected_spending,
            year_balance=selected_balance,
            is_forecast=selected_forecast,
            selected_budget=selected_budget,
            selected_title=selected_title,
            chart=chart,
            defaults=connection_defaults,
            year_settings=year_settings,
            overrides=override_values,
        )

    @app.post("/import")
    def import_csv():
        uploaded_file = request.files.get("file")
        if not uploaded_file or not uploaded_file.filename:
            flash("Choose the converter's normalized output CSV first.", "error")
            return redirect(url_for("index"))
        try:
            content = uploaded_file.stream.read().decode("utf-8-sig")
            result = import_normalized_csv(
                app.config["DATABASE_PATH"], content, uploaded_file.filename
            )
        except (UnicodeDecodeError, ValueError) as error:
            flash(str(error), "error")
            return redirect(url_for("index"))

        flash(
            "Imported {} transaction(s). {} duplicate candidate(s) remain visible "
            "for review.".format(
                result.imported_count, result.duplicate_candidate_count
            ),
            "success",
        )
        return redirect(url_for("index"))

    @app.post("/budget/defaults")
    def update_defaults():
        try:
            save_budget_defaults(
                app.config["DATABASE_PATH"],
                _parse_required_amount(request.form, "salary_one", "Salary one"),
                _parse_required_amount(request.form, "salary_two", "Salary two"),
                _parse_required_amount(request.form, "mortgage", "Mortgage"),
                _parse_required_amount(
                    request.form, "forecast", "Yearly monthly forecast"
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
                request.form, "forecast", "Yearly monthly forecast"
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


def _get_month_overrides(
    database_path: str, year: int, month: Optional[int]
) -> Dict[str, Optional[int]]:
    if month is None:
        return {
            "salary_one_minor": None,
            "salary_two_minor": None,
            "mortgage_minor": None,
            "forecast_minor": None,
        }

    from dashboard.store import connect

    connection = connect(database_path)
    try:
        row = connection.execute(
            """
            SELECT salary_one_minor, salary_two_minor, mortgage_minor, forecast_minor
            FROM monthly_budgets WHERE year = ? AND month = ?
            """,
            (year, month),
        ).fetchone()
        if row is None:
            return {
                "salary_one_minor": None,
                "salary_two_minor": None,
                "mortgage_minor": None,
                "forecast_minor": None,
            }
        return dict(row)
    finally:
        connection.close()


def _dashboard_url(form: Dict[str, str]) -> str:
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
    values = {"year": year}
    if month is not None:
        values["month"] = month
    return url_for("index", **values)

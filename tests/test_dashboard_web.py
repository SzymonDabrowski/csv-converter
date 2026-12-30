import io
import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from werkzeug.datastructures import MultiDict

from dashboard.finance import (
    get_effective_budget,
    get_year_settings,
    save_budget_defaults,
    save_monthly_overrides,
    save_year_settings,
)
from dashboard.store import (
    ConverterImportSummary,
    clear_imported_data,
    duplicate_recovery_revision,
    import_converter_outputs,
    import_normalized_csv,
    list_duplicate_groups,
    list_pending_ambiguous,
    list_removed_duplicates,
    list_transactions,
    parse_amount,
)
from dashboard.web import create_app


class DashboardWebTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "dashboard.sqlite3")
        self.app = create_app(self.database_path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_bulk_delete_snapshot_includes_all_filtered_pages(self):
        rows = "".join(
            "01.02.2026\tJedzenie\tEssential\t1,00\tMatch {}\n".format(number)
            for number in range(27)
        )
        import_normalized_csv(
            self.database_path,
            rows + "01.02.2026\tJedzenie\tEssential\t2,00\tOther\n",
            "bank.csv",
        )
        page = self.client.get("/?year=2026&month=2&filter_description=Match")
        match = re.search(
            rb'<script type="application/json" class="transaction-selection-snapshot">(.*?)</script>',
            page.data,
        )
        snapshot = json.loads(match.group(1))
        selected = snapshot["transactions"]
        self.assertEqual(len(selected), 27)
        self.assertEqual(
            len(re.findall(rb'class="transaction-select-row"', page.data)), 25
        )
        self.assertEqual(
            self.client.post(
                "/transactions/delete-bulk", json={"transactions": selected}
            ).status_code,
            400,
        )
        response = self.client.post(
            "/transactions/delete-bulk",
            json={"confirm": True, **snapshot},
        )
        self.assertEqual(response.get_json(), {"deleted": 27})
        remaining = list_transactions(self.database_path, 2026)
        self.assertEqual([item.description for item in remaining], ["Other"])
        self.assertEqual(list_removed_duplicates(self.database_path), [])

    def test_bulk_delete_rejects_locks_stale_and_invalid_input(self):
        import_normalized_csv(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tOpen\n"
            "01.03.2026\tJedzenie\tEssential\t2,00\tLocked\n",
            "bank.csv",
        )
        transactions = list_transactions(self.database_path, 2026)
        selection = [[str(item.id), item.fingerprint] for item in transactions]
        revision = str(duplicate_recovery_revision(self.database_path))
        self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "3", "action": "complete"},
        )
        locked_page = self.client.get("/?year=2026&month=3").get_data(as_text=True)
        self.assertRegex(
            locked_page,
            r'class="secondary-button transaction-select-matching"[^>]*disabled',
        )
        self.assertRegex(locked_page, r'class="transaction-select-page"[^>]*disabled')
        self.assertRegex(locked_page, r'class="transaction-select-row"[^>]*disabled')
        self.assertRegex(locked_page, r'class="transaction-selection-count"[^>]*hidden')
        year_page = self.client.get("/?year=2026").get_data(as_text=True)
        self.assertRegex(
            year_page,
            r'class="secondary-button transaction-select-matching"(?![^>]*disabled)',
        )
        self.assertRegex(
            year_page, r'class="transaction-selection-count"(?![^>]*hidden)'
        )
        response = self.client.post(
            "/transactions/delete-bulk",
            json={"confirm": True, "transactions": selection, "revision": revision},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("No transactions deleted.", response.get_json()["error"])
        self.assertIn("2026-03", response.get_json()["error"])
        stale = [[selection[0][0], "stale"], selection[1]]
        response = self.client.post(
            "/transactions/delete-bulk",
            json={"confirm": True, "transactions": stale, "revision": revision},
        )
        self.assertEqual(response.status_code, 409)
        for invalid in (
            [],
            [["bad", "x"]],
            [[True, "x"]],
            [selection[0], selection[0]],
        ):
            response = self.client.post(
                "/transactions/delete-bulk",
                json={"confirm": True, "transactions": invalid, "revision": revision},
            )
            self.assertEqual(response.status_code, 400)
        self.assertEqual(list_transactions(self.database_path, 2026), transactions)
        self.client.post(
            "/period/complete", data={"year": "2026", "action": "complete"}
        )
        locked_year = self.client.get("/?year=2026").get_data(as_text=True)
        self.assertRegex(
            locked_year,
            r'class="secondary-button transaction-select-matching"[^>]*disabled',
        )
        self.assertRegex(locked_year, r'class="transaction-selection-count"[^>]*hidden')

    def test_bulk_delete_rejects_reused_ids_with_identical_fingerprints(self):
        row = "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n"
        import_normalized_csv(self.database_path, row, "bank.csv")
        transaction = list_transactions(self.database_path, 2026)[0]
        revision = str(duplicate_recovery_revision(self.database_path))
        clear_imported_data(self.database_path)
        import_normalized_csv(self.database_path, row, "bank.csv")
        self.assertEqual(list_transactions(self.database_path, 2026)[0], transaction)
        response = self.client.post(
            "/transactions/delete-bulk",
            json={
                "confirm": True,
                "transactions": [[str(transaction.id), transaction.fingerprint]],
                "revision": revision,
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)

    def test_delete_requires_confirmation_and_permanently_removes_transaction(self):
        import_normalized_csv(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "bank.csv",
        )
        transaction = list_transactions(self.database_path, 2026)[0]
        url = "/transactions/{}/delete".format(transaction.id)
        data = {"year": "2026", "month": "11", "fingerprint": transaction.fingerprint}
        page = self.client.get("/?year=2026&month=11")
        self.assertIn(b"Delete Shop from 2026-11-20", page.data)
        self.assertIn(
            b"Permanently delete this transaction. This cannot be undone.", page.data
        )
        headers = {"X-Requested-With": "XMLHttpRequest"}
        response = self.client.post(url, data=data, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Confirm permanent deletion", response.get_json()["error"])
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)
        data["confirm"] = "yes"
        response = self.client.post(url, data=data, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "deleted"})
        self.assertEqual(list_transactions(self.database_path, 2026), [])
        self.assertEqual(list_removed_duplicates(self.database_path), [])
        self.assertEqual(
            self.client.post(url, data=data, headers=headers).status_code, 409
        )

    def test_delete_respects_completed_periods(self):
        import_normalized_csv(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "bank.csv",
        )
        transaction = list_transactions(self.database_path, 2026)[0]
        self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "11", "action": "complete"},
        )
        page = self.client.get("/?year=2026&month=11")
        self.assertRegex(
            page.get_data(as_text=True),
            r'class="transaction-delete-button"[^>]+disabled',
        )
        response = self.client.post(
            "/transactions/{}/delete".format(transaction.id),
            data={"confirm": "yes", "fingerprint": transaction.fingerprint},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("2026-11 is complete", response.get_json()["error"])
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)

    def test_delete_without_javascript_redirects_to_transaction_view(self):
        import_normalized_csv(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "bank.csv",
        )
        transaction = list_transactions(self.database_path, 2026)[0]
        response = self.client.post(
            "/transactions/{}/delete".format(transaction.id),
            data={
                "confirm": "yes",
                "fingerprint": transaction.fingerprint,
                "year": "2026",
                "month": "11",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Transaction permanently deleted.", response.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_completion_requires_explicit_reopen_and_disables_editing(self):
        import_normalized_csv(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n",
            "bank.csv",
        )
        response = self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "2", "action": "complete"},
            follow_redirects=True,
        )
        self.assertIn(b"Complete - read-only", response.data)
        self.assertIn(b'name="confirm" value="yes" required', response.data)
        self.assertRegex(
            response.get_data(as_text=True),
            r'class="transaction-edit-open"[^>]+disabled',
        )
        self.assertNotIn(b'class="manual-transaction-form"', response.data)
        response = self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "2", "action": "reopen"},
            follow_redirects=True,
        )
        self.assertIn(b"Confirm that you want to reopen", response.data)
        self.assertIn(b"Complete - read-only", response.data)
        response = self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "2", "action": "reopen", "confirm": "yes"},
            follow_redirects=True,
        )
        self.assertIn(b"Open for edits", response.data)
        self.assertIn(b'class="manual-transaction-form"', response.data)

    def test_completion_blocks_direct_transaction_request(self):
        self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "2", "action": "complete"},
        )
        response = self.client.post(
            "/transactions/add",
            data={
                "year": "2026",
                "month": "2",
                "transaction_date": "2026-02-01",
                "category": "Jedzenie",
                "priority": "Essential",
                "amount": "1",
                "description": "Shop",
            },
            follow_redirects=True,
        )
        self.assertIn(b"2026-02 is complete and read-only", response.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_monthly_overrides_allow_open_months_when_another_is_complete(self):
        self.client.post(
            "/period/complete",
            data={"year": "2026", "month": "2", "action": "complete"},
        )
        response = self.client.get("/?year=2026")
        self.assertRegex(
            response.get_data(as_text=True), r'name="salary_one_2"[^>]+disabled'
        )
        self.assertIn(b"February (done)", response.data)
        response = self.client.post(
            "/budget/months",
            data={
                "year": "2026",
                "salary_one_1": "12",
                "salary_two_1": "",
                "mortgage_1": "",
                "forecast_1": "",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Monthly overrides saved.", response.data)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 1).salary_one_minor, 1200
        )

    def test_dashboard_renders_local_year_month_and_forecast_views(self):
        import_normalized_csv(
            self.database_path,
            "02.02.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "out_combined.csv",
        )
        response = self.client.get("/?year=2026&month=2")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Spending overview", response.data)
        self.assertIn(b'id="open-import-dialog"', response.data)
        self.assertIn(b'class="nav-import-action"', response.data)
        self.assertIn(b'class="download-icon"', response.data)
        self.assertIn(b"<span>Import</span>", response.data)
        self.assertIn(b'<optgroup label="Months">', response.data)
        self.assertIn(b"<dialog", response.data)
        self.assertIn(b'id="import-dialog"', response.data)
        self.assertIn(b'id="close-import-dialog"', response.data)
        self.assertIn(b"February", response.data)
        self.assertIn(b"3 214,00", response.data)
        self.assertIn(b"Spending by category and priority", response.data)
        self.assertNotIn(b"Selected month", response.data)
        self.assertIn(b'class="priority-chart-net-label">Net</span>', response.data)
        self.assertIn(b'class="matrix-category-column"', response.data)
        self.assertIn(b'class="matrix-priority-column" span="4"', response.data)
        self.assertIn(b'class="matrix-total-column"', response.data)
        self.assertNotIn(b'class="priority-chart-zero-line"', response.data)
        self.assertNotIn(b"<span>0</span>", response.data)
        self.assertIn(b"Essential", response.data)
        self.assertIn(b'id="show-empty-categories" type="checkbox"', response.data)
        self.assertIn(b"Show categories with no transactions", response.data)
        self.assertNotIn(b">Negative</span>", response.data)
        self.assertIn(b'data-empty-category="true"', response.data)
        self.assertIn(b'<tr data-empty-category="false">', response.data)
        self.assertIn(b'<tr data-empty-category="true" hidden>', response.data)
        self.assertIn(b'data-empty-category="true" hidden', response.data)
        self.assertIn(b">AGD</span>", response.data)
        self.assertIn(b">Pies</span>", response.data)
        self.assertIn(b"Cumulative savings", response.data)
        self.assertIn(b"Monthly balance", response.data)
        self.assertIn(b"Cumulative total", response.data)
        self.assertIn(b"Dorotka", response.data)
        self.assertIn(b"Szymon", response.data)
        self.assertIn(b'aria-labelledby="income-summary-title"', response.data)
        self.assertIn(b"Income and monthly budget", response.data)
        self.assertIn(b'class="summary-groups panel"', response.data)
        self.assertIn(b'class="summary-row summary-income"', response.data)
        self.assertIn(b'class="summary-row summary-mortgage"', response.data)
        self.assertIn(b'class="summary-row summary-budget"', response.data)
        self.assertNotIn(b'class="card', response.data)
        self.assertIn(b"Mortgage", response.data)
        self.assertIn(b'aria-labelledby="period-summary-title"', response.data)
        self.assertIn(b"Month overview", response.data)
        overview = response.data.split(b'aria-labelledby="period-summary-title"', 1)[
            1
        ].split(b"</section>", 1)[0]
        self.assertRegex(
            overview,
            rb'<div class="summary-row summary-mortgage">\s*<dt>Spending',
        )
        self.assertRegex(
            overview,
            rb'<div class="summary-row summary-income">\s*<dt>Balance</dt>',
        )
        self.assertLess(
            overview.index(b"<dt>Balance</dt>"),
            overview.index(b"<dt>Spending"),
        )
        self.assertIn(b"<dt>Cumulative savings February</dt>", overview)
        self.assertIn(b"Clear imported data", response.data)
        self.assertNotIn("średnio na dzień".encode("utf-8"), response.data.lower())
        self.assertNotIn(b"https://", response.data)

    def test_settings_dialog_contains_budget_and_recovery_for_selected_period(self):
        for month in (None, 2):
            with self.subTest(month=month):
                url = "/?year=2026"
                if month:
                    url += "&month={}".format(month)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                navigation = response.data.split(b'class="nav-import-action"', 1)[
                    1
                ].split(b"</form>", 1)[0]
                self.assertIn(b'id="open-import-dialog"', navigation)
                self.assertIn(b'id="open-settings-dialog"', navigation)
                dialog = response.data.split(b'id="settings-dialog"', 1)[1].split(
                    b"</dialog>", 1
                )[0]
                self.assertIn(b'data-settings-target="defaults"', dialog)
                self.assertIn(b'data-settings-target="year"', dialog)
                self.assertIn(b'data-settings-target="months"', dialog)
                self.assertIn(b'data-settings-target="recovery"', dialog)
                self.assertIn(b'data-settings-target="clear"', dialog)
                self.assertIn(b'action="/data/clear"', dialog)
                import_dialog = response.data.split(b'id="import-dialog"', 1)[1].split(
                    b"</dialog>", 1
                )[0]
                self.assertNotIn(b'action="/data/clear"', import_dialog)
                self.assertIn(b"Monthly overrides for 2026", dialog)
                self.assertIn(b'name="salary_one_1"', dialog)
                self.assertIn(b'name="forecast_12"', dialog)
                self.assertIn(b'id="data-recovery"', dialog)
                if month:
                    self.assertIn(
                        b'form class="settings-form" method="post" action="/budget/month/income"',
                        response.data,
                    )
                else:
                    self.assertNotIn(b'action="/budget/month/income"', response.data)

    def test_flash_messages_have_a_dismiss_control(self):
        self.client.post(
            "/budget/year",
            data={"year": "2026", "opening_balance": "", "forecast": "invalid"},
        )

        response = self.client.get("/?year=2026")

        self.assertIn(b'class="message error"', response.data)
        self.assertIn(b'class="dismiss-message" type="button"', response.data)
        self.assertIn(b'aria-label="Dismiss message"', response.data)

    def test_empty_month_hides_empty_categories_by_default(self):
        response = self.client.get("/?year=2026&month=3")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No spending transactions for this period yet.", response.data)
        self.assertIn(b'class="priority-chart"', response.data)
        self.assertIn(b'class="matrix"', response.data)
        self.assertIn(b'<tr data-empty-category="true" hidden>', response.data)
        self.assertIn(b'data-empty-category="true" hidden', response.data)
        self.assertIn(b">AGD</span>", response.data)
        self.assertIn(b">Jedzenie</span>", response.data)
        self.assertIn(b">Pies</span>", response.data)

    def test_month_chart_shows_positive_and_negative_category_amounts(self):
        import_normalized_csv(
            self.database_path,
            "03.03.2026\tJedzenie\tEssential\t10,00\tGroceries\n"
            "04.03.2026\tAGD\tEssential\t-4,00\tRefund\n"
            "05.03.2026\tTransport\tNice to have\t2,00\tBus\n"
            "06.03.2026\tAGD\tNice to have\t-5,00\tRefund\n",
            "signed-transactions.csv",
        )

        response = self.client.get("/?year=2026&month=3")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'class="diverging-stack negative-stack"', response.data)
        self.assertIn(b'class="diverging-stack positive-stack"', response.data)
        self.assertIn(b'class="priority-chart-zero-line"', response.data)
        self.assertIn(
            b'<span class="priority-chart-zero-line" aria-hidden="true"', response.data
        )
        self.assertNotIn(b">Negative</span>", response.data)
        self.assertNotIn(b">Positive</span>", response.data)
        self.assertIn(b'style="--zero-position: 33.33%"', response.data)
        self.assertIn(b'data-chart-category="AGD"', response.data)
        self.assertIn(
            b'data-chart-detail="AGD: Essential: -4,00 z\xc5\x82"', response.data
        )
        self.assertIn(
            b'<p class="chart-hover-detail" role="status" aria-live="polite"></p>',
            response.data,
        )
        self.assertIn(
            'data-chart-tooltip="Jedzenie: Essential: 10,00 zł"'.encode("utf-8"),
            response.data,
        )
        self.assertIn(
            'data-chart-tooltip="AGD: Essential: -4,00 zł"'.encode("utf-8"),
            response.data,
        )
        self.assertIn(
            'class="priority-total">6,00 zł</strong>'.encode("utf-8"), response.data
        )
        self.assertIn(
            'class="priority-total">-3,00 zł</strong>'.encode("utf-8"), response.data
        )

    def test_year_view_has_spending_and_projected_savings_charts(self):
        save_budget_defaults(
            self.database_path,
            salary_one_minor=100000,
            salary_two_minor=200000,
            mortgage_minor=10000,
            forecast_minor=321400,
        )
        response = self.client.get("/?year=2027")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Monthly spending", response.data)
        self.assertIn(b"Actual transactions", response.data)
        self.assertIn(b"Year overview", response.data)
        overview = response.data.split(b'aria-labelledby="period-summary-title"', 1)[
            1
        ].split(b"</section>", 1)[0]
        self.assertIn(
            b'class="summary-row summary-year-income summary-income"', overview
        )
        self.assertIn(b'class="summary-row summary-mortgage"', overview)
        self.assertIn("36 000,00".encode("utf-8"), overview)
        self.assertNotIn(b"Dorotka monthly default", response.data)
        self.assertNotIn(b"Mortgage monthly default", response.data)
        self.assertLess(
            overview.index(b"<dt>Income</dt>"),
            overview.index(b"<dt>Spending"),
        )
        self.assertLess(
            overview.index(b"<dt>Spending"),
            overview.index(b"<dt>Cumulative savings"),
        )
        self.assertIn(b'class="summary-count"', response.data)
        self.assertIn(b"Cumulative savings", response.data)
        self.assertIn(b"forecast-line", response.data)
        self.assertIn(b'class="balance-gridline"', response.data)
        self.assertIn(b'class="balance-axis-label"', response.data)
        self.assertIn(b'id="savings-hover-detail"', response.data)
        self.assertIn(b'data-chart-tooltip="January\n', response.data)
        self.assertIn(b'class="balance-point-target"', response.data)
        self.assertIn(b'<text x="0"', response.data)
        self.assertIn(b"Forecast", response.data)

    def test_savings_comparison_adds_forecast_to_opening_amount(self):
        save_budget_defaults(self.database_path, 100000, 0, 0, 30000)
        save_year_settings(self.database_path, 2020, 50000, 30000)
        page = self.client.get("/?year=2020").get_data(as_text=True)
        table = page.split('<table class="monthly-savings">', 1)[1]
        january = table.split("<tbody>", 1)[1].split("</tr>", 1)[0]

        # No January transactions: actual is 1 500,00 against a forecast 800,00.
        self.assertIn("1 500,00 zł", january)
        self.assertIn("800,00 zł", january)
        self.assertIn("+700,00 zł", january)
        self.assertIn(
            "January\nActual: 1 500,00 zł\nPlan: 800,00 zł\nDifference: +700,00 zł",
            page,
        )

    def test_savings_comparison_plan_is_the_same_in_a_month_view(self):
        save_budget_defaults(self.database_path, 100000, 0, 0, 30000)
        save_year_settings(self.database_path, 2020, 50000, 30000)
        page = self.client.get("/?year=2020&month=2").get_data(as_text=True)
        table = page.split('<table class="monthly-savings">', 1)[1]
        rows = table.split("<tbody>", 1)[1].split("</tr>")

        # Plan: 800,00, 1 100,00, 1 400,00 regardless of the selected month.
        self.assertIn("800,00 zł", rows[0])
        self.assertIn("1 400,00 zł", rows[2])
        self.assertIn("+2 100,00 zł", rows[2])
        self.assertIn("February: 1 400,00 zł ahead of plan", page)

    def test_savings_comparison_is_disabled_without_anything_to_compare(self):
        page = self.client.get("/?year=9998").get_data(as_text=True)
        table = page.split('<table class="monthly-savings">', 1)[1]
        january = table.split("<tbody>", 1)[1].split("</tr>", 1)[0]

        self.assertIn(">-</td>", january)
        self.assertIn("January\nProjected: ", page)
        self.assertRegex(page, r'id="savings-comparison-toggle"[^>]* disabled')

    def test_savings_chart_edge_hover_bands_fit_within_chart(self):
        page = self.client.get("/?year=2020").get_data(as_text=True)
        charts = re.findall(r'<svg class="balance-chart".*?</svg>', page, re.S)
        self.assertEqual(len(charts), 2)
        for chart in charts:
            view_width = float(re.search(r'viewBox="0 0 ([^ ]+) 224"', chart).group(1))
            grid = re.search(r'<line x1="([^"]+)" y1="[^"]+" x2="([^"]+)"', chart)
            grid_start, grid_end = map(float, grid.groups())
            bands = re.findall(
                r'<rect x="([^"]+)" y="0" width="([^"]+)" height="224" '
                r'class="balance-point-target"',
                chart,
            )
            points = re.findall(
                r'<circle cx="([^"]+)" cy="[^"]+" r="[^"]+" '
                r'class="balance-point (?:forecast-point)?"',
                chart,
            )
            self.assertEqual(len(bands), 12)
            self.assertEqual(len(points), 12)
            for index in (0, 11):
                start, width = map(float, bands[index])
                self.assertAlmostEqual(start + width / 2, float(points[index]))
                self.assertGreaterEqual(start, 0)
                self.assertLessEqual(start + width, view_width - 16 + 1e-8)
            self.assertAlmostEqual(float(bands[0][1]), float(bands[-1][1]))
            self.assertAlmostEqual(float(points[0]), grid_start)
            self.assertAlmostEqual(float(points[-1]), grid_end)

    def test_savings_chart_scale_tracks_balances_without_forcing_zero(self):
        cases = (
            (10000, 1000, 11000, 22000, [10000, 20000, 30000]),
            (-30000, 1000, -29000, -18000, [-30000, -20000, -10000]),
            (-6500, 1000, -5500, 5500, [-10000, 0, 10000]),
            (10000, 0, 10000, 10000, [9900, 10000, 10100]),
            (-10000, 0, -10000, -10000, [-10100, -10000, -9900]),
            (1, 0, 1, 1, [0, 1, 2]),
            (0, 0, 0, 0, [-1, 0, 1]),
            (10000000, 400000, 10400000, 14800000, [10000000, 12500000, 15000000]),
        )
        for opening, income, smallest, largest, expected_ticks in cases:
            with self.subTest(opening=opening, income=income):
                save_budget_defaults(self.database_path, income, 0, 0, 0)
                save_year_settings(self.database_path, 2020, opening, 0)
                chart = (
                    self.client.get("/?year=2020")
                    .get_data(as_text=True)
                    .split('<svg class="balance-chart"', 1)[1]
                    .split("</svg>", 1)[0]
                )
                labels = re.findall(r'class="balance-axis-label">([^<]+)</text>', chart)
                ticks = [parse_amount(label.replace("zł", "")) for label in labels]
                self.assertEqual(ticks, list(reversed(expected_ticks)))
                self.assertLessEqual(min(ticks), smallest)
                self.assertGreaterEqual(max(ticks), largest)
                if min(ticks) > 0:
                    self.assertGreater(min(ticks), 0)
                    self.assertNotIn('class="zero-axis"', chart)
                elif max(ticks) < 0:
                    self.assertLess(max(ticks), 0)
                    self.assertNotIn('class="zero-axis"', chart)
                else:
                    self.assertIn('class="zero-axis"', chart)
                points = re.findall(r'cy="([^"]+)" r="3.5" class="balance-point', chart)
                self.assertEqual(len(points), 12)
                self.assertTrue(all(18 < float(y) < 188 for y in points))

    def test_monthly_spending_chart_includes_priority_breakdown(self):
        import_normalized_csv(
            self.database_path,
            "02.02.2026\tJedzenie\tEssential\t10,00\tGroceries\n"
            "02.02.2026\tAGD\tNice to have\t5,00\tAppliance\n"
            "02.02.2026\tTransport\tHave to have\t-2,00\tRefund\n",
            "priority-chart.csv",
        )

        response = self.client.get("/?year=2026")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="monthly-chart-view"', response.data)
        self.assertIn(b'<option value="">Total spending</option>', response.data)
        self.assertIn(b'<option value="all">All priorities</option>', response.data)
        chart_options = response.data.split(b'id="monthly-chart-view"', 1)[1].split(
            b"</select>", 1
        )[0]
        self.assertNotIn(b'<option value="Essential">', chart_options)
        self.assertIn(b'data-priority="Essential"', response.data)
        self.assertIn(
            b'class="chart-priority-legend-button" data-priority="Essential" aria-pressed="false"',
            response.data,
        )
        self.assertIn(b'data-amount="10,00 z\xc5\x82"', response.data)
        self.assertIn(b'data-positive-height="', response.data)
        self.assertIn(b'data-priority="Have to have"', response.data)
        self.assertIn(b'data-amount="-2,00 z\xc5\x82"', response.data)
        self.assertIn(b'id="chart-tooltip" aria-hidden="true" hidden', response.data)
        self.assertIn(b'data-chart-tooltip="February: 13,00 z\xc5\x82"', response.data)
        self.assertIn(b'class="chart-legend year-chart-legend"', response.data)
        self.assertIn(
            b'class="chart-legend year-chart-legend" aria-label="Spending priorities" hidden',
            response.data,
        )

    def test_monthly_spending_views_share_scale_with_refunds(self):
        import_normalized_csv(
            self.database_path,
            "01.01.2020\tJedzenie\tEssential\t60,00\tFood\n"
            "01.01.2020\tTransport\tHave to have\t60,00\tTravel\n"
            "01.01.2020\tAGD\tNice to have\t-80,00\tRefund\n"
            "01.02.2020\tJedzenie\tEssential\t100,00\tFood\n",
            "chart.csv",
        )
        response = self.client.get("/?year=2020")
        january = response.data.split(b'data-month="January"', 1)[1].split(
            b"aria-label=", 1
        )[0]
        february = response.data.split(b'data-month="February"', 1)[1].split(
            b"aria-label=", 1
        )[0]
        self.assertIn(b'data-total-height="50"', january)
        self.assertIn(b'data-positive-height="150"', january)
        self.assertIn(b'data-total-height="125"', february)
        self.assertIn(b'data-positive-height="125"', february)

    def test_monthly_spending_chart_axis_uses_zero_and_round_values(self):
        cases = (
            (1200000, [("0 zł", 0.0), ("5 000 zł", 62.5), ("10 000 zł", 125.0)]),
            (0, [("0 zł", 0.0)]),
        )
        for income, expected in cases:
            with self.subTest(income=income):
                save_budget_defaults(self.database_path, income, 0, 0, 0)
                page = self.client.get("/?year=2098").get_data(as_text=True)
                ticks = re.findall(
                    r'class="year-chart-tick" style="bottom: ([^p]+)px"><span>([^<]+)<',
                    page,
                )
                self.assertEqual(
                    [(label, float(offset)) for offset, label in ticks], expected
                )

    def test_monthly_spending_scale_includes_forecasts(self):
        save_budget_defaults(
            self.database_path,
            salary_one_minor=20000,
            salary_two_minor=0,
            mortgage_minor=0,
            forecast_minor=0,
        )
        import_normalized_csv(
            self.database_path,
            "01.01.2098\tJedzenie\tEssential\t100,00\tFood\n",
            "future.csv",
        )
        response = self.client.get("/?year=2098")
        january = response.data.split(b'data-month="January"', 1)[1].split(
            b"aria-label=", 1
        )[0]
        self.assertIn(b'data-total-height="150"', january)
        self.assertIn(b'data-positive-height="75"', january)

    def test_import_route_keeps_duplicate_rows_visible_in_dashboard(self):
        with patch(
            "dashboard.web.import_original_files",
            return_value=ConverterImportSummary(1, 1, 0, 0),
        ) as import_files:
            response = self.client.post(
                "/import",
                data={
                    "files": [
                        (io.BytesIO(b"original bank csv"), "bank-one.csv"),
                        (io.BytesIO(b"second source csv"), "bank-two.csv"),
                    ]
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 302)
        import_files.assert_called_once_with(
            self.database_path,
            [
                ("bank-one.csv", b"original bank csv"),
                ("bank-two.csv", b"second source csv"),
            ],
        )
        dashboard = self.client.get("/")
        self.assertIn(b"possible duplicate", dashboard.data.lower())

    def test_year_overview_shows_duplicate_candidate_count_below_import_count(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row + row, "duplicates.csv")

        response = self.client.get("/?year=2026")

        self.assertEqual(response.status_code, 200)
        imported_position = response.data.index(b"Imported transactions:</strong> 2")
        duplicate_position = response.data.index(
            b"2 duplicate candidates remain visible"
        )
        self.assertLess(imported_position, duplicate_position)

    def test_manual_transaction_form_adds_transaction(self):
        response = self.client.post(
            "/transactions/add",
            data={
                "year": "2026",
                "month": "11",
                "transaction_date": "2026-11-20",
                "category": "Jedzenie",
                "priority": "Essential",
                "amount": "14.70",
                "description": "Shop",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Transaction added.", response.data)
        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].description, "Shop")
        year_response = self.client.get("/?year=2026")
        self.assertIn(b"Imported transactions:</strong> 0", year_response.data)

    def test_manual_transaction_form_adds_several_rows_at_once(self):
        data = {
            "year": "2026",
            "transaction_date": ["2026-11-20", "2026-12-01"],
            "category": ["Jedzenie", "Transport"],
            "priority": ["Essential", "Essential"],
            "amount": ["14.70", "5"],
            "description": ["Shop", "Bus"],
        }
        response = self.client.post("/transactions/add", data=data)

        self.assertEqual(urlparse(response.location).query, "year=2026")
        saved = list_transactions(self.database_path, 2026)
        self.assertEqual({item.description for item in saved}, {"Shop", "Bus"})

    def test_manual_transaction_rows_are_all_rejected_if_one_is_invalid(self):
        data = {
            "year": "2026",
            "transaction_date": ["2026-11-20", "2026-11-21"],
            "category": ["Jedzenie", "Invalid"],
            "priority": ["Essential", "Essential"],
            "amount": ["14.70", "5"],
            "description": ["Shop", "Bus"],
        }
        response = self.client.post(
            "/transactions/add", data=data, follow_redirects=True
        )

        self.assertIn(b"Row 2: Choose a valid transaction category.", response.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_async_manual_transactions_report_success_and_atomic_errors(self):
        data = {
            "year": "2026",
            "month": "11",
            "transaction_date": ["2026-11-20", "2026-12-01"],
            "category": ["Jedzenie", "Invalid"],
            "priority": ["Essential", "Essential"],
            "amount": ["14.70", "5"],
            "description": ["Shop", "Bus"],
        }
        headers = {"X-Requested-With": "XMLHttpRequest"}
        response = self.client.post("/transactions/add", data=data, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Row 2:", response.get_json()["error"])
        self.assertEqual(list_transactions(self.database_path, 2026), [])

        data["category"][1] = "Transport"
        response = self.client.post("/transactions/add", data=data, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"message": "2 transactions added."})
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)
        self.assertNotIn(
            b"transactions added.", self.client.get("/?year=2026&month=11").data
        )

    def test_manual_transaction_rejects_invalid_category(self):
        response = self.client.post(
            "/transactions/add",
            data={
                "year": "2026",
                "transaction_date": "2026-11-20",
                "category": "Invalid",
                "priority": "Essential",
                "amount": "14.70",
                "description": "Shop",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Choose a valid transaction category.", response.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_manual_transaction_rejects_invalid_dates_and_accepts_refunds(self):
        data = {
            "year": "2026",
            "transaction_date": "2026-02-30",
            "category": "Jedzenie",
            "priority": "Essential",
            "amount": "-14.70",
            "description": "Refund",
        }
        invalid = self.client.post(
            "/transactions/add", data=data, follow_redirects=True
        )
        self.assertIn(b"Enter a valid transaction date.", invalid.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

        data["transaction_date"] = "2026-02-28"
        self.client.post("/transactions/add", data=data)
        self.assertEqual(
            list_transactions(self.database_path, 2026, 2)[0].amount_minor, -1470
        )

    def test_edit_transaction_updates_values_and_selected_period(self):
        import_normalized_csv(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "bank.csv",
        )
        original = list_transactions(self.database_path, 2026)[0]
        page = self.client.get("/?year=2026&month=11&filter_description=Shop")
        self.assertIn(b"transaction-edit-open", page.data)
        self.assertIn(b'class="transaction-edit-row" hidden', page.data)
        self.assertIn(original.fingerprint.encode(), page.data)
        self.assertIn(
            ('id="edit-transaction-{}-unit">zł</span>'.format(original.id)).encode(),
            page.data,
        )
        income_icon = re.search(
            rb'class="income-edit-button"[^>]*>\s*(<svg.*?</svg>)',
            page.data,
            re.DOTALL,
        )
        transaction_icon = re.search(
            rb'class="transaction-edit-open"[^>]*>\s*(<svg.*?</svg>)',
            page.data,
            re.DOTALL,
        )
        self.assertIsNotNone(income_icon)
        self.assertIsNotNone(transaction_icon)
        self.assertEqual(income_icon.group(1), transaction_icon.group(1))
        data = {
            "fingerprint": original.fingerprint,
            "transaction_date": "2027-01-02",
            "category": "Transport",
            "priority": "Nice to have",
            "amount": "-12,34",
            "description": "Refund",
            "year": "2026",
            "month": "11",
        }
        response = self.client.post(
            "/transactions/{}/edit".format(original.id),
            data=data,
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list_transactions(self.database_path, 2026), [])
        saved = list_transactions(self.database_path, 2027)[0]
        self.assertEqual(
            (
                saved.id,
                saved.category,
                saved.priority,
                saved.amount_minor,
                saved.description,
            ),
            (original.id, "Transport", "Nice to have", -1234, "Refund"),
        )
        new_page = self.client.get("/?year=2027&month=1")
        self.assertIn(b"Refund", new_page.data)
        self.assertIn(b"-12,34", new_page.data)
        stale = self.client.post(
            "/transactions/{}/edit".format(original.id),
            data=data,
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(stale.status_code, 409)

    def test_edit_transaction_rejects_invalid_fields_without_saving(self):
        import_normalized_csv(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "bank.csv",
        )
        original = list_transactions(self.database_path, 2026)[0]
        data = {
            "fingerprint": original.fingerprint,
            "transaction_date": "2026-11-20",
            "category": "Jedzenie",
            "priority": "Essential",
            "amount": "14,70",
            "description": "Shop",
        }
        for field, value in (
            ("transaction_date", "2026-02-30"),
            ("category", "Not a category"),
            ("priority", "Invalid"),
            ("amount", "1.234"),
            ("amount", "9" * 100),
            ("description", "   "),
        ):
            with self.subTest(field=field, value=value):
                invalid = dict(data, **{field: value})
                response = self.client.post(
                    "/transactions/{}/edit".format(original.id),
                    data=invalid,
                    headers={"X-Requested-With": "XMLHttpRequest"},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    list_transactions(self.database_path, 2026)[0], original
                )

    def test_transaction_table_paginates_by_selected_page_size(self):
        lines = [
            "01.{:02d}.2026\tJedzenie\tEssential\t1,00\tExpense {}\n".format(
                (index - 1) % 12 + 1, index
            )
            for index in range(1, 28)
        ]
        import_normalized_csv(self.database_path, "".join(lines), "transactions.csv")

        first_page = self.client.get("/?year=2026&per_page=25")
        second_page = self.client.get("/?year=2026&per_page=25&page=2")

        self.assertEqual(first_page.status_code, 200)
        self.assertIn(b"Showing 1-25 of 27", first_page.data)
        self.assertIn(b'id="transaction-pages"', first_page.data)
        self.assertIn(b'id="transaction-page-announcement"', first_page.data)
        self.assertIn(
            b'class="transaction-page-error" role="alert" hidden', first_page.data
        )
        self.assertIn(b'name="per_page"', first_page.data)
        self.assertIn(b'value="250"', first_page.data)
        pagination = first_page.data.split(b'class="transaction-pagination"', 1)[
            1
        ].split(b"</form>", 1)[0]
        self.assertIn(b'name="per_page" data-applied="25"', pagination)
        self.assertIn(b"<noscript><button", pagination)
        self.assertIn(b'aria-controls="transaction-filter-fields"', first_page.data)
        self.assertIn(b'aria-controls="transaction-sort-fields"', first_page.data)
        self.assertIn(b'aria-label="Transaction filters"', first_page.data)
        self.assertIn(b'aria-label="Transaction sorting"', first_page.data)
        self.assertIn(b"Next", first_page.data)
        self.assertEqual(first_page.data.count(b'id="transaction-row-'), 25)
        self.assertEqual(second_page.data.count(b'id="transaction-row-'), 2)
        self.assertIn(b"Showing 26-27 of 27", second_page.data)
        self.assertIn(b">Previous</a>", second_page.data)
        self.assertIn(b"Imported transactions:</strong> 27", first_page.data)
        self.assertIn(b"Imported transactions:</strong> 27", second_page.data)
        all_rows = self.client.get("/?year=2026&per_page=50")
        self.assertEqual(all_rows.data.count(b'id="transaction-row-'), 27)
        self.assertIn(b'name="per_page" data-applied="50"', all_rows.data)
        self.assertEqual(self.client.get("/?year=2026&per_page=26").status_code, 400)

    def test_transaction_filters_combine_without_changing_dashboard_totals(self):
        import_normalized_csv(
            self.database_path,
            "01.03.2026\tJedzenie\tEssential\t-4,00\tShop refund\n"
            "01.03.2026\tJedzenie\tEssential\t12,00\tShop before\n"
            "02.03.2026\tJedzenie\tEssential\t10,00\tSHOP first\n"
            "02.03.2026\tJedzenie\tEssential\t9,00\tShop below\n"
            "03.03.2026\tJedzenie\tEssential\t20,00\tShop last\n"
            "03.03.2026\tJedzenie\tEssential\t21,00\tShop above\n"
            "04.03.2026\tJedzenie\tNice to have\t15,00\tShop other priority\n"
            "05.03.2026\tTransport\tEssential\t15,00\tShop other category\n"
            "06.03.2026\tJedzenie\tEssential\t15,00\tDifferent merchant\n"
            "07.03.2026\tJedzenie\tEssential\t15,00\tShop after\n",
            "transactions.csv",
        )
        base = self.client.get("/?year=2026&month=3")
        filtered = self.client.get(
            "/",
            query_string={
                "year": 2026,
                "month": 3,
                "filter_category": "Jedzenie",
                "filter_priority": "Essential",
                "filter_description": "sHoP",
                "amount_min": "10,00",
                "amount_max": "20.00",
                "date_from": "02.03.2026",
                "date_to": "03.03.2026",
            },
        )
        self.assertEqual(filtered.status_code, 200)
        table = filtered.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Filters (active)", table)
        self.assertIn(b"Showing 1-2 of 2", table)
        self.assertIn(b">SHOP first</td>", table)
        self.assertIn(b">Shop last</td>", table)
        self.assertNotIn(b">Shop refund</td>", table)
        self.assertNotIn(b">Shop other priority</td>", table)
        self.assertNotIn(b">Shop other category</td>", table)
        self.assertNotIn(b">Different merchant</td>", table)
        self.assertNotIn(b">Shop before</td>", table)
        self.assertNotIn(b">Shop after</td>", table)
        self.assertNotIn(b">Shop below</td>", table)
        self.assertNotIn(b">Shop above</td>", table)
        for section in (
            b"financial-summary",
            b"spending-breakdown",
            b"cumulative-savings",
        ):
            marker = b'id="' + section + b'"'
            before = base.data.split(marker, 1)[1].split(b"</section>", 1)[0]
            after = filtered.data.split(marker, 1)[1].split(b"</section>", 1)[0]
            if section == b"financial-summary":
                before = re.sub(rb'<input type="hidden"[^>]*>', b"", before)
                after = re.sub(rb'<input type="hidden"[^>]*>', b"", after)
                before = re.sub(rb"\s+", b" ", before)
                after = re.sub(rb"\s+", b" ", after)
            self.assertEqual(before, after)

        no_match = self.client.get("/?year=2026&month=3&filter_description=absent")
        self.assertIn(b"No transactions match these filters", no_match.data)
        self.assertIn(b"Try changing or clearing the filters.", no_match.data)
        refund = self.client.get("/?year=2026&month=3&amount_min=-4&amount_max=-4")
        table = refund.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Showing 1-1 of 1", table)
        self.assertIn(b">Shop refund</td>", table)

    def test_transaction_sort_and_filters_apply_before_pagination(self):
        lines = [
            "01.03.2026\tJedzenie\tEssential\t{},00\tShop {:02d}\n".format(index, index)
            for index in range(1, 28)
        ]
        lines.append("02.03.2026\tTransport\tEssential\t100,00\tOther\n")
        import_normalized_csv(self.database_path, "".join(lines), "transactions.csv")
        query = {
            "year": 2026,
            "month": 3,
            "filter_category": "Jedzenie",
            "filter_description": "shop",
            "sort_by": "amount",
            "sort_order": "desc",
            "per_page": 25,
        }
        first = self.client.get("/", query_string=query)
        table = first.data.split(b'id="transaction-pages"', 1)[1]
        filter_form = table.split(b'id="transaction-filter-fields"', 1)[1].split(
            b"</form>", 1
        )[0]
        sort_form = table.split(b'id="transaction-sort-fields"', 1)[1].split(
            b"</form>", 1
        )[0]
        self.assertIn(b'name="sort_by" value="amount"', filter_form)
        self.assertIn(b'name="sort_order" value="desc"', filter_form)
        self.assertIn(b'name="filter_category" value="Jedzenie"', sort_form)
        self.assertIn(b'name="filter_description" value="shop"', sort_form)
        self.assertIn(b"Showing 1-25 of 27", table)
        self.assertLess(table.index(b">Shop 27</td>"), table.index(b">Shop 03</td>"))
        self.assertNotIn(b">Shop 02</td>", table)
        self.assertIn(b"filter_category=Jedzenie", table)
        self.assertIn(b"sort_order=desc", table)
        clear_sort = re.search(
            rb'href="([^"]*)" data-clear="transaction-sort', table
        ).group(1)
        self.assertIn(b"filter_category=Jedzenie", clear_sort)
        self.assertNotIn(b"sort_", clear_sort)
        self.assertIn(b'data-clear="transaction-filter-fields"', table)
        query["page"] = 2
        second = self.client.get("/", query_string=query)
        table = second.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Showing 26-27 of 27", table)
        self.assertLess(table.index(b">Shop 02</td>"), table.index(b">Shop 01</td>"))
        self.assertNotIn(b">Other</td>", table)

        date_desc = self.client.get(
            "/?year=2026&month=3&sort_by=date&sort_order=desc&per_page=50"
        )
        table = date_desc.data.split(b'id="transaction-pages"', 1)[1]
        self.assertLess(table.index(b">Other</td>"), table.index(b">Shop 27</td>"))
        self.assertLess(table.index(b">Shop 27</td>"), table.index(b">Shop 01</td>"))

    def test_multiple_categories_and_priorities_persist_across_pagination(self):
        lines = [
            "01.03.2026\t{}\t{}\t1,00\tMatch {:02d}\n".format(
                "Jedzenie" if index % 2 else "Transport",
                "Essential" if index % 3 else "Nice to have",
                index,
            )
            for index in range(1, 28)
        ]
        lines += [
            "02.03.2026\tAGD\tEssential\t1,00\tWrong category\n",
            "03.03.2026\tJedzenie\tShouldn't have\t1,00\tWrong priority\n",
        ]
        import_normalized_csv(self.database_path, "".join(lines), "bank.csv")
        query = {
            "year": 2026,
            "month": 3,
            "filter_category": ["Jedzenie", "Transport"],
            "filter_priority": ["Essential", "Nice to have"],
            "sort_by": "date",
            "sort_order": "asc",
        }

        first = self.client.get("/", query_string=query)
        table = first.data.split(b'id="transaction-pages"', 1)[1]
        filter_form = table.split(b'id="transaction-filter-fields"', 1)[1].split(
            b"</form>", 1
        )[0]
        for field, value in (
            (b"filter_category", b"Jedzenie"),
            (b"filter_category", b"Transport"),
            (b"filter_priority", b"Essential"),
            (b"filter_priority", b"Nice to have"),
        ):
            self.assertIn(
                b'type="checkbox" name="' + field + b'" value="' + value + b'" checked',
                filter_form,
            )
        self.assertIn(b"<summary>Select categories</summary>", filter_form)
        self.assertIn(b"<summary>Select priorities</summary>", filter_form)
        self.assertIn(b'aria-label="Choose from date"><svg', filter_form)
        self.assertIn(b'aria-label="Choose to date"><svg', filter_form)
        self.assertNotIn(b">Calendar</button>", filter_form)
        self.assertIn(b"Showing 1-25 of 27", table)
        self.assertIn(b"filter_category=Jedzenie&amp;filter_category=Transport", table)
        self.assertIn(
            b"filter_priority=Essential&amp;filter_priority=Nice+to+have", table
        )
        sort_form = table.split(b'id="transaction-sort-fields"', 1)[1].split(
            b"</form>", 1
        )[0]
        for field, value in (
            (b"filter_category", b"Jedzenie"),
            (b"filter_category", b"Transport"),
            (b"filter_priority", b"Essential"),
            (b"filter_priority", b"Nice to have"),
        ):
            self.assertIn(b'name="' + field + b'" value="' + value + b'"', sort_form)
        query["page"] = 2
        second = self.client.get("/", query_string=query)
        table = second.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Showing 26-27 of 27", table)
        self.assertIn(b">Match 26</td>", table)
        self.assertIn(b">Match 27</td>", table)
        self.assertNotIn(b">Wrong category</td>", table)
        self.assertNotIn(b">Wrong priority</td>", table)

    def test_date_filter_uses_day_month_year_across_months(self):
        import_normalized_csv(
            self.database_path,
            "19.02.2026\tJedzenie\tEssential\t1,00\tBefore\n"
            "20.02.2026\tJedzenie\tEssential\t1,00\tFirst\n"
            "05.03.2026\tJedzenie\tEssential\t1,00\tLast\n"
            "06.03.2026\tJedzenie\tEssential\t1,00\tAfter\n",
            "bank.csv",
        )
        response = self.client.get(
            "/?year=2026&date_from=20.02.2026&date_to=05.03.2026"
        )
        table = response.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Showing 1-2 of 2", table)
        self.assertIn(b">First</td>", table)
        self.assertIn(b">Last</td>", table)
        self.assertNotIn(b">Before</td>", table)
        self.assertNotIn(b">After</td>", table)
        self.assertIn(b'name="date_from" type="text" placeholder="dd.mm.yyyy"', table)
        self.assertIn(b'name="transaction_date" type="date"', response.data)

    def test_manual_entry_error_preserves_multiple_filter_selections(self):
        response = self.client.post(
            "/transactions/add",
            data={
                "year": "2026",
                "transaction_date": "invalid",
                "filter_category": ["Jedzenie", "Transport"],
                "filter_priority": ["Essential", "Nice to have"],
                "date_from": "20.02.2026",
            },
        )
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response.location).query)
        self.assertEqual(query["filter_category"], ["Jedzenie", "Transport"])
        self.assertEqual(query["filter_priority"], ["Essential", "Nice to have"])
        self.assertEqual(query["date_from"], ["20.02.2026"])

    def test_transaction_filters_do_not_hide_duplicate_review(self):
        duplicate = "01.03.2026\tJedzenie\tEssential\t10,00\tShop\n"
        other = "02.03.2026\tTransport\tEssential\t5,00\tBus\n"
        import_normalized_csv(self.database_path, duplicate * 2 + other, "bank.csv")

        response = self.client.get("/?year=2026&month=3&filter_category=Transport")

        self.assertIn(b"2 possible duplicate transactions", response.data)
        self.assertIn(b"Review duplicates</button>", response.data)
        table = response.data.split(b'id="transaction-pages"', 1)[1]
        self.assertIn(b"Showing 1-1 of 1", table)
        self.assertIn(b">Bus</td>", table)
        self.assertNotIn(b">Shop</td>", table)

    def test_transaction_filter_rejects_invalid_ranges_and_sort(self):
        cases = (
            ({"amount_min": "invalid"}, b"Enter valid minimum and maximum amounts"),
            (
                {"amount_min": "2", "amount_max": "1"},
                b"Minimum amount cannot exceed maximum amount.",
            ),
            ({"date_from": "30.02.2026"}, b"Enter valid transaction filter dates"),
            ({"date_from": "2026-02-28"}, b"Enter valid transaction filter dates"),
            (
                {"date_from": "02.03.2026", "date_to": "01.03.2026"},
                b"Start date cannot be after end date.",
            ),
            ({"sort_by": "description"}, b"Choose a valid transaction sort order."),
        )
        for query, message in cases:
            with self.subTest(query=query):
                response = self.client.get("/", query_string=query)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.data)

    def test_transaction_amount_filters_accept_decimal_values_and_normalize_dots(self):
        for value in (
            "1",
            "1,0",
            "1,01",
            "0,1",
            "0,06",
            "12",
            "12,0",
            "20",
            "0,95",
            "1,00",
            "25,5",
            "2.50",
            "-4.25",
        ):
            for field in ("amount_min", "amount_max"):
                with self.subTest(field=field, value=value):
                    response = self.client.get(
                        "/", query_string={"year": 2026, field: value}
                    )
                    self.assertEqual(response.status_code, 200)
                    expected = 'name="{}"'.format(field).encode()
                    filter_form = response.data.split(
                        b'id="transaction-filter-fields"', 1
                    )[1].split(b"</form>", 1)[0]
                    amount_input = filter_form.split(expected, 1)[1].split(b">", 1)[0]
                    self.assertIn(
                        'value="{}"'.format(value.replace(".", ",")).encode(),
                        amount_input,
                    )
                    self.assertIn(b'placeholder="0,00"', amount_input)
                    self.assertIn("zł".encode(), filter_form)

    def test_transaction_amount_filters_reject_non_decimal_values(self):
        for field in ("amount_min", "amount_max"):
            for value in (
                "1e2",
                "1,2,3",
                "12,,00,,,aa",
                "1,234",
                "-1.234",
                "2,",
                ",5",
                "+3",
                "1 000",
                " 1",
                "1 ",
                "12abc",
            ):
                with self.subTest(field=field, value=value):
                    response = self.client.get(
                        "/", query_string={"year": 2026, field: value}
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(
                        b"Enter valid minimum and maximum amounts", response.data
                    )

    def test_duplicate_badge_appears_after_description(self):
        duplicate = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        other = "20.11.2026\tTransport\tEssential\t3,00\tBus\n"
        import_normalized_csv(self.database_path, duplicate * 2 + other, "bank.csv")

        response = self.client.get("/?year=2026&month=11")
        table = response.data.split(b'id="transaction-pages"', 1)[1]
        self.assertNotIn(b"<th>Review</th>", table)
        self.assertEqual(
            table.count(
                b'<td>Shop <span class="badge duplicate">Possible duplicate</span></td>'
            ),
            2,
        )
        self.assertIn(b"<td>Bus</td>", table)
        self.assertIn(b"Review duplicates</button>", response.data)

    def test_duplicate_actions_require_confirmation_and_update_candidates(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row + row, "duplicates.csv")
        transactions = list_transactions(self.database_path, 2026, 11)
        dashboard = self.client.get("/?year=2026&month=11")
        self.assertIn(b"Possible duplicate", dashboard.data)
        self.assertIn(b"Review duplicates", dashboard.data)
        self.assertIn(b'name="keep_id"', dashboard.data)
        self.assertNotIn(b'class="duplicate-review-actions"', dashboard.data)

        rejected = self.client.post(
            "/transactions/{}/duplicate".format(transactions[1].id),
            data={"action": "remove", "year": "2026", "month": "11"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(len(list_transactions(self.database_path, 2026, 11)), 2)

        kept = self.client.post(
            "/transactions/{}/duplicate".format(transactions[0].id),
            data={"action": "keep", "year": "2026", "month": "11"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(kept.status_code, 200)
        self.assertEqual(kept.get_json(), {"status": "kept"})
        reviewed = list_transactions(self.database_path, 2026, 11)
        self.assertFalse(reviewed[0].duplicate_candidate)
        self.assertTrue(reviewed[1].duplicate_candidate)

        removed = self.client.post(
            "/transactions/{}/duplicate".format(reviewed[1].id),
            data={
                "action": "remove",
                "remove_confirmed": "yes",
                "year": "2026",
                "month": "11",
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            follow_redirects=True,
        )
        self.assertEqual(removed.status_code, 200)
        self.assertNotIn(b"Possible duplicate", removed.data)
        self.assertNotIn(b"Possible duplicate transaction removed.", removed.data)
        remaining = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0].duplicate_candidate)

    def test_duplicate_modal_respects_period_and_is_not_limited_by_page(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        other = "20.12.2026\tJedzenie\tEssential\t8,00\tOther\n"
        import_normalized_csv(self.database_path, row * 27 + other * 2, "bank.csv")

        november = self.client.get("/?year=2026&month=11&per_page=25")
        december = self.client.get("/?year=2026&month=12")
        self.assertIn(b"<strong>Warning:</strong> 27 possible duplicate", november.data)
        self.assertIn(b"27 possible duplicate transactions", november.data)
        self.assertIn(b'name="fingerprint" value="', november.data)
        self.assertEqual(november.data.count(b'name="member_id"'), 27)
        self.assertNotIn(b">Other</dd>", november.data)
        self.assertEqual(december.data.count(b'name="member_id"'), 2)
        self.assertIn(b">Other</dd>", december.data)

    def test_duplicate_modal_starts_with_one_group_and_navigation(self):
        first = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        second = "21.11.2026\tJedzenie\tEssential\t8,00\tOther\n"
        import_normalized_csv(self.database_path, first * 2 + second * 2, "bank.csv")

        dashboard = self.client.get("/?year=2026&month=11")

        self.assertIn(b"Group 1 of 2", dashboard.data)
        self.assertIn(b'data-duplicate-navigation="-1" disabled', dashboard.data)
        self.assertIn(b'data-duplicate-navigation="1" >Next', dashboard.data)
        self.assertEqual(dashboard.data.count(b" hidden>\n                  <input"), 1)

    def test_duplicate_group_review_requires_confirmation_and_rejects_stale_data(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "first.csv")
        members = [str(item.id) for item in list_transactions(self.database_path, 2026)]
        headers = {"X-Requested-With": "XMLHttpRequest"}
        group = list_duplicate_groups(self.database_path, 2026)[0]
        data = {
            "fingerprint": group.fingerprint,
            "recovery_revision": group.recovery_revision,
            "member_id": members,
            "keep_id": [members[0]],
        }

        rejected = self.client.post(
            "/transactions/duplicates/review", data=data, headers=headers
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)
        data["remove_confirmed"] = "yes"
        import_normalized_csv(self.database_path, row, "second.csv")
        stale = self.client.post(
            "/transactions/duplicates/review", data=data, headers=headers
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 3)
        data["member_id"] = [
            str(item.id) for item in list_transactions(self.database_path, 2026)
        ]
        accepted = self.client.post(
            "/transactions/duplicates/review", data=data, headers=headers
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.get_json(), {"status": "reviewed"})
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)

    def test_old_duplicate_review_is_rejected_after_restoring_reused_ids(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        group = list_duplicate_groups(self.database_path, 2026)[0]
        members = [str(item.id) for item in group.transactions]
        headers = {"X-Requested-With": "XMLHttpRequest"}
        data = {
            "fingerprint": group.fingerprint,
            "recovery_revision": group.recovery_revision,
            "member_id": members,
            "remove_confirmed": "yes",
        }
        removed = self.client.post(
            "/transactions/duplicates/review", data=data, headers=headers
        )
        self.assertEqual(removed.status_code, 200)
        removal = list_removed_duplicates(self.database_path)[0]
        restored = self.client.post(
            "/data/recovery/{}".format(removal.id),
            data={"action": "restore"},
            headers=headers,
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(
            [str(item.id) for item in list_transactions(self.database_path, 2026)],
            members,
        )

        stale = self.client.post(
            "/transactions/duplicates/review", data=data, headers=headers
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)

    def test_removed_duplicate_recovery_is_available_in_settings_and_updates_totals(
        self,
    ):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 3, "bank.csv")
        group = list_duplicate_groups(self.database_path, 2026)[0]
        members = [str(item.id) for item in group.transactions]
        self.client.post(
            "/transactions/duplicates/review",
            data={
                "year": "2026",
                "month": "11",
                "fingerprint": group.fingerprint,
                "recovery_revision": group.recovery_revision,
                "member_id": members,
                "keep_id": [members[0]],
                "remove_confirmed": "yes",
            },
        )
        removed = list_removed_duplicates(self.database_path)[0]
        dashboard = self.client.get("/?year=2026&month=11")
        self.assertIn(b'id="data-recovery"', dashboard.data)
        self.assertIn(b"Restore group", dashboard.data)
        self.assertIn(b"Delete group permanently", dashboard.data)
        self.assertIn(b"bank.csv", dashboard.data)
        self.assertIn(b"14,70", dashboard.data)
        self.assertNotIn(b"Review duplicates</button>", dashboard.data)

        restored = self.client.post(
            "/data/recovery/{}".format(removed.id),
            data={"action": "restore", "transaction_id": removed.transactions[0].id},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.get_json(), {"message": "1 transaction(s) restored."})
        refreshed = self.client.get("/?year=2026&month=11")
        self.assertIn(b"29,40", refreshed.data)
        self.assertIn(b"Review duplicates</button>", refreshed.data)
        self.assertEqual(
            len(list_removed_duplicates(self.database_path)[0].transactions), 1
        )

        rejected = self.client.post(
            "/data/recovery/{}".format(removed.id),
            data={"action": "delete"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(len(list_removed_duplicates(self.database_path)), 1)
        deleted = self.client.post(
            "/data/recovery/{}".format(removed.id),
            data={"action": "delete", "delete_confirmed": "yes"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(list_removed_duplicates(self.database_path), [])
        self.assertEqual(len(list_transactions(self.database_path, 2026, 11)), 2)

    def test_ambiguous_rows_wait_for_a_dashboard_decision(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tUnknown merchant\n",
            "",
            ["bank.csv"],
        )

        dashboard = self.client.get("/?year=2026&month=11")

        self.assertIn(b"Ambiguous transactions", dashboard.data)
        self.assertIn(b"Unknown merchant", dashboard.data)
        self.assertIn(b"Choose category", dashboard.data)
        self.assertIn(b"Choose priority", dashboard.data)
        self.assertIn(b"<th>Category</th>", dashboard.data)
        self.assertNotIn(b"Suggested category", dashboard.data)
        self.assertIn(b'class="review-category-column"', dashboard.data)
        self.assertIn(b'class="review-decision-column"', dashboard.data)
        self.assertIn(b"Add transaction", dashboard.data)
        self.assertIn(b"Ignore", dashboard.data)
        self.assertIn(b'class="review-actions"', dashboard.data)
        self.assertIn(b'class="review-action-icon"', dashboard.data)
        self.assertIn(b'aria-label="Add transaction"', dashboard.data)
        self.assertIn(b'aria-label="Ignore transaction"', dashboard.data)
        self.assertIn(b"dashboard.js", dashboard.data)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_bulk_ignore_resolves_only_selected_ambiguous_rows(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tFirst\n"
            "21.11.2026\tAmbiguous\t=\t5,00\tSecond\n"
            "22.11.2026\tAmbiguous\t=\t3,00\tLeave pending\n",
            "",
            ["bank.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)

        response = self.client.post(
            "/ambiguous/bulk",
            json={
                "action": "ignore",
                "decisions": [{"id": pending[0].id}, {"id": pending[1].id}],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"status": "ignore", "resolved_ids": [pending[0].id, pending[1].id]},
        )
        self.assertEqual(
            [row.description for row in list_pending_ambiguous(self.database_path)],
            ["Leave pending"],
        )
        self.assertIn(b"Select all", self.client.get("/").data)
        self.assertIn(b"Accept selected", self.client.get("/").data)

    def test_bulk_accept_uses_each_selected_rows_category_and_priority(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tFirst\n"
            "21.11.2026\tAmbiguous\t=\t5,00\tSecond\n"
            "22.11.2026\tAmbiguous\t=\t3,00\tLeave pending\n",
            "",
            ["bank.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)

        response = self.client.post(
            "/ambiguous/bulk",
            json={
                "action": "classify",
                "decisions": [
                    {
                        "id": pending[0].id,
                        "category": "Jedzenie",
                        "priority": "Essential",
                    },
                    {
                        "id": pending[1].id,
                        "category": "Transport",
                        "priority": "Nice to have",
                    },
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"status": "classify", "resolved_ids": [pending[0].id, pending[1].id]},
        )
        self.assertEqual(
            [row.description for row in list_pending_ambiguous(self.database_path)],
            ["Leave pending"],
        )
        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(
            [(row.description, row.category, row.priority) for row in transactions],
            [
                ("First", "Jedzenie", "Essential"),
                ("Second", "Transport", "Nice to have"),
            ],
        )

    def test_bulk_accept_requires_individual_category_and_priority_values(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tFirst\n",
            "",
            ["bank.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]

        response = self.client.post(
            "/ambiguous/bulk",
            json={
                "action": "classify",
                "decisions": [{"id": ambiguous.id, "category": "Jedzenie"}],
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json(),
            {"error": "Choose a category and priority for each accepted row."},
        )
        self.assertEqual(len(list_pending_ambiguous(self.database_path)), 1)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_ambiguous_review_action_classifies_and_ignores_rows(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tTo classify\n"
            "21.11.2026\tAmbiguous\t=\t5,00\tTo ignore\n",
            "",
            ["bank.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)

        classified = self.client.post(
            "/ambiguous/{}".format(pending[0].id),
            data={
                "action": "classify",
                "category": "Jedzenie",
                "priority": "Essential",
                "year": "2026",
                "month": "11",
            },
        )
        ignored = self.client.post(
            "/ambiguous/{}".format(pending[1].id),
            data={"action": "ignore", "year": "2026", "month": "11"},
        )

        self.assertEqual(classified.status_code, 302)
        self.assertEqual(ignored.status_code, 302)
        self.assertEqual(list_pending_ambiguous(self.database_path), [])
        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].category, "Jedzenie")
        self.assertEqual(transactions[0].description, "To classify")

    def test_async_ignore_resolves_row_without_redirecting(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tTo ignore\n",
            "",
            ["bank.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]

        response = self.client.post(
            "/ambiguous/{}".format(ambiguous.id),
            data={"action": "ignore", "year": "2026", "month": "11"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ignored"})
        self.assertEqual(list_pending_ambiguous(self.database_path), [])

    def test_async_classification_returns_updated_dashboard(self):
        import_converter_outputs(
            self.database_path,
            "",
            "20.11.2026\tAmbiguous\t=\t10,00\tTo classify\n",
            "",
            ["bank.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]

        response = self.client.post(
            "/ambiguous/{}".format(ambiguous.id),
            data={
                "action": "classify",
                "category": "Jedzenie",
                "priority": "Essential",
                "year": "2026",
                "month": "11",
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"To classify", response.data)
        self.assertIn(b"10,00", response.data)
        self.assertNotIn(b"Ambiguous transaction classified and added.", response.data)
        self.assertNotIn(b"Ambiguous transactions", response.data)
        self.assertEqual(list_pending_ambiguous(self.database_path), [])

    def test_invalid_original_upload_shows_error_without_converter_run(self):
        response = self.client.post(
            "/import",
            data={"files": (io.BytesIO(b"not csv"), "invalid.txt")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/")
        self.assertIn(b"Only original .csv bank exports", dashboard.data)

    def test_clear_data_requires_confirmation_and_preserves_budget_settings(self):
        import_converter_outputs(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "21.11.2026\tAmbiguous\t=\t5,00\tReview\n",
            "",
            ["bank.csv"],
        )
        save_budget_defaults(self.database_path, 500000, 400000, 200000, 321400)
        save_year_settings(self.database_path, 2026, 75000, 330000)

        rejected = self.client.post("/data/clear", data={})
        self.assertEqual(rejected.status_code, 302)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)

        cleared = self.client.post("/data/clear", data={"confirm": "yes"})
        self.assertEqual(cleared.status_code, 302)
        self.assertEqual(list_transactions(self.database_path, 2026), [])
        self.assertEqual(list_pending_ambiguous(self.database_path), [])
        self.assertEqual(
            get_year_settings(self.database_path, 2026).opening_balance_minor, 75000
        )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 1).salary_one_minor,
            500000,
        )
        dashboard = self.client.get("/")
        self.assertIn(b"Budget settings were kept", dashboard.data)

    def test_budget_forms_save_defaults_year_settings_and_overrides(self):
        defaults_response = self.client.post(
            "/budget/defaults",
            data={
                "year": "2026",
                "month": "2",
                "salary_one": "5000.00",
                "salary_two": "3000.00",
                "mortgage": "2000.00",
                "forecast": "3214.00",
            },
        )
        year_response = self.client.post(
            "/budget/year",
            data={
                "year": "2026",
                "month": "2",
                "opening_balance": "1000.00",
                "forecast": "3400.00",
            },
        )
        month_response = self.client.post(
            "/budget/month",
            data={
                "year": "2026",
                "month": "2",
                "salary_one": "4500.00",
                "salary_two": "",
                "mortgage": "",
                "forecast": "3500.00",
            },
        )

        self.assertEqual(defaults_response.status_code, 302)
        self.assertEqual(year_response.status_code, 302)
        self.assertEqual(month_response.status_code, 302)
        budget = get_effective_budget(self.app.config["DATABASE_PATH"], 2026, 2)
        self.assertEqual(budget.salary_one_minor, 450000)
        self.assertEqual(budget.salary_two_minor, 300000)
        self.assertEqual(budget.mortgage_minor, 200000)
        self.assertEqual(budget.forecast_minor, 350000)
        self.assertEqual(budget.opening_balance_minor, 100000)

    def test_income_editor_preserves_monthly_forecast(self):
        save_monthly_overrides(self.database_path, 2026, 2, 10000, 20000, 30000, 40000)
        response = self.client.post(
            "/budget/month/income",
            data={
                "year": "2026",
                "month": "2",
                "salary_one": "150.00",
                "salary_two": "",
                "mortgage": "350.00",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Monthly income and mortgage saved.", response.data)
        budget = get_effective_budget(self.database_path, 2026, 2)
        self.assertEqual(budget.salary_one_minor, 15000)
        self.assertEqual(budget.salary_two_minor, 0)
        self.assertEqual(budget.mortgage_minor, 35000)
        self.assertEqual(budget.forecast_minor, 40000)

    def test_inline_income_edit_saves_together_and_preserves_forecast(self):
        save_budget_defaults(self.database_path, 10000, 20000, 30000, 40000)
        save_monthly_overrides(self.database_path, 2026, 2, 11000, 22000, 33000, 44000)
        dashboard = self.client.get("/?year=2026&month=2")
        self.assertEqual(
            dashboard.data.count(b'aria-label="Edit income and mortgage"'), 1
        )
        for field in ("salary_one", "salary_two", "mortgage"):
            self.assertIn(
                ('name="{}" type="number"'.format(field)).encode(),
                dashboard.data,
            )
        self.assertIn(b'<noscript><details class="income-edit">', dashboard.data)
        response = self.client.post(
            "/budget/month/income",
            data={
                "year": "2026",
                "month": "2",
                "salary_one": "150.00",
                "salary_two": "0",
                "mortgage": "",
                "filter_description": "shop",
                "per_page": "50",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Monthly income and mortgage saved.", response.data)
        self.assertIn(b'name="per_page" data-applied="50"', response.data)
        save_budget_defaults(self.database_path, 10000, 20000, 31000, 40000)
        budget = get_effective_budget(self.database_path, 2026, 2)
        self.assertEqual(
            (
                budget.salary_one_minor,
                budget.salary_two_minor,
                budget.mortgage_minor,
                budget.forecast_minor,
            ),
            (15000, 0, 31000, 44000),
        )

    def test_inline_income_edit_rejects_invalid_requests(self):
        save_monthly_overrides(self.database_path, 2026, 2, 11000, 22000, 33000, 44000)
        for amount, message in (
            ("-1", b"Monthly overrides cannot be negative."),
            ("999999999999999999999999", b"Monthly override amount is too large."),
        ):
            with self.subTest(amount=amount):
                response = self.client.post(
                    "/budget/month/income",
                    data={
                        "year": "2026",
                        "month": "2",
                        "salary_one": "500",
                        "salary_two": amount,
                        "mortgage": "",
                    },
                    follow_redirects=True,
                )
                self.assertIn(message, response.data)
        response = self.client.post(
            "/budget/month/income",
            data={"year": "2026", "month": "2"},
            follow_redirects=True,
        )
        self.assertIn(
            b"All income and mortgage fields must be provided.", response.data
        )
        duplicate = self.client.post(
            "/budget/month/income",
            data=MultiDict(
                [
                    ("year", "2026"),
                    ("month", "2"),
                    ("salary_one", "1"),
                    ("salary_one", "2"),
                    ("salary_two", "1"),
                    ("mortgage", "1"),
                ]
            ),
            follow_redirects=True,
        )
        self.assertIn(
            b"All income and mortgage fields must be provided.", duplicate.data
        )
        budget = get_effective_budget(self.database_path, 2026, 2)
        self.assertEqual(
            (
                budget.salary_one_minor,
                budget.salary_two_minor,
                budget.mortgage_minor,
                budget.forecast_minor,
            ),
            (11000, 22000, 33000, 44000),
        )

    def test_year_monthly_overrides_save_multiple_months_atomically(self):
        save_budget_defaults(self.database_path, 10000, 20000, 30000, 40000)
        save_monthly_overrides(self.database_path, 2026, 2, 11000, None, None, 45000)
        data = {"year": "2026"}
        for month in range(1, 13):
            for name in ("salary_one", "salary_two", "mortgage", "forecast"):
                data["{}_{}".format(name, month)] = ""
        data["salary_one_2"] = "120.00"
        data["forecast_2"] = "500.00"
        data["mortgage_3"] = "350.00"
        data["forecast_12"] = "-1"
        rejected = self.client.post("/budget/months", data=data, follow_redirects=True)
        self.assertIn(b"Monthly overrides cannot be negative", rejected.data)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).salary_one_minor, 11000
        )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 3).mortgage_minor, 30000
        )

        data["forecast_12"] = "999999999999999999999999999999"
        oversized = self.client.post("/budget/months", data=data, follow_redirects=True)
        self.assertIn(b"Monthly override amount is too large.", oversized.data)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).salary_one_minor, 11000
        )

        data["forecast_12"] = ""
        saved = self.client.post("/budget/months", data=data, follow_redirects=True)
        self.assertIn(b"Monthly overrides saved.", saved.data)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).salary_one_minor, 12000
        )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).forecast_minor, 50000
        )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 3).mortgage_minor, 35000
        )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 3).salary_one_minor, 10000
        )

        del data["forecast_12"]
        missing = self.client.post("/budget/months", data=data, follow_redirects=True)
        self.assertIn(b"All monthly override fields must be provided.", missing.data)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).forecast_minor, 50000
        )

    def test_rejects_invalid_month_selection(self):
        response = self.client.get("/?year=2026&month=13")

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()

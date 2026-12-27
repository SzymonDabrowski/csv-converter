import io
import os
import tempfile
import unittest

from dashboard.finance import get_effective_budget
from dashboard.store import import_normalized_csv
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

    def test_dashboard_renders_local_year_month_and_forecast_views(self):
        import_normalized_csv(
            self.database_path,
            "02.02.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "out_combined.csv",
        )
        response = self.client.get("/?year=2026&month=2")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Spending overview", response.data)
        self.assertIn(b"February", response.data)
        self.assertIn(b"3 214,00", response.data)
        self.assertIn(b"Spending by category and priority", response.data)
        self.assertIn(b"Essential", response.data)
        self.assertIn(b"Cumulative savings", response.data)
        self.assertIn(b"Monthly balance", response.data)
        self.assertIn(b"Cumulative total", response.data)
        self.assertIn(b"Dorotka", response.data)
        self.assertIn(b"Szymon", response.data)
        self.assertIn(b"Kredyt", response.data)
        self.assertNotIn("średnio na dzień".encode("utf-8"), response.data.lower())
        self.assertNotIn(b"https://", response.data)

    def test_year_view_has_spending_and_projected_savings_charts(self):
        response = self.client.get("/?year=2027")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Monthly spending", response.data)
        self.assertIn(b"Cumulative savings", response.data)
        self.assertIn(b"forecast-line", response.data)
        self.assertIn(b"Forecast", response.data)

    def test_import_route_keeps_duplicate_rows_visible_in_dashboard(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        response = self.client.post(
            "/import",
            data={"file": (io.BytesIO((row + row).encode("utf-8")), "out.csv")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/?year=2026&month=11")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Possible duplicate", dashboard.data)
        self.assertIn(b"14,70", dashboard.data)

    def test_invalid_import_shows_error_without_storing_partial_rows(self):
        content = (
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
            "bad-date\tTransport\tEssential\t8,00\tTrain\n"
        )
        response = self.client.post(
            "/import",
            data={"file": (io.BytesIO(content.encode("utf-8")), "invalid.csv")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/?year=2026&month=11")
        self.assertIn(b"Invalid date", dashboard.data)
        self.assertIn(b"0 row(s)", dashboard.data)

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

    def test_rejects_invalid_month_selection(self):
        response = self.client.get("/?year=2026&month=13")

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()

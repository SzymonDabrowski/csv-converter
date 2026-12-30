import os
import tempfile
import unittest
from datetime import date

from dashboard.finance import (
    MonthlyOverrides,
    build_spending_matrix,
    calculate_year,
    get_effective_budget,
    get_year_settings,
    save_budget_defaults,
    save_monthly_overrides,
    save_year_monthly_overrides,
    save_year_settings,
)
from dashboard.store import TransactionRow, import_normalized_csv, set_period_complete


class DashboardFinanceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "dashboard.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_completed_period_blocks_direct_budget_edits_but_not_shared_defaults(self):
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(ValueError, "2026-02"):
            save_monthly_overrides(self.database_path, 2026, 2, 1, 2, 3, 4)
        with self.assertRaisesRegex(ValueError, "2026-02"):
            save_year_monthly_overrides(
                self.database_path,
                2026,
                [
                    MonthlyOverrides(1, 1, None, None, None),
                    MonthlyOverrides(2, 2, None, None, None),
                ],
            )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 1).salary_one_minor, 0
        )
        save_budget_defaults(self.database_path, 100, 0, 0, 0)
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 2).salary_one_minor, 100
        )
        set_period_complete(self.database_path, 2026, None, True)
        with self.assertRaisesRegex(ValueError, "Year 2026"):
            save_year_settings(self.database_path, 2026, 10, 20)

    def test_shared_budget_defaults_and_monthly_overrides(self):
        save_budget_defaults(
            self.database_path,
            salary_one_minor=500000,
            salary_two_minor=300000,
            mortgage_minor=200000,
            forecast_minor=321400,
        )
        save_year_settings(self.database_path, 2026, 125000, 321400)
        save_monthly_overrides(
            self.database_path,
            2026,
            2,
            salary_one_minor=450000,
            salary_two_minor=None,
            mortgage_minor=None,
            forecast_minor=400000,
        )

        january = get_effective_budget(self.database_path, 2026, 1)
        february = get_effective_budget(self.database_path, 2026, 2)

        self.assertEqual(january.salary_one_minor, 500000)
        self.assertEqual(january.salary_two_minor, 300000)
        self.assertEqual(january.mortgage_minor, 200000)
        self.assertEqual(january.forecast_minor, 321400)
        self.assertEqual(january.opening_balance_minor, 125000)
        self.assertEqual(february.salary_one_minor, 450000)
        self.assertEqual(february.salary_two_minor, 300000)
        self.assertEqual(february.mortgage_minor, 200000)
        self.assertEqual(february.forecast_minor, 400000)

    def test_2026_forecast_default_is_3214_pln(self):
        self.assertEqual(
            get_year_settings(self.database_path, 2026).forecast_minor, 321400
        )

    def test_batch_monthly_overrides_roll_back_on_database_error(self):
        save_monthly_overrides(self.database_path, 2026, 1, 10000, None, None, None)
        with self.assertRaises(OverflowError):
            save_year_monthly_overrides(
                self.database_path,
                2026,
                [
                    MonthlyOverrides(1, 20000, None, None, None),
                    MonthlyOverrides(2, 10**25, None, None, None),
                ],
            )
        self.assertEqual(
            get_effective_budget(self.database_path, 2026, 1).salary_one_minor, 10000
        )

    def test_spending_matrix_totals_by_category_and_priority(self):
        matrix = build_spending_matrix(
            [
                TransactionRow(
                    1, "2026-01-05", "Jedzenie", "Essential", 1250, "Shop", False
                ),
                TransactionRow(
                    2, "2026-01-06", "Jedzenie", "Have to have", 250, "Shop", False
                ),
                TransactionRow(
                    3, "2026-01-07", "Transport", "Nice to have", 500, "Train", False
                ),
            ]
        )

        self.assertEqual(
            matrix.priorities,
            ["Essential", "Have to have", "Nice to have", "Shouldn't have"],
        )
        self.assertEqual(
            [row.category for row in matrix.rows], ["Jedzenie", "Transport"]
        )
        self.assertEqual(matrix.rows[0].total_minor, 1500)
        self.assertEqual(matrix.totals_by_priority["Essential"], 1250)
        self.assertEqual(matrix.totals_by_priority["Have to have"], 250)
        self.assertEqual(matrix.total_minor, 2000)

    def test_calculates_month_balance_and_running_annual_total(self):
        save_budget_defaults(
            self.database_path,
            salary_one_minor=500000,
            salary_two_minor=300000,
            mortgage_minor=200000,
            forecast_minor=321400,
        )
        save_year_settings(self.database_path, 2026, 100000, 321400)
        import_normalized_csv(
            self.database_path,
            "05.01.2026\tJedzenie\tEssential\t1000,00\tGroceries\n",
            "out_combined.csv",
        )

        year = calculate_year(self.database_path, 2026, today=date(2026, 1, 15))

        january = year[0].summary
        february = year[1].summary
        self.assertEqual(january.spending_minor, 100000)
        self.assertEqual(january.balance_minor, 500000)
        self.assertEqual(january.annual_total_minor, 600000)
        self.assertFalse(january.is_forecast)
        self.assertEqual(february.spending_minor, 278600)
        self.assertEqual(february.balance_minor, 321400)
        self.assertEqual(february.annual_total_minor, 921400)
        self.assertTrue(february.is_forecast)
        self.assertEqual(year[0].spending_by_category, {"Jedzenie": 100000})

    def test_current_month_keeps_actual_savings_and_is_in_progress(self):
        save_budget_defaults(self.database_path, 500000, 0, 0, 100000)
        import_normalized_csv(
            self.database_path,
            "05.01.2030\tJedzenie\tEssential\t1000,00\tGroceries\n",
            "out_combined.csv",
        )

        year = calculate_year(self.database_path, 2030, today=date(2030, 1, 15))
        january = year[0].summary

        self.assertTrue(january.in_progress)
        self.assertFalse(january.is_forecast)
        self.assertEqual(january.balance_minor, 400000)
        self.assertFalse(year[1].summary.in_progress)


if __name__ == "__main__":
    unittest.main()

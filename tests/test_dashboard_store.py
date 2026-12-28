import os
import tempfile
import unittest

from dashboard.store import (
    import_converter_outputs,
    import_normalized_csv,
    list_pending_ambiguous,
    list_transactions,
    resolve_ambiguous,
)


class DashboardStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "dashboard.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_imports_tab_separated_converter_output_and_lists_by_month(self):
        summary = import_normalized_csv(
            self.database_path,
            "31.01.2026\tJedzenie\tEssential\t14,70\tShop\n"
            "01.02.2026\tTransport\tHave to have\t8,0\tTrain\n",
            "out_combined.csv",
        )

        self.assertEqual(summary.imported_count, 2)
        self.assertEqual(summary.duplicate_candidate_count, 0)
        january = list_transactions(self.database_path, 2026, 1)
        self.assertEqual(len(january), 1)
        self.assertEqual(january[0].transaction_date, "2026-01-31")
        self.assertEqual(january[0].amount_minor, 1470)
        self.assertEqual(january[0].description, "Shop")
        self.assertEqual(len(list_transactions(self.database_path, 2026, 2)), 1)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)

    def test_keeps_duplicate_candidates_visible_within_and_across_imports(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        first = import_normalized_csv(self.database_path, row + row, "first.csv")

        self.assertEqual(first.imported_count, 2)
        self.assertEqual(first.duplicate_candidate_count, 2)
        self.assertTrue(
            all(
                transaction.duplicate_candidate
                for transaction in list_transactions(self.database_path, 2026, 11)
            )
        )

        second = import_normalized_csv(self.database_path, row, "second.csv")
        self.assertEqual(second.imported_count, 1)
        self.assertEqual(second.duplicate_candidate_count, 1)
        self.assertEqual(
            sum(
                transaction.duplicate_candidate
                for transaction in list_transactions(self.database_path, 2026, 11)
            ),
            3,
        )

    def test_rejects_invalid_input_without_partially_importing_rows(self):
        with self.assertRaisesRegex(ValueError, "Invalid date"):
            import_normalized_csv(
                self.database_path,
                "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
                "not-a-date\tTransport\tEssential\t8,00\tTrain\n",
                "invalid.csv",
            )

        self.assertFalse(os.path.exists(self.database_path))

    def test_rejects_comma_delimited_input(self):
        with self.assertRaisesRegex(ValueError, "five tab-separated columns"):
            import_normalized_csv(
                self.database_path,
                "20.11.2026,Jedzenie,Essential,14.70,Shop\n",
                "comma.csv",
            )

    def test_converter_outputs_import_regular_queue_ambiguous_and_exclude_ignored(self):
        result = import_converter_outputs(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "21.11.2026\tAmbiguous\t=\t-5,00\tUnknown source\n",
            "22.11.2026\tIgnored\t=\t100,00\tInternal transfer\n",
            ["bank-export.csv"],
        )

        self.assertEqual(result.imported_count, 1)
        self.assertEqual(result.pending_ambiguous_count, 1)
        self.assertEqual(result.ignored_count, 1)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)
        pending = list_pending_ambiguous(self.database_path)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].amount_minor, -500)
        self.assertEqual(pending[0].description, "Unknown source")

    def test_classifying_ambiguous_row_adds_transaction_and_resolves_queue(self):
        import_converter_outputs(
            self.database_path,
            "",
            "21.11.2026\tAmbiguous\t=\t-5,00\tRefund\n",
            "",
            ["bank-export.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]

        self.assertTrue(
            resolve_ambiguous(
                self.database_path,
                ambiguous.id,
                "classify",
                "Jedzenie",
                "Essential",
            )
        )
        self.assertEqual(list_pending_ambiguous(self.database_path), [])
        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].amount_minor, -500)
        self.assertEqual(transactions[0].category, "Jedzenie")

    def test_ignoring_ambiguous_row_keeps_it_out_of_transactions(self):
        import_converter_outputs(
            self.database_path,
            "",
            "21.11.2026\tAmbiguous\t=\t5,00\tUnknown\n",
            "",
            ["bank-export.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]

        self.assertTrue(resolve_ambiguous(self.database_path, ambiguous.id, "ignore"))
        self.assertEqual(list_pending_ambiguous(self.database_path), [])
        self.assertEqual(list_transactions(self.database_path, 2026), [])


if __name__ == "__main__":
    unittest.main()

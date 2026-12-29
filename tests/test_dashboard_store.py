import os
import tempfile
import unittest

from dashboard.finance import (
    get_effective_budget,
    get_year_settings,
    save_budget_defaults,
    save_monthly_overrides,
    save_year_settings,
)
from dashboard.store import (
    DuplicateReviewConflict,
    add_manual_transaction,
    clear_imported_data,
    import_converter_outputs,
    import_normalized_csv,
    list_duplicate_groups,
    list_pending_ambiguous,
    list_transactions,
    resolve_ambiguous,
    resolve_ambiguous_bulk,
    resolve_duplicate_candidate,
    resolve_duplicate_group,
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

    def test_manual_transaction_marks_matching_import_as_duplicate_candidate(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row, "bank.csv")

        add_manual_transaction(
            self.database_path,
            "2026-11-20",
            "Jedzenie",
            "Essential",
            1470,
            " Shop ",
        )

        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(transactions), 2)
        self.assertTrue(all(item.duplicate_candidate for item in transactions))
        self.assertEqual(transactions[1].description, "Shop")

    def test_keep_marks_only_selected_duplicate_candidate_as_reviewed(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row + row, "duplicates.csv")
        transactions = list_transactions(self.database_path, 2026, 11)

        self.assertTrue(
            resolve_duplicate_candidate(self.database_path, transactions[0].id, "keep")
        )

        reviewed = list_transactions(self.database_path, 2026, 11)
        self.assertFalse(reviewed[0].duplicate_candidate)
        self.assertTrue(reviewed[1].duplicate_candidate)
        self.assertFalse(
            resolve_duplicate_candidate(self.database_path, transactions[0].id, "keep")
        )

    def test_removing_duplicate_clears_warning_when_only_one_match_remains(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row + row, "duplicates.csv")
        transactions = list_transactions(self.database_path, 2026, 11)

        self.assertTrue(
            resolve_duplicate_candidate(
                self.database_path, transactions[0].id, "remove"
            )
        )

        remaining = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0].duplicate_candidate)

    def test_removing_one_of_three_duplicates_keeps_other_candidates_flagged(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 3, "duplicates.csv")
        transactions = list_transactions(self.database_path, 2026, 11)

        self.assertTrue(
            resolve_duplicate_candidate(
                self.database_path, transactions[0].id, "remove"
            )
        )

        remaining = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(len(remaining), 2)
        self.assertTrue(all(item.duplicate_candidate for item in remaining))

    def test_duplicate_groups_include_previously_kept_matches_and_respect_period(self):
        november = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        december = "20.12.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, november * 2, "first.csv")
        import_normalized_csv(self.database_path, december * 2, "second.csv")
        first_id = list_transactions(self.database_path, 2026, 11)[0].id
        resolve_duplicate_candidate(self.database_path, first_id, "keep")

        groups = list_duplicate_groups(self.database_path, 2026, 11)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].transactions), 2)
        self.assertEqual(groups[0].transactions[0].id, first_id)
        self.assertEqual(groups[0].transactions[0].source_file, "first.csv")
        self.assertEqual(len(list_duplicate_groups(self.database_path, 2026)), 2)
        self.assertEqual(list_duplicate_groups(self.database_path, 2027), [])

    def test_duplicate_group_can_keep_all_some_or_none(self):
        for day, kept_count in ((1, 3), (2, 1), (3, 0)):
            with self.subTest(kept_count=kept_count):
                row = "{:02d}.11.2026\tJedzenie\tEssential\t14,70\tShop\n".format(day)
                import_normalized_csv(self.database_path, row * 3, "duplicates.csv")
                group = list_duplicate_groups(self.database_path, 2026, 11)[0]
                member_ids = [item.id for item in group.transactions]
                resolve_duplicate_group(
                    self.database_path,
                    group.fingerprint,
                    member_ids,
                    member_ids[:kept_count],
                    remove_confirmed=True,
                )
                remaining = [
                    item
                    for item in list_transactions(self.database_path, 2026, 11)
                    if item.id in member_ids
                ]
                self.assertEqual(len(remaining), kept_count)
                self.assertTrue(all(not item.duplicate_candidate for item in remaining))
                self.assertEqual(
                    list_duplicate_groups(self.database_path, 2026, 11), []
                )

    def test_duplicate_group_rejects_unconfirmed_invalid_and_stale_decisions(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "first.csv")
        members = [item.id for item in list_transactions(self.database_path, 2026)]
        fingerprint = list_duplicate_groups(self.database_path, 2026)[0].fingerprint

        with self.assertRaisesRegex(ValueError, "Confirm removal"):
            resolve_duplicate_group(self.database_path, fingerprint, members, [], False)
        with self.assertRaisesRegex(ValueError, "Invalid duplicate"):
            resolve_duplicate_group(
                self.database_path, fingerprint, members, [9999], True
            )
        with self.assertRaisesRegex(ValueError, "Invalid duplicate"):
            resolve_duplicate_group(
                self.database_path, fingerprint, [9223372036854775808], [], True
            )
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(self.database_path, "wrong", members, [], True)
        import_normalized_csv(self.database_path, row, "second.csv")
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(self.database_path, fingerprint, members, [], True)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 3)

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

    def test_bulk_classifies_selected_rows_with_their_individual_values(self):
        import_converter_outputs(
            self.database_path,
            "",
            "21.11.2026\tAmbiguous\t=\t5,00\tFirst\n"
            "22.11.2026\tAmbiguous\t=\t6,00\tSecond\n"
            "23.11.2026\tAmbiguous\t=\t7,00\tLeave pending\n",
            "",
            ["bank-export.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)
        decisions = [
            (pending[0].id, "classify", "Jedzenie", "Essential"),
            (pending[1].id, "classify", "Transport", "Nice to have"),
        ]

        resolved = resolve_ambiguous_bulk(self.database_path, decisions)

        self.assertEqual(resolved, [pending[0].id, pending[1].id])
        remaining = list_pending_ambiguous(self.database_path)
        self.assertEqual([row.description for row in remaining], ["Leave pending"])
        transactions = list_transactions(self.database_path, 2026, 11)
        self.assertEqual(
            [(row.description, row.category, row.priority) for row in transactions],
            [
                ("First", "Jedzenie", "Essential"),
                ("Second", "Transport", "Nice to have"),
            ],
        )

    def test_bulk_ignore_resolves_only_selected_rows(self):
        import_converter_outputs(
            self.database_path,
            "",
            "21.11.2026\tAmbiguous\t=\t5,00\tFirst\n"
            "22.11.2026\tAmbiguous\t=\t6,00\tSecond\n"
            "23.11.2026\tAmbiguous\t=\t7,00\tLeave pending\n",
            "",
            ["bank-export.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)

        resolved = resolve_ambiguous_bulk(
            self.database_path,
            [
                (pending[0].id, "ignore", None, None),
                (pending[1].id, "ignore", None, None),
            ],
        )

        self.assertEqual(resolved, [pending[0].id, pending[1].id])
        self.assertEqual(
            [row.description for row in list_pending_ambiguous(self.database_path)],
            ["Leave pending"],
        )
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_bulk_classification_rolls_back_if_a_decision_is_invalid(self):
        import_converter_outputs(
            self.database_path,
            "",
            "21.11.2026\tAmbiguous\t=\t5,00\tFirst\n"
            "22.11.2026\tAmbiguous\t=\t6,00\tSecond\n",
            "",
            ["bank-export.csv"],
        )
        pending = list_pending_ambiguous(self.database_path)

        with self.assertRaisesRegex(ValueError, "valid transaction category"):
            resolve_ambiguous_bulk(
                self.database_path,
                [
                    (pending[0].id, "classify", "Jedzenie", "Essential"),
                    (pending[1].id, "classify", "Invalid", "Essential"),
                ],
            )

        self.assertEqual(len(list_pending_ambiguous(self.database_path)), 2)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_clear_removes_imports_and_review_history_but_not_budget_settings(self):
        import_converter_outputs(
            self.database_path,
            "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n",
            "21.11.2026\tAmbiguous\t=\t5,00\tReview\n",
            "22.11.2026\tIgnored\t=\t2,00\tTransfer\n",
            ["bank.csv"],
        )
        ambiguous = list_pending_ambiguous(self.database_path)[0]
        resolve_ambiguous(self.database_path, ambiguous.id, "ignore")
        save_budget_defaults(self.database_path, 500000, 400000, 200000, 321400)
        save_year_settings(self.database_path, 2026, 75000, 330000)
        save_monthly_overrides(self.database_path, 2026, 11, 450000, None, None, 340000)

        cleared = clear_imported_data(self.database_path)

        self.assertEqual(cleared.transaction_count, 1)
        self.assertEqual(cleared.ambiguous_count, 1)
        self.assertEqual(list_transactions(self.database_path, 2026), [])
        self.assertEqual(list_pending_ambiguous(self.database_path), [])
        self.assertEqual(
            get_year_settings(self.database_path, 2026).opening_balance_minor, 75000
        )
        budget = get_effective_budget(self.database_path, 2026, 11)
        self.assertEqual(budget.salary_one_minor, 450000)
        self.assertEqual(budget.salary_two_minor, 400000)
        self.assertEqual(budget.mortgage_minor, 200000)
        self.assertEqual(budget.forecast_minor, 340000)


if __name__ == "__main__":
    unittest.main()

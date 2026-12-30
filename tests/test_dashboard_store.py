import os
import sqlite3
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
    CompletedPeriodError,
    SCHEMA,
    add_manual_transaction,
    add_manual_transactions,
    clear_imported_data,
    completed_periods,
    connect,
    delete_transaction,
    delete_transactions,
    import_converter_outputs,
    import_normalized_csv,
    list_duplicate_groups,
    list_pending_ambiguous,
    list_removed_duplicates,
    list_transactions,
    resolve_ambiguous,
    resolve_ambiguous_bulk,
    resolve_duplicate_candidate,
    resolve_duplicate_group,
    resolve_removed_duplicates,
    set_period_complete,
    update_transaction,
)


class DashboardStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "dashboard.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_bulk_delete_is_permanent_and_updates_affected_duplicate_groups(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(
            self.database_path,
            row * 2 + "21.11.2026\tTransport\tEssential\t5,00\tBus\n",
            "bank.csv",
        )
        transactions = list_transactions(self.database_path, 2026)
        delete_transactions(
            self.database_path,
            [
                (transactions[0].id, transactions[0].fingerprint),
                (transactions[2].id, transactions[2].fingerprint),
            ],
        )
        remaining = list_transactions(self.database_path, 2026)
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0].duplicate_candidate)
        self.assertEqual(list_duplicate_groups(self.database_path, 2026), [])
        self.assertEqual(list_removed_duplicates(self.database_path), [])

    def test_bulk_delete_rejects_stale_locked_and_invalid_selections_atomically(self):
        import_normalized_csv(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tOpen\n"
            "01.03.2026\tJedzenie\tEssential\t2,00\tLocked\n",
            "bank.csv",
        )
        transactions = list_transactions(self.database_path, 2026)
        selected = [(item.id, item.fingerprint) for item in transactions]
        with self.assertRaises(DuplicateReviewConflict):
            delete_transactions(
                self.database_path, [selected[0], (selected[1][0], "stale")]
            )
        set_period_complete(self.database_path, 2026, 3, True)
        with self.assertRaisesRegex(CompletedPeriodError, "2026-03"):
            delete_transactions(self.database_path, selected)
        for invalid in ([], [selected[0], selected[0]], [(True, "value")]):
            with self.assertRaises(ValueError):
                delete_transactions(self.database_path, invalid)
        self.assertEqual(list_transactions(self.database_path, 2026), transactions)

    def test_permanent_deletion_updates_duplicate_review_without_archiving(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        original_group = list_duplicate_groups(self.database_path, 2026)[0]
        transactions = list_transactions(self.database_path, 2026)
        delete_transaction(
            self.database_path, transactions[0].id, transactions[0].fingerprint
        )
        remaining = list_transactions(self.database_path, 2026)
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0].duplicate_candidate)
        self.assertEqual(list_duplicate_groups(self.database_path, 2026), [])
        self.assertEqual(list_removed_duplicates(self.database_path), [])
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(
                self.database_path,
                original_group.fingerprint,
                [item.id for item in original_group.transactions],
                [],
                True,
                original_group.recovery_revision,
            )
        import_normalized_csv(self.database_path, row, "again.csv")
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)

    def test_permanent_deletion_rejects_stale_and_locked_transactions(self):
        add_manual_transaction(
            self.database_path, "2026-11-20", "Jedzenie", "Essential", 100, "Shop"
        )
        transaction = list_transactions(self.database_path, 2026)[0]
        with self.assertRaises(DuplicateReviewConflict):
            delete_transaction(self.database_path, transaction.id, "stale")
        set_period_complete(self.database_path, 2026, 11, True)
        with self.assertRaisesRegex(CompletedPeriodError, "2026-11"):
            delete_transaction(
                self.database_path, transaction.id, transaction.fingerprint
            )
        self.assertEqual(list_transactions(self.database_path, 2026), [transaction])
        set_period_complete(self.database_path, 2026, 11, False)
        set_period_complete(self.database_path, 2026, None, True)
        with self.assertRaisesRegex(CompletedPeriodError, "2026"):
            delete_transaction(
                self.database_path, transaction.id, transaction.fingerprint
            )
        set_period_complete(self.database_path, 2026, None, False)
        delete_transaction(self.database_path, transaction.id, transaction.fingerprint)
        with self.assertRaises(DuplicateReviewConflict):
            delete_transaction(
                self.database_path, transaction.id, transaction.fingerprint
            )

    def test_permanent_deletion_cannot_modify_a_completed_duplicate_group(self):
        row = "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        transaction = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            transaction.id,
            transaction.fingerprint,
            "2026-03-01",
            transaction.category,
            transaction.priority,
            100,
            "Edited",
        )
        open_row = list_transactions(self.database_path, 2026, 3)[0]
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(CompletedPeriodError, "2026-02"):
            delete_transaction(self.database_path, open_row.id, open_row.fingerprint)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)

    def test_bulk_delete_rejects_locked_duplicate_component_without_partial_deletion(
        self,
    ):
        row = "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        transaction = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            transaction.id,
            transaction.fingerprint,
            "2026-03-01",
            transaction.category,
            transaction.priority,
            100,
            "Edited",
        )
        add_manual_transaction(
            self.database_path, "2026-03-02", "Transport", "Essential", 200, "Bus"
        )
        selected = [
            (item.id, item.fingerprint)
            for item in list_transactions(self.database_path, 2026, 3)
        ]
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(CompletedPeriodError, "2026-02"):
            delete_transactions(self.database_path, selected)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 3)

    def test_completion_hierarchy_preserves_month_flags_on_year_reopen(self):
        set_period_complete(self.database_path, 2026, 2, True)
        set_period_complete(self.database_path, 2026, None, True)
        with self.assertRaisesRegex(CompletedPeriodError, "Year 2026"):
            set_period_complete(self.database_path, 2026, 2, False)
        with self.assertRaisesRegex(CompletedPeriodError, "Year 2026"):
            add_manual_transaction(
                self.database_path, "2026-03-01", "Jedzenie", "Essential", 100, "Shop"
            )
        set_period_complete(self.database_path, 2026, None, False)
        self.assertEqual(completed_periods(self.database_path, 2026), {2})
        with self.assertRaisesRegex(CompletedPeriodError, "2026-02"):
            add_manual_transaction(
                self.database_path, "2026-02-01", "Jedzenie", "Essential", 100, "Shop"
            )
        set_period_complete(self.database_path, 2026, 2, False)
        add_manual_transaction(
            self.database_path, "2026-02-01", "Jedzenie", "Essential", 100, "Shop"
        )
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)

    def test_completed_period_blocks_atomic_import_and_manual_batches_and_clear(self):
        import_normalized_csv(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tExisting\n",
            "bank.csv",
        )
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(ValueError, "2026-02"):
            import_converter_outputs(
                self.database_path,
                "01.03.2026\tJedzenie\tEssential\t1,00\tNew\n",
                "02.02.2026\tAmbiguous\t=\t1,00\tPending\n",
                "",
                ["bank.csv"],
            )
        with self.assertRaisesRegex(ValueError, "2026-02"):
            add_manual_transactions(
                self.database_path,
                [
                    ("2026-03-01", "Jedzenie", "Essential", 100, "New"),
                    ("2026-02-01", "Jedzenie", "Essential", 100, "Locked"),
                ],
            )
        with self.assertRaisesRegex(ValueError, "2026-02"):
            clear_imported_data(self.database_path)
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 1)
        self.assertEqual(list_pending_ambiguous(self.database_path), [])

    def test_locked_source_and_destination_reject_edit_and_duplicate_reimport(self):
        original_row = "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n"
        import_normalized_csv(self.database_path, original_row, "bank.csv")
        original = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            original.id,
            original.fingerprint,
            "2026-03-01",
            original.category,
            original.priority,
            100,
            "Edited",
        )
        edited = list_transactions(self.database_path, 2026)[0]
        set_period_complete(self.database_path, 2026, 3, True)
        with self.assertRaisesRegex(ValueError, "2026-03"):
            import_normalized_csv(self.database_path, original_row, "again.csv")
        with self.assertRaisesRegex(ValueError, "2026-03"):
            update_transaction(
                self.database_path,
                edited.id,
                edited.fingerprint,
                "2026-04-01",
                edited.category,
                edited.priority,
                100,
                "Edited",
            )
        set_period_complete(self.database_path, 2026, 3, False)
        set_period_complete(self.database_path, 2026, 4, True)
        with self.assertRaisesRegex(ValueError, "2026-04"):
            update_transaction(
                self.database_path,
                edited.id,
                edited.fingerprint,
                "2026-04-01",
                edited.category,
                edited.priority,
                100,
                "Edited",
            )
        self.assertEqual(list_transactions(self.database_path, 2026)[0], edited)

    def test_locked_ambiguous_and_recovery_actions_are_rejected(self):
        import_converter_outputs(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n" * 2,
            "02.02.2026\tAmbiguous\t=\t1,00\tUnknown\n",
            "",
            ["bank.csv"],
        )
        group = list_duplicate_groups(self.database_path, 2026)[0]
        ids = [row.id for row in group.transactions]
        resolve_duplicate_group(
            self.database_path,
            group.fingerprint,
            ids,
            ids[:1],
            True,
            group.recovery_revision,
        )
        removed = list_removed_duplicates(self.database_path)[0]
        pending = list_pending_ambiguous(self.database_path)[0]
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(ValueError, "2026-02"):
            resolve_ambiguous(self.database_path, pending.id, "ignore")
        for action in ("restore", "delete"):
            with self.subTest(action=action), self.assertRaisesRegex(
                ValueError, "2026-02"
            ):
                resolve_removed_duplicates(
                    self.database_path, removed.id, None, action, True
                )
        self.assertEqual(len(list_removed_duplicates(self.database_path)), 1)
        self.assertEqual(len(list_pending_ambiguous(self.database_path)), 1)

    def test_locked_cross_period_duplicate_group_and_ambiguous_bulk_are_atomic(self):
        import_converter_outputs(
            self.database_path,
            "01.02.2026\tJedzenie\tEssential\t1,00\tShop\n" * 2,
            "02.02.2026\tAmbiguous\t=\t1,00\tLocked\n"
            "02.03.2026\tAmbiguous\t=\t1,00\tOpen\n",
            "",
            ["bank.csv"],
        )
        first = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            first.id,
            first.fingerprint,
            "2026-03-01",
            first.category,
            first.priority,
            100,
            "Edited",
        )
        group = list_duplicate_groups(self.database_path, 2026)[0]
        ids = [row.id for row in group.transactions]
        pending = list_pending_ambiguous(self.database_path)
        set_period_complete(self.database_path, 2026, 2, True)
        with self.assertRaisesRegex(ValueError, "2026-02"):
            resolve_duplicate_group(
                self.database_path,
                group.fingerprint,
                ids,
                ids[:1],
                True,
                group.recovery_revision,
            )
        with self.assertRaisesRegex(ValueError, "2026-02"):
            resolve_ambiguous_bulk(
                self.database_path,
                [
                    (pending[1].id, "ignore", None, None),
                    (pending[0].id, "ignore", None, None),
                ],
            )
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)
        self.assertEqual(len(list_pending_ambiguous(self.database_path)), 2)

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

    def test_edit_reimport_review_and_restore_preserve_original_fingerprint(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row, "bank.csv")
        original = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            original.id,
            original.fingerprint,
            "2027-01-03",
            "Transport",
            "Nice to have",
            -250,
            "Edited",
        )
        edited = list_transactions(self.database_path, 2027)[0]
        self.assertEqual(edited.id, original.id)
        self.assertEqual(edited.amount_minor, -250)
        self.assertEqual(list_transactions(self.database_path, 2026), [])

        import_normalized_csv(self.database_path, row, "again.csv")
        group = list_duplicate_groups(self.database_path, 2026, 11)[0]
        self.assertEqual(
            {item.description for item in group.transactions}, {"Shop", "Edited"}
        )
        self.assertEqual(len(list_duplicate_groups(self.database_path, 2027, 1)), 1)
        ids = [item.id for item in group.transactions]
        resolve_duplicate_group(
            self.database_path,
            group.fingerprint,
            ids,
            [item.id for item in group.transactions if item.description == "Shop"],
            True,
            group.recovery_revision,
        )
        removed = list_removed_duplicates(self.database_path)[0]
        resolve_removed_duplicates(
            self.database_path, removed.id, None, "restore", False
        )
        restored_group = list_duplicate_groups(self.database_path, 2026)[0]
        self.assertEqual(
            {item.description for item in restored_group.transactions},
            {"Shop", "Edited"},
        )

    def test_edit_detects_current_matches_and_rejects_stale_saves(self):
        add_manual_transaction(
            self.database_path, "2026-11-20", "Jedzenie", "Essential", 100, "First"
        )
        add_manual_transaction(
            self.database_path, "2026-11-20", "Jedzenie", "Essential", 200, "Second"
        )
        first, second = list_transactions(self.database_path, 2026)
        update_transaction(
            self.database_path,
            second.id,
            second.fingerprint,
            first.transaction_date,
            first.category,
            first.priority,
            first.amount_minor,
            first.description,
        )
        self.assertTrue(
            all(
                item.duplicate_candidate
                for item in list_transactions(self.database_path, 2026)
            )
        )
        with self.assertRaises(DuplicateReviewConflict):
            update_transaction(
                self.database_path,
                second.id,
                second.fingerprint,
                "2026-11-20",
                "Jedzenie",
                "Essential",
                300,
                "Stale",
            )
        self.assertEqual(
            len(list_duplicate_groups(self.database_path, 2026)[0].transactions), 2
        )

    def test_edit_rejects_duplicate_review_opened_before_the_edit(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        group = list_duplicate_groups(self.database_path, 2026)[0]
        member_ids = [item.id for item in group.transactions]
        transaction = list_transactions(self.database_path, 2026)[0]
        update_transaction(
            self.database_path,
            transaction.id,
            transaction.fingerprint,
            transaction.transaction_date,
            transaction.category,
            transaction.priority,
            transaction.amount_minor,
            "Edited",
        )
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(
                self.database_path,
                group.fingerprint,
                member_ids,
                member_ids[:1],
                True,
                group.recovery_revision,
            )
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)

    def test_migrates_existing_transaction_and_recovery_fingerprints(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.executescript(
                SCHEMA.replace("    original_fingerprint TEXT,\n", "")
            )
            connection.execute(
                "INSERT INTO transactions (transaction_date, category, priority, amount_minor, "
                "description, fingerprint, source_file) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    "2026-11-20",
                    "Jedzenie",
                    "Essential",
                    100,
                    "Shop",
                    "legacy",
                    "bank.csv",
                ),
            )
            connection.execute(
                "INSERT INTO removed_duplicate_transactions "
                "(id, removal_id, transaction_date, category, priority, amount_minor, "
                "description, fingerprint, source_file, imported_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "removed",
                    "group",
                    "2026-11-20",
                    "Jedzenie",
                    "Essential",
                    100,
                    "Shop",
                    "legacy",
                    "bank.csv",
                    "2026-11-20",
                ),
            )
            connection.commit()
        finally:
            connection.close()
        connection = connect(self.database_path)
        try:
            for table in ("transactions", "removed_duplicate_transactions"):
                self.assertEqual(
                    connection.execute(
                        "SELECT original_fingerprint FROM " + table
                    ).fetchone()[0],
                    "legacy",
                )
        finally:
            connection.close()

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
                    recovery_revision=group.recovery_revision,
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
        group = list_duplicate_groups(self.database_path, 2026)[0]
        fingerprint = group.fingerprint
        revision = group.recovery_revision

        with self.assertRaisesRegex(ValueError, "Confirm removal"):
            resolve_duplicate_group(
                self.database_path, fingerprint, members, [], False, revision
            )
        with self.assertRaisesRegex(ValueError, "Invalid duplicate"):
            resolve_duplicate_group(
                self.database_path, fingerprint, members, [9999], True, revision
            )
        with self.assertRaisesRegex(ValueError, "Invalid duplicate"):
            resolve_duplicate_group(
                self.database_path,
                fingerprint,
                [9223372036854775808],
                [],
                True,
                revision,
            )
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(
                self.database_path, "wrong", members, [], True, revision
            )
        import_normalized_csv(self.database_path, row, "second.csv")
        with self.assertRaises(DuplicateReviewConflict):
            resolve_duplicate_group(
                self.database_path, fingerprint, members, [], True, revision
            )
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 3)

    def test_removed_duplicates_restore_individually_and_by_group(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 3, "bank.csv")
        original_group = list_duplicate_groups(self.database_path, 2026)[0]
        members = [item.id for item in original_group.transactions]
        resolve_duplicate_group(
            self.database_path,
            original_group.fingerprint,
            members,
            members[:1],
            True,
            original_group.recovery_revision,
        )
        removed = list_removed_duplicates(self.database_path)
        self.assertEqual(len(removed), 1)
        self.assertEqual(len(removed[0].transactions), 2)
        first = removed[0].transactions[0]
        self.assertEqual(first.source_file, "bank.csv")

        add_manual_transaction(
            self.database_path, "2026-11-21", "Jedzenie", "Essential", 100, "Other"
        )
        self.assertEqual(
            resolve_removed_duplicates(
                self.database_path, removed[0].id, first.id, "restore", False
            ),
            1,
        )
        self.assertEqual(
            len(list_removed_duplicates(self.database_path)[0].transactions), 1
        )
        self.assertEqual(
            resolve_removed_duplicates(
                self.database_path, removed[0].id, None, "restore", False
            ),
            1,
        )
        self.assertEqual(list_removed_duplicates(self.database_path), [])
        restored = list_transactions(self.database_path, 2026, 11)
        matches = [item for item in restored if item.description == "Shop"]
        self.assertEqual(len(matches), 3)
        self.assertTrue(all(item.duplicate_candidate for item in matches))
        self.assertEqual(len({item.id for item in restored}), 4)
        self.assertEqual(len(list_duplicate_groups(self.database_path, 2026)), 1)
        connection = connect(self.database_path)
        try:
            sources = connection.execute(
                "SELECT source_file, imported_at FROM transactions WHERE description = ?",
                ("Shop",),
            ).fetchall()
        finally:
            connection.close()
        self.assertTrue(
            all(
                item["source_file"] == "bank.csv"
                and item["imported_at"] == first.imported_at
                for item in sources
            )
        )

    def test_removed_duplicates_require_confirmation_for_permanent_deletion(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 3, "bank.csv")
        group = list_duplicate_groups(self.database_path, 2026)[0]
        members = [item.id for item in group.transactions]
        resolve_duplicate_group(
            self.database_path,
            group.fingerprint,
            members,
            [],
            True,
            group.recovery_revision,
        )
        removed = list_removed_duplicates(self.database_path)[0]
        with self.assertRaisesRegex(ValueError, "Confirm permanent deletion"):
            resolve_removed_duplicates(
                self.database_path, removed.id, None, "delete", False
            )
        self.assertEqual(
            len(list_removed_duplicates(self.database_path)[0].transactions), 3
        )
        item = removed.transactions[0]
        self.assertEqual(
            resolve_removed_duplicates(
                self.database_path, removed.id, item.id, "delete", True
            ),
            1,
        )
        with self.assertRaises(DuplicateReviewConflict):
            resolve_removed_duplicates(
                self.database_path, removed.id, item.id, "restore", False
            )
        self.assertEqual(
            resolve_removed_duplicates(
                self.database_path, removed.id, None, "delete", True
            ),
            2,
        )
        self.assertEqual(list_removed_duplicates(self.database_path), [])
        self.assertEqual(list_transactions(self.database_path, 2026), [])

    def test_legacy_removal_is_recoverable_after_clear_and_restore_reopens_review(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        transaction = list_transactions(self.database_path, 2026)[0]
        resolve_duplicate_candidate(self.database_path, transaction.id, "remove")
        removed = list_removed_duplicates(self.database_path)[0]
        clear_imported_data(self.database_path)
        self.assertEqual(len(list_removed_duplicates(self.database_path)), 1)

        resolve_removed_duplicates(
            self.database_path, removed.id, None, "restore", False
        )
        restored = list_transactions(self.database_path, 2026)
        self.assertEqual(len(restored), 1)
        self.assertTrue(restored[0].duplicate_candidate)
        self.assertEqual(len(list_duplicate_groups(self.database_path, 2026)), 1)

    def test_failed_duplicate_archive_and_restore_are_atomic(self):
        row = "20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"
        import_normalized_csv(self.database_path, row * 2, "bank.csv")
        group = list_duplicate_groups(self.database_path, 2026)[0]
        members = [item.id for item in group.transactions]
        connection = connect(self.database_path)
        try:
            connection.executescript(
                """
                CREATE TRIGGER reject_second_archive
                BEFORE INSERT ON removed_duplicate_transactions
                WHEN EXISTS (SELECT 1 FROM removed_duplicate_transactions)
                BEGIN SELECT RAISE(ABORT, 'archive failure'); END;
                """
            )
        finally:
            connection.close()
        with self.assertRaisesRegex(sqlite3.IntegrityError, "archive failure"):
            resolve_duplicate_group(
                self.database_path,
                group.fingerprint,
                members,
                [],
                True,
                group.recovery_revision,
            )
        self.assertEqual(len(list_transactions(self.database_path, 2026)), 2)
        self.assertEqual(list_removed_duplicates(self.database_path), [])

        connection = connect(self.database_path)
        try:
            connection.execute("DROP TRIGGER reject_second_archive")
            connection.commit()
        finally:
            connection.close()
        resolve_duplicate_group(
            self.database_path,
            group.fingerprint,
            members,
            [],
            True,
            group.recovery_revision,
        )
        removed = list_removed_duplicates(self.database_path)[0]
        connection = connect(self.database_path)
        try:
            connection.executescript(
                """
                CREATE TRIGGER reject_second_restore
                BEFORE INSERT ON transactions
                WHEN EXISTS (SELECT 1 FROM transactions)
                BEGIN SELECT RAISE(ABORT, 'restore failure'); END;
                """
            )
        finally:
            connection.close()
        with self.assertRaisesRegex(sqlite3.IntegrityError, "restore failure"):
            resolve_removed_duplicates(
                self.database_path, removed.id, None, "restore", False
            )
        self.assertEqual(list_transactions(self.database_path, 2026), [])
        self.assertEqual(
            len(list_removed_duplicates(self.database_path)[0].transactions), 2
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

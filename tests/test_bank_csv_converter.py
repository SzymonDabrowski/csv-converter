import unittest
import os
import tempfile

from exceptions import WrongSignatureError
from bank_csv_converter import (
    export_output_files,
    merge_buckets,
    remove_rows_seen_in_previous_files,
)


class RemoveRowsSeenInPreviousFilesTests(unittest.TestCase):
    def test_exception_is_exported_from_consistent_lowercase_package_module(self):
        self.assertTrue(issubclass(WrongSignatureError, Exception))

    def test_removes_only_exact_rows_repeated_across_files(self):
        header = ["Description", "Balance"]
        row_with_first_balance = ["Card payment", "3206.85"]
        row_with_second_balance = ["Card payment", "3214.75"]
        seen_rows = set()

        first_file = [
            header,
            row_with_first_balance,
            row_with_second_balance,
            row_with_second_balance,
        ]
        self.assertEqual(
            remove_rows_seen_in_previous_files(first_file, seen_rows),
            first_file,
        )

        second_file = [
            header,
            row_with_first_balance,
            row_with_second_balance,
            ["Card  payment", "3206.85"],
            ["New payment", "3198.95"],
        ]
        self.assertEqual(
            remove_rows_seen_in_previous_files(second_file, seen_rows),
            [header, ["Card  payment", "3206.85"], ["New payment", "3198.95"]],
        )

    def test_merge_preserves_distinct_source_rows_with_same_processed_output(self):
        processed_row = ["11.12.2026", "Other", "Essential", "7,90", "Koleo"]

        output, ambiguous, ignored = merge_buckets(
            [([processed_row, processed_row.copy()], [], [])]
        )

        self.assertEqual(output, [processed_row, processed_row])
        self.assertEqual(ambiguous, [])
        self.assertEqual(ignored, [])

    def test_merge_preserves_all_rows_across_multiple_buckets(self):
        first_output = ["02.01.2026", "Regular", "Essential"]
        second_output = ["03.01.2026", "Regular", "Essential"]
        first_ambiguous = ["02.01.2026", "Ambiguous", "Essential"]
        second_ambiguous = ["03.01.2026", "Ambiguous", "Essential"]
        first_ignored = ["02.01.2026", "Ignored", "="]
        second_ignored = ["03.01.2026", "Ignored", "="]

        output, ambiguous, ignored = merge_buckets(
            [
                ([first_output], [first_ambiguous], [first_ignored]),
                ([second_output], [second_ambiguous], [second_ignored]),
            ]
        )

        self.assertEqual(output, [first_output, second_output])
        self.assertEqual(ambiguous, [first_ambiguous, second_ambiguous])
        self.assertEqual(ignored, [first_ignored, second_ignored])

    def test_export_refreshes_empty_output_groups(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_file = os.path.join(temp_dir, "out.csv")
            ambiguous_file = os.path.join(temp_dir, "out_ambiguous.csv")
            ignored_file = os.path.join(temp_dir, "out_ignored.csv")
            for filename in (output_file, ambiguous_file, ignored_file):
                with open(filename, "w", encoding="utf-8") as stale_file:
                    stale_file.write("stale data")

            export_output_files(
                [["2026.01.01"]],
                [],
                [],
                output_file,
                ambiguous_file,
                ignored_file,
            )

            with open(output_file, "r", encoding="utf-8") as refreshed_file:
                self.assertIn("2026.01.01", refreshed_file.read())
            self.assertEqual(os.path.getsize(ambiguous_file), 0)
            self.assertEqual(os.path.getsize(ignored_file), 0)


if __name__ == "__main__":
    unittest.main()

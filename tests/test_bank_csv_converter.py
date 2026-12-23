import unittest

from bank_csv_converter import merge_buckets, remove_rows_seen_in_previous_files


class RemoveRowsSeenInPreviousFilesTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

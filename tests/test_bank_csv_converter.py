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


if __name__ == "__main__":
    unittest.main()

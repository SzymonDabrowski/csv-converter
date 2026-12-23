import unittest

from processors.millennium_processor import MillenniumProcessor


class MillenniumDateFormatTests(unittest.TestCase):
    def test_sorts_iso_dates_and_formats_output_dates(self):
        source_rows = [
            [
                "account",
                "2026-12-11",
                "",
                "payment",
                "",
                "",
                "description",
                "-7.90",
                "",
            ],
            [
                "account",
                "2026-12-01",
                "",
                "payment",
                "",
                "",
                "description",
                "-8.10",
                "",
            ],
        ]

        filtered_rows = MillenniumProcessor.filter_and_sort_data(source_rows)
        output_rows = MillenniumProcessor.process(
            filtered_rows, MillenniumProcessor.get_category_groups()
        )

        self.assertEqual(
            [row[0] for row in output_rows],
            ["01.12.2026", "11.12.2026"],
        )

    def test_ignored_transaction_uses_equals_priority_marker(self):
        data = [
            [
                "2026-12-01",
                "PRZELEW PRZYCHODZĄCY",
                "Counterparty",
                "Przelew na drugie konto",
                "",
                "11856.12",
            ]
        ]

        output_rows = MillenniumProcessor.process(
            data, MillenniumProcessor.get_category_groups()
        )

        self.assertEqual(output_rows[0][1], "Ignored")
        self.assertEqual(output_rows[0][2], "=")


if __name__ == "__main__":
    unittest.main()

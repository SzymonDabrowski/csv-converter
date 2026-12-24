import unittest
import copy

import millennium_dict
from category import Category
from processors.millennium_processor import MillenniumProcessor


class MillenniumDateFormatTests(unittest.TestCase):
    def test_category_group_updates_do_not_mutate_module_dictionary(self):
        original = copy.deepcopy(millennium_dict.category_groups)
        groups = MillenniumProcessor.get_category_groups()

        groups[Category.AMBIGUOUS]["categories"].append("new category")

        self.assertEqual(millennium_dict.category_groups, original)

    def test_category_discovery_includes_first_transaction(self):
        data = [
            ["2026-12-11", "", "UNIQUE FIRST MERCHANT", "payment", "", ""],
            ["2026-12-01", "", "BIEDRONKA", "payment", "", ""],
        ]

        categories = MillenniumProcessor.get_categories(data)

        self.assertIn("unique first merchant payment", categories)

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

    def test_credit_card_payoffs_are_categorized_as_ignored(self):
        data = [
            [
                "2026-11-20",
                "SPŁATA KARTY",
                "",
                "",
                "-0.07",
                "",
            ],
            [
                "2026-11-27",
                "WCZEŚN.SPŁ.KARTY:",
                "",
                "",
                "-500.00",
                "",
            ],
            [
                "2026-12-02",
                "WCZEŚN.SPŁ.KARTY:",
                "",
                "",
                "-4664.85",
                "",
            ],
            [
                "2026-12-11",
                "WCZEŚN.SPŁ.KARTY:",
                "",
                "",
                "-843.59",
                "",
            ],
        ]
        category_groups = MillenniumProcessor.get_category_groups()
        categories = MillenniumProcessor.get_categories(data)
        MillenniumProcessor.update_categories(categories, category_groups)

        output_rows = MillenniumProcessor.process(
            [row.copy() for row in data], category_groups
        )
        regular, ambiguous, ignored = MillenniumProcessor.group_output_data(output_rows)

        self.assertEqual(regular, [])
        self.assertEqual(ambiguous, [])
        self.assertEqual(len(ignored), 4)
        self.assertEqual([row[1] for row in ignored], ["Ignored"] * 4)
        self.assertEqual([row[2] for row in ignored], ["="] * 4)


if __name__ == "__main__":
    unittest.main()

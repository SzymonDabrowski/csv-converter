import unittest
import copy

from category import Category
import pekao_sa_dict
from processors.pekao_sa_processor import PekaoSaProcessor


class PekaoInternalTransferTests(unittest.TestCase):
    def test_category_group_updates_do_not_mutate_module_dictionary(self):
        original = copy.deepcopy(pekao_sa_dict.category_groups)
        groups = PekaoSaProcessor.get_category_groups()

        groups[Category.OTHERS]["categories"].append("new category")

        self.assertEqual(pekao_sa_dict.category_groups, original)

    def test_category_discovery_includes_first_transaction(self):
        data = [
            [
                "01.12.2026",
                "New merchant",
                "-10,00",
                "new category",
                "Payee",
            ],
            [
                "02.12.2026",
                "Another merchant",
                "-20,00",
                "bez kategorii",
                "Payee",
            ],
        ]

        categories = PekaoSaProcessor.get_categories(data)

        self.assertIn("new category", categories)

    def test_internal_transfer_is_grouped_as_ignored(self):
        data = [
            [
                "01.12.2026",
                "Przelew na drugie konto",
                "-11 856,12",
                "bez kategorii",
                "Przelew na drugie konto",
            ]
        ]

        processed = PekaoSaProcessor.process(
            data, PekaoSaProcessor.get_category_groups()
        )
        regular, ambiguous, ignored = PekaoSaProcessor.group_output_data(processed)

        self.assertEqual(regular, [])
        self.assertEqual(ambiguous, [])
        self.assertEqual(len(ignored), 1)
        self.assertEqual(ignored[0][1], Category.IGNORED.value)
        self.assertEqual(ignored[0][2], "=")

    def test_other_uncategorized_transaction_remains_in_others(self):
        data = [
            [
                "01.12.2026",
                "ordinary transfer",
                "-10,00",
                "bez kategorii",
                "Payee",
            ]
        ]

        processed = PekaoSaProcessor.process(
            data, PekaoSaProcessor.get_category_groups()
        )

        self.assertEqual(processed[0][1], Category.OTHERS.value)


if __name__ == "__main__":
    unittest.main()

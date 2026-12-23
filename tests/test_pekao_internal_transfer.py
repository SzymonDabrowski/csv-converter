import unittest

from category import Category
from processors.pekao_sa_processor import PekaoSaProcessor


class PekaoInternalTransferTests(unittest.TestCase):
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

import unittest

from category import Category
from processors.pekao_sa_processor import PekaoSaProcessor


class PekaoInvestmentTests(unittest.TestCase):
    def test_xtb_sa_transaction_is_grouped_as_ignored(self):
        data = [
            [
                "01.12.2026",
                "XTB S.A.",
                "-2 355,00",
                "bez kategorii",
                "XTB.COM PROSTA 67,WARSAW",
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


if __name__ == "__main__":
    unittest.main()

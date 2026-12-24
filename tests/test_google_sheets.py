import unittest

from utils.google_sheets import (
    GoogleSheetsSyncError,
    build_sheet_requests,
    extract_spreadsheet_id,
    find_budget_block_start,
    group_rows_by_month,
    sync_rows,
)


BUDGET_BLOCK = [
    ["01.01.2026", "Dziecko", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Pies", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Odzież", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Samorozwój", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Uroda", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Zdrowie", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Mieszkanie", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Transport", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "AGD", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Jedzenie", "Essential", "0,00 zł", "-"],
    ["01.01.2026", "Rachunki", "Have to have", "0,00 zł", "-"],
    ["01.01.2026", "Rozrywka", "Nice to have", "0,00 zł", "-"],
    ["01.01.2026", "Inne", "Shouldn't have", "0,00 zł", "-"],
]


class FakeRequest:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeValues:
    def __init__(self, owner):
        self.owner = owner

    def get(self, spreadsheetId, range, valueRenderOption):
        self.owner.value_ranges.append(range)
        tab_name = range.split("!")[0].strip("'")
        return FakeRequest({"values": self.owner.values_by_tab.get(tab_name, [])})


class FakeSpreadsheets:
    def __init__(self, owner):
        self.owner = owner

    def get(self, spreadsheetId, fields):
        return FakeRequest({"sheets": self.owner.sheets})

    def values(self):
        return FakeValues(self.owner)

    def batchUpdate(self, spreadsheetId, body):
        self.owner.batch_body = body
        return FakeRequest({})


class FakeService:
    def __init__(self, sheets, values_by_tab):
        self.sheets = sheets
        self.values_by_tab = values_by_tab
        self.value_ranges = []
        self.batch_body = None
        self._spreadsheets = FakeSpreadsheets(self)

    def spreadsheets(self):
        return self._spreadsheets


class GoogleSheetsHelpersTests(unittest.TestCase):
    def test_extracts_spreadsheet_id_from_url_or_accepts_raw_id(self):
        self.assertEqual(
            extract_spreadsheet_id(
                "https://docs.google.com/spreadsheets/d/abc_123-x/edit?usp=sharing"
            ),
            "abc_123-x",
        )
        self.assertEqual(extract_spreadsheet_id("abc_123-x"), "abc_123-x")

    def test_groups_rows_using_polish_month_tabs(self):
        grouped = group_rows_by_month(
            [
                ["02.01.2026", "Jedzenie", "Essential", "14,7", "Shop"],
                ["01.02.2026", "Transport", "Essential", "8,0", "Train"],
            ]
        )
        self.assertEqual(list(grouped), ["Styczeń", "Luty"])
        self.assertEqual(len(grouped["Styczeń"]), 1)
        self.assertEqual(len(grouped["Luty"]), 1)

    def test_rejects_rows_that_cannot_be_safely_written(self):
        with self.assertRaises(GoogleSheetsSyncError):
            group_rows_by_month([["bad date", "Only two columns"]])
        with self.assertRaises(GoogleSheetsSyncError):
            group_rows_by_month(
                [["not a date", "Jedzenie", "Essential", "1,0", "Shop"]]
            )

    def test_finds_the_protected_block_after_existing_transactions(self):
        values = [["old transaction", "Food", "Essential"]] + BUDGET_BLOCK
        self.assertEqual(find_budget_block_start(values), 1)

    def test_rejects_data_after_the_protected_block(self):
        with self.assertRaises(GoogleSheetsSyncError):
            find_budget_block_start(BUDGET_BLOCK + [["unexpected data"]])

    def test_builds_insert_and_value_update_before_protected_block(self):
        row = ["02.01.2026", "Jedzenie", "Essential", "14,7", "Shop"]
        requests = build_sheet_requests(17, 1, [row, row])

        self.assertEqual(requests[0]["insertDimension"]["range"]["startIndex"], 41)
        self.assertEqual(requests[0]["insertDimension"]["range"]["endIndex"], 42)
        update = requests[1]["updateCells"]
        self.assertEqual(update["range"]["startRowIndex"], 40)
        self.assertEqual(update["range"]["endRowIndex"], 42)
        self.assertEqual(
            update["rows"][0]["values"][0]["userEnteredValue"]["numberValue"],
            46024.0,
        )
        self.assertEqual(
            update["rows"][0]["values"][3]["userEnteredValue"]["numberValue"],
            14.7,
        )
        self.assertEqual(len(update["rows"]), 2)

    def test_rejects_an_invalid_amount_before_writing(self):
        with self.assertRaises(GoogleSheetsSyncError):
            build_sheet_requests(
                17,
                1,
                [["02.01.2026", "Jedzenie", "Essential", "not numeric", "Shop"]],
            )

    def test_clears_stale_transaction_cells_without_inserting_rows(self):
        row = ["02.01.2026", "Jedzenie", "Essential", "14,7", "Shop"]
        requests = build_sheet_requests(17, 3, [row])

        self.assertEqual(len(requests), 1)
        update = requests[0]["updateCells"]
        self.assertEqual(update["range"]["endRowIndex"], 43)
        self.assertEqual(len(update["rows"]), 3)
        self.assertEqual(update["rows"][1]["values"], [{}] * 5)
        self.assertEqual(update["rows"][2]["values"], [{}] * 5)

    def test_sync_only_updates_tabs_with_rows(self):
        service = FakeService(
            sheets=[
                {"properties": {"title": "Styczeń", "sheetId": 1}},
                {"properties": {"title": "Luty", "sheetId": 2}},
            ],
            values_by_tab={"Styczeń": BUDGET_BLOCK},
        )

        count = sync_rows(
            [["02.01.2026", "Jedzenie", "Essential", "14,7", "Shop"]],
            "sheet-id",
            service,
        )

        self.assertEqual(count, 1)
        self.assertEqual(service.value_ranges, ["'Styczeń'!B41:F"])
        self.assertIsNotNone(service.batch_body)

    def test_preflights_all_months_before_writing(self):
        service = FakeService(
            sheets=[
                {"properties": {"title": "Styczeń", "sheetId": 1}},
                {"properties": {"title": "Luty", "sheetId": 2}},
            ],
            values_by_tab={"Styczeń": BUDGET_BLOCK, "Luty": []},
        )

        with self.assertRaises(GoogleSheetsSyncError):
            sync_rows(
                [
                    ["02.01.2026", "Jedzenie", "Essential", "14,7", "Shop"],
                    ["02.02.2026", "Transport", "Essential", "8,0", "Train"],
                ],
                "sheet-id",
                service,
            )

        self.assertIsNone(service.batch_body)


if __name__ == "__main__":
    unittest.main()

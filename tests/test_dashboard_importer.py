import csv
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import millennium_dict
from dashboard.importer import (
    MAX_SOURCE_FILES,
    OriginalImportError,
    import_original_files,
)
from dashboard.store import (
    list_duplicate_groups,
    list_transactions,
)
from dashboard.web import create_app


def millennium_export(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(millennium_dict.signature)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def payment(merchant, amount):
    return [
        "account",
        "2026-11-20",
        "2026-11-20",
        "card payment",
        "",
        merchant,
        "payment",
        amount,
        "",
        "100.00",
        "PLN",
    ]


class DashboardImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "dashboard.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_runs_batch_converter_on_only_staged_originals_and_imports_outputs(self):
        def fake_run(command, cwd, env, **_kwargs):
            self.assertTrue(command[0].lower().endswith("cmd.exe"))
            self.assertEqual(command[1:4], ["/d", "/c", "call"])
            self.assertEqual(command[-1], "--preserve-repeated-rows")
            self.assertEqual(len(command[5:-1]), 2)
            self.assertTrue(all(path.startswith(cwd) for path in command[5:-1]))
            self.assertEqual(env["BANK_CONVERTER_PYTHON"], os.sys.executable)
            for path in command[5:-1]:
                self.assertTrue(os.path.isfile(path))
            outputs = {
                "out_combined.csv": ("20.11.2026\tJedzenie\tEssential\t14,70\tShop\n"),
                "out_combined_ambiguous.csv": (
                    "21.11.2026\tAmbiguous\t=\t5,00\tReview\n"
                ),
                "out_combined_ignored.csv": (
                    "22.11.2026\tIgnored\t=\t1,00\tTransfer\n"
                ),
            }
            for name, content in outputs.items():
                with open(os.path.join(cwd, name), "w", encoding="utf-8") as output:
                    output.write(content)
            return type(
                "Completed", (), {"returncode": 0, "stdout": "", "stderr": ""}
            )()

        with patch("dashboard.importer.subprocess.run", side_effect=fake_run):
            result = import_original_files(
                self.database_path,
                [("bank-one.csv", b"first source"), ("bank-two.csv", b"second source")],
            )

        self.assertEqual(result.imported_count, 1)
        self.assertEqual(result.pending_ambiguous_count, 1)
        self.assertEqual(result.ignored_count, 1)

    def test_rejects_empty_non_csv_and_too_many_sources(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            import_original_files(self.database_path, [])
        with self.assertRaisesRegex(ValueError, "empty"):
            import_original_files(self.database_path, [("bank.csv", b"")])
        with self.assertRaisesRegex(ValueError, "original .csv"):
            import_original_files(self.database_path, [("bank.txt", b"data")])
        with self.assertRaisesRegex(ValueError, "no more than"):
            import_original_files(
                self.database_path,
                [
                    ("bank-{}.csv".format(index), b"data")
                    for index in range(MAX_SOURCE_FILES + 1)
                ],
            )

    def test_surfaces_batch_converter_failures(self):
        completed = type(
            "Completed",
            (),
            {"returncode": 1, "stdout": "", "stderr": "unknown bank file"},
        )()
        with patch("dashboard.importer.subprocess.run", return_value=completed):
            with self.assertRaisesRegex(OriginalImportError, "unknown bank file"):
                import_original_files(
                    self.database_path, [("bank.csv", b"original source")]
                )

    @unittest.skipUnless(os.name == "nt", "Dashboard batch converter requires Windows")
    def test_batch_keeps_all_copies_when_a_file_has_repeated_rows(self):
        shop = payment("BIEDRONKA", "-10.00")
        train = payment("LIDL", "-20.00")
        single = ("single.csv", millennium_export([shop, train]))
        repeated = ("repeated.csv", millennium_export([shop, shop, train]))

        for index, files in enumerate(([single, repeated], [repeated, single])):
            with self.subTest(order=index):
                database_path = os.path.join(
                    self.temp_dir.name, f"order-{index}.sqlite3"
                )
                app = create_app(database_path)
                app.config["TESTING"] = True
                client = app.test_client()
                response = client.post(
                    "/import",
                    data={
                        "files": [
                            (io.BytesIO(content), name) for name, content in files
                        ]
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(response.status_code, 302)
                dashboard = client.get("/?year=2026&month=11")
                self.assertIn(b"imported 4 transaction(s)", dashboard.data)
                self.assertIn(b"3 possible duplicate transactions", dashboard.data)
                self.assertIn(b"50,00", dashboard.data)
                transactions = list_transactions(database_path, 2026, 11)
                self.assertEqual(sum(row.amount_minor for row in transactions), 5000)
                groups = list_duplicate_groups(database_path, 2026, 11)
                self.assertEqual(len(groups), 1)
                group = groups[0]
                self.assertEqual(len(group.transactions), 3)
                members = [str(row.id) for row in group.transactions]
                review = client.post(
                    "/transactions/duplicates/review",
                    data={
                        "year": "2026",
                        "month": "11",
                        "fingerprint": group.fingerprint,
                        "recovery_revision": group.recovery_revision,
                        "member_id": members,
                        "keep_id": members[:2],
                        "remove_confirmed": "yes",
                    },
                )
                self.assertEqual(review.status_code, 302)
                remaining = list_transactions(database_path, 2026, 11)
                self.assertEqual(sum(row.amount_minor for row in remaining), 4000)
                self.assertEqual(list_duplicate_groups(database_path, 2026, 11), [])
                dashboard = client.get("/?year=2026&month=11")
                self.assertIn(b"40,00", dashboard.data)

    @unittest.skipUnless(os.name == "nt", "Dashboard batch converter requires Windows")
    def test_batch_keeps_repeated_rows_in_single_file_for_review(self):
        row = payment("BIEDRONKA", "-10.00")
        import_original_files(
            self.database_path, [("single.csv", millennium_export([row, row]))]
        )
        groups = list_duplicate_groups(self.database_path, 2026, 11)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].transactions), 2)

    @unittest.skipUnless(os.name == "nt", "Dashboard batch converter requires Windows")
    def test_batch_keeps_different_raw_rows_with_matching_normalized_output(self):
        first = payment("BIEDRONKA", "-10.00")
        second = first.copy()
        second[9] = "90.00"
        result = import_original_files(
            self.database_path,
            [
                ("first.csv", millennium_export([first])),
                ("second.csv", millennium_export([second])),
            ],
        )
        self.assertEqual(result.imported_count, 2)
        groups = list_duplicate_groups(self.database_path, 2026, 11)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].transactions), 2)

    @unittest.skipUnless(os.name == "nt", "Dashboard batch converter requires Windows")
    def test_batch_preserves_repeated_ambiguous_and_ignored_rows_in_their_workflows(
        self,
    ):
        ambiguous = payment("UNKNOWN MERCHANT", "-5.00")
        ignored = payment("", "-6.00")
        ignored[3] = "SPŁATA KARTY"
        result = import_original_files(
            self.database_path,
            [
                ("first.csv", millennium_export([ambiguous, ignored])),
                (
                    "second.csv",
                    millennium_export([ambiguous, ambiguous, ignored, ignored]),
                ),
            ],
        )
        self.assertEqual(result.imported_count, 0)
        self.assertEqual(result.pending_ambiguous_count, 3)
        self.assertEqual(result.ignored_count, 3)
        self.assertEqual(list_transactions(self.database_path, 2026, 11), [])

    def test_converter_cli_keeps_its_default_cross_file_deduplication(self):
        row = payment("BIEDRONKA", "-10.00")
        source_paths = []
        for index, rows in enumerate(([row], [row, row])):
            source_path = os.path.join(self.temp_dir.name, f"source-{index}.csv")
            with open(source_path, "wb") as source:
                source.write(millennium_export(rows))
            source_paths.append(source_path)
        output_path = os.path.join(self.temp_dir.name, "output.csv")
        converter = os.path.abspath(
            os.path.join(os.path.dirname(__file__), os.pardir, "bank_csv_converter.py")
        )
        for options, expected_count in (([], 1), (["--no-dedupe"], 3)):
            with self.subTest(options=options):
                subprocess.run(
                    [sys.executable, converter]
                    + source_paths
                    + ["-o", output_path]
                    + options,
                    check=True,
                    capture_output=True,
                )
                with open(output_path, encoding="utf-8", newline="") as output:
                    self.assertEqual(
                        len(list(csv.reader(output, delimiter="\t"))), expected_count
                    )


if __name__ == "__main__":
    unittest.main()

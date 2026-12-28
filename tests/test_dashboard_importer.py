import os
import tempfile
import unittest
from unittest.mock import patch

from dashboard.importer import (
    MAX_SOURCE_FILES,
    OriginalImportError,
    import_original_files,
)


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
            self.assertEqual(len(command[5:]), 2)
            self.assertTrue(all(path.startswith(cwd) for path in command[5:]))
            self.assertEqual(env["BANK_CONVERTER_PYTHON"], os.sys.executable)
            for path in command[5:]:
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


if __name__ == "__main__":
    unittest.main()

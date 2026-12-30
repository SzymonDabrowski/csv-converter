import os
import subprocess
import sys
import tempfile
from typing import Sequence, Tuple

from dashboard.store import ConverterImportSummary, import_converter_outputs

MAX_SOURCE_FILES = 20
CONVERTER_TIMEOUT_SECONDS = 180
RUN_BATCH_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, "run.bat")
)


class OriginalImportError(RuntimeError):
    """Raised when original bank files cannot be converted and imported."""


def _validate_source_files(source_files: Sequence[Tuple[str, bytes]]) -> None:
    if not source_files:
        raise ValueError("Select at least one original bank CSV file.")
    if len(source_files) > MAX_SOURCE_FILES:
        raise ValueError(
            "Select no more than {} original CSV files per import.".format(
                MAX_SOURCE_FILES
            )
        )
    for filename, content in source_files:
        if not filename or not filename.lower().endswith(".csv"):
            raise ValueError("Only original .csv bank exports can be imported.")
        if not content:
            raise ValueError("{} is empty.".format(os.path.basename(filename)))


def _read_converter_output(workspace: str, filename: str) -> str:
    path = os.path.join(workspace, filename)
    if not os.path.isfile(path):
        raise OriginalImportError("The converter did not create {}.".format(filename))
    with open(path, "r", encoding="utf-8-sig", newline="") as output_file:
        return output_file.read()


def import_original_files(
    database_path: str, source_files: Sequence[Tuple[str, bytes]]
) -> ConverterImportSummary:
    """Run the repository batch converter on selected originals, then import results."""
    _validate_source_files(source_files)
    names = [os.path.basename(name) for name, _ in source_files]
    with tempfile.TemporaryDirectory(prefix="bank-dashboard-import-") as workspace:
        input_paths = []
        for index, (_, content) in enumerate(source_files, start=1):
            staged_name = "source_{:02d}.csv".format(index)
            staged_path = os.path.join(workspace, staged_name)
            with open(staged_path, "wb") as staged_file:
                staged_file.write(content)
            input_paths.append(staged_path)

        environment = os.environ.copy()
        environment["BANK_CONVERTER_PYTHON"] = sys.executable
        command = (
            [
                os.environ.get("COMSPEC", "cmd.exe"),
                "/d",
                "/c",
                "call",
                RUN_BATCH_PATH,
            ]
            + input_paths
            + ["--preserve-repeated-rows"]
        )
        try:
            result = subprocess.run(
                command,
                cwd=workspace,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=CONVERTER_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise OriginalImportError(
                "The converter exceeded its {} second time limit.".format(
                    CONVERTER_TIMEOUT_SECONDS
                )
            ) from error
        except OSError as error:
            raise OriginalImportError(
                "Could not start run.bat: {}.".format(error)
            ) from error

        if result.returncode:
            details = result.stderr.strip() or result.stdout.strip()
            message = "run.bat failed with exit code {}.".format(result.returncode)
            if details:
                message += "\n" + details[-2000:]
            raise OriginalImportError(message)

        return import_converter_outputs(
            database_path,
            _read_converter_output(workspace, "out_combined.csv"),
            _read_converter_output(workspace, "out_combined_ambiguous.csv"),
            _read_converter_output(workspace, "out_combined_ignored.csv"),
            names,
        )

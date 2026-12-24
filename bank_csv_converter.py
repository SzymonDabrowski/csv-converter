import argparse
import logging
import os
import time
from datetime import datetime
from typing import Iterable, List, Set, Tuple
from utils import csv_reader
from utils import sanitizer
from utils.config import OUTPUT_DATE_FORMAT
from utils import google_sheets
import bank
from exceptions import WrongSignatureError
from processors import millennium_processor
from processors import pekao_sa_processor
from processors import bank_processor
import pekao_sa_dict
import millennium_dict

PROCESSOR_REGISTRY = {
    tuple(pekao_sa_dict.signature): pekao_sa_processor.PekaoSaProcessor,
    tuple(millennium_dict.signature): millennium_processor.MillenniumProcessor,
}


def sort_by_date(rows: List[List[str]]) -> List[List[str]]:
    """
    Sort rows chronologically by the date in column 0 (DD.MM.YYYY).
    """
    if not rows:
        return rows

    def parse_date(row: List[str]) -> datetime:
        date_str = str(row[0]).strip()
        try:
            return datetime.strptime(date_str, OUTPUT_DATE_FORMAT)
        except ValueError:
            return datetime.max

    return sorted(rows, key=parse_date)


def determine_processor(filename: str) -> bank_processor.BankProcessor:
    """
    Determine the appropriate bank processor based on the file signature.

    Args:
        filename (str): Path to the CSV file.

    Returns:
        bank_processor.BankProcessor: An instance of the determined bank processor.

    Raises:
        WrongSignatureError: If the bank processor cannot be determined based on the signature.
    """
    signature = tuple(csv_reader.Csv.get_column_names(filename))
    try:
        return PROCESSOR_REGISTRY[signature]()
    except KeyError:
        raise WrongSignatureError(f"Unknown CSV signature: {signature}")


def determine_output_files(args, filenames: List[str]) -> Tuple[str, str, str]:
    """
    Determine the output file names based on the provided arguments and input filenames.
    """
    output_file = args.output
    if not output_file:
        if len(filenames) == 1:
            base_filename, _ = os.path.splitext(os.path.basename(filenames[0]))
            output_file = f"out_{base_filename}.csv"
        else:
            output_file = "out_combined.csv"

    base_output = os.path.splitext(output_file)[0]
    ambiguous_file = base_output + "_ambiguous.csv"
    ignored_file = base_output + "_ignored.csv"

    return (output_file, ambiguous_file, ignored_file)


def remove_rows_seen_in_previous_files(
    data: List[List[str]], seen_rows: Set[Tuple[str, ...]]
) -> List[List[str]]:
    """
    Remove rows repeated in earlier input files, preserving duplicates within this file.
    """
    if len(data) < 2:
        return data

    header = data[0]
    data_rows = data[1:]
    duplicate_keys = {tuple(row) for row in data_rows} & seen_rows
    seen_rows.update(tuple(row) for row in data_rows)

    return [header] + [row for row in data_rows if tuple(row) not in duplicate_keys]


def merge_buckets(
    buckets: Iterable[Tuple[List[List[str]], List[List[str]], List[List[str]]]],
) -> Tuple[List[List[str]], List[List[str]], List[List[str]]]:
    """
    Combine processed output, ambiguous, and ignored tables across multiple files.
    """
    merged_output: List[List[str]] = []
    merged_ambiguous: List[List[str]] = []
    merged_ignored: List[List[str]] = []

    for out_rows, amb_rows, ign_rows in buckets:
        merged_output.extend(out_rows)
        merged_ambiguous.extend(amb_rows)
        merged_ignored.extend(ign_rows)

    merged_output = sort_by_date(merged_output)
    merged_ambiguous = sort_by_date(merged_ambiguous)
    merged_ignored = sort_by_date(merged_ignored)

    return merged_output, merged_ambiguous, merged_ignored


def export_output_files(
    output_data: List[List[str]],
    ambiguous_data: List[List[str]],
    ignored_data: List[List[str]],
    output_file: str,
    ambiguous_file: str,
    ignored_file: str,
) -> None:
    """Refresh all expected output files, including empty result groups."""
    csv_reader.Csv.export(output_data, output_file, sanitize=True)
    csv_reader.Csv.export(ambiguous_data, ambiguous_file, sanitize=True)
    csv_reader.Csv.export(ignored_data, ignored_file, sanitize=True)


def main():
    parser = argparse.ArgumentParser(description="Process one or more CSV files.")
    parser.add_argument("filenames", nargs="+", type=str, help="Path(s) to CSV file(s)")
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="Output CSV file (default: out_<filename>.csv or out_combined.csv)",
    )
    parser.add_argument(
        "--no-dedupe",
        action="store_true",
        help="Disable cross-file deduplication",
    )
    parser.add_argument(
        "--sync-google-sheets",
        action="store_true",
        help="Opt in to syncing the output CSV to Google Sheets",
    )
    parser.add_argument(
        "--google-spreadsheet",
        type=str,
        default=None,
        help="Google Sheets URL or spreadsheet ID (required when syncing)",
    )
    parser.add_argument(
        "--google-oauth-client",
        type=str,
        default="credentials.json",
        help="Desktop OAuth client JSON file (default: credentials.json)",
    )
    parser.add_argument(
        "--google-oauth-token",
        type=str,
        default="token.json",
        help="Local OAuth token file (default: token.json)",
    )

    args = parser.parse_args()
    if args.sync_google_sheets and not args.google_spreadsheet:
        parser.error("--google-spreadsheet is required with --sync-google-sheets")
    if args.google_spreadsheet and not args.sync_google_sheets:
        parser.error("--google-spreadsheet requires --sync-google-sheets")

    dedupe = not args.no_dedupe

    per_file_buckets = []
    seen_input_rows: Set[Tuple[str, ...]] = set()
    for filename in args.filenames:
        processor = determine_processor(filename)
        bank_instance = bank.Bank(processor)

        data = csv_reader.Csv.read(filename)
        if dedupe:
            data = remove_rows_seen_in_previous_files(data, seen_input_rows)
        data = sanitizer.Sanitizer.sanitize_data(data)
        processed_data = bank_instance.process(data)
        buckets = bank_instance.group_output_data(processed_data)
        per_file_buckets.append(buckets)

    output_data, ambiguous_data, ignored_data = merge_buckets(per_file_buckets)

    output_file, ambiguous_file, ignored_file = determine_output_files(
        args, args.filenames
    )

    start = time.perf_counter()
    export_output_files(
        output_data,
        ambiguous_data,
        ignored_data,
        output_file,
        ambiguous_file,
        ignored_file,
    )
    elapsed = time.perf_counter() - start

    logging.info("Time taken to export: %.6f seconds", elapsed)

    if args.sync_google_sheets:
        output_rows = sanitizer.Sanitizer.sanitize_data(output_data)
        if not output_rows:
            logging.info("No output rows to sync; Google Sheets was not changed")
        else:
            service = google_sheets.create_sheets_service(
                args.google_oauth_client, args.google_oauth_token
            )
            synced_months = google_sheets.sync_rows(
                output_rows, args.google_spreadsheet, service
            )
            logging.info("Synchronized Google Sheets month tabs: %d", synced_months)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()

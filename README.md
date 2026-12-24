# Project Name

## Overview

This project is designed to process CSV files from a bank and perform various operations on the data to extract useful information. It leverages Python and includes modules for reading CSV files, defining bank structures, and processing data based on certain rules.

## Features

- **CSV File Processing:** The project processes a CSV file containing bank data.
- **Bank Module:** The `bank` module defines a structure for handling bank-related operations.
- **Data Processing:** The project includes functionality to remove column names, filter and sort data, and handle ambiguous data.
- **Category Management:** Categories are managed and compared, and priority exceptions are checked.
- **Export Functionality:** Processed data can be exported to a new CSV file.
- **Google Sheets Sync:** Optionally replace monthly transaction data in a Google spreadsheet.

## Getting Started

### Prerequisites

- Python installed (version 3.9.13)

### Installation

Clone the repository and go to project directory.

Install dependencies:
```
pip install -r requirements.txt
```

Install commit hooks (Windows):
```
python -m pre_commit install
```

In case you would like to perform pre-commit on all files (Windows), do call:
```
python.exe -m pre_commit run --all-files
```


### Usage

Run the converter with one or more input files:

```powershell
python bank_csv_converter.py input1.csv input2.csv -o output.csv
```

- `input1.csv`, `input2.csv`: paths to supported bank CSV files.
- Exact repeated source rows across different input files are included only once.
  Rows that differ in any column are retained, and duplicate rows within one file
  are preserved.
- `-o output.csv`: optional output filename. By default, one input produces
  `out_<filename>.csv` and multiple inputs produce `out_combined.csv`.
- `--no-dedupe`: keep repeated source rows across input files.
- `--sync-google-sheets`: opt in to syncing the generated output to Google Sheets.
- `--google-spreadsheet`: spreadsheet URL or ID; required when syncing.

On Windows, run `run.bat` from the directory containing the bank CSV files to
process them together. It skips generated `out_*.csv` files. This runs the
converter, not the test suite.

### Google Sheets Sync

Syncing is opt-in and only updates month tabs that have transactions in the
current output. The converter writes the five output columns to `B:F`, starting
at row 41, and leaves the headers in row 40 untouched. On each touched tab it
replaces the transaction area, preserving the 13 budget/category rows at the
bottom. If more transaction rows are needed, it inserts rows before that
protected block. Dates and amounts are written as spreadsheet numbers; other
month tabs are left unchanged. Only `B:F` transaction values are replaced;
when rows must be inserted, complete sheet rows shift down to preserve the
budget block and the remaining row contents.

Before the first sync:

1. In Google Cloud Console, enable the Google Sheets API and create an OAuth
   client ID for a Desktop app.
2. Save the downloaded client JSON as `credentials.json` in the project
   directory. The account used to authorize must have access to the spreadsheet.
3. Run the converter with the sync options:

   ```powershell
   python bank_csv_converter.py input1.csv input2.csv `
     --sync-google-sheets `
     --google-spreadsheet "https://docs.google.com/spreadsheets/d/SPREADSHEET_ID/edit"
   ```

The first sync opens a browser for Google authorization. The refresh token is
stored locally in `token.json`; both OAuth files are ignored by Git. Custom file
locations can be provided with `--google-oauth-client` and
`--google-oauth-token`. If a month tab or its protected budget block cannot be
found, the sync stops before changing the spreadsheet.

### Tests

Run the unit tests separately from the repository directory:

```powershell
python -m unittest discover -s tests -v
```

### Contributing

If you'd like to contribute to this project, follow these steps:

1. Fork the repository.
2. Create a new branch for your feature: git checkout -b feature-name.
3. Make changes and commit: git commit -m 'Add new feature'.
4. Push to the branch: git push origin feature-name.
5. Submit a pull request.

### License

This project is licensed under the [MIT License](LICENSE.txt). See the [LICENSE.txt](LICENSE.txt) file for the full license text.

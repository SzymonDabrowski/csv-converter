# Project Name

## Overview

This project is designed to process CSV files from a bank and perform various operations on the data to extract useful information. It leverages Python and includes modules for reading CSV files, defining bank structures, and processing data based on certain rules.

## Features

- **CSV File Processing:** The project processes a CSV file containing bank data.
- **Bank Module:** The `bank` module defines a structure for handling bank-related operations.
- **Data Processing:** The project includes functionality to remove column names, filter and sort data, and handle ambiguous data.
- **Category Management:** Categories are managed and compared, and priority exceptions are checked.
- **Export Functionality:** Processed data can be exported to a new CSV file.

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
- `--preserve-repeated-rows`: keep all copies across input files when a row
  occurs more than once in any one file; other cross-file matches are deduplicated.

On Windows, run `run.bat` from the directory containing the bank CSV files to
process them together. It skips generated `out_*.csv` files. This runs the
converter, not the test suite.

### Local Finance Dashboard

#### MVP scope

- Keep the dashboard, transactions, and settings local while preserving the
  existing converter CLI.
- Import original bank exports through the converter. Keep potential duplicates
  visible for review rather than silently discarding them.
- Provide year and month views with transactions, category and priority spending
  totals, and charts.
- Support two salaries and a mortgage with shared defaults and monthly overrides.
  Budget is income minus mortgage; monthly balance is budget minus spending.
- Calculate cumulative savings from a user-provided opening amount and monthly
  balances, with editable future-month forecasts. Exclude average per day.
- Defer dashboard import of existing normalized output and data export.

#### Using the dashboard

The dashboard imports the converter's normalized, tab-delimited output; it does
not replace the bank converter workflow or connect to a remote service. Install
the project dependencies and start it locally:

```powershell
python dashboard_app.py
```

Open `http://127.0.0.1:5000`, then select one or more original bank CSV exports.
The dashboard stages only those files in a temporary directory, runs
`run.bat`, imports regular rows from `out_combined.csv`, excludes rows from
`out_combined_ignored.csv`, and queues rows from `out_combined_ambiguous.csv`
for your review. Pending ambiguous rows do not affect spending totals. Assign a
category and priority to add one as a transaction, or explicitly ignore it.
Within one batch, exact raw rows appearing once per file are deduplicated across
files. If a raw row occurs more than once in any one file, all copies across
the batch are retained: regular transactions appear in duplicate review,
ambiguous rows await classification, and ignored rows are excluded as usual.
Regular duplicate candidates count toward spending until you decide which to keep.
Select multiple ambiguous rows to ignore them in bulk, or accept those with
their own category and priority selected; incomplete rows remain pending.
Transactions and budget settings are stored in the local
`bank_dashboard.sqlite3` file. The database is ignored by Git. To use a
different local database file or port:

```powershell
python dashboard_app.py --database "C:\Users\you\Finance\dashboard.sqlite3" --port 5050
```

The dashboard offers year and month views, a category-by-priority spending
matrix, and spending charts. The month view stacks category spending by
priority in a horizontal diverging chart: positive amounts extend right,
negative amounts left, and each row shows net spending. When a month has
negative amounts, a zero label and guide line mark the change in direction.
Use the chart option to show empty categories in both the matrix and chart. The
year view charts monthly spending and cumulative savings; the monthly spending
chart can show total spending or stack all priorities. Click a priority in the
legend to highlight it, and click it again to restore the full stack. Hover or
focus a chart point or bar for its value, including each category segment in
the month view; the all-priorities view shows each priority on a separate line.
A monthly balance table shows actual and forecast
values, with forecast months marked separately. Enter two salary defaults and a
mortgage; month-specific values can override them. The summary labels default
to Dorotka, Szymon, and Mortgage. Each year has an opening amount and monthly
spending forecast. Use the menu beside Import to open settings and edit overrides
for multiple months at once. In a month view, income and mortgage can also be
edited from the summary. Blank override fields use the shared or yearly defaults.
The initial forecast is 3,214 PLN per month; future months
use the forecast unless you set a monthly override. Monthly balance is income
minus mortgage minus spending, and the annual total adds each month's balance
to the year's opening amount. Repeated transactions are imported rather than discarded and are
marked as possible duplicates next to their descriptions. Transactions can also
be added by hand, including negative amounts for refunds; matching manual entries are
flagged as possible duplicates. Use Review duplicates above the transactions
table to compare matching entries for the selected period and choose which to
keep. Unselected entries are removed only after confirmation and remain in
totals until then. In settings, removed duplicates can be restored individually
or by removal group, or permanently deleted after confirmation. Restored
entries return to duplicate review. Recovery remains local and has no automatic
expiry; removals made before this feature cannot be recovered. Clearing active
transaction data leaves recoverable removals in place. Future months continue
to use their spending forecast for budget and savings calculations. The
transactions table supports 25, 50, 100, or 250 rows per page. Changing the
selection applies it immediately, and page changes keep the table in view.
With JavaScript disabled, use Apply to change the page size. Filter by one or
more categories and priorities using checkbox dropdowns, description, amount or
date, and sort by date or amount in either direction. Amount filters accept
decimal values with a comma or dot and up to two decimal places, including
negative values for refunds. Enter
filter dates as `dd.mm.yyyy`
or use the calendar icon when supported by the browser. Filters combine and apply to the
selected year or month; they do not change totals or charts.
Clearing transaction data also removes
manual entries. The dashboard's `run.bat`
explicit-file mode processes only the files selected for that import and writes
the converter outputs into its temporary workspace.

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

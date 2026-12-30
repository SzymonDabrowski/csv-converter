# CSV Converter and Finance Dashboard

## Overview

Convert supported bank CSV exports into categorized transactions, then explore
them in a local finance dashboard. The dashboard keeps transactions and budget
settings on your machine and does not replace the converter CLI.

## Features

- **Bank CSV conversion:** Process Millennium and Pekao SA exports, categorize
  transactions, and write tab-delimited output.
- **Local dashboard:** Import original exports, review ambiguous transactions and
  possible duplicates, and add transactions manually.
- **Spending views:** Explore year and month views with category and priority
  totals, charts, and a filterable, sortable transactions table.
- **Budget and savings:** Set salary and mortgage defaults, monthly overrides,
  opening balances, and spending forecasts.

## Getting Started

### Prerequisites

- Python 3.9 (the project uses version 3.9.13).
- Windows for importing bank exports through the dashboard. Running `run.bat`
  directly requires `python3.9.exe` on PATH unless `BANK_CONVERTER_PYTHON` is set;
  dashboard imports set it to the dashboard's Python interpreter.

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
- By default, exact source rows seen in an earlier input file are removed from
  later files. Rows that differ in any column are retained, as are repeated rows
  within a file when the row has not appeared in an earlier file.
- `-o output.csv`: optional output filename. By default, one input produces
  `out_<filename>.csv` and multiple inputs produce `out_combined.csv`.
- `--no-dedupe`: keep repeated source rows across input files.
- `--preserve-repeated-rows`: keep all copies across input files when a row
  occurs more than once in any one file; other cross-file matches are deduplicated.

Incoming Pekao pension and benefit payments categorized as `Emerytura, renta`,
loan repayments explicitly labeled `Spłata pożyczki`, and holiday benefits
explicitly labeled `Świadczenie świąteczne z ZFŚS` are ignored as non-spending
income. Other uncertain incoming transactions remain available for review.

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

##### Start the dashboard

Install the project dependencies and start the dashboard locally:

```powershell
python dashboard_app.py
```

Open `http://127.0.0.1:5000`. Transactions and budget settings stay on your
machine in `bank_dashboard.sqlite3`, which is ignored by Git. To use a different
local database or port:

```powershell
python dashboard_app.py --database "C:\Users\you\Finance\dashboard.sqlite3" --port 5050
```

##### Import transactions

Select up to 20 original bank CSV exports per import. The upload request is
limited to 10 MiB, including multipart overhead. The dashboard runs `run.bat`
on only the selected files in a temporary directory, then reads the converter's
tab-delimited output:

- Regular rows from `out_combined.csv` become transactions.
- Rows from `out_combined_ignored.csv` are excluded.
- Rows from `out_combined_ambiguous.csv` await your decision and do not affect
  spending totals. Assign each a category and priority, or ignore it. You can
  accept or ignore multiple rows at once; incomplete rows remain pending.

The dashboard does not replace the converter CLI or connect to a remote service.

##### Review duplicates

Within an import batch, exact raw rows appearing once per file are deduplicated
across files. If a raw row occurs more than once in any one file, all copies
across the batch are retained: regular rows appear in duplicate review,
ambiguous rows await classification, and ignored rows are excluded as usual.
Other matching transactions, including manual entries, are flagged as possible
duplicates rather than discarded.

Select **Review duplicates** above the transactions table to compare matches in
the selected period and choose which to keep. Candidates count toward spending
until unselected entries are removed after confirmation.

In settings, restore removed duplicates individually or by removal group, or
permanently delete them after confirmation. Restored entries return to duplicate
review. Recovery stays local and has no automatic expiry; removals made before
this feature cannot be recovered. Clearing active transaction data leaves
recoverable removals in place.

##### Budget and forecasts

Set two salary defaults and a mortgage. The summary labels default to Dorotka,
Szymon, and Mortgage. Each year also has an opening amount and monthly spending
forecast. Use the menu beside **Import** to change settings or edit multiple
monthly overrides. In a month view, income and mortgage can also be edited
from the summary. Blank overrides use the shared or yearly defaults.

The forecast is expected monthly savings, initially 3,214 PLN. A future month's
balance equals its forecast, and its forecast spending is income minus mortgage
minus that amount (negative if the forecast cannot be met). For the current and
earlier months, the balance is income minus mortgage minus spending. The current
month is marked **In progress** (hover over the label for details), because further spending will
lower its savings. Cumulative savings start from the year's opening amount and
add each month's balance. The monthly balance table distinguishes actual,
in-progress, and forecast values.

Turn on **Compare with forecast** in **Cumulative savings** to compare savings
with the plan: the opening amount plus every month's forecast, using the current
forecast settings. The plan is the same in the year and month views. The table
shows its totals and, up to the current month, how far actual savings are ahead
or behind. A month view highlights the selected month and states its position
against the plan. The switch is off by default, remembered in the browser, and
disabled while there is nothing to compare.

##### Views and charts

The year and month views show transactions, spending by category and priority,
and charts.

- **Month:** The horizontal chart stacks category spending by priority, with
  positive amounts to the right, negative amounts to the left, and net spending
  on each row. A zero label and guide appear when there are negative amounts.
  Use the chart option to show empty categories in both the matrix and chart.
- **Year:** Charts show monthly spending and cumulative savings. Choose total
  spending or all priorities; click a priority in the legend to highlight it,
  and click again to restore the full stack.

Hover over or focus a chart point or bar for its value. The month chart shows
each category segment; the all-priorities view shows each priority separately.

##### Complete a month or year

Use **Mark month complete** or **Mark year complete** in the selected period.
Completed periods are read-only until explicitly reopened with confirmation. A
completed year locks every month; reopening the year preserves any separately
completed months. Imports, reviews, recovery, clearing data, and bulk edits are
rejected in full if they would modify a completed period. Shared budget defaults
remain editable, so those defaults or changes to earlier months can still affect
calculated figures in a completed period.

##### Transactions table

Select **Edit** beside a transaction to change its date, category, priority,
amount, or description. Save or cancel the inline edit. Totals and charts update
after saving; changing the date may move the row to another period. Edits do not
change the source or keep an edit history.

Use the delete icon to permanently remove a transaction after confirmation.
This cannot be undone or restored from duplicate recovery; reimport the original
bank export or add the transaction manually if needed. Completed periods must be
reopened first.

With JavaScript enabled, select individual rows, all rows on the current page,
or all rows matching the current filters, then choose **Delete selected**.
Changing pages or filters clears the selection. If no filters are active, all
matching rows means the entire selected period. Bulk deletion is permanent and
requires confirmation; if any selected row or affected duplicate group belongs
to a completed period, nothing is deleted.

The dashboard retains each imported transaction's original converted
fingerprint. If the same converted row is imported again after an edit, both
transactions are flagged for duplicate review, even if their current values or
periods differ. Matching is not guaranteed if the original data or converter
classification changes. Removed duplicates retain this fingerprint if restored.

Add transactions manually, including negative amounts for refunds. Use **Add
another** to enter several at once; they are saved together, and none are saved
if a row is invalid. With JavaScript enabled, adding transactions keeps the
current view and position while updating its totals. Clearing
transaction data (**Menu** > **Clear imported data**) also removes manual
entries.

- Choose 25, 50, 100, or 250 rows per page. The selection applies immediately;
  without JavaScript, use **Apply**. Page changes keep the table in view.
- Filter by categories, priorities, description, amount, or date, and sort by
  date or amount in either direction. Filters combine within the selected year
  or month and do not change totals or charts.
- Amount filters accept a comma or dot, up to two decimal places, and negative
  values. Enter dates as `dd.mm.yyyy` or use the calendar icon when supported.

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

This project is licensed under the [MIT License](LICENSE.txt).
See the [LICENSE.txt](LICENSE.txt) file for the full license text.

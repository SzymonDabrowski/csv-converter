# Repository guidance for GitHub Copilot

## Existing project

- This is a Python 3.9 project. Keep changes compatible with Python 3.9.
- Preserve the existing bank converter CLI and its output unless a task explicitly changes them.
- Check the existing processors, category rules, and tests before changing transaction processing.
- The converter's `.csv` output is tab-delimited. Do not assume comma-delimited input or output.
- Run tests with `python -m unittest discover -s tests -v`.
- Avoid adding dependencies when the standard library or existing project code is sufficient.
- Once the feature is implemented, ask the user to review and confirm that it meets the requirements before committing or merging the changes.
- Commit automatically only if user explicitly allowed it.

## Local finance dashboard direction

- The planned dashboard is local-first. Keep imported transactions, budget values, and any database on the user's machine; do not add cloud sync or external data transmission unless explicitly requested.
- The MVP imports original bank exports through the converter and retains the existing converter CLI. Importing existing normalized output through the dashboard and data export are deferred unless requested.
- Deduplicate exact raw rows across files in a dashboard import batch, except when a row repeats within any one file: retain all copies across that batch for review. Keep other duplicate candidates visible; do not silently discard potentially legitimate transactions with identical visible fields.
- The dashboard should support year and month views, transactions, spending totals by category and priority, and a chart.
- Budget inputs include both salaries and mortgage. Support shared defaults with monthly overrides.
- Budget is income minus mortgage. Monthly balance/savings is budget minus spending. Annual total is the prior total plus the current month's balance, starting from a user-provided opening amount for the year.
- Future-month forecast values should be editable. Do not include the average-per-day metric in the dashboard.
- Before selecting a dashboard framework or adding dependencies, verify the choice against the existing project and the requested scope.

## UX/UI

- Do not use · or other AI-slop or non-standard characters in the dashboard. Use standard ASCII characters for all text and labels.

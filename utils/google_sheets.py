import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Sequence, Tuple
from urllib.parse import urlparse

from utils.config import OUTPUT_DATE_FORMAT

MONTH_TABS = (
    "Styczeń",
    "Luty",
    "Marzec",
    "Kwiecień",
    "Maj",
    "Czerwiec",
    "Lipiec",
    "Sierpień",
    "Wrzesień",
    "Październik",
    "Listopad",
    "Grudzień",
)
FIRST_TRANSACTION_ROW = 41
FIRST_TRANSACTION_ROW_INDEX = FIRST_TRANSACTION_ROW - 1
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"

_BUDGET_CATEGORIES = (
    ("Dziecko", "Essential"),
    ("Pies", "Essential"),
    ("Odzież", "Essential"),
    ("Samorozwój", "Essential"),
    ("Uroda", "Essential"),
    ("Zdrowie", "Essential"),
    ("Mieszkanie", "Essential"),
    ("Transport", "Essential"),
    ("AGD", "Essential"),
    ("Jedzenie", "Essential"),
    ("Rachunki", "Have to have"),
    ("Rozrywka", "Nice to have"),
    ("Inne", "Shouldn't have"),
)
_BUDGET_DATE = "01.01.2026"


class GoogleSheetsSyncError(RuntimeError):
    """Raised when the spreadsheet cannot be safely synchronized."""


def extract_spreadsheet_id(spreadsheet: str) -> str:
    """Accept a Google Sheets URL or a raw spreadsheet ID."""
    value = spreadsheet.strip()
    if not value:
        raise ValueError("A Google spreadsheet URL or ID is required.")

    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc:
        if (
            parsed.scheme not in ("http", "https")
            or parsed.netloc.lower() != "docs.google.com"
        ):
            raise ValueError("Expected a docs.google.com spreadsheet URL or ID.")
        match = re.match(r"^/spreadsheets/d/([A-Za-z0-9_-]+)(?:/|$)", parsed.path)
        if not match:
            raise ValueError("The URL does not contain a Google spreadsheet ID.")
        return match.group(1)

    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("The spreadsheet ID contains invalid characters.")
    return value


def group_rows_by_month(rows: Sequence[Sequence[str]]) -> Dict[str, List[List[str]]]:
    """Group five-column converter rows by their Polish month tab."""
    grouped: Dict[str, List[List[str]]] = {}
    for row_number, row in enumerate(rows, start=1):
        if len(row) != 5:
            raise GoogleSheetsSyncError(
                "Expected five output columns on row {} but found {}.".format(
                    row_number, len(row)
                )
            )
        try:
            transaction_date = datetime.strptime(row[0].strip(), OUTPUT_DATE_FORMAT)
        except ValueError as error:
            raise GoogleSheetsSyncError(
                "Invalid transaction date on output row {}: {!r}.".format(
                    row_number, row[0]
                )
            ) from error

        month_tab = MONTH_TABS[transaction_date.month - 1]
        grouped.setdefault(month_tab, []).append(list(row))
    return grouped


def find_budget_block_start(values: Sequence[Sequence[str]]) -> int:
    """Return the budget block's zero-based offset from row 41."""
    expected = tuple(
        (_BUDGET_DATE, category, priority) for category, priority in _BUDGET_CATEGORIES
    )
    matches = []
    for start in range(len(values) - len(expected) + 1):
        candidate = tuple(
            tuple(str(cell).strip() for cell in row[:3])
            for row in values[start : start + len(expected)]
        )
        if candidate == expected:
            matches.append(start)

    if len(matches) != 1:
        raise GoogleSheetsSyncError(
            "Expected to find the protected 13-row budget block exactly once "
            "below row {}; found {} matches.".format(
                FIRST_TRANSACTION_ROW, len(matches)
            )
        )

    block_end = matches[0] + len(expected)
    trailing_values = values[block_end:]
    if any(any(str(cell).strip() for cell in row) for row in trailing_values):
        raise GoogleSheetsSyncError(
            "The protected budget block is not at the end of the month tab."
        )
    return matches[0]


def _transaction_cells(row: Sequence[str]) -> List[dict]:
    transaction_date = datetime.strptime(row[0].strip(), OUTPUT_DATE_FORMAT).date()
    try:
        amount = Decimal(row[3].strip().replace(",", "."))
    except InvalidOperation as error:
        raise GoogleSheetsSyncError(
            "Invalid transaction amount: {!r}.".format(row[3])
        ) from error
    if not amount.is_finite():
        raise GoogleSheetsSyncError("Invalid transaction amount: {!r}.".format(row[3]))

    date_serial = (transaction_date - date(1899, 12, 30)).days
    return [
        {"userEnteredValue": {"numberValue": float(date_serial)}},
        {"userEnteredValue": {"stringValue": row[1]}},
        {"userEnteredValue": {"stringValue": row[2]}},
        {"userEnteredValue": {"numberValue": float(amount)}},
        {"userEnteredValue": {"stringValue": row[4]}},
    ]


def build_sheet_requests(
    sheet_id: int,
    budget_block_offset: int,
    rows: Sequence[Sequence[str]],
) -> List[dict]:
    """Replace transaction values while keeping the protected block intact."""
    available_rows = budget_block_offset
    rows_to_insert = max(0, len(rows) - available_rows)
    budget_block_offset += rows_to_insert

    requests = []
    if rows_to_insert:
        insert_at = FIRST_TRANSACTION_ROW_INDEX + available_rows
        requests.append(
            {
                "insertDimension": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "ROWS",
                        "startIndex": insert_at,
                        "endIndex": insert_at + rows_to_insert,
                    },
                    "inheritFromBefore": True,
                }
            }
        )

    cell_rows = []
    for row_index in range(budget_block_offset):
        if row_index < len(rows):
            cells = _transaction_cells(rows[row_index])
        else:
            cells = [{} for _ in range(5)]
        cell_rows.append({"values": cells})

    if cell_rows:
        requests.append(
            {
                "updateCells": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": FIRST_TRANSACTION_ROW_INDEX,
                        "endRowIndex": FIRST_TRANSACTION_ROW_INDEX
                        + budget_block_offset,
                        "startColumnIndex": 1,
                        "endColumnIndex": 6,
                    },
                    "rows": cell_rows,
                    "fields": "userEnteredValue",
                }
            }
        )
    return requests


def create_sheets_service(client_secrets_file: str, token_file: str) -> Any:
    """Authorize a desktop Google user and build the Sheets API service."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as error:
        raise GoogleSheetsSyncError(
            "Google Sheets dependencies are missing; install requirements.txt."
        ) from error

    credentials = None
    if os.path.exists(token_file):
        credentials = Credentials.from_authorized_user_file(token_file, [SHEETS_SCOPE])

    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())

    if not credentials or not credentials.valid:
        if not os.path.isfile(client_secrets_file):
            raise FileNotFoundError(
                "OAuth client file {!r} was not found. Download a Desktop app "
                "OAuth client JSON and pass it with --google-oauth-client.".format(
                    client_secrets_file
                )
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            client_secrets_file, [SHEETS_SCOPE]
        )
        credentials = flow.run_local_server(port=0)

    with open(token_file, "w", encoding="utf-8") as token:
        token.write(credentials.to_json())

    return build("sheets", "v4", credentials=credentials, cache_discovery=False)


def sync_rows(rows: Sequence[Sequence[str]], spreadsheet: str, service: Any) -> int:
    """Safely replace rows on the corresponding month tabs."""
    spreadsheet_id = extract_spreadsheet_id(spreadsheet)
    grouped_rows = group_rows_by_month(rows)
    if not grouped_rows:
        return 0

    spreadsheets = service.spreadsheets()
    metadata = spreadsheets.get(
        spreadsheetId=spreadsheet_id,
        fields="sheets(properties(sheetId,title))",
    ).execute()
    sheet_properties = {
        sheet["properties"]["title"]: sheet["properties"]["sheetId"]
        for sheet in metadata.get("sheets", [])
    }

    missing_tabs = sorted(set(grouped_rows) - set(sheet_properties))
    if missing_tabs:
        raise GoogleSheetsSyncError(
            "The spreadsheet is missing month tab(s): {}.".format(
                ", ".join(missing_tabs)
            )
        )

    requests = []
    for month_tab, month_rows in grouped_rows.items():
        quoted_tab = month_tab.replace("'", "''")
        response = (
            spreadsheets.values()
            .get(
                spreadsheetId=spreadsheet_id,
                range="'{}'!B{}:F".format(quoted_tab, FIRST_TRANSACTION_ROW),
                valueRenderOption="FORMATTED_VALUE",
            )
            .execute()
        )
        values = response.get("values", [])
        block_offset = find_budget_block_start(values)
        requests.extend(
            build_sheet_requests(sheet_properties[month_tab], block_offset, month_rows)
        )

    if requests:
        spreadsheets.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()
    return len(grouped_rows)

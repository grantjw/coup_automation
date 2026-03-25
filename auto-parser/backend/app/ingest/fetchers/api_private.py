from __future__ import annotations

from dataclasses import dataclass

from google.oauth2 import service_account
from googleapiclient.discovery import build


@dataclass(frozen=True)
class SheetGrid:
    grid: list[list[str]]
    fetched_via: str
    tab_name: str | None = None


def fetch_private_api(*, sheet_id: str, tab_name: str, service_account_json_path: str) -> SheetGrid:
    """
    Private sheet fetch via Google Sheets API.

    Notes:
    - This runs sync (API client is sync). For MVP we call it in a thread if needed.
    - Requires the sheet to be shared with the service account email.
    """
    creds = service_account.Credentials.from_service_account_file(
        service_account_json_path,
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    svc = build("sheets", "v4", credentials=creds, cache_discovery=False)

    # Read a whole tab (A:ZZ). This is pragmatic; tune per vendor later.
    rng = f"{tab_name}!A:ZZ"
    resp = svc.spreadsheets().values().get(spreadsheetId=sheet_id, range=rng).execute()
    values = resp.get("values") or []

    grid: list[list[str]] = [[str(c).strip() for c in row] for row in values]
    return SheetGrid(grid=grid, fetched_via="sheets_api", tab_name=tab_name)


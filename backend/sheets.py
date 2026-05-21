"""Google Sheets integration — creates one sheet per scrape request."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

HEADERS = [
    "Name", "Phone", "Street", "City", "State",
    "Latitude", "Longitude", "Website", "Type", "Sub Type",
    "Category", "Status", "Location Link", "About / Description", "Photo URL",
]

_BACKEND_DIR = Path(__file__).resolve().parent


def resolve_service_account_json_path() -> str:
    """
    Resolve GOOGLE_SERVICE_ACCOUNT_JSON to an absolute path.
    Relative paths are resolved against the backend/ directory (not process CWD),
    so uvicorn can be started from the repo root.
    """
    raw = (settings.google_service_account_json or "").strip()
    if not raw:
        raise FileNotFoundError(
            "GOOGLE_SERVICE_ACCOUNT_JSON is empty. Set it in backend/.env "
            "(e.g. service_account.json)."
        )

    p = Path(raw).expanduser()
    if p.is_file():
        return str(p.resolve())

    cleaned = raw.lstrip("./").lstrip("\\/")
    candidate = _BACKEND_DIR / cleaned
    if candidate.is_file():
        return str(candidate.resolve())

    raise FileNotFoundError(
        f"Service account JSON not found. Tried: {p.resolve()} and {candidate}. "
        "Place service_account.json in backend/ or set an absolute path in .env."
    )


def verify_sheets_credentials_sync() -> dict:
    """
    Load credentials and list spreadsheets (first page) to confirm Sheets + Drive access.
    """
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependencies. Run: pip install gspread google-auth"
        ) from exc

    json_path = resolve_service_account_json_path()
    creds = Credentials.from_service_account_file(json_path, scopes=SCOPES)
    client = gspread.authorize(creds)
    files = client.list_spreadsheet_files()
    return {
        "credentials_file": json_path,
        "service_account_email": creds.service_account_email,
        "spreadsheet_files_visible": len(files),
    }


def _sync_create_sheet(location: str, places: List[Dict[str, Any]]) -> str:
    """Synchronous sheet creation — runs inside an executor thread."""
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependencies. Run: pip install gspread google-auth"
        ) from exc

    json_path = resolve_service_account_json_path()
    creds = Credentials.from_service_account_file(json_path, scopes=SCOPES)
    client = gspread.authorize(creds)
    sa_email = creds.service_account_email

    sheet_name = location.strip().title()
    folder_id = (settings.google_sheets_folder_id or "").strip()

    try:
        if folder_id:
            spreadsheet = client.create(sheet_name, folder_id=folder_id)
        else:
            spreadsheet = client.create(sheet_name)
    except Exception as exc:
        err = str(exc).lower()
        if "quota" in err or "403" in str(exc):
            raise RuntimeError(
                "Google Drive blocked creating a spreadsheet (often: service account storage quota). "
                f"In Google Drive, create a folder, share it with this service account as Editor: {sa_email}. "
                "Open the folder in your browser and copy its ID from the URL "
                "(the part after /folders/). Set GOOGLE_SHEETS_FOLDER_ID in backend/.env to that ID."
            ) from exc
        raise

    # Allow anyone with the link to view.
    spreadsheet.share(None, perm_type="anyone", role="reader", notify=False)

    if settings.google_sheets_share_email:
        spreadsheet.share(
            settings.google_sheets_share_email,
            perm_type="user",
            role="writer",
            notify=False,
        )

    worksheet = spreadsheet.sheet1
    worksheet.update_title(sheet_name)

    rows: List[List[str]] = [HEADERS]
    for place in places:
        addr = place.get("address") or {}
        if hasattr(addr, "dict"):
            addr = addr.dict()

        rows.append([
            str(place.get("name") or ""),
            str(place.get("phone") or ""),
            str(addr.get("street") or ""),
            str(addr.get("city") or ""),
            str(addr.get("state") or ""),
            str(place.get("latitude") or ""),
            str(place.get("longitude") or ""),
            str(place.get("website") or ""),
            str(place.get("type") or ""),
            str(place.get("sub_type") or ""),
            str(place.get("category") or ""),
            str(place.get("status") or ""),
            str(place.get("location_link") or ""),
            str(place.get("about") or place.get("description") or ""),
            str(place.get("photo_url") or ""),
        ])

    # gspread 6+: update(values, range_name, raw=...) — values first, not "A1" first.
    num_rows = len(rows)
    num_cols = len(HEADERS)
    end_col_letter = chr(ord("A") + num_cols - 1)  # A..O for 15 cols
    range_a1 = f"A1:{end_col_letter}{num_rows}"
    worksheet.update(rows, range_a1, raw=True)

    try:
        worksheet.format(f"A1:{end_col_letter}1", {"textFormat": {"bold": True}})
    except Exception:
        pass

    return spreadsheet.url


async def create_location_sheet(
    location: str, places: List[Dict[str, Any]]
) -> Optional[str]:
    """
    Create a Google Sheet named after the location, populate it, and return the URL.
    Returns None if GOOGLE_SERVICE_ACCOUNT_JSON is not configured.
    """
    if not (settings.google_service_account_json or "").strip():
        return None

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _sync_create_sheet, location, places)

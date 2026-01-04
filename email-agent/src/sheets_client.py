"""
Google Sheets Client for AI Email Agent

This module handles logging all email activity to a Google Sheet:
- Incoming emails with their categories
- Generated drafts
- Approval/rejection status
- Feedback received

Why Google Sheets?
-----------------
1. Easy to view and share with team members
2. No database setup needed
3. Built-in search, filter, and chart features
4. Accessible from any device
5. Can export to CSV for analysis

Sheet Structure:
---------------
The log sheet has these columns:
| Timestamp | From | Subject | Category | Draft Preview | Status | Feedback |

Authentication:
--------------
Uses the same OAuth credentials as Gmail. The first time you run,
it will ask for permission to access your Google Sheets.
"""

from datetime import datetime
from typing import List, Dict, Any, Optional
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


class SheetsClient:
    """
    Client for logging to Google Sheets.

    Creates a structured log of all email agent activity that you
    can use for:
    - Tracking email volume and categories
    - Reviewing past decisions
    - Analyzing response patterns
    - Building reports

    Usage:
        sheets = SheetsClient(
            credentials_path="credentials/credentials.json",
            token_path="credentials/token.json",
            spreadsheet_id="your_spreadsheet_id",
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )

        # Log an email
        sheets.log_email(
            email_from="client@example.com",
            email_subject="Inquiry",
            category="LEAD",
            draft_preview="Thanks for reaching out...",
            status="PENDING"
        )
    """

    # Column headers for the log sheet
    HEADERS = [
        "Timestamp",
        "From",
        "Subject",
        "Category",
        "Draft Preview",
        "Status",
        "Feedback",
        "Email ID",
        "Draft ID"
    ]

    def __init__(
        self,
        credentials_path: Path,
        token_path: Path,
        spreadsheet_id: str,
        sheet_name: str = "Email Log",
        scopes: List[str] = None
    ):
        """
        Initialize the Sheets client.

        Args:
            credentials_path: Path to OAuth credentials JSON
            token_path: Path to store auth token
            spreadsheet_id: ID of your Google Sheet
            sheet_name: Name of the sheet/tab to use
            scopes: OAuth scopes (defaults to spreadsheets scope)
        """
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.spreadsheet_id = spreadsheet_id
        self.sheet_name = sheet_name
        self.scopes = scopes or [
            "https://www.googleapis.com/auth/spreadsheets"
        ]

        self.service = None
        self._authenticated = False

    def _authenticate(self) -> None:
        """
        Authenticate with Google Sheets API.

        Similar to Gmail authentication - uses OAuth with saved tokens.
        """
        if self._authenticated:
            return

        creds = None

        # Load existing token
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(
                str(self.token_path),
                self.scopes
            )

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Credentials not found: {self.credentials_path}"
                    )

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path),
                    self.scopes
                )
                creds = flow.run_local_server(port=0)

            # Save token
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.token_path, "w") as f:
                f.write(creds.to_json())

        self.service = build("sheets", "v4", credentials=creds)
        self._authenticated = True

    def _ensure_headers(self) -> None:
        """
        Ensure the sheet has proper headers.

        Checks row 1 and adds headers if missing.
        """
        self._authenticate()

        try:
            # Read first row
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A1:I1"
            ).execute()

            existing = result.get("values", [[]])[0]

            # Add headers if missing or incomplete
            if not existing or existing != self.HEADERS:
                self.service.spreadsheets().values().update(
                    spreadsheetId=self.spreadsheet_id,
                    range=f"{self.sheet_name}!A1:I1",
                    valueInputOption="RAW",
                    body={"values": [self.HEADERS]}
                ).execute()

                # Format header row (bold)
                self._format_header_row()

        except HttpError as e:
            if "Unable to parse range" in str(e):
                # Sheet doesn't exist, create it
                self._create_sheet()
            else:
                raise

    def _create_sheet(self) -> None:
        """
        Create the log sheet if it doesn't exist.
        """
        try:
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={
                    "requests": [{
                        "addSheet": {
                            "properties": {"title": self.sheet_name}
                        }
                    }]
                }
            ).execute()

            # Add headers
            self.service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A1:I1",
                valueInputOption="RAW",
                body={"values": [self.HEADERS]}
            ).execute()

        except HttpError as e:
            print(f"⚠️ Could not create sheet: {e}")

    def _format_header_row(self) -> None:
        """
        Apply formatting to the header row.
        """
        try:
            # Get sheet ID
            spreadsheet = self.service.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id
            ).execute()

            sheet_id = None
            for sheet in spreadsheet.get("sheets", []):
                if sheet["properties"]["title"] == self.sheet_name:
                    sheet_id = sheet["properties"]["sheetId"]
                    break

            if sheet_id is None:
                return

            # Apply bold formatting
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={
                    "requests": [{
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": 0,
                                "endRowIndex": 1
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "textFormat": {"bold": True},
                                    "backgroundColor": {
                                        "red": 0.9,
                                        "green": 0.9,
                                        "blue": 0.9
                                    }
                                }
                            },
                            "fields": "userEnteredFormat(textFormat,backgroundColor)"
                        }
                    }]
                }
            ).execute()

        except HttpError:
            pass  # Formatting is optional

    def log_email(
        self,
        email_from: str,
        email_subject: str,
        category: str,
        draft_preview: str = "",
        status: str = "PENDING",
        feedback: str = "",
        email_id: str = "",
        draft_id: str = ""
    ) -> bool:
        """
        Log an email entry to the sheet.

        Args:
            email_from: Sender address
            email_subject: Subject line
            category: Email category (LEAD, etc.)
            draft_preview: First ~100 chars of draft
            status: Current status (PENDING, SENT, REJECTED)
            feedback: Any feedback provided
            email_id: Gmail email ID
            draft_id: Gmail draft ID

        Returns:
            True if logged successfully
        """
        self._authenticate()
        self._ensure_headers()

        # Build row data
        row = [
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            email_from[:50],  # Truncate for readability
            email_subject[:80],
            category,
            draft_preview[:200] if draft_preview else "",
            status,
            feedback[:200] if feedback else "",
            email_id,
            draft_id
        ]

        try:
            self.service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A:I",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]}
            ).execute()

            print(f"   📊 Logged to Sheets: {email_subject[:30]}...")
            return True

        except HttpError as e:
            print(f"   ⚠️ Could not log to Sheets: {e}")
            return False

    def update_status(
        self,
        draft_id: str,
        status: str,
        feedback: str = ""
    ) -> bool:
        """
        Update the status of an existing entry by draft ID.

        Args:
            draft_id: The Gmail draft ID to find
            status: New status
            feedback: Updated feedback

        Returns:
            True if updated successfully
        """
        self._authenticate()

        try:
            # Find the row with this draft ID
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A:I"
            ).execute()

            rows = result.get("values", [])

            for i, row in enumerate(rows):
                if len(row) >= 9 and row[8] == draft_id:
                    # Found it - update status and feedback columns
                    row_num = i + 1  # 1-indexed
                    updates = [[status, feedback if feedback else row[6] if len(row) > 6 else ""]]

                    self.service.spreadsheets().values().update(
                        spreadsheetId=self.spreadsheet_id,
                        range=f"{self.sheet_name}!F{row_num}:G{row_num}",
                        valueInputOption="RAW",
                        body={"values": updates}
                    ).execute()

                    return True

            return False  # Draft ID not found

        except HttpError as e:
            print(f"   ⚠️ Could not update Sheets: {e}")
            return False

    def get_recent_entries(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Get recent log entries.

        Args:
            limit: Maximum entries to return

        Returns:
            List of entry dictionaries
        """
        self._authenticate()

        try:
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A:I"
            ).execute()

            rows = result.get("values", [])

            if len(rows) <= 1:  # Only headers
                return []

            # Convert to list of dicts (skip header)
            entries = []
            for row in rows[-limit:][::-1]:  # Most recent first
                if len(row) >= 6:
                    entries.append({
                        "timestamp": row[0] if len(row) > 0 else "",
                        "from": row[1] if len(row) > 1 else "",
                        "subject": row[2] if len(row) > 2 else "",
                        "category": row[3] if len(row) > 3 else "",
                        "draft_preview": row[4] if len(row) > 4 else "",
                        "status": row[5] if len(row) > 5 else "",
                        "feedback": row[6] if len(row) > 6 else "",
                        "email_id": row[7] if len(row) > 7 else "",
                        "draft_id": row[8] if len(row) > 8 else "",
                    })

            return entries

        except HttpError as e:
            print(f"⚠️ Could not read Sheets: {e}")
            return []

    def get_stats(self) -> Dict[str, Any]:
        """
        Get statistics from the log.

        Returns:
            Dict with category counts, status counts, etc.
        """
        self._authenticate()

        try:
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.sheet_name}!A:I"
            ).execute()

            rows = result.get("values", [])

            if len(rows) <= 1:
                return {"total": 0}

            # Count by category and status
            categories = {}
            statuses = {}

            for row in rows[1:]:  # Skip header
                if len(row) >= 6:
                    cat = row[3] if len(row) > 3 else "UNKNOWN"
                    status = row[5] if len(row) > 5 else "UNKNOWN"

                    categories[cat] = categories.get(cat, 0) + 1
                    statuses[status] = statuses.get(status, 0) + 1

            return {
                "total": len(rows) - 1,
                "by_category": categories,
                "by_status": statuses
            }

        except HttpError as e:
            print(f"⚠️ Could not get stats: {e}")
            return {"total": 0, "error": str(e)}


class MockSheetsClient:
    """
    Mock client for testing without Google API access.

    Use this in development or tests when you don't want to
    hit the real Google Sheets API.
    """

    def __init__(self, *args, **kwargs):
        self.logs = []

    def log_email(self, **kwargs) -> bool:
        self.logs.append(kwargs)
        print(f"   📊 [MOCK] Logged: {kwargs.get('email_subject', '')[:30]}")
        return True

    def update_status(self, draft_id: str, status: str, feedback: str = "") -> bool:
        print(f"   📊 [MOCK] Updated {draft_id}: {status}")
        return True

    def get_recent_entries(self, limit: int = 20) -> List[Dict[str, Any]]:
        return self.logs[-limit:]

    def get_stats(self) -> Dict[str, Any]:
        return {"total": len(self.logs), "mock": True}

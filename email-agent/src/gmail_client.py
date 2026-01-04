"""
Gmail API Client for AI Email Agent

This module handles all Gmail operations:
- Reading unread emails
- Creating drafts
- Sending emails
- Marking emails as read

How Gmail API Authentication Works:
----------------------------------
1. First run: Opens browser for Google OAuth consent
2. User grants permissions to the app
3. Token is saved locally for future runs
4. Subsequent runs: Uses saved token automatically
5. Token auto-refreshes when needed

Gmail API Concepts:
------------------
- Messages: Individual emails with ID, thread ID, labels
- Threads: Conversation chains (multiple messages)
- Labels: Gmail's tag system (INBOX, UNREAD, SENT, etc.)
- Drafts: Unsent messages stored in Drafts folder
"""

import base64
import json
from email.mime.text import MIMEText
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Any
from dataclasses import dataclass

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


@dataclass
class Email:
    """
    Represents an email message with all relevant fields.

    This is our internal representation of an email, parsed from
    Gmail's API response into a clean, usable format.
    """
    id: str                    # Gmail's unique message ID
    thread_id: str             # Conversation thread ID
    sender: str                # From address
    sender_name: str           # Sender's display name (if available)
    to: str                    # To address
    subject: str               # Email subject line
    body: str                  # Plain text body content
    date: datetime             # When the email was received
    labels: List[str]          # Gmail labels (INBOX, UNREAD, etc.)
    snippet: str               # Short preview text


@dataclass
class Draft:
    """
    Represents an email draft saved in Gmail.

    After creating a draft, we store this info to track it
    and send it later when approved.
    """
    id: str                    # Gmail's draft ID
    message_id: str            # The underlying message ID
    to: str                    # Recipient
    subject: str               # Subject line
    body: str                  # Draft content


class GmailClient:
    """
    Client for interacting with Gmail API.

    Usage:
        # Initialize (will prompt for auth on first run)
        gmail = GmailClient(credentials_path, token_path, scopes)

        # Get unread emails
        emails = gmail.get_unread_emails(since_hours=24)

        # Create a draft
        draft = gmail.create_draft(
            to="recipient@example.com",
            subject="Re: Your inquiry",
            body="Thanks for reaching out..."
        )

        # Send the draft
        gmail.send_draft(draft.id)
    """

    def __init__(
        self,
        credentials_path: Path,
        token_path: Path,
        scopes: List[str]
    ):
        """
        Initialize Gmail client with OAuth credentials.

        Args:
            credentials_path: Path to credentials.json from Google Cloud Console
            token_path: Path where auth token will be saved
            scopes: List of Gmail API scopes needed

        The first time you run this, it will open a browser window
        for you to authenticate with Google. After that, it uses
        the saved token.
        """
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.scopes = scopes
        self.service = None
        self._authenticate()

    def _authenticate(self) -> None:
        """
        Authenticate with Gmail API using OAuth 2.0.

        This handles the full OAuth flow:
        1. Check for existing valid token
        2. Refresh token if expired
        3. Run full OAuth flow if no token exists

        The token is saved to token_path for future use.
        """
        creds = None

        # Step 1: Try to load existing token
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(
                str(self.token_path),
                self.scopes
            )

        # Step 2: Handle missing or expired credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                # Token expired but we have refresh token - just refresh
                print("🔄 Refreshing Gmail authentication token...")
                creds.refresh(Request())
            else:
                # No valid credentials - run full OAuth flow
                print("🔐 Gmail authentication required...")
                print("   A browser window will open for you to sign in.")
                print("   (This only happens once)")

                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Credentials file not found: {self.credentials_path}\n"
                        f"Download it from Google Cloud Console > APIs > Credentials"
                    )

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path),
                    self.scopes
                )
                creds = flow.run_local_server(port=0)

            # Save the credentials for next run
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.token_path, "w") as token_file:
                token_file.write(creds.to_json())
            print("✅ Gmail authentication successful!")

        # Step 3: Build the Gmail service object
        self.service = build("gmail", "v1", credentials=creds)

    def get_unread_emails(
        self,
        since_hours: int = 24,
        max_results: int = 50
    ) -> List[Email]:
        """
        Fetch unread emails from the inbox.

        Args:
            since_hours: Only get emails from the last N hours
            max_results: Maximum number of emails to fetch

        Returns:
            List of Email objects with parsed content

        Note:
            This filters for emails that are:
            - In the INBOX (not spam, trash, etc.)
            - Marked as UNREAD
            - Received within the time window
        """
        try:
            # Build search query for Gmail
            # Gmail uses a special query syntax similar to search operators
            since_date = datetime.now() - timedelta(hours=since_hours)
            query = (
                f"is:unread "
                f"in:inbox "
                f"after:{since_date.strftime('%Y/%m/%d')}"
            )

            print(f"📥 Fetching unread emails (last {since_hours} hours)...")

            # Step 1: Get list of message IDs matching our query
            results = self.service.users().messages().list(
                userId="me",
                q=query,
                maxResults=max_results
            ).execute()

            messages = results.get("messages", [])

            if not messages:
                print("   No new unread emails found.")
                return []

            print(f"   Found {len(messages)} unread email(s)")

            # Step 2: Fetch full details for each message
            emails = []
            for msg_data in messages:
                email = self._get_email_details(msg_data["id"])
                if email:
                    emails.append(email)

            return emails

        except HttpError as error:
            print(f"❌ Gmail API error: {error}")
            raise

    def _get_email_details(self, message_id: str) -> Optional[Email]:
        """
        Fetch and parse full details for a single email.

        Args:
            message_id: Gmail's unique message ID

        Returns:
            Email object with all fields populated, or None if parse fails

        This does the heavy lifting of:
        1. Fetching the raw message from Gmail
        2. Parsing headers (From, To, Subject, Date)
        3. Extracting the plain text body
        4. Converting to our Email dataclass
        """
        try:
            # Fetch the full message
            message = self.service.users().messages().get(
                userId="me",
                id=message_id,
                format="full"
            ).execute()

            # Parse headers into a dict for easy access
            headers = {}
            for header in message.get("payload", {}).get("headers", []):
                headers[header["name"].lower()] = header["value"]

            # Extract sender info
            from_header = headers.get("from", "Unknown")
            sender_name, sender_email = self._parse_sender(from_header)

            # Extract body text
            body = self._extract_body(message.get("payload", {}))

            # Parse date
            date_str = headers.get("date", "")
            try:
                # Gmail dates are in RFC 2822 format
                from email.utils import parsedate_to_datetime
                date = parsedate_to_datetime(date_str)
            except (ValueError, TypeError):
                date = datetime.now()

            return Email(
                id=message_id,
                thread_id=message.get("threadId", ""),
                sender=sender_email,
                sender_name=sender_name,
                to=headers.get("to", ""),
                subject=headers.get("subject", "(No Subject)"),
                body=body,
                date=date,
                labels=message.get("labelIds", []),
                snippet=message.get("snippet", "")
            )

        except HttpError as error:
            print(f"   ⚠️  Could not fetch email {message_id}: {error}")
            return None

    def _parse_sender(self, from_header: str) -> tuple[str, str]:
        """
        Parse the From header into name and email.

        From headers can be in several formats:
        - "John Doe <john@example.com>"
        - "john@example.com"
        - "<john@example.com>"

        Returns:
            Tuple of (display_name, email_address)
        """
        import re

        # Pattern to match "Name <email>" format
        match = re.match(r'^"?([^"<]+)"?\s*<([^>]+)>$', from_header.strip())

        if match:
            return match.group(1).strip(), match.group(2).strip()

        # Pattern for just email or <email>
        email_match = re.match(r'^<?([^<>]+@[^<>]+)>?$', from_header.strip())
        if email_match:
            email = email_match.group(1).strip()
            return email.split("@")[0], email

        return from_header, from_header

    def _extract_body(self, payload: Dict[str, Any]) -> str:
        """
        Extract plain text body from email payload.

        Gmail API returns emails in a nested MIME structure.
        This function recursively searches for the plain text part.

        Email structure can be:
        - Simple: Just a body with data
        - Multipart: Multiple parts (text + HTML, or text + attachments)
        - Nested: Multipart containing multipart

        We prefer plain text over HTML for cleaner AI processing.
        """
        # Check if this part has direct body data
        if "body" in payload and "data" in payload["body"]:
            mime_type = payload.get("mimeType", "")
            if mime_type == "text/plain" or not payload.get("parts"):
                # Decode base64url encoded content
                data = payload["body"]["data"]
                decoded = base64.urlsafe_b64decode(data).decode("utf-8")
                return decoded

        # Check nested parts (multipart emails)
        if "parts" in payload:
            # First, look for plain text part
            for part in payload["parts"]:
                if part.get("mimeType") == "text/plain":
                    body = self._extract_body(part)
                    if body:
                        return body

            # If no plain text, recursively search all parts
            for part in payload["parts"]:
                body = self._extract_body(part)
                if body:
                    return body

        return ""

    def create_draft(
        self,
        to: str,
        subject: str,
        body: str,
        reply_to_message_id: Optional[str] = None
    ) -> Draft:
        """
        Create a draft email in Gmail's Drafts folder.

        Args:
            to: Recipient email address
            subject: Email subject line
            body: Email body text
            reply_to_message_id: If replying, the original message ID

        Returns:
            Draft object with the created draft's ID

        The draft will appear in your Gmail Drafts folder,
        where you can review it before sending.
        """
        try:
            # Create the email message
            message = MIMEText(body)
            message["to"] = to
            message["subject"] = subject

            # If this is a reply, add threading headers
            if reply_to_message_id:
                # Get original message for headers
                original = self.service.users().messages().get(
                    userId="me",
                    id=reply_to_message_id,
                    format="metadata",
                    metadataHeaders=["Message-ID", "References"]
                ).execute()

                headers = {
                    h["name"]: h["value"]
                    for h in original.get("payload", {}).get("headers", [])
                }

                if "Message-ID" in headers:
                    message["In-Reply-To"] = headers["Message-ID"]
                    refs = headers.get("References", "")
                    message["References"] = f"{refs} {headers['Message-ID']}".strip()

            # Encode for Gmail API
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")

            # Create the draft
            draft_body = {"message": {"raw": raw}}

            # If replying, attach to the same thread
            if reply_to_message_id:
                original = self.service.users().messages().get(
                    userId="me",
                    id=reply_to_message_id,
                    format="minimal"
                ).execute()
                draft_body["message"]["threadId"] = original.get("threadId")

            draft = self.service.users().drafts().create(
                userId="me",
                body=draft_body
            ).execute()

            print(f"   ✏️  Draft created: {subject[:50]}...")

            return Draft(
                id=draft["id"],
                message_id=draft["message"]["id"],
                to=to,
                subject=subject,
                body=body
            )

        except HttpError as error:
            print(f"❌ Failed to create draft: {error}")
            raise

    def send_draft(self, draft_id: str) -> Dict[str, Any]:
        """
        Send a previously created draft.

        Args:
            draft_id: The ID of the draft to send

        Returns:
            The sent message details from Gmail API

        After sending, the draft is removed from Drafts folder
        and the message appears in Sent folder.
        """
        try:
            result = self.service.users().drafts().send(
                userId="me",
                body={"id": draft_id}
            ).execute()

            print(f"   📤 Email sent! Message ID: {result['id']}")
            return result

        except HttpError as error:
            print(f"❌ Failed to send draft: {error}")
            raise

    def delete_draft(self, draft_id: str) -> None:
        """
        Delete a draft (e.g., if rejected during review).

        Args:
            draft_id: The ID of the draft to delete
        """
        try:
            self.service.users().drafts().delete(
                userId="me",
                id=draft_id
            ).execute()
            print(f"   🗑️  Draft deleted")

        except HttpError as error:
            print(f"❌ Failed to delete draft: {error}")
            raise

    def mark_as_read(self, message_id: str) -> None:
        """
        Mark an email as read (remove UNREAD label).

        Args:
            message_id: The ID of the message to mark as read

        We call this after processing an email so it won't
        be picked up again on the next run.
        """
        try:
            self.service.users().messages().modify(
                userId="me",
                id=message_id,
                body={"removeLabelIds": ["UNREAD"]}
            ).execute()

        except HttpError as error:
            print(f"⚠️  Could not mark message as read: {error}")

    def get_draft(self, draft_id: str) -> Optional[Draft]:
        """
        Retrieve details of a specific draft.

        Args:
            draft_id: The ID of the draft to retrieve

        Returns:
            Draft object or None if not found
        """
        try:
            draft = self.service.users().drafts().get(
                userId="me",
                id=draft_id,
                format="full"
            ).execute()

            message = draft.get("message", {})
            headers = {
                h["name"].lower(): h["value"]
                for h in message.get("payload", {}).get("headers", [])
            }

            body = self._extract_body(message.get("payload", {}))

            return Draft(
                id=draft_id,
                message_id=message.get("id", ""),
                to=headers.get("to", ""),
                subject=headers.get("subject", ""),
                body=body
            )

        except HttpError as error:
            print(f"⚠️  Could not retrieve draft: {error}")
            return None

"""
AI Email Agent - Main Orchestrator

This is the entry point for the email agent. It coordinates all components:
- Gmail client for reading emails and managing drafts
- Ollama client for AI categorization and drafting
- Telegram bot for human review
- Feedback store for learning
- Google Sheets for logging
- Scheduler for timed runs

Run Modes:
---------
1. Scheduled: Run automatically at 7:30 AM and 12:30 PM
   python -m src.main --scheduled

2. Once: Process emails once and exit
   python -m src.main --once

3. Interactive: Run with Telegram bot for live interaction
   python -m src.main --interactive

4. Test: Run with mock services for testing
   python -m src.main --test
"""

import asyncio
import argparse
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Optional

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import config, load_config
from src.gmail_client import GmailClient, Email
from src.ollama_client import OllamaClient, check_ollama_status
from src.categorizer import EmailCategorizer, CategorizedEmail
from src.drafter import EmailDrafter, DraftResult, format_drafts_for_review
from src.feedback_store import FeedbackStore
from src.sheets_client import SheetsClient, MockSheetsClient
from src.telegram_bot import TelegramBot, TelegramNotifier
from src.scheduler import EmailAgentScheduler


class EmailAgent:
    """
    Main email agent that orchestrates all components.

    This is the central class that ties everything together.
    It provides high-level methods for the common workflows:
    - process_emails(): Fetch, categorize, draft, and send for review
    - handle_approval(): Send an approved draft
    - handle_feedback(): Learn from feedback and optionally regenerate

    Usage:
        agent = EmailAgent()
        await agent.initialize()
        await agent.process_emails()
    """

    def __init__(self):
        """
        Initialize the email agent.

        Components are initialized lazily in initialize() to allow
        for proper async setup and error handling.
        """
        # Core components (initialized in initialize())
        self.gmail: Optional[GmailClient] = None
        self.ollama: Optional[OllamaClient] = None
        self.categorizer: Optional[EmailCategorizer] = None
        self.drafter: Optional[EmailDrafter] = None
        self.feedback_store: Optional[FeedbackStore] = None
        self.sheets: Optional[SheetsClient] = None
        self.telegram: Optional[TelegramBot] = None
        self.scheduler: Optional[EmailAgentScheduler] = None

        # State tracking
        self.pending_drafts: List[DraftResult] = []
        self.is_initialized = False

    async def initialize(self, use_mocks: bool = False) -> None:
        """
        Initialize all components.

        Args:
            use_mocks: If True, use mock services for testing

        This sets up all the clients and connections needed
        for the agent to run. Call this before any other methods.
        """
        print("🚀 Initializing Email Agent...")

        # Reload config in case it wasn't loaded at import time
        global config
        if config is None:
            config = load_config()

        # Check Ollama first (required)
        print("\n1️⃣  Checking Ollama...")
        ollama_status = check_ollama_status(config.ollama.host)
        if not ollama_status["running"]:
            print(f"   ❌ Ollama not running at {config.ollama.host}")
            print("   Start it with: ollama serve")
            raise RuntimeError("Ollama not available")

        # Initialize Ollama client
        self.ollama = OllamaClient(
            host=config.ollama.host,
            categorizer_model=config.ollama.categorizer_model,
            drafter_model=config.ollama.drafter_model
        )

        # Initialize Gmail client
        print("\n2️⃣  Setting up Gmail...")
        self.gmail = GmailClient(
            credentials_path=config.google.credentials_path,
            token_path=config.google.token_path,
            scopes=config.google.SCOPES
        )

        # Initialize categorizer and drafter
        print("\n3️⃣  Setting up AI components...")
        self.categorizer = EmailCategorizer(self.ollama)
        self.drafter = EmailDrafter(
            ollama_client=self.ollama,
            gmail_client=self.gmail,
            business_name=config.agent.business_name,
            your_name=config.agent.your_name,
            your_email=config.agent.your_email,
            max_words=config.agent.max_draft_words
        )

        # Initialize feedback store
        print("\n4️⃣  Setting up feedback store...")
        db_path = Path(__file__).parent.parent / "data" / "feedback.db"
        self.feedback_store = FeedbackStore(str(db_path))

        # Initialize Google Sheets (or mock)
        print("\n5️⃣  Setting up Google Sheets...")
        if use_mocks or not config.google.sheets_id:
            self.sheets = MockSheetsClient()
            print("   Using mock Sheets client")
        else:
            self.sheets = SheetsClient(
                credentials_path=config.google.credentials_path,
                token_path=config.google.token_path,
                spreadsheet_id=config.google.sheets_id,
                sheet_name=config.google.sheets_tab_name
            )

        # Initialize Telegram bot
        print("\n6️⃣  Setting up Telegram...")
        if config.telegram.bot_token and config.telegram.user_id:
            self.telegram = TelegramBot(
                token=config.telegram.bot_token,
                user_id=config.telegram.user_id,
                on_approved=self._handle_approval,
                on_feedback=self._handle_feedback,
                on_rejected=self._handle_rejection
            )
        else:
            print("   ⚠️  Telegram not configured (will skip notifications)")

        # Initialize scheduler
        print("\n7️⃣  Setting up scheduler...")
        self.scheduler = EmailAgentScheduler(
            timezone=config.schedule.timezone,
            morning_time=config.schedule.morning_time,
            afternoon_time=config.schedule.afternoon_time
        )
        self.scheduler.set_job(self.process_emails)

        self.is_initialized = True
        print("\n✅ Email Agent initialized successfully!")

    async def process_emails(self) -> List[DraftResult]:
        """
        Main processing workflow: fetch, categorize, draft, notify.

        Returns:
            List of DraftResult objects for emails that got drafts

        This is the core workflow that runs on schedule or manually:
        1. Fetch unread emails from Gmail
        2. Categorize each email
        3. Generate draft responses for non-IGNORE emails
        4. Log to Google Sheets
        5. Send summary to Telegram for review
        """
        if not self.is_initialized:
            raise RuntimeError("Agent not initialized. Call initialize() first.")

        print("\n📬 Processing emails...")

        # Step 1: Fetch unread emails
        emails = self.gmail.get_unread_emails(since_hours=12)

        if not emails:
            print("   No unread emails to process")
            if self.telegram:
                await self.telegram.send_message(
                    "📭 No new emails to review this time!"
                )
            return []

        print(f"   Found {len(emails)} unread email(s)")

        # Step 2: Categorize emails
        print("\n🏷️  Categorizing emails...")
        categorized = self.categorizer.categorize_batch(emails)
        print(self.categorizer.format_summary(categorized))

        # Step 3: Load feedback context for drafting
        feedback_context = self.feedback_store.get_lessons_for_prompt()
        if feedback_context:
            print(f"   📚 Loaded {feedback_context.count('- ')} learned lessons")
        self.drafter.set_feedback_context(feedback_context)

        # Step 4: Generate drafts
        print("\n✍️  Generating drafts...")
        drafts = self.drafter.create_drafts_batch(categorized)

        # Step 5: Log to Google Sheets
        print("\n📊 Logging to Sheets...")
        for draft in drafts:
            self.sheets.log_email(
                email_from=draft.email.sender,
                email_subject=draft.email.subject,
                category=draft.category,
                draft_preview=draft.draft_text[:200],
                status="PENDING",
                email_id=draft.email.id,
                draft_id=draft.draft.id
            )

            # Also log to feedback store for history
            self.feedback_store.log_draft(
                email_id=draft.email.id,
                email_from=draft.email.sender,
                email_subject=draft.email.subject,
                email_category=draft.category,
                draft_text=draft.draft_text,
                gmail_draft_id=draft.draft.id
            )

        # Step 6: Store pending drafts for Telegram handling
        self.pending_drafts = drafts

        # Step 7: Send to Telegram for review
        if self.telegram and drafts:
            print("\n📱 Sending to Telegram...")
            telegram_drafts = [
                {
                    "gmail_draft_id": d.draft.id,
                    "email_from": d.email.sender,
                    "email_subject": d.email.subject,
                    "category": d.category,
                    "draft_text": d.draft_text,
                    "original_email_id": d.email.id
                }
                for d in drafts
            ]
            await self.telegram.send_drafts_for_review(telegram_drafts)

        print(f"\n✅ Processed {len(emails)} emails, created {len(drafts)} drafts")
        return drafts

    async def _handle_approval(self, draft_id: str, draft_info: any) -> None:
        """
        Handle draft approval from Telegram.

        Args:
            draft_id: Gmail draft ID to send
            draft_info: PendingDraft object with details
        """
        print(f"📤 Sending approved draft: {draft_id}")

        try:
            # Send the draft
            self.gmail.send_draft(draft_id)

            # Update status in Sheets
            self.sheets.update_status(draft_id, "SENT")

            # Update in feedback store
            self.feedback_store.update_draft_status(draft_id, "sent")

        except Exception as e:
            print(f"❌ Failed to send draft: {e}")
            raise

    async def _handle_feedback(
        self,
        draft_id: str,
        draft_info: any,
        feedback_text: str
    ) -> None:
        """
        Handle feedback from Telegram.

        Args:
            draft_id: Gmail draft ID
            draft_info: PendingDraft object
            feedback_text: Your feedback

        Stores the feedback and extracts a lesson for future use.
        """
        print(f"📝 Processing feedback for draft: {draft_id}")
        print(f"   Feedback: {feedback_text}")

        try:
            # Find the original draft result
            original_draft = None
            for d in self.pending_drafts:
                if d.draft.id == draft_id:
                    original_draft = d
                    break

            if not original_draft:
                print("   ⚠️  Could not find original draft")
                return

            # Extract a lesson from the feedback
            lesson = self.ollama.extract_lesson(
                original_draft.draft_text,
                feedback_text
            )
            print(f"   Learned: {lesson}")

            # Store feedback
            self.feedback_store.add_feedback(
                email_from=original_draft.email.sender,
                email_subject=original_draft.email.subject,
                email_category=original_draft.category,
                original_draft=original_draft.draft_text,
                feedback_text=feedback_text,
                learned_lesson=lesson
            )

            # Store lesson for future prompts
            self.feedback_store.add_lesson(
                category=original_draft.category,
                lesson_text=lesson,
                source_feedback=feedback_text
            )

            # Update Sheets
            self.sheets.update_status(draft_id, "FEEDBACK", feedback_text)

        except Exception as e:
            print(f"❌ Failed to process feedback: {e}")

    async def _handle_rejection(self, draft_id: str, draft_info: any) -> None:
        """
        Handle draft rejection from Telegram.

        Args:
            draft_id: Gmail draft ID to delete
            draft_info: PendingDraft object
        """
        print(f"🗑️  Deleting rejected draft: {draft_id}")

        try:
            # Delete the Gmail draft
            self.gmail.delete_draft(draft_id)

            # Update status
            self.sheets.update_status(draft_id, "REJECTED")
            self.feedback_store.update_draft_status(draft_id, "rejected")

        except Exception as e:
            print(f"❌ Failed to delete draft: {e}")

    def start_scheduled(self) -> None:
        """
        Start the agent in scheduled mode.

        Runs at configured times (7:30 AM and 12:30 PM PST).
        Blocks until interrupted.
        """
        print("\n⏰ Starting scheduled mode...")
        print(f"   Times: {config.schedule.morning_time}, {config.schedule.afternoon_time}")
        print(f"   Timezone: {config.schedule.timezone}")
        print("\n   Press Ctrl+C to stop\n")

        self.scheduler.start()

        try:
            # Keep running
            asyncio.get_event_loop().run_forever()
        except KeyboardInterrupt:
            print("\n\n⏹️  Stopping scheduler...")
            self.scheduler.stop()

    async def run_once(self) -> None:
        """
        Run the agent once and exit.

        Good for testing or manual runs.
        """
        await self.initialize()
        await self.process_emails()

    async def run_interactive(self) -> None:
        """
        Run with Telegram bot for interactive review.

        The bot will listen for your responses and process them.
        """
        await self.initialize()

        if not self.telegram:
            print("❌ Telegram not configured. Add credentials to .env")
            return

        # Process emails first
        await self.process_emails()

        # Then start listening for responses
        print("\n🤖 Starting Telegram bot (listening for responses)...")
        print("   Press Ctrl+C to stop\n")

        await self.telegram.start_polling()


def print_banner():
    """Print the startup banner."""
    banner = """
    ╔═══════════════════════════════════════════╗
    ║        AI EMAIL AGENT - Resworks LLC       ║
    ╠═══════════════════════════════════════════╣
    ║  Categorize • Draft • Review • Send        ║
    ╚═══════════════════════════════════════════╝
    """
    print(banner)


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="AI Email Agent for Resworks LLC")
    parser.add_argument(
        "--mode",
        choices=["scheduled", "once", "interactive", "test"],
        default="once",
        help="Run mode (default: once)"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run with mock services"
    )

    args = parser.parse_args()

    print_banner()

    agent = EmailAgent()

    try:
        if args.mode == "scheduled":
            await agent.initialize(use_mocks=args.test)
            agent.start_scheduled()

        elif args.mode == "interactive":
            await agent.run_interactive()

        elif args.mode == "test":
            print("🧪 Running in test mode with mocks...")
            await agent.initialize(use_mocks=True)
            await agent.process_emails()

        else:  # once
            await agent.run_once()

    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        if config and config.debug:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

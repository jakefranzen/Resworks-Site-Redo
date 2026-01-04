"""
Telegram Bot for AI Email Agent

This module provides the Telegram interface for reviewing and approving
email drafts. It handles:
- Sending batched draft summaries
- Parsing your approval/feedback responses
- Triggering sends or regenerations based on your input

How the Bot Works:
-----------------
1. Agent generates drafts and sends a summary to your Telegram
2. You reply with numbered feedback (e.g., "1: approved", "2: make shorter")
3. Bot parses your response and takes action:
   - "approved" → Send the email
   - feedback text → Store feedback and optionally regenerate
   - "reject" → Delete the draft

Telegram Bot Setup:
------------------
1. Message @BotFather on Telegram
2. Send /newbot and follow prompts
3. Copy the bot token to your .env file
4. Get your user ID from @userinfobot
5. Add your user ID to .env (for security)
"""

import asyncio
import re
from typing import List, Dict, Optional, Callable, Any
from dataclasses import dataclass, field
from datetime import datetime

from telegram import Update, Bot
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)


@dataclass
class PendingDraft:
    """
    A draft awaiting review in the current batch.

    Attributes:
        number: Position in the batch (1, 2, 3...)
        gmail_draft_id: The Gmail draft ID for sending
        email_from: Original sender
        email_subject: Subject line
        category: Email category
        draft_text: The generated response
        original_email_id: Original email's Gmail ID
    """
    number: int
    gmail_draft_id: str
    email_from: str
    email_subject: str
    category: str
    draft_text: str
    original_email_id: str


@dataclass
class FeedbackResponse:
    """
    Parsed feedback from your Telegram reply.

    Attributes:
        draft_number: Which draft this applies to (0 for "all")
        action: What to do (approved, reject, feedback)
        feedback_text: Your feedback if action is "feedback"
    """
    draft_number: int  # 0 means all
    action: str  # approved, reject, feedback
    feedback_text: str = ""


class TelegramBot:
    """
    Telegram bot for email draft review.

    The bot maintains state about pending drafts and handles
    asynchronous communication with Telegram's API.

    Usage:
        bot = TelegramBot(
            token="your_bot_token",
            user_id=your_telegram_id,
            on_approved=handle_approved,
            on_feedback=handle_feedback,
            on_rejected=handle_rejected
        )

        # Send drafts for review
        await bot.send_drafts_for_review(drafts)

        # Bot automatically handles your replies via callbacks
    """

    def __init__(
        self,
        token: str,
        user_id: int,
        on_approved: Optional[Callable] = None,
        on_feedback: Optional[Callable] = None,
        on_rejected: Optional[Callable] = None
    ):
        """
        Initialize the Telegram bot.

        Args:
            token: Bot token from @BotFather
            user_id: Your Telegram user ID (for security)
            on_approved: Callback when draft is approved
            on_feedback: Callback when feedback is provided
            on_rejected: Callback when draft is rejected
        """
        self.token = token
        self.user_id = user_id
        self.on_approved = on_approved
        self.on_feedback = on_feedback
        self.on_rejected = on_rejected

        # Track pending drafts for the current batch
        self.pending_drafts: Dict[int, PendingDraft] = {}

        # Telegram bot instance
        self.bot = Bot(token=token)
        self.application: Optional[Application] = None

    async def send_message(self, text: str, parse_mode: str = "Markdown") -> None:
        """
        Send a message to your Telegram.

        Args:
            text: The message text
            parse_mode: Markdown or HTML formatting
        """
        try:
            await self.bot.send_message(
                chat_id=self.user_id,
                text=text,
                parse_mode=parse_mode
            )
        except Exception as e:
            print(f"❌ Failed to send Telegram message: {e}")

    async def send_drafts_for_review(
        self,
        drafts: List[Dict[str, Any]]
    ) -> None:
        """
        Send a batch of drafts for review.

        Args:
            drafts: List of draft dictionaries with required fields:
                - gmail_draft_id: Draft ID in Gmail
                - email_from: Original sender
                - email_subject: Subject line
                - category: Email category
                - draft_text: Generated response
                - original_email_id: Original email ID

        Sends a formatted message to Telegram and stores drafts
        for later processing when you respond.
        """
        if not drafts:
            await self.send_message("📭 No drafts to review - inbox is quiet!")
            return

        # Clear previous pending drafts
        self.pending_drafts.clear()

        # Build and store pending drafts
        for i, draft in enumerate(drafts, 1):
            self.pending_drafts[i] = PendingDraft(
                number=i,
                gmail_draft_id=draft["gmail_draft_id"],
                email_from=draft["email_from"],
                email_subject=draft["email_subject"],
                category=draft["category"],
                draft_text=draft["draft_text"],
                original_email_id=draft.get("original_email_id", "")
            )

        # Format the review message
        message = self._format_review_message(drafts)

        await self.send_message(message)

    def _format_review_message(self, drafts: List[Dict[str, Any]]) -> str:
        """
        Format drafts into a Telegram message.

        Args:
            drafts: List of draft dictionaries

        Returns:
            Formatted string with numbered drafts
        """
        category_emoji = {
            "LEAD": "🎯",
            "PARTNERSHIP": "🤝",
            "OFFER": "📦",
            "PERSONAL": "👤",
        }

        lines = [
            "📧 *Email Drafts Ready for Review*",
            "━" * 28,
            ""
        ]

        for i, draft in enumerate(drafts, 1):
            emoji = category_emoji.get(draft["category"], "📧")

            # Truncate preview
            preview = draft["draft_text"][:120].replace('\n', ' ')
            if len(draft["draft_text"]) > 120:
                preview += "..."

            lines.extend([
                f"*{i}. {emoji} [{draft['category']}]*",
                f"From: {draft['email_from'][:30]}",
                f"Subj: {draft['email_subject'][:40]}",
                f"_{preview}_",
                ""
            ])

        lines.extend([
            "━" * 28,
            "*Reply with:*",
            "`1: approved` → Send email #1",
            "`2: shorter please` → Revise #2",
            "`all: approved` → Send all",
            "`3: reject` → Delete draft #3"
        ])

        return "\n".join(lines)

    def parse_response(self, text: str) -> List[FeedbackResponse]:
        """
        Parse your Telegram reply into actionable feedback.

        Args:
            text: Your message text

        Returns:
            List of FeedbackResponse objects

        Handles various formats:
        - "1: approved"
        - "2: make it shorter"
        - "all: approved"
        - "3: reject"
        - Multi-line with multiple items
        """
        responses = []
        lines = text.strip().split('\n')

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Pattern: "number: action/feedback" or "all: action"
            match = re.match(r'^(\d+|all)\s*[:]\s*(.+)$', line, re.IGNORECASE)

            if match:
                number_str = match.group(1).lower()
                action_text = match.group(2).strip().lower()

                # Determine draft number (0 means all)
                if number_str == "all":
                    draft_number = 0
                else:
                    draft_number = int(number_str)

                # Determine action
                if action_text in ["approved", "approve", "send", "ok", "yes", "y"]:
                    responses.append(FeedbackResponse(
                        draft_number=draft_number,
                        action="approved"
                    ))
                elif action_text in ["reject", "rejected", "delete", "no", "n", "skip"]:
                    responses.append(FeedbackResponse(
                        draft_number=draft_number,
                        action="reject"
                    ))
                else:
                    # Treat as feedback for revision
                    responses.append(FeedbackResponse(
                        draft_number=draft_number,
                        action="feedback",
                        feedback_text=match.group(2).strip()  # Keep original case
                    ))

        return responses

    async def handle_message(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """
        Handle incoming messages (callback for telegram-bot library).

        Args:
            update: Telegram update object
            context: Callback context
        """
        # Security: only respond to authorized user
        if update.effective_user.id != self.user_id:
            return

        text = update.message.text
        responses = self.parse_response(text)

        if not responses:
            await update.message.reply_text(
                "🤔 I didn't understand that format.\n"
                "Try: `1: approved` or `2: make it shorter`",
                parse_mode="Markdown"
            )
            return

        # Process each response
        results = []

        for response in responses:
            if response.draft_number == 0:
                # Apply to all drafts
                draft_numbers = list(self.pending_drafts.keys())
            else:
                if response.draft_number in self.pending_drafts:
                    draft_numbers = [response.draft_number]
                else:
                    results.append(f"❌ Draft #{response.draft_number} not found")
                    continue

            for num in draft_numbers:
                draft = self.pending_drafts[num]
                result = await self._process_draft_response(draft, response)
                results.append(result)

        # Send confirmation
        await update.message.reply_text(
            "\n".join(results),
            parse_mode="Markdown"
        )

    async def _process_draft_response(
        self,
        draft: PendingDraft,
        response: FeedbackResponse
    ) -> str:
        """
        Process a single draft response.

        Args:
            draft: The pending draft
            response: The parsed response

        Returns:
            Status message for this draft
        """
        if response.action == "approved":
            if self.on_approved:
                try:
                    await self._call_handler(
                        self.on_approved,
                        draft.gmail_draft_id,
                        draft
                    )
                    # Remove from pending
                    self.pending_drafts.pop(draft.number, None)
                    return f"✅ #{draft.number} sent to {draft.email_from}"
                except Exception as e:
                    return f"❌ #{draft.number} failed: {e}"
            return f"⚠️ #{draft.number} approved (no handler)"

        elif response.action == "reject":
            if self.on_rejected:
                try:
                    await self._call_handler(
                        self.on_rejected,
                        draft.gmail_draft_id,
                        draft
                    )
                    self.pending_drafts.pop(draft.number, None)
                    return f"🗑️ #{draft.number} deleted"
                except Exception as e:
                    return f"❌ #{draft.number} delete failed: {e}"
            return f"⚠️ #{draft.number} rejected (no handler)"

        elif response.action == "feedback":
            if self.on_feedback:
                try:
                    await self._call_handler(
                        self.on_feedback,
                        draft.gmail_draft_id,
                        draft,
                        response.feedback_text
                    )
                    return f"📝 #{draft.number} feedback noted: _{response.feedback_text}_"
                except Exception as e:
                    return f"❌ #{draft.number} feedback failed: {e}"
            return f"⚠️ #{draft.number} feedback (no handler)"

        return f"❓ #{draft.number} unknown action"

    async def _call_handler(self, handler: Callable, *args) -> Any:
        """
        Call a handler, handling both sync and async functions.

        Args:
            handler: The callback function
            *args: Arguments to pass

        Returns:
            Handler result
        """
        if asyncio.iscoroutinefunction(handler):
            return await handler(*args)
        else:
            return handler(*args)

    async def handle_start(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """
        Handle /start command.
        """
        if update.effective_user.id != self.user_id:
            return

        await update.message.reply_text(
            "👋 *Email Agent Bot Active*\n\n"
            "I'll send you email drafts for review at 7:30 AM and 12:30 PM.\n\n"
            "*Commands:*\n"
            "/status - Check agent status\n"
            "/check - Check for new emails now\n"
            "/stats - View feedback statistics",
            parse_mode="Markdown"
        )

    async def handle_status(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """
        Handle /status command.
        """
        if update.effective_user.id != self.user_id:
            return

        pending_count = len(self.pending_drafts)
        status = "🟢 Active" if self.application else "🔴 Inactive"

        await update.message.reply_text(
            f"*Email Agent Status*\n\n"
            f"Status: {status}\n"
            f"Pending drafts: {pending_count}\n"
            f"Time: {datetime.now().strftime('%I:%M %p')}",
            parse_mode="Markdown"
        )

    def setup_handlers(self, application: Application) -> None:
        """
        Set up message handlers for the bot.

        Args:
            application: Telegram Application instance
        """
        application.add_handler(CommandHandler("start", self.handle_start))
        application.add_handler(CommandHandler("status", self.handle_status))
        application.add_handler(
            MessageHandler(
                filters.TEXT & ~filters.COMMAND,
                self.handle_message
            )
        )

    async def start_polling(self) -> None:
        """
        Start the bot in polling mode.

        This runs the bot continuously, listening for your messages.
        Use this for development or simple deployments.
        """
        self.application = Application.builder().token(self.token).build()
        self.setup_handlers(self.application)

        print("🤖 Telegram bot started, waiting for messages...")
        await self.application.run_polling()

    async def stop(self) -> None:
        """
        Stop the bot gracefully.
        """
        if self.application:
            await self.application.stop()


class TelegramNotifier:
    """
    Simplified notifier for one-way messages (no interaction needed).

    Use this for simpler integrations where you just want to send
    notifications without handling responses.

    Usage:
        notifier = TelegramNotifier(token, user_id)
        await notifier.send("Draft ready for review!")
    """

    def __init__(self, token: str, user_id: int):
        """
        Initialize the notifier.

        Args:
            token: Bot token
            user_id: Your Telegram user ID
        """
        self.bot = Bot(token=token)
        self.user_id = user_id

    async def send(
        self,
        text: str,
        parse_mode: str = "Markdown"
    ) -> bool:
        """
        Send a message.

        Args:
            text: Message text
            parse_mode: Formatting mode

        Returns:
            True if sent successfully
        """
        try:
            await self.bot.send_message(
                chat_id=self.user_id,
                text=text,
                parse_mode=parse_mode
            )
            return True
        except Exception as e:
            print(f"❌ Telegram send failed: {e}")
            return False

    async def send_error(self, error: str) -> bool:
        """
        Send an error notification.

        Args:
            error: Error message

        Returns:
            True if sent successfully
        """
        return await self.send(
            f"⚠️ *Email Agent Error*\n\n`{error}`"
        )

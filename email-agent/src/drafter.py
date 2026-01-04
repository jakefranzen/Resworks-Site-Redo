"""
Email Draft Generator for AI Email Agent

This module handles the generation of professional email responses
using local Ollama models with context from past feedback.

The drafting process:
1. Load relevant feedback/lessons from previous corrections
2. Build a context-aware prompt with business info
3. Generate response using the high-quality drafter model
4. Create the draft in Gmail's Drafts folder

The agent gets smarter over time by incorporating your feedback
into future prompts, learning your preferences and writing style.
"""

from typing import Optional, List, Dict
from dataclasses import dataclass
from datetime import datetime

from src.gmail_client import GmailClient, Email, Draft
from src.ollama_client import OllamaClient
from src.categorizer import CategorizedEmail


@dataclass
class DraftResult:
    """
    Result of the draft generation process.

    Attributes:
        email: The original email being responded to
        category: The email's category
        draft: The Gmail Draft object (with ID for later sending)
        draft_text: The generated response text
        created_at: When the draft was created
    """
    email: Email
    category: str
    draft: Draft
    draft_text: str
    created_at: datetime


class EmailDrafter:
    """
    Generates and manages email draft responses.

    This class coordinates between:
    - OllamaClient: For generating response text
    - GmailClient: For creating drafts in Gmail
    - FeedbackStore: For incorporating past learnings

    Usage:
        drafter = EmailDrafter(
            ollama_client=ollama,
            gmail_client=gmail,
            business_name="Resworks LLC",
            your_name="Jake"
        )

        # Generate draft for a categorized email
        result = drafter.create_draft(categorized_email)

        # The draft is now in Gmail's Drafts folder
        print(f"Draft created: {result.draft.id}")
    """

    def __init__(
        self,
        ollama_client: OllamaClient,
        gmail_client: GmailClient,
        business_name: str = "Resworks LLC",
        your_name: str = "",
        your_email: str = "",
        max_words: int = 200
    ):
        """
        Initialize the email drafter.

        Args:
            ollama_client: Configured OllamaClient for AI generation
            gmail_client: Configured GmailClient for draft creation
            business_name: Your company name (for context)
            your_name: Your name (for signatures)
            your_email: Your email (for reference)
            max_words: Maximum words for generated responses
        """
        self.ollama = ollama_client
        self.gmail = gmail_client
        self.business_name = business_name
        self.your_name = your_name
        self.your_email = your_email
        self.max_words = max_words

        # Cache for feedback context (loaded from FeedbackStore)
        self._feedback_context: str = ""

    def set_feedback_context(self, context: str) -> None:
        """
        Set the feedback context to include in drafting prompts.

        Args:
            context: Formatted string of learned lessons/preferences

        This is typically called before a drafting session with
        the latest lessons from the FeedbackStore.
        """
        self._feedback_context = context

    def create_draft(
        self,
        categorized_email: CategorizedEmail,
        additional_context: str = ""
    ) -> Optional[DraftResult]:
        """
        Generate and save a draft response for an email.

        Args:
            categorized_email: The categorized email to respond to
            additional_context: Optional extra context for this specific draft

        Returns:
            DraftResult with draft details, or None if skipped/failed

        This is the main method for creating drafts. It:
        1. Generates response text using Ollama
        2. Creates a Gmail draft
        3. Returns the result for tracking
        """
        email = categorized_email.email
        category = categorized_email.category

        # Skip if this category shouldn't get responses
        if not categorized_email.should_respond:
            print(f"   ⏭️  Skipping (category: {category})")
            return None

        print(f"   ✍️  Drafting response for: {email.subject[:40]}...")

        # Combine feedback contexts
        full_context = self._feedback_context
        if additional_context:
            full_context = f"{full_context}\n\n{additional_context}".strip()

        # Generate the response
        try:
            draft_text = self.ollama.draft_response(
                email_body=email.body,
                subject=email.subject,
                sender=email.sender,
                sender_name=email.sender_name,
                category=category,
                business_name=self.business_name,
                your_name=self.your_name,
                feedback_context=full_context,
                max_words=self.max_words
            )
        except Exception as e:
            print(f"   ❌ Draft generation failed: {e}")
            return None

        # Build reply subject (add Re: if not already present)
        subject = email.subject
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"

        # Create the Gmail draft
        try:
            draft = self.gmail.create_draft(
                to=email.sender,
                subject=subject,
                body=draft_text,
                reply_to_message_id=email.id
            )
        except Exception as e:
            print(f"   ❌ Could not save draft to Gmail: {e}")
            return None

        # Mark original email as read so we don't process it again
        try:
            self.gmail.mark_as_read(email.id)
        except Exception as e:
            print(f"   ⚠️  Could not mark email as read: {e}")

        return DraftResult(
            email=email,
            category=category,
            draft=draft,
            draft_text=draft_text,
            created_at=datetime.now()
        )

    def create_drafts_batch(
        self,
        categorized_emails: List[CategorizedEmail]
    ) -> List[DraftResult]:
        """
        Generate drafts for multiple categorized emails.

        Args:
            categorized_emails: List of categorized emails

        Returns:
            List of DraftResult objects (only for emails that got drafts)

        Processes emails in order, skipping IGNORE category.
        """
        results = []

        # Filter to only emails that should get responses
        to_draft = [e for e in categorized_emails if e.should_respond]

        print(f"\n📝 Generating {len(to_draft)} draft(s)...")

        for categorized in to_draft:
            result = self.create_draft(categorized)
            if result:
                results.append(result)

        print(f"   ✅ Created {len(results)} draft(s)")

        return results

    def regenerate_draft(
        self,
        draft_result: DraftResult,
        feedback: str
    ) -> Optional[DraftResult]:
        """
        Regenerate a draft based on user feedback.

        Args:
            draft_result: The original draft that needs revision
            feedback: User's feedback on what to change

        Returns:
            New DraftResult with regenerated draft, or None if failed

        This is called when you provide feedback like "make it shorter"
        during the Telegram review process.
        """
        email = draft_result.email

        print(f"   🔄 Regenerating draft with feedback: {feedback[:50]}...")

        # Generate revised response
        try:
            new_text = self.ollama.regenerate_with_feedback(
                original_email=email.body,
                original_draft=draft_result.draft_text,
                feedback=feedback,
                category=draft_result.category,
                business_name=self.business_name,
                your_name=self.your_name
            )
        except Exception as e:
            print(f"   ❌ Regeneration failed: {e}")
            return None

        # Delete old draft
        try:
            self.gmail.delete_draft(draft_result.draft.id)
        except Exception as e:
            print(f"   ⚠️  Could not delete old draft: {e}")

        # Create new draft
        subject = email.subject
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"

        try:
            new_draft = self.gmail.create_draft(
                to=email.sender,
                subject=subject,
                body=new_text,
                reply_to_message_id=email.id
            )
        except Exception as e:
            print(f"   ❌ Could not save revised draft: {e}")
            return None

        return DraftResult(
            email=email,
            category=draft_result.category,
            draft=new_draft,
            draft_text=new_text,
            created_at=datetime.now()
        )


def format_drafts_for_review(drafts: List[DraftResult]) -> str:
    """
    Format drafts into a numbered list for Telegram review.

    Args:
        drafts: List of DraftResult objects

    Returns:
        Formatted string ready for Telegram message

    This creates the batched summary message you'll receive
    at 7:30 AM and 12:30 PM.
    """
    if not drafts:
        return "📭 No drafts to review - inbox is quiet!"

    # Build header
    lines = [
        "📧 *Email Drafts Ready for Review*",
        "━" * 32,
        ""
    ]

    # Add each draft
    for i, draft in enumerate(drafts, 1):
        email = draft.email
        category_emoji = {
            "LEAD": "🎯",
            "PARTNERSHIP": "🤝",
            "OFFER": "📦",
            "PERSONAL": "👤",
        }.get(draft.category, "📧")

        # Truncate preview to reasonable length
        preview = draft.draft_text[:150].replace('\n', ' ')
        if len(draft.draft_text) > 150:
            preview += "..."

        lines.extend([
            f"*{i}. {category_emoji} [{draft.category}]*",
            f"   From: {email.sender_name or email.sender}",
            f"   Subject: {email.subject[:50]}",
            f"   Draft: _{preview}_",
            ""
        ])

    # Add instructions
    lines.extend([
        "━" * 32,
        "*How to respond:*",
        "• `1: approved` - Send email #1",
        "• `2: make it shorter` - Revise #2",
        "• `all: approved` - Send all drafts",
        "• `3: reject` - Delete draft #3",
    ])

    return "\n".join(lines)

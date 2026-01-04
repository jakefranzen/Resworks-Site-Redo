"""
Email Categorizer for AI Email Agent

This module provides the high-level categorization logic for incoming emails.
It wraps the Ollama client and adds business logic like:
- Pre-filtering known spam patterns
- Caching categories for processed emails
- Detailed logging of categorization decisions

Email Categories:
----------------
LEAD        - Potential clients interested in your services
PARTNERSHIP - Collaboration or business partnership opportunities
OFFER       - Products/services being marketed to you
PERSONAL    - Real humans reaching out personally
IGNORE      - Spam, ads, automated notifications (skip these)
"""

import re
from typing import Optional, List, Dict
from dataclasses import dataclass

from src.gmail_client import Email
from src.ollama_client import OllamaClient


@dataclass
class CategorizedEmail:
    """
    An email with its assigned category and confidence indicators.

    Attributes:
        email: The original Email object
        category: Assigned category (LEAD, PARTNERSHIP, etc.)
        confidence: How confident we are in this categorization
        reason: Brief explanation of why this category was chosen
        should_respond: Whether a draft response should be created
    """
    email: Email
    category: str
    confidence: str  # HIGH, MEDIUM, LOW
    reason: str
    should_respond: bool


class EmailCategorizer:
    """
    Categorizes incoming emails using a combination of rules and AI.

    The categorization process:
    1. Pre-filter: Check for obvious spam/notification patterns
    2. AI Classification: Use Ollama for nuanced categorization
    3. Post-process: Add confidence and reasoning

    Usage:
        categorizer = EmailCategorizer(ollama_client)

        for email in emails:
            result = categorizer.categorize(email)
            if result.should_respond:
                # Create draft response
                pass
    """

    # ============================================
    # SPAM AND NOTIFICATION PATTERNS
    # ============================================
    # These patterns are checked BEFORE calling the AI model
    # to save time on obvious cases

    IGNORE_DOMAINS = [
        "noreply@",
        "no-reply@",
        "notifications@",
        "alerts@",
        "mailer@",
        "automated@",
        "donotreply@",
        "bounce@",
        "postmaster@",
    ]

    IGNORE_SUBJECT_PATTERNS = [
        r"^(re:\s*)*your\s+(order|receipt|invoice|shipment)",
        r"^(re:\s*)*password\s+reset",
        r"^(re:\s*)*verify\s+your",
        r"^(re:\s*)*confirm\s+your",
        r"^(re:\s*)*welcome\s+to",
        r"^(re:\s*)*your\s+subscription",
        r"^(re:\s*)*(weekly|daily|monthly)\s+(digest|summary|report)",
        r"^(re:\s*)*unsubscribe",
        r"^(re:\s*)*out\s+of\s+office",
        r"^(re:\s*)*automatic\s+reply",
    ]

    IGNORE_SENDER_PATTERNS = [
        r"@(shopify|stripe|paypal|square|mailchimp|hubspot)\.com$",
        r"@(github|gitlab|bitbucket)\.com$",
        r"@(slack|notion|asana|trello|monday)\.com$",
        r"@(zoom|calendly|meetup)\.com$",
        r"@(cursor|anthropic|openai)\.com$",  # Tech tool notifications
    ]

    # Keywords that strongly suggest a lead
    LEAD_INDICATORS = [
        "interested in your services",
        "need help with",
        "looking for a consultant",
        "can you help",
        "quote for",
        "pricing",
        "availability",
        "hire",
    ]

    def __init__(self, ollama_client: OllamaClient):
        """
        Initialize the categorizer.

        Args:
            ollama_client: Configured OllamaClient instance for AI categorization
        """
        self.ollama = ollama_client

    def categorize(self, email: Email) -> CategorizedEmail:
        """
        Categorize a single email.

        Args:
            email: The Email object to categorize

        Returns:
            CategorizedEmail with category, confidence, and reasoning

        This is the main entry point for categorization. It combines
        rule-based pre-filtering with AI classification.
        """
        print(f"   📧 Categorizing: {email.subject[:50]}...")

        # Step 1: Check for obvious ignore patterns
        ignore_reason = self._check_ignore_patterns(email)
        if ignore_reason:
            return CategorizedEmail(
                email=email,
                category="IGNORE",
                confidence="HIGH",
                reason=ignore_reason,
                should_respond=False
            )

        # Step 2: Check for strong lead indicators
        lead_match = self._check_lead_indicators(email)
        if lead_match:
            return CategorizedEmail(
                email=email,
                category="LEAD",
                confidence="HIGH",
                reason=f"Contains lead indicator: '{lead_match}'",
                should_respond=True
            )

        # Step 3: Use AI for nuanced categorization
        category = self.ollama.categorize(
            email_body=email.body,
            subject=email.subject,
            sender=email.sender,
            sender_name=email.sender_name
        )

        # Step 4: Build response
        return CategorizedEmail(
            email=email,
            category=category,
            confidence="MEDIUM",  # AI categorization is medium confidence
            reason="AI classification",
            should_respond=(category != "IGNORE")
        )

    def categorize_batch(self, emails: List[Email]) -> List[CategorizedEmail]:
        """
        Categorize multiple emails.

        Args:
            emails: List of Email objects to categorize

        Returns:
            List of CategorizedEmail objects

        This is a convenience method for processing multiple emails.
        Results maintain the same order as input.
        """
        results = []

        for email in emails:
            result = self.categorize(email)
            results.append(result)

            # Log the result
            status = "✓ respond" if result.should_respond else "✗ skip"
            print(f"      [{result.category}] {status} - {result.reason}")

        return results

    def _check_ignore_patterns(self, email: Email) -> Optional[str]:
        """
        Check if email matches any ignore patterns.

        Args:
            email: The email to check

        Returns:
            Reason string if should ignore, None otherwise

        This runs before AI classification to quickly filter
        obvious spam and automated notifications.
        """
        sender_lower = email.sender.lower()
        subject_lower = email.subject.lower()

        # Check sender domain patterns
        for pattern in self.IGNORE_DOMAINS:
            if pattern in sender_lower:
                return f"Automated sender: {pattern}"

        # Check sender regex patterns
        for pattern in self.IGNORE_SENDER_PATTERNS:
            if re.search(pattern, sender_lower, re.IGNORECASE):
                return f"Notification service sender"

        # Check subject patterns
        for pattern in self.IGNORE_SUBJECT_PATTERNS:
            if re.search(pattern, subject_lower, re.IGNORECASE):
                return f"Automated notification subject"

        # Check for common newsletter unsubscribe footers
        body_lower = email.body.lower()
        if any(phrase in body_lower for phrase in [
            "unsubscribe from this list",
            "manage your preferences",
            "email preferences",
            "you received this email because",
            "this is an automated message",
        ]):
            return "Newsletter or automated email detected"

        return None

    def _check_lead_indicators(self, email: Email) -> Optional[str]:
        """
        Check if email contains strong lead indicators.

        Args:
            email: The email to check

        Returns:
            The matched indicator phrase, or None

        These patterns strongly suggest someone is interested
        in your services, so we flag them as leads immediately.
        """
        combined_text = f"{email.subject} {email.body}".lower()

        for indicator in self.LEAD_INDICATORS:
            if indicator in combined_text:
                return indicator

        return None

    def get_category_stats(
        self,
        categorized_emails: List[CategorizedEmail]
    ) -> Dict[str, int]:
        """
        Get statistics on categorization results.

        Args:
            categorized_emails: List of categorized emails

        Returns:
            Dict mapping category names to counts

        Useful for summary messages and logging.
        """
        stats = {
            "LEAD": 0,
            "PARTNERSHIP": 0,
            "OFFER": 0,
            "PERSONAL": 0,
            "IGNORE": 0,
        }

        for email in categorized_emails:
            if email.category in stats:
                stats[email.category] += 1

        return stats

    def format_summary(
        self,
        categorized_emails: List[CategorizedEmail]
    ) -> str:
        """
        Format a text summary of categorization results.

        Args:
            categorized_emails: List of categorized emails

        Returns:
            Formatted string summary

        Used for logging and status updates.
        """
        stats = self.get_category_stats(categorized_emails)
        respond_count = sum(1 for e in categorized_emails if e.should_respond)

        summary = f"""
📊 Email Categorization Summary
{'='*35}
  LEAD:        {stats['LEAD']:3}
  PARTNERSHIP: {stats['PARTNERSHIP']:3}
  OFFER:       {stats['OFFER']:3}
  PERSONAL:    {stats['PERSONAL']:3}
  IGNORE:      {stats['IGNORE']:3}
{'='*35}
  Total:       {len(categorized_emails):3}
  Responding:  {respond_count:3}
"""
        return summary.strip()

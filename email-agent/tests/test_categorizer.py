"""
Tests for Email Categorizer

Run with: pytest tests/test_categorizer.py -v
"""

import pytest
from datetime import datetime
from unittest.mock import Mock, MagicMock

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.gmail_client import Email
from src.categorizer import EmailCategorizer, CategorizedEmail


class MockOllamaClient:
    """Mock Ollama client for testing without actual AI calls."""

    def categorize(self, email_body, subject, sender, sender_name=""):
        """Simple rule-based mock categorization."""
        combined = f"{subject} {email_body}".lower()

        if any(word in combined for word in ["interested", "help", "services", "pricing"]):
            return "LEAD"
        elif any(word in combined for word in ["partnership", "collaborate", "together"]):
            return "PARTNERSHIP"
        elif any(word in combined for word in ["offer", "discount", "deal", "try our"]):
            return "OFFER"
        else:
            return "PERSONAL"


def create_test_email(
    sender: str = "test@example.com",
    sender_name: str = "Test User",
    subject: str = "Test Subject",
    body: str = "Test body content"
) -> Email:
    """Helper to create test Email objects."""
    return Email(
        id="test_id_123",
        thread_id="thread_123",
        sender=sender,
        sender_name=sender_name,
        to="me@mycompany.com",
        subject=subject,
        body=body,
        date=datetime.now(),
        labels=["INBOX", "UNREAD"],
        snippet=body[:100]
    )


class TestEmailCategorizer:
    """Tests for EmailCategorizer class."""

    @pytest.fixture
    def categorizer(self):
        """Create categorizer with mock Ollama client."""
        mock_ollama = MockOllamaClient()
        return EmailCategorizer(mock_ollama)

    def test_ignore_noreply_sender(self, categorizer):
        """Emails from no-reply addresses should be ignored."""
        email = create_test_email(
            sender="noreply@company.com",
            subject="Your order confirmation"
        )
        result = categorizer.categorize(email)

        assert result.category == "IGNORE"
        assert result.should_respond == False
        assert "Automated sender" in result.reason

    def test_ignore_notification_subject(self, categorizer):
        """Emails with notification subjects should be ignored."""
        email = create_test_email(
            subject="Password reset requested",
            body="Click here to reset your password"
        )
        result = categorizer.categorize(email)

        assert result.category == "IGNORE"
        assert result.should_respond == False

    def test_ignore_newsletter_footer(self, categorizer):
        """Emails with newsletter footers should be ignored."""
        email = create_test_email(
            body="Great content here... Click to unsubscribe from this list"
        )
        result = categorizer.categorize(email)

        assert result.category == "IGNORE"
        assert result.should_respond == False

    def test_lead_indicator_detection(self, categorizer):
        """Strong lead indicators should be detected immediately."""
        email = create_test_email(
            subject="Interested in your services",
            body="I'm looking for help with my business workflows"
        )
        result = categorizer.categorize(email)

        assert result.category == "LEAD"
        assert result.confidence == "HIGH"
        assert result.should_respond == True

    def test_ai_categorization_lead(self, categorizer):
        """AI should categorize genuine lead emails correctly."""
        email = create_test_email(
            sender="potential@client.com",
            subject="Question about consulting",
            body="We need help automating our processes"
        )
        result = categorizer.categorize(email)

        assert result.category == "LEAD"
        assert result.should_respond == True

    def test_ai_categorization_partnership(self, categorizer):
        """AI should categorize partnership emails correctly."""
        email = create_test_email(
            sender="partner@agency.com",
            subject="Let's collaborate",
            body="I think we could work together on some projects"
        )
        result = categorizer.categorize(email)

        assert result.category == "PARTNERSHIP"
        assert result.should_respond == True

    def test_batch_categorization(self, categorizer):
        """Batch categorization should process multiple emails."""
        emails = [
            create_test_email(sender="noreply@spam.com"),
            create_test_email(subject="Interested in services"),
            create_test_email(subject="Partnership opportunity"),
        ]

        results = categorizer.categorize_batch(emails)

        assert len(results) == 3
        assert results[0].category == "IGNORE"
        assert results[1].category == "LEAD"
        assert results[2].category == "PARTNERSHIP"

    def test_category_stats(self, categorizer):
        """Stats should correctly count categories."""
        categorized = [
            CategorizedEmail(
                create_test_email(), "LEAD", "HIGH", "test", True
            ),
            CategorizedEmail(
                create_test_email(), "LEAD", "HIGH", "test", True
            ),
            CategorizedEmail(
                create_test_email(), "IGNORE", "HIGH", "test", False
            ),
        ]

        stats = categorizer.get_category_stats(categorized)

        assert stats["LEAD"] == 2
        assert stats["IGNORE"] == 1
        assert stats["PARTNERSHIP"] == 0


class TestIgnorePatterns:
    """Tests for the pre-filter ignore patterns."""

    @pytest.fixture
    def categorizer(self):
        return EmailCategorizer(MockOllamaClient())

    @pytest.mark.parametrize("sender", [
        "notifications@github.com",
        "alerts@stripe.com",
        "noreply@shopify.com",
        "automated@cursor.com",
    ])
    def test_ignore_known_senders(self, categorizer, sender):
        """Known automated senders should be ignored."""
        email = create_test_email(sender=sender)
        result = categorizer.categorize(email)
        assert result.category == "IGNORE"

    @pytest.mark.parametrize("subject", [
        "Your order has shipped",
        "Password reset link",
        "Verify your email address",
        "Weekly digest for Jan 1",
    ])
    def test_ignore_known_subjects(self, categorizer, subject):
        """Known automated subject patterns should be ignored."""
        email = create_test_email(
            sender="real@company.com",
            subject=subject
        )
        result = categorizer.categorize(email)
        assert result.category == "IGNORE"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

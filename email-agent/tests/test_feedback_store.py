"""
Tests for Feedback Store

Run with: pytest tests/test_feedback_store.py -v
"""

import pytest
import tempfile
import os
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.feedback_store import FeedbackStore


class TestFeedbackStore:
    """Tests for FeedbackStore class."""

    @pytest.fixture
    def temp_db(self):
        """Create a temporary database for testing."""
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        yield path
        os.unlink(path)

    @pytest.fixture
    def store(self, temp_db):
        """Create a FeedbackStore with temporary database."""
        return FeedbackStore(temp_db)

    def test_add_feedback(self, store):
        """Should successfully add feedback."""
        feedback_id = store.add_feedback(
            email_from="client@example.com",
            email_subject="Test Subject",
            email_category="LEAD",
            original_draft="Dear Sir...",
            feedback_text="too formal",
            learned_lesson="Avoid formal greetings"
        )

        assert feedback_id > 0

    def test_add_lesson(self, store):
        """Should successfully add a lesson."""
        lesson_id = store.add_lesson(
            category="LEAD",
            lesson_text="Keep responses under 100 words",
            source_feedback="too long"
        )

        assert lesson_id > 0

    def test_get_lessons_for_prompt(self, store):
        """Should retrieve lessons formatted for prompt."""
        # Add some lessons
        store.add_lesson("LEAD", "Be conversational", "too formal")
        store.add_lesson("LEAD", "Keep it short", "too long")
        store.add_lesson("ALL", "Sign off with 'Best,'", "inconsistent signature")

        context = store.get_lessons_for_prompt(category="LEAD")

        assert "LEARNED PREFERENCES" in context
        assert "Be conversational" in context
        assert "Keep it short" in context
        assert "Sign off with" in context

    def test_get_lessons_empty(self, store):
        """Should return empty string when no lessons."""
        context = store.get_lessons_for_prompt(category="LEAD")
        assert context == ""

    def test_log_draft(self, store):
        """Should log draft to database."""
        draft_id = store.log_draft(
            email_id="gmail_123",
            email_from="sender@example.com",
            email_subject="Test",
            email_category="LEAD",
            draft_text="Thanks for reaching out...",
            gmail_draft_id="draft_456"
        )

        assert draft_id > 0

    def test_update_draft_status(self, store):
        """Should update draft status."""
        store.log_draft(
            email_id="gmail_123",
            email_from="sender@example.com",
            email_subject="Test",
            email_category="LEAD",
            draft_text="Draft text",
            gmail_draft_id="draft_456"
        )

        store.update_draft_status("draft_456", "sent")

        # Verify by checking stats
        stats = store.get_stats()
        assert stats["drafts_by_status"].get("sent", 0) >= 1

    def test_get_recent_feedback(self, store):
        """Should retrieve recent feedback."""
        # Add multiple feedback entries
        for i in range(5):
            store.add_feedback(
                email_from=f"client{i}@example.com",
                email_subject=f"Subject {i}",
                email_category="LEAD",
                original_draft=f"Draft {i}",
                feedback_text=f"Feedback {i}"
            )

        recent = store.get_recent_feedback(limit=3)

        assert len(recent) == 3

    def test_get_stats(self, store):
        """Should return correct statistics."""
        # Add some data
        store.add_feedback(
            email_from="a@test.com",
            email_subject="Test",
            email_category="LEAD",
            original_draft="Draft",
            feedback_text="Feedback"
        )
        store.add_lesson("LEAD", "Lesson text", "feedback")

        stats = store.get_stats()

        assert stats["feedback_count"] == 1
        assert stats["active_lessons"] == 1

    def test_deactivate_lesson(self, store):
        """Should deactivate a lesson."""
        lesson_id = store.add_lesson("LEAD", "Old lesson", "old feedback")

        store.deactivate_lesson(lesson_id)

        # Lesson should not appear in prompt context
        context = store.get_lessons_for_prompt(category="LEAD")
        assert "Old lesson" not in context


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

"""
Feedback Storage for AI Email Agent

This module manages the SQLite database that stores:
- Your feedback on drafts
- Learned lessons extracted from feedback
- Draft history for reference

The Learning System:
-------------------
When you provide feedback like "too formal, be more casual", the agent:
1. Stores the feedback in the database
2. Extracts a reusable lesson using AI
3. Includes that lesson in future drafting prompts

Over time, this builds a personalized writing guide that makes
the agent increasingly aligned with your preferences.

Database Schema:
---------------
- feedback: Individual feedback entries with original draft and correction
- lessons: Extracted reusable lessons for the system prompt
- drafts: History of all drafts for analytics and debugging
"""

import sqlite3
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Dict, Any
from dataclasses import dataclass
from contextlib import contextmanager


@dataclass
class FeedbackEntry:
    """
    A single feedback entry from a draft review.

    Attributes:
        id: Database ID
        timestamp: When feedback was given
        email_from: Original email sender
        email_subject: Original email subject
        email_category: Category (LEAD, PARTNERSHIP, etc.)
        original_draft: The draft that received feedback
        feedback_text: Your feedback
        revised_draft: The corrected draft (if you provided one)
        learned_lesson: AI-extracted lesson for future use
    """
    id: int
    timestamp: datetime
    email_from: str
    email_subject: str
    email_category: str
    original_draft: str
    feedback_text: str
    revised_draft: Optional[str]
    learned_lesson: Optional[str]


@dataclass
class Lesson:
    """
    A learned lesson extracted from feedback.

    Attributes:
        id: Database ID
        timestamp: When the lesson was learned
        category: Which email category this applies to (or "ALL")
        lesson_text: The actual lesson/rule
        source_feedback: The original feedback this came from
        times_applied: How many times this lesson has been used
    """
    id: int
    timestamp: datetime
    category: str
    lesson_text: str
    source_feedback: str
    times_applied: int


class FeedbackStore:
    """
    SQLite-based storage for feedback and learned lessons.

    The store automatically creates the database and tables
    if they don't exist. All operations are synchronous for
    simplicity.

    Usage:
        store = FeedbackStore("data/feedback.db")

        # Store feedback
        store.add_feedback(
            email_from="client@example.com",
            email_subject="Inquiry",
            email_category="LEAD",
            original_draft="Dear Sir...",
            feedback_text="too formal",
            revised_draft=None,
            learned_lesson="Avoid formal greetings like 'Dear Sir'"
        )

        # Get lessons for prompts
        context = store.get_lessons_for_prompt(category="LEAD")
    """

    def __init__(self, db_path: str = "data/feedback.db"):
        """
        Initialize the feedback store.

        Args:
            db_path: Path to the SQLite database file

        Creates the database and tables if they don't exist.
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_database()

    @contextmanager
    def _get_connection(self):
        """
        Context manager for database connections.

        Ensures connections are properly closed and transactions
        are committed or rolled back appropriately.
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row  # Enable dict-like access
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_database(self) -> None:
        """
        Initialize database tables if they don't exist.

        Creates three tables:
        - feedback: Stores individual feedback entries
        - lessons: Stores extracted reusable lessons
        - drafts: Stores draft history for reference
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Feedback table: stores your corrections and comments
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    email_from TEXT NOT NULL,
                    email_subject TEXT NOT NULL,
                    email_category TEXT NOT NULL,
                    original_draft TEXT NOT NULL,
                    feedback_text TEXT NOT NULL,
                    revised_draft TEXT,
                    learned_lesson TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Lessons table: extracted reusable rules
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    lesson_text TEXT NOT NULL,
                    source_feedback TEXT NOT NULL,
                    times_applied INTEGER DEFAULT 0,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Drafts table: history of all generated drafts
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    email_id TEXT NOT NULL,
                    email_from TEXT NOT NULL,
                    email_subject TEXT NOT NULL,
                    email_category TEXT NOT NULL,
                    draft_text TEXT NOT NULL,
                    gmail_draft_id TEXT,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Create indexes for common queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_feedback_category
                ON feedback(email_category)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_lessons_category
                ON lessons(category)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_drafts_status
                ON drafts(status)
            """)

    def add_feedback(
        self,
        email_from: str,
        email_subject: str,
        email_category: str,
        original_draft: str,
        feedback_text: str,
        revised_draft: Optional[str] = None,
        learned_lesson: Optional[str] = None
    ) -> int:
        """
        Store feedback for a draft.

        Args:
            email_from: Original email sender
            email_subject: Original email subject
            email_category: Category (LEAD, PARTNERSHIP, etc.)
            original_draft: The draft that received feedback
            feedback_text: Your feedback text
            revised_draft: If you provided a corrected version
            learned_lesson: AI-extracted lesson (optional)

        Returns:
            The ID of the created feedback entry
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO feedback (
                    timestamp, email_from, email_subject, email_category,
                    original_draft, feedback_text, revised_draft, learned_lesson
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now().isoformat(),
                email_from,
                email_subject,
                email_category,
                original_draft,
                feedback_text,
                revised_draft,
                learned_lesson
            ))
            return cursor.lastrowid

    def add_lesson(
        self,
        category: str,
        lesson_text: str,
        source_feedback: str
    ) -> int:
        """
        Store a learned lesson.

        Args:
            category: Category this applies to (or "ALL")
            lesson_text: The lesson/rule text
            source_feedback: The original feedback it came from

        Returns:
            The ID of the created lesson
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO lessons (
                    timestamp, category, lesson_text, source_feedback
                ) VALUES (?, ?, ?, ?)
            """, (
                datetime.now().isoformat(),
                category,
                lesson_text,
                source_feedback
            ))
            return cursor.lastrowid

    def get_lessons_for_prompt(
        self,
        category: Optional[str] = None,
        limit: int = 10
    ) -> str:
        """
        Get lessons formatted for inclusion in the drafting prompt.

        Args:
            category: Filter by category (or get all if None)
            limit: Maximum number of lessons to include

        Returns:
            Formatted string ready for prompt injection

        This is the key method for the learning system. It retrieves
        relevant lessons and formats them as prompt additions.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            if category:
                # Get category-specific and general lessons
                cursor.execute("""
                    SELECT lesson_text FROM lessons
                    WHERE is_active = 1
                    AND (category = ? OR category = 'ALL')
                    ORDER BY times_applied DESC, timestamp DESC
                    LIMIT ?
                """, (category, limit))
            else:
                # Get all active lessons
                cursor.execute("""
                    SELECT lesson_text FROM lessons
                    WHERE is_active = 1
                    ORDER BY times_applied DESC, timestamp DESC
                    LIMIT ?
                """, (limit,))

            rows = cursor.fetchall()

            if not rows:
                return ""

            # Format lessons as a prompt section
            lessons = [row["lesson_text"] for row in rows]
            formatted = "LEARNED PREFERENCES (from your previous feedback):\n"
            for lesson in lessons:
                formatted += f"- {lesson}\n"

            return formatted

    def increment_lesson_usage(self, lesson_id: int) -> None:
        """
        Increment the usage count for a lesson.

        Args:
            lesson_id: The ID of the lesson that was applied

        Called when a lesson is included in a drafting prompt.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE lessons
                SET times_applied = times_applied + 1
                WHERE id = ?
            """, (lesson_id,))

    def deactivate_lesson(self, lesson_id: int) -> None:
        """
        Deactivate a lesson (don't use it anymore).

        Args:
            lesson_id: The ID of the lesson to deactivate

        Use this if a lesson is no longer relevant.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE lessons
                SET is_active = 0
                WHERE id = ?
            """, (lesson_id,))

    def log_draft(
        self,
        email_id: str,
        email_from: str,
        email_subject: str,
        email_category: str,
        draft_text: str,
        gmail_draft_id: str
    ) -> int:
        """
        Log a generated draft for history tracking.

        Args:
            email_id: Original email's Gmail ID
            email_from: Sender address
            email_subject: Subject line
            email_category: Category
            draft_text: The generated draft
            gmail_draft_id: The Gmail draft ID

        Returns:
            The ID of the created draft record
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO drafts (
                    timestamp, email_id, email_from, email_subject,
                    email_category, draft_text, gmail_draft_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now().isoformat(),
                email_id,
                email_from,
                email_subject,
                email_category,
                draft_text,
                gmail_draft_id
            ))
            return cursor.lastrowid

    def update_draft_status(
        self,
        gmail_draft_id: str,
        status: str
    ) -> None:
        """
        Update the status of a draft.

        Args:
            gmail_draft_id: The Gmail draft ID
            status: New status (pending, sent, rejected)
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE drafts
                SET status = ?
                WHERE gmail_draft_id = ?
            """, (status, gmail_draft_id))

    def get_recent_feedback(
        self,
        category: Optional[str] = None,
        limit: int = 5
    ) -> List[FeedbackEntry]:
        """
        Get recent feedback entries.

        Args:
            category: Filter by category (optional)
            limit: Maximum entries to return

        Returns:
            List of FeedbackEntry objects
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            if category:
                cursor.execute("""
                    SELECT * FROM feedback
                    WHERE email_category = ?
                    ORDER BY timestamp DESC
                    LIMIT ?
                """, (category, limit))
            else:
                cursor.execute("""
                    SELECT * FROM feedback
                    ORDER BY timestamp DESC
                    LIMIT ?
                """, (limit,))

            rows = cursor.fetchall()

            return [
                FeedbackEntry(
                    id=row["id"],
                    timestamp=datetime.fromisoformat(row["timestamp"]),
                    email_from=row["email_from"],
                    email_subject=row["email_subject"],
                    email_category=row["email_category"],
                    original_draft=row["original_draft"],
                    feedback_text=row["feedback_text"],
                    revised_draft=row["revised_draft"],
                    learned_lesson=row["learned_lesson"]
                )
                for row in rows
            ]

    def get_stats(self) -> Dict[str, Any]:
        """
        Get statistics about the feedback store.

        Returns:
            Dict with counts and summaries
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Count feedback by category
            cursor.execute("""
                SELECT email_category, COUNT(*) as count
                FROM feedback
                GROUP BY email_category
            """)
            feedback_by_category = {
                row["email_category"]: row["count"]
                for row in cursor.fetchall()
            }

            # Count active lessons
            cursor.execute("""
                SELECT COUNT(*) as count FROM lessons WHERE is_active = 1
            """)
            active_lessons = cursor.fetchone()["count"]

            # Count drafts by status
            cursor.execute("""
                SELECT status, COUNT(*) as count
                FROM drafts
                GROUP BY status
            """)
            drafts_by_status = {
                row["status"]: row["count"]
                for row in cursor.fetchall()
            }

            return {
                "feedback_count": sum(feedback_by_category.values()),
                "feedback_by_category": feedback_by_category,
                "active_lessons": active_lessons,
                "drafts_by_status": drafts_by_status,
                "total_drafts": sum(drafts_by_status.values())
            }

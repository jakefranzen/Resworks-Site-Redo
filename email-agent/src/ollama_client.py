"""
Ollama Client for AI Email Agent

This module provides a clean interface to local Ollama models for:
- Email categorization (fast, using lightweight model)
- Response drafting (high quality, using capable model)

About Ollama:
-------------
Ollama is a tool for running large language models locally on your machine.
It handles model downloading, GPU acceleration, and provides a simple API.

Key Concepts:
- Models: Pre-trained AI models (llama3, qwen3, mistral, etc.)
- Prompts: Instructions you give to the model
- System Prompt: Persistent instructions that define the model's behavior
- Context Window: How much text the model can "see" at once
- Temperature: Randomness in responses (0 = deterministic, 1 = creative)

Your Hardware:
--------------
With Ryzen 7 7700X, 32GB RAM, and RX 7800 XT:
- You can run models up to ~13B parameters comfortably
- AMD GPU works via ROCm (may need setup)
- 32GB RAM allows larger context windows
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
import ollama


@dataclass
class ModelResponse:
    """
    Represents a response from an Ollama model.

    Attributes:
        content: The generated text
        model: Which model generated this response
        prompt_tokens: How many tokens were in the input
        response_tokens: How many tokens were in the output
        total_duration_ms: How long the generation took
    """
    content: str
    model: str
    prompt_tokens: int
    response_tokens: int
    total_duration_ms: float


class OllamaClient:
    """
    Client for interacting with local Ollama models.

    This client provides specialized methods for the email agent's needs:
    - categorize(): Quick classification of email type
    - draft_response(): Generate professional email responses

    Usage:
        client = OllamaClient(host="http://localhost:11434")

        # Categorize an email
        category = client.categorize(email_content, subject, sender)

        # Generate a response
        draft = client.draft_response(email_content, category, feedback_context)
    """

    def __init__(
        self,
        host: str = "http://localhost:11434",
        categorizer_model: str = "llama3.2:3b",
        drafter_model: str = "qwen3"
    ):
        """
        Initialize the Ollama client.

        Args:
            host: Ollama server URL (default localhost)
            categorizer_model: Model for fast email classification
            drafter_model: Model for high-quality response generation
        """
        self.host = host
        self.categorizer_model = categorizer_model
        self.drafter_model = drafter_model

        # Configure the Ollama client
        # Note: ollama library uses environment variable or default host
        self._client = ollama.Client(host=host)

        # Verify connection and models
        self._verify_setup()

    def _verify_setup(self) -> None:
        """
        Verify Ollama is running and required models are available.

        This runs on startup to fail fast if something is misconfigured.
        """
        try:
            # List available models
            models = self._client.list()
            available = [m["name"] for m in models.get("models", [])]

            print(f"🤖 Connected to Ollama at {self.host}")
            print(f"   Available models: {', '.join(available) if available else 'None'}")

            # Check for required models
            for required in [self.categorizer_model, self.drafter_model]:
                # Handle model names with and without tags
                base_name = required.split(":")[0]
                if not any(base_name in m for m in available):
                    print(f"   ⚠️  Model '{required}' not found. Install with:")
                    print(f"      ollama pull {required}")

        except Exception as e:
            print(f"❌ Could not connect to Ollama: {e}")
            print(f"   Make sure Ollama is running: ollama serve")
            raise

    def categorize(
        self,
        email_body: str,
        subject: str,
        sender: str,
        sender_name: str = ""
    ) -> str:
        """
        Categorize an email using the fast categorizer model.

        Args:
            email_body: The email content
            subject: Email subject line
            sender: Sender's email address
            sender_name: Sender's display name (if available)

        Returns:
            One of: LEAD, PARTNERSHIP, OFFER, PERSONAL, IGNORE

        This uses a smaller, faster model because we run it on every
        email and need quick results. The prompt is designed to get
        a single-word response for reliable parsing.
        """
        # Build the categorization prompt
        # We use a very structured prompt to get consistent output
        system_prompt = """You are an email categorizer for Resworks LLC, an AI consulting firm for small businesses.

Your job is to categorize incoming emails into exactly one of these categories:

LEAD - Someone interested in AI consulting services, asking about how you can help their business
PARTNERSHIP - Collaboration opportunities, joint ventures, complementary service providers
OFFER - Products, tools, or services being marketed TO you (not asking for your services)
PERSONAL - Real humans reaching out personally, networking, catching up, genuine correspondence
IGNORE - Automated emails, ads, spam, newsletters, notifications, receipts, no-reply addresses

Respond with ONLY the category name, nothing else. Just one word."""

        user_prompt = f"""Categorize this email:

From: {sender_name} <{sender}>
Subject: {subject}

{email_body[:2000]}

Category:"""

        try:
            response = self._client.chat(
                model=self.categorizer_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                options={
                    "temperature": 0.1,  # Low temp for consistent categorization
                    "num_predict": 20,   # We only need one word
                }
            )

            # Parse the response
            raw_category = response["message"]["content"].strip().upper()

            # Extract just the category word (handle cases where model adds extra text)
            valid_categories = ["LEAD", "PARTNERSHIP", "OFFER", "PERSONAL", "IGNORE"]

            for category in valid_categories:
                if category in raw_category:
                    return category

            # Default to PERSONAL if we can't parse (safer than IGNORE)
            print(f"   ⚠️  Could not parse category '{raw_category}', defaulting to PERSONAL")
            return "PERSONAL"

        except Exception as e:
            print(f"   ❌ Categorization failed: {e}")
            return "PERSONAL"  # Safe default

    def draft_response(
        self,
        email_body: str,
        subject: str,
        sender: str,
        sender_name: str,
        category: str,
        business_name: str = "Resworks LLC",
        your_name: str = "",
        feedback_context: str = "",
        max_words: int = 200
    ) -> str:
        """
        Generate a professional email response.

        Args:
            email_body: The original email content
            subject: Original subject line
            sender: Sender's email address
            sender_name: Sender's display name
            category: The email category (LEAD, PARTNERSHIP, etc.)
            business_name: Your company name
            your_name: Your name for the signature
            feedback_context: Previous feedback to incorporate
            max_words: Maximum words for the response

        Returns:
            The generated email draft text

        This uses the higher-quality drafter model because these
        responses represent your business to clients.
        """
        # Build category-specific guidance
        category_guidance = self._get_category_guidance(category)

        # Build the system prompt with business context
        system_prompt = f"""You are an AI email assistant for {business_name}, a consulting firm that helps small businesses leverage AI to improve their workflows and processes.

WRITING STYLE:
- Professional but warm and approachable
- Concise and direct (under {max_words} words)
- Sound like a real person, not a corporate template
- No fluff or filler phrases
- No excessive formality or stiffness

{category_guidance}

RESPONSE FORMAT:
- Start with a greeting using their name if available
- Address their message directly
- Include a clear next step or call to action when appropriate
- End with a simple sign-off
- Keep it under {max_words} words

{feedback_context}

DO NOT:
- Use phrases like "I hope this email finds you well"
- Be overly salesy or pushy
- Make promises you can't keep
- Use corporate jargon
- Add excessive exclamation marks"""

        user_prompt = f"""Write a response to this {category.lower()} email:

From: {sender_name or sender}
Subject: {subject}

---
{email_body[:3000]}
---

Draft a response:"""

        try:
            response = self._client.chat(
                model=self.drafter_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                options={
                    "temperature": 0.7,  # Some creativity for natural responses
                    "num_predict": 500,  # Enough for a good response
                }
            )

            draft = response["message"]["content"].strip()

            # Add signature if name is provided
            if your_name and not any(sign in draft.lower() for sign in ["best,", "regards,", "thanks,", "cheers,"]):
                draft += f"\n\nBest,\n{your_name}"

            return draft

        except Exception as e:
            print(f"   ❌ Draft generation failed: {e}")
            return f"[Draft generation failed: {e}]"

    def _get_category_guidance(self, category: str) -> str:
        """
        Get category-specific writing guidance.

        Args:
            category: The email category

        Returns:
            String with guidance for this category type
        """
        guidance = {
            "LEAD": """FOR LEADS:
- Express genuine interest in helping their business
- Ask a clarifying question to understand their needs
- Suggest a brief call or meeting as next step
- Be enthusiastic but not pushy""",

            "PARTNERSHIP": """FOR PARTNERSHIPS:
- Show interest in the opportunity
- Ask relevant questions about the collaboration
- Be open but don't over-commit
- Suggest a call to explore further""",

            "OFFER": """FOR OFFERS:
- Be polite but brief
- Don't express too much interest unless it's genuinely useful
- It's okay to politely decline
- Don't feel obligated to engage further""",

            "PERSONAL": """FOR PERSONAL EMAILS:
- Match the tone of the original message
- Be genuine and friendly
- Respond to their actual message, not a template
- Keep it natural and conversational""",
        }

        return guidance.get(category, "Respond professionally and appropriately.")

    def regenerate_with_feedback(
        self,
        original_email: str,
        original_draft: str,
        feedback: str,
        category: str,
        business_name: str = "Resworks LLC",
        your_name: str = ""
    ) -> str:
        """
        Regenerate a draft incorporating user feedback.

        Args:
            original_email: The email being responded to
            original_draft: The original draft that received feedback
            feedback: The user's feedback on what to change
            category: Email category
            business_name: Your company name
            your_name: Your name for signature

        Returns:
            New draft incorporating the feedback

        This is called when you provide feedback like "make it shorter"
        or "be more casual" during the Telegram review.
        """
        system_prompt = f"""You are revising an email draft based on feedback.

Original context: This is a {category.lower()} email for {business_name}.

The user provided this feedback on the original draft:
"{feedback}"

Apply this feedback to create an improved version. Only make changes that address the feedback - don't change other aspects unnecessarily."""

        user_prompt = f"""Original email received:
---
{original_email[:2000]}
---

Original draft:
---
{original_draft}
---

Feedback: {feedback}

Write the revised draft:"""

        try:
            response = self._client.chat(
                model=self.drafter_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                options={
                    "temperature": 0.5,  # Less creativity when revising
                    "num_predict": 500,
                }
            )

            revised = response["message"]["content"].strip()

            if your_name and not any(sign in revised.lower() for sign in ["best,", "regards,", "thanks,", "cheers,"]):
                revised += f"\n\nBest,\n{your_name}"

            return revised

        except Exception as e:
            print(f"   ❌ Revision failed: {e}")
            return original_draft  # Return original if revision fails

    def extract_lesson(self, original_draft: str, feedback: str) -> str:
        """
        Extract a reusable lesson from feedback for future prompts.

        Args:
            original_draft: The draft that received feedback
            feedback: The user's feedback

        Returns:
            A concise lesson to add to future system prompts

        This helps the agent learn from your corrections. The extracted
        lesson gets stored and included in future drafting prompts.
        """
        prompt = f"""A user provided feedback on an email draft. Extract a concise, reusable lesson.

Original draft snippet: "{original_draft[:500]}"

Feedback: "{feedback}"

Write a one-sentence rule for future emails (e.g., "Keep responses under 100 words" or "Avoid formal language like 'Dear Sir'"):"""

        try:
            response = self._client.chat(
                model=self.categorizer_model,  # Use fast model for this
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.3, "num_predict": 100}
            )

            lesson = response["message"]["content"].strip()

            # Clean up the lesson
            lesson = lesson.replace('"', '').strip()
            if not lesson.endswith('.'):
                lesson += '.'

            return lesson

        except Exception as e:
            print(f"   ⚠️  Could not extract lesson: {e}")
            return feedback  # Just use the raw feedback


def check_ollama_status(host: str = "http://localhost:11434") -> Dict[str, Any]:
    """
    Check if Ollama is running and get system status.

    Args:
        host: Ollama server URL

    Returns:
        Dict with status information

    Useful for troubleshooting and displaying in status messages.
    """
    try:
        client = ollama.Client(host=host)
        models = client.list()

        return {
            "running": True,
            "host": host,
            "models": [m["name"] for m in models.get("models", [])],
            "model_count": len(models.get("models", []))
        }

    except Exception as e:
        return {
            "running": False,
            "host": host,
            "error": str(e),
            "models": [],
            "model_count": 0
        }

"""
AI Email Agent for Resworks LLC

This package provides an autonomous email agent that:
- Reads incoming Gmail messages
- Categorizes them using local Ollama models
- Drafts professional responses
- Sends summaries to Telegram for human review
- Auto-sends approved responses
- Learns from feedback to improve over time

Usage:
    from src.main import EmailAgent

    agent = EmailAgent()
    agent.run()  # Process emails now
    agent.start_scheduler()  # Run on schedule
"""

__version__ = "1.0.0"
__author__ = "Resworks LLC"

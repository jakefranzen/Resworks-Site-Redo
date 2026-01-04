"""
Configuration Management for AI Email Agent

This module loads and validates all configuration from environment variables.
It uses python-dotenv to load from a .env file and provides sensible defaults
where appropriate.

Why a config module?
-------------------
1. Centralizes all configuration in one place
2. Validates settings at startup (fail fast)
3. Provides type hints and documentation
4. Makes it easy to swap between dev/prod environments
"""

import os
from pathlib import Path
from dataclasses import dataclass
from typing import Optional
from dotenv import load_dotenv

# ============================================
# LOAD ENVIRONMENT VARIABLES
# ============================================
# Find the .env file relative to this config file
# This works whether you run from project root or src/
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(env_path)


@dataclass
class GoogleConfig:
    """
    Google API configuration for Gmail and Sheets.

    Attributes:
        credentials_path: Path to OAuth credentials JSON from Google Cloud Console
        token_path: Path where the auth token will be cached after first login
        sheets_id: The ID of your Google Sheets spreadsheet for logging
        sheets_tab_name: The name of the tab within the spreadsheet
    """
    credentials_path: Path
    token_path: Path
    sheets_id: str
    sheets_tab_name: str

    # Gmail API scopes we need
    # - gmail.readonly: Read emails
    # - gmail.compose: Create and send drafts
    # - gmail.modify: Mark emails as read
    SCOPES = [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.compose",
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/spreadsheets",
    ]


@dataclass
class TelegramConfig:
    """
    Telegram bot configuration for the review interface.

    Attributes:
        bot_token: The token from @BotFather
        user_id: Your personal user ID (only you can interact with the bot)
    """
    bot_token: str
    user_id: int


@dataclass
class OllamaConfig:
    """
    Ollama configuration for local AI models.

    Attributes:
        host: The Ollama server URL (usually localhost)
        categorizer_model: Fast model for email classification
        drafter_model: High-quality model for response generation
    """
    host: str
    categorizer_model: str
    drafter_model: str


@dataclass
class ScheduleConfig:
    """
    Scheduling configuration for automated runs.

    Attributes:
        timezone: Timezone for schedule (e.g., "America/Los_Angeles" for PST)
        morning_time: Morning run time in "HH:MM" format
        afternoon_time: Afternoon run time in "HH:MM" format
    """
    timezone: str
    morning_time: str
    afternoon_time: str


@dataclass
class AgentConfig:
    """
    Business-specific configuration for the email agent.

    Attributes:
        business_name: Your LLC name (used in signatures)
        your_name: Your personal name
        your_email: Your email address
        max_draft_words: Maximum words for generated responses
    """
    business_name: str
    your_name: str
    your_email: str
    max_draft_words: int


@dataclass
class Config:
    """
    Master configuration object that holds all sub-configurations.

    This is the main config object you'll import and use throughout the app:

        from src.config import config

        print(config.telegram.bot_token)
        print(config.ollama.drafter_model)
    """
    google: GoogleConfig
    telegram: TelegramConfig
    ollama: OllamaConfig
    schedule: ScheduleConfig
    agent: AgentConfig
    environment: str
    debug: bool


def _get_env(key: str, default: Optional[str] = None, required: bool = True) -> str:
    """
    Get an environment variable with validation.

    Args:
        key: The environment variable name
        default: Default value if not set
        required: If True, raises error when missing and no default

    Returns:
        The environment variable value

    Raises:
        ValueError: If required variable is missing
    """
    value = os.getenv(key, default)
    if required and value is None:
        raise ValueError(
            f"Missing required environment variable: {key}\n"
            f"Please copy .env.example to .env and fill in your values."
        )
    return value


def load_config() -> Config:
    """
    Load and validate all configuration from environment variables.

    This function is called once at module load time. If any required
    configuration is missing, it will raise a clear error message.

    Returns:
        Config: The fully loaded and validated configuration

    Raises:
        ValueError: If required configuration is missing
    """
    # Determine base path for credentials
    base_path = Path(__file__).parent.parent

    return Config(
        google=GoogleConfig(
            credentials_path=base_path / _get_env(
                "GOOGLE_CREDENTIALS_PATH",
                "credentials/credentials.json"
            ),
            token_path=base_path / _get_env(
                "GOOGLE_TOKEN_PATH",
                "credentials/token.json"
            ),
            sheets_id=_get_env("GOOGLE_SHEETS_ID", "", required=False),
            sheets_tab_name=_get_env("GOOGLE_SHEETS_TAB_NAME", "Email Log"),
        ),
        telegram=TelegramConfig(
            bot_token=_get_env("TELEGRAM_BOT_TOKEN", "", required=False),
            user_id=int(_get_env("TELEGRAM_USER_ID", "0", required=False)),
        ),
        ollama=OllamaConfig(
            host=_get_env("OLLAMA_HOST", "http://localhost:11434"),
            categorizer_model=_get_env("OLLAMA_CATEGORIZER_MODEL", "llama3.2:3b"),
            drafter_model=_get_env("OLLAMA_DRAFTER_MODEL", "qwen3"),
        ),
        schedule=ScheduleConfig(
            timezone=_get_env("TIMEZONE", "America/Los_Angeles"),
            morning_time=_get_env("SCHEDULE_MORNING", "07:30"),
            afternoon_time=_get_env("SCHEDULE_AFTERNOON", "12:30"),
        ),
        agent=AgentConfig(
            business_name=_get_env("BUSINESS_NAME", "Resworks LLC"),
            your_name=_get_env("YOUR_NAME", ""),
            your_email=_get_env("YOUR_EMAIL", ""),
            max_draft_words=int(_get_env("MAX_DRAFT_WORDS", "200")),
        ),
        environment=_get_env("ENVIRONMENT", "production"),
        debug=_get_env("DEBUG", "false").lower() == "true",
    )


# ============================================
# LOAD CONFIG AT IMPORT TIME
# ============================================
# This makes config available as a simple import:
#     from src.config import config
#
# If configuration is invalid, we fail fast at startup
# rather than later during execution.

try:
    config = load_config()
except ValueError as e:
    # In development, we want to see the error but not crash on import
    # This allows running tests without a full .env file
    import sys
    print(f"⚠️  Configuration Warning: {e}", file=sys.stderr)
    config = None

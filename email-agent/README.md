# AI Email Agent for Resworks LLC

An autonomous email agent that reads, categorizes, and drafts responses to your Gmail inbox using local AI models (Ollama).

## Features

- 📧 **Automatic Email Processing** - Fetches unread emails from Gmail
- 🏷️ **Smart Categorization** - Classifies emails as Leads, Partnerships, Offers, Personal, or Ignore
- ✍️ **AI-Powered Drafts** - Generates professional responses using local Ollama models
- 📱 **Telegram Review** - Sends batched drafts to Telegram for your approval
- 📊 **Google Sheets Logging** - Tracks all emails and responses
- 🧠 **Learning System** - Improves over time from your feedback
- ⏰ **Scheduled Runs** - Processes emails at 7:30 AM and 12:30 PM PST

## Quick Start

### 1. Prerequisites

```bash
# Install Python 3.11+
python --version  # Should be 3.11 or higher

# Install Ollama
# Visit: https://ollama.ai/download

# Pull required models
ollama pull llama3.2:3b   # Fast categorization
ollama pull qwen3         # Quality drafting
```

### 2. Setup

```bash
# Clone and enter directory
cd email-agent

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env
```

### 3. Configure Credentials

#### Google API (Gmail & Sheets)

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project
3. Enable **Gmail API** and **Google Sheets API**
4. Go to **Credentials** > **Create Credentials** > **OAuth client ID**
5. Choose "Desktop application"
6. Download the JSON file
7. Save as `credentials/credentials.json`

#### Telegram Bot

1. Message [@BotFather](https://t.me/botfather) on Telegram
2. Send `/newbot` and follow prompts
3. Copy the bot token to your `.env` file
4. Message [@userinfobot](https://t.me/userinfobot) to get your user ID
5. Add your user ID to `.env`

#### Google Sheets

1. Create a new Google Sheet
2. Copy the spreadsheet ID from the URL:
   `https://docs.google.com/spreadsheets/d/[THIS_IS_THE_ID]/edit`
3. Add to your `.env` file

### 4. Configure .env

Edit `.env` with your values:

```env
# Google
GOOGLE_CREDENTIALS_PATH=credentials/credentials.json
GOOGLE_TOKEN_PATH=credentials/token.json
GOOGLE_SHEETS_ID=your_spreadsheet_id

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_USER_ID=your_user_id

# Your Info
BUSINESS_NAME=Resworks LLC
YOUR_NAME=Your Name
YOUR_EMAIL=your@email.com
```

### 5. First Run

```bash
# Run once to test (will prompt for Google auth)
python -m src.main --mode once
```

A browser window will open for Google authentication. After authorizing, the agent will process your emails.

## Usage

### Run Modes

```bash
# Process emails once
python -m src.main --mode once

# Run on schedule (7:30 AM & 12:30 PM PST)
python -m src.main --mode scheduled

# Interactive mode with Telegram bot
python -m src.main --mode interactive

# Test with mock services
python -m src.main --mode test
```

### Telegram Commands

When you receive a batch of drafts, respond with:

| Command | Action |
|---------|--------|
| `1: approved` | Send email #1 |
| `2: make it shorter` | Revise email #2 with feedback |
| `all: approved` | Send all drafts |
| `3: reject` | Delete draft #3 |

### Example Telegram Message

```
📧 Email Drafts Ready for Review
━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. 🎯 [LEAD]
   From: sarah@smallbiz.com
   Subj: Need help with inventory
   Draft: Hi Sarah, Thanks for reaching out...

2. 🤝 [PARTNERSHIP]
   From: mike@agency.io
   Subj: Collaboration idea
   Draft: Hi Mike, This sounds interesting...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Reply: "1: approved" or "2: more casual"
```

## Project Structure

```
email-agent/
├── src/
│   ├── main.py           # Entry point
│   ├── config.py         # Configuration
│   ├── gmail_client.py   # Gmail API
│   ├── ollama_client.py  # Local AI models
│   ├── categorizer.py    # Email classification
│   ├── drafter.py        # Response generation
│   ├── telegram_bot.py   # Review interface
│   ├── feedback_store.py # Learning system
│   ├── sheets_client.py  # Logging
│   └── scheduler.py      # Timed runs
├── prompts/              # AI prompts
├── data/                 # SQLite database
├── credentials/          # Google credentials
├── .env                  # Configuration
└── requirements.txt      # Dependencies
```

## Email Categories

| Category | Description | Action |
|----------|-------------|--------|
| **LEAD** | Potential clients | Draft warm, helpful response |
| **PARTNERSHIP** | Collaboration offers | Draft interested, exploratory response |
| **OFFER** | Products marketed to you | Draft polite acknowledgment |
| **PERSONAL** | Real human outreach | Draft genuine, friendly response |
| **IGNORE** | Spam, notifications | Skip - no draft created |

## Learning System

The agent learns from your feedback:

1. You provide feedback like "too formal, be more casual"
2. Agent extracts a lesson: "Avoid formal language, use conversational tone"
3. Lesson is stored in the database
4. Future drafts include learned lessons in the AI prompt

Over time, the agent increasingly matches your communication style.

## Troubleshooting

### Ollama not running
```bash
# Start Ollama
ollama serve

# Check status
curl http://localhost:11434/api/tags
```

### Gmail authentication issues
```bash
# Delete token and re-authenticate
rm credentials/token.json
python -m src.main --mode once
```

### Telegram bot not responding
- Ensure bot token is correct
- Verify your user ID matches
- Check that you've started a chat with the bot

## Hardware Requirements

Tested on:
- AMD Ryzen 7 7700X
- 32GB RAM
- AMD RX 7800 XT (ROCm support)

Minimum:
- 16GB RAM
- Any modern CPU
- GPU optional (CPU inference works)

## License

MIT License - See LICENSE file

## Support

For issues or questions:
- Open an issue on GitHub
- Email: your@email.com

# AI Email Agent - Design Document

## Project Overview

An autonomous email agent for Resworks LLC that:
1. Reads incoming Gmail messages
2. Categorizes them using local AI (Ollama)
3. Drafts professional responses
4. Sends batched summaries to Telegram for human review
5. Auto-sends approved responses
6. Learns from feedback to improve over time

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           EMAIL AGENT ARCHITECTURE                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   SCHEDULED TRIGGER (7:30 AM & 12:30 PM PST)                               │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │   Gmail API     │  ◄── Fetch unread emails since last run              │
│   │   (Reader)      │                                                       │
│   └────────┬────────┘                                                       │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐      ┌─────────────────┐                             │
│   │   Categorizer   │ ───► │  llama3.2:3b    │  Fast classification        │
│   │                 │      │  (Ollama)       │                             │
│   └────────┬────────┘      └─────────────────┘                             │
│            │                                                                │
│            ├── IGNORE ──► Skip (ads, spam, notifications)                  │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐      ┌─────────────────┐                             │
│   │  Draft Writer   │ ───► │     qwen3       │  Quality responses          │
│   │                 │      │   (Ollama)      │                             │
│   └────────┬────────┘      └─────────────────┘                             │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │   Gmail API     │  ◄── Save draft to Gmail Drafts folder               │
│   │   (Drafts)      │                                                       │
│   └────────┬────────┘                                                       │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │  Telegram Bot   │  ◄── Send batched summary with numbered drafts       │
│   │                 │                                                       │
│   └────────┬────────┘                                                       │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │  Human Review   │  ◄── You reply: "1: approved" or "2: make shorter"   │
│   │  (via Telegram) │                                                       │
│   └────────┬────────┘                                                       │
│            │                                                                │
│            ├── APPROVED ──► Send email via Gmail API                       │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐      ┌─────────────────┐                             │
│   │ Feedback Store  │ ───► │    SQLite DB    │  Learn from corrections     │
│   │                 │      │                 │                             │
│   └────────┬────────┘      └─────────────────┘                             │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │  Google Sheets  │  ◄── Log all emails, categories, responses           │
│   │    (Logger)     │                                                       │
│   └─────────────────┘                                                       │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Email Categories

| Category | Description | Action |
|----------|-------------|--------|
| **LEAD** | Potential client inquiring about services | Draft warm, professional response |
| **PARTNERSHIP** | Collaboration or partnership opportunities | Draft interested, exploratory response |
| **OFFER** | Tools, services, or deals being offered to you | Draft polite acknowledgment or decline |
| **PERSONAL** | Real humans reaching out personally | Draft friendly, genuine response |
| **IGNORE** | Ads, spam, automated notifications | Skip - no draft created |

---

## Project Structure

```
email-agent/
├── src/
│   ├── __init__.py           # Package initialization
│   ├── main.py               # Entry point - orchestrates the workflow
│   ├── config.py             # Configuration and environment variables
│   ├── gmail_client.py       # Gmail API: read, draft, send
│   ├── sheets_client.py      # Google Sheets: logging
│   ├── ollama_client.py      # Ollama: categorize and draft
│   ├── telegram_bot.py       # Telegram: review interface
│   ├── categorizer.py        # Email categorization logic
│   ├── drafter.py            # Response generation logic
│   ├── feedback_store.py     # SQLite: store feedback for learning
│   └── scheduler.py          # Cron-like scheduling
│
├── prompts/
│   ├── categorizer.md        # System prompt for categorization
│   ├── drafter.md            # System prompt for drafting
│   └── examples/             # Few-shot examples for better responses
│       ├── lead_examples.md
│       ├── partnership_examples.md
│       └── personal_examples.md
│
├── data/
│   └── feedback.db           # SQLite database (created at runtime)
│
├── credentials/
│   └── .gitkeep              # Google API credentials go here (gitignored)
│
├── tests/
│   ├── test_categorizer.py   # Unit tests for categorization
│   ├── test_drafter.py       # Unit tests for drafting
│   └── test_integration.py   # End-to-end tests
│
├── .env.example              # Template for environment variables
├── .gitignore                # Ignore credentials, .env, etc.
├── requirements.txt          # Python dependencies
├── setup.py                  # Package setup
├── DESIGN.md                 # This document
└── README.md                 # Quick start guide
```

---

## Technology Stack

| Component | Technology | Why |
|-----------|------------|-----|
| **Language** | Python 3.11+ | Best Ollama support, excellent Google API libraries |
| **Gmail/Sheets** | `google-api-python-client` | Official Google library |
| **AI Models** | Ollama (local) | Free, private, runs on your hardware |
| **Telegram** | `python-telegram-bot` | Mature, async-friendly library |
| **Scheduling** | `APScheduler` | Reliable, supports cron expressions |
| **Database** | SQLite | Zero setup, file-based, perfect for feedback storage |
| **Config** | `python-dotenv` | Clean environment variable management |

---

## Ollama Model Strategy

Given your hardware (Ryzen 7 7700X, 32GB RAM, RX 7800 XT):

### Current Models
| Model | Parameters | Use Case | Speed |
|-------|------------|----------|-------|
| `qwen3` | 8B | Draft generation (primary) | Medium |
| `llama3.2:3b` | 3B | Fast categorization | Fast |
| `dolphin-phi` | 2.7B | Backup/uncensored responses | Fast |

### Recommended Addition
```bash
ollama pull mistral:7b  # Excellent for professional writing
```

### Why This Split?
- **Categorization** needs to be FAST (runs on every email)
- **Drafting** needs to be HIGH QUALITY (your client-facing voice)
- Using smaller model for categorization saves time and resources

---

## Data Flow - Step by Step

### 1. Scheduled Trigger (7:30 AM / 12:30 PM PST)
```python
# Scheduler wakes up the agent
scheduler.run_job("process_emails")
```

### 2. Fetch Unread Emails
```python
# Get emails since last run, excluding already-processed
emails = gmail.get_unread_emails(since=last_run_time)
# Returns: [{"id": "...", "from": "...", "subject": "...", "body": "..."}]
```

### 3. Categorize Each Email
```python
# Fast classification using llama3.2:3b
for email in emails:
    category = categorizer.classify(email)  # LEAD | PARTNERSHIP | OFFER | PERSONAL | IGNORE
    if category == "IGNORE":
        continue  # Skip to next email
```

### 4. Generate Draft Response
```python
# High-quality drafting using qwen3
draft = drafter.generate(
    email=email,
    category=category,
    feedback_context=feedback_store.get_relevant_feedback()  # Learn from past corrections
)
```

### 5. Save Draft to Gmail
```python
# Create draft in Gmail (appears in Drafts folder)
draft_id = gmail.create_draft(
    to=email["from"],
    subject=f"Re: {email['subject']}",
    body=draft
)
```

### 6. Log to Google Sheets
```python
# Record everything for your repository
sheets.append_row([
    timestamp,
    email["from"],
    email["subject"],
    category,
    draft[:500],  # Truncated preview
    "PENDING_REVIEW"
])
```

### 7. Send Telegram Summary
```python
# Batch all drafts into one numbered message
message = "📧 Email Drafts Ready for Review\n\n"
for i, draft in enumerate(drafts, 1):
    message += f"{i}. [{draft.category}] {draft.subject}\n"
    message += f"   From: {draft.sender}\n"
    message += f"   Draft: {draft.preview}...\n\n"
message += "Reply with number + feedback (e.g., '1: approved' or '2: make it shorter')"

telegram.send_message(message)
```

### 8. Process Your Response
```python
# You reply: "1: approved" or "2: too formal, be more casual"
# Bot parses and acts:
if feedback == "approved":
    gmail.send_draft(draft_id)
    sheets.update_status(row, "SENT")
else:
    feedback_store.save(email, draft, feedback)  # Learn from this
    # Optionally regenerate with feedback
```

---

## Feedback Learning System

The agent gets smarter over time by incorporating your feedback:

### Feedback Storage (SQLite)
```sql
CREATE TABLE feedback (
    id INTEGER PRIMARY KEY,
    timestamp TEXT,
    email_category TEXT,
    original_draft TEXT,
    your_feedback TEXT,
    corrected_draft TEXT,  -- If you provided one
    learned_lesson TEXT    -- AI-extracted principle
);
```

### Dynamic Prompt Enhancement
Before drafting, the system:
1. Retrieves recent feedback for this email category
2. Injects learned lessons into the system prompt
3. Generates response with your preferences baked in

```python
# Example: Your feedback "too formal" becomes a prompt addition
LEARNED_PREFERENCES = """
Based on previous feedback:
- Avoid overly formal language
- Use conversational but professional tone
- Keep responses concise (under 150 words)
"""
```

---

## Security Considerations

| Risk | Mitigation |
|------|------------|
| API credentials exposed | Store in `.env`, never commit to git |
| Email data privacy | 100% local processing via Ollama |
| Telegram security | Bot token in `.env`, only responds to your user ID |
| Auto-send mistakes | Human-in-loop required before any send |

---

## Setup Checklist

### Google Cloud Console
- [ ] Create project
- [ ] Enable Gmail API
- [ ] Enable Google Sheets API
- [ ] Create OAuth 2.0 credentials
- [ ] Download `credentials.json`

### Telegram
- [ ] Create bot via @BotFather
- [ ] Get bot token
- [ ] Get your user ID (via @userinfobot)

### Local Environment
- [ ] Install Python 3.11+
- [ ] Install Ollama
- [ ] Pull required models
- [ ] Verify ROCm for AMD GPU (optional but faster)

### Google Sheets
- [ ] Create "Email Agent Log" spreadsheet
- [ ] Note the spreadsheet ID from URL
- [ ] Share with service account email (if using service account)

---

## Development Phases

### Phase 1: Foundation (Day 1)
- [x] Design document (this file)
- [ ] Project structure setup
- [ ] Configuration management
- [ ] Gmail API connection

### Phase 2: Core Logic (Day 2)
- [ ] Ollama integration
- [ ] Email categorization
- [ ] Draft generation
- [ ] Gmail draft creation

### Phase 3: Review Interface (Day 3)
- [ ] Telegram bot setup
- [ ] Batched summary messages
- [ ] Feedback parsing
- [ ] Auto-send on approval

### Phase 4: Learning & Logging (Day 4)
- [ ] SQLite feedback store
- [ ] Dynamic prompt enhancement
- [ ] Google Sheets logging

### Phase 5: Scheduling & Polish (Day 5)
- [ ] APScheduler integration
- [ ] Error handling
- [ ] Retry logic
- [ ] Testing

---

## Sample Interactions

### Telegram Message (What You'll Receive)
```
📧 Email Drafts Ready for Review
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. [LEAD] Inquiry about AI consulting
   From: john@smallbusiness.com
   Draft: Hi John, Thanks for reaching out! I'd love to
   learn more about the workflow challenges you're facing...

2. [PARTNERSHIP] Collaboration opportunity
   From: sarah@techstartup.io
   Draft: Hi Sarah, This sounds like an interesting
   opportunity. I'd be happy to schedule a call to...

3. [OFFER] New AI tool launch
   From: marketing@aitool.com
   Draft: Thanks for sharing this. I'll take a look at
   the platform and reach out if it fits our needs...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Reply: [number]: [approved/feedback]
Examples: "1: approved" or "2: make it warmer"
```

### Your Response Options
```
1: approved
2: approved
3: too eager, just acknowledge politely
```

### Result
- Email 1: Sent immediately
- Email 2: Sent immediately
- Email 3: Feedback stored, draft regenerated or noted for future

---

## Next Steps

Ready to start building? Here's the order:

1. **Set up project structure** - Create all folders and files
2. **Configure environment** - `.env` file, credentials
3. **Build Gmail client** - Read emails, create drafts
4. **Build Ollama client** - Connect to local models
5. **Build categorizer** - Classify emails
6. **Build drafter** - Generate responses
7. **Build Telegram bot** - Review interface
8. **Build scheduler** - Timed triggers
9. **Build feedback system** - Learn from corrections
10. **Test end-to-end** - Full workflow validation

Let's begin! 🚀

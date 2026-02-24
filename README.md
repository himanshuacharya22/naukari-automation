# Naukri Job Application Automation

Automate your Naukri.com job search and applications using **Playwright** for browser control and **Gemini AI** to intelligently answer application questionnaires.

---

## Features

- 🔍 **Smart job search** — searches by keyword, location, and experience
- 🤖 **Gemini AI form answering** — answers text questions, dropdowns, radio buttons, and checkboxes based on your profile
- 📄 **Multi-step form support** — handles paginated application wizards
- 💾 **Session persistence** — saves login state so you don't need to log in every run
- 📋 **JSONL application log** — tracks every applied / skipped / errored job
- 🧪 **Dry-run mode** — simulate everything without actually submitting

---

## Requirements

- Python 3.11+
- A Naukri.com account
- A [Gemini API key](https://aistudio.google.com/app/apikey) *(optional but recommended)*

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure your `.env`

```bash
cp .env.example .env
```

Edit `.env` and fill in:

| Variable | Description |
|---|---|
| `NAUKRI_EMAIL` | Your Naukri login email |
| `NAUKRI_PASSWORD` | Your Naukri password |
| `NAUKRI_KEYWORDS` | Search keywords, e.g. `python developer` |
| `NAUKRI_LOCATION` | City filter, e.g. `Bengaluru` (blank = all) |
| `NAUKRI_EXPERIENCE` | Years of experience filter, e.g. `3` |
| `NAUKRI_MAX_APPS` | Max applications per run (default `10`) |
| `NAUKRI_HEADLESS` | `true` = no browser window, `false` = visible |
| `NAUKRI_DRY_RUN` | `true` = simulate only, `false` = real apply |
| `GEMINI_API_KEY` | Your Gemini API key for AI form answering |
| `CANDIDATE_NAME` | Your full name |
| `CANDIDATE_SKILLS` | Comma-separated skills |
| `CANDIDATE_TOTAL_EXPERIENCE` | e.g. `3 years` |
| `CANDIDATE_NOTICE_PERIOD` | e.g. `30 days` or `Immediate` |
| `CANDIDATE_CURRENT_CTC` | e.g. `8 LPA` |
| `CANDIDATE_EXPECTED_CTC` | e.g. `12 LPA` |
| `CANDIDATE_CURRENT_LOCATION` | Your current city |
| `CANDIDATE_SUMMARY` | 2-3 sentence bio for open-ended questions |

---

## Usage

### Step 1 — Save your login session (run once)

```bash
python main.py init-session
```

A browser window opens. Log in manually if needed (handles captcha/OTP). The session is saved to `playwright/.auth/naukri_state.json`.

### Step 2 — Run the automation (dry-run by default)

```bash
python main.py run
```

In dry-run mode the bot scans job cards, shows what it *would* do, and generates Gemini AI answers — but does **not** actually click Apply.

### Step 3 — Real applications

Once you're happy with the dry-run output, edit `.env` and set:

```
NAUKRI_DRY_RUN=false
```

Or use the flag directly:

```bash
python main.py run --no-dry-run
```

### Other options

```bash
python main.py run --headed          # Force visible browser even in headless mode
python main.py status                # Print application log summary
```

---

## Project Structure

```
naukri-automation/
├── main.py              # CLI entry point
├── config.py            # Settings loaded from .env
├── auth.py              # Naukri login + session management
├── search.py            # Job search URL builder + card iterator + pagination
├── apply.py             # Apply button detection + AI-powered form filling
├── gemini_client.py     # Gemini AI API wrapper
├── logger.py            # JSONL structured application logger
├── requirements.txt
├── .env.example
└── logs/
    └── applied_jobs.jsonl   # Auto-created on first run
```

---

## How Gemini AI Answering Works

When the bot opens an application form, it:

1. Finds all visible form fields (text inputs, dropdowns, radios, checkboxes)
2. For each field, sends a prompt to Gemini containing:
   - Your **candidate profile** (skills, experience, CTC, etc.)
   - The **job context** (title + company)
   - The **field label** and any available options
3. Gemini returns the best answer, which is then filled in
4. For multi-step forms, the bot clicks **Next/Continue/Submit** and repeats

If Gemini is not configured, rule-based defaults are used (name, email, notice period, CTC, etc.).

---

## Safety Notes

> ⚠️ **Always run with `NAUKRI_DRY_RUN=true` first** to review what the bot will do.
> 
> ⚠️ The bot skips **"Apply on company site"** buttons to avoid external redirects.
> 
> ⚠️ Keep `NAUKRI_MAX_APPS` reasonable (10–20) to avoid triggering bot detection.

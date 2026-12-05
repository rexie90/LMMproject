# موعدك · Mawidak

**Mawidak** (Arabic for "your appointment") is a bilingual, multi-turn chatbot that books a university student an office-hours appointment with a faculty member and produces a structured booking record. Built for CS4509 – Special Topics I: LLM Applications at Umm Al-Qura University.

## Features

- **Bilingual (Arabic / English):** Detects the user's language from each message and replies in the same language. The detected language is kept unchanged for digit-only input, course codes, short yes/ok words, and answers to name or topic questions. Arabic replies are rendered right-to-left.
- **Multi-turn slot filling:** Collects five required fields (instructor, date, time, topic, student name) and one optional field (course code) across any number of turns.
- **LLM-powered understanding:** Uses Gemini to interpret free-text input, resolve relative dates ("next Sunday", "بكرة"), and handle ambiguous expressions.
- **Code-side validation:** All business rules are enforced by Python, not the LLM — office-hour windows, day restrictions, :00/:30 slots, future dates, and duplicate-booking checks.
- **Conflict detection:** Checks availability before confirming. If a slot is taken, suggests the nearest free times.
- **Correction without restart:** Users can change any field after seeing the summary; only that field is re-validated.
- **Structured output:** Confirmation summary followed by a JSON booking record with a unique booking ID (MWD-YYYYMMDD-NNNN).
- **Graceful error handling:** Covers missing/invalid API key, 429 rate limit, 503 overload, timeout, 404 model, and malformed JSON — without crashing.

## Setup

### Prerequisites

- Python 3.11+
- A free [Google AI Studio](https://aistudio.google.com/) account for a Gemini API key

### Steps

**macOS / Linux:**

```bash
# 1. Clone the repo
git clone https://github.com/rexie90/LMMproject.git
cd LMMproject

# 2. Create and activate a virtual environment
python3.11 -m venv .venv
source .venv/bin/activate          # bash / zsh

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Open .env and replace "your_api_key_here" with your real key
```

**Windows PowerShell:**

```powershell
git clone https://github.com/rexie90/LMMproject.git
cd LMMproject

py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
# If blocked: Set-ExecutionPolicy -Scope Process Bypass

pip install -r requirements.txt
copy .env.example .env
# Open .env and replace "your_api_key_here" with your real key
```

Your `.env` should look like:

```
GOOGLE_API_KEY=<your key from Google AI Studio>
GEMINI_MODEL=gemini-3.8-flash
GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODEL_2=gemini-3.1-flash-lite
```

> **Note:** `gemini-2.5-flash` returns 404 for new API keys (Google limits it to accounts that previously used it). The app uses `gemini-3.8-flash` as primary. If that is unavailable or rate-limited, it automatically falls back to `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`.

### Verify setup

After completing the steps above, run the environment check to confirm everything works:

```bash
python check_setup.py
```

This checks Python version, installed packages, the API key, and makes one live Gemini call. All four checks should print OK.

## Running the App

**macOS / Linux (bash/zsh):**
```bash
source .venv/bin/activate   # if not already active
streamlit run src/app.py
```

**Windows PowerShell:**
```powershell
.\.venv\Scripts\Activate.ps1   # if not already active
streamlit run src/app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

The app uses a custom visual theme defined in:
- `.streamlit/config.toml` — sets the four Streamlit base colors (ink `#14213d`, amber `#e8a317`, page `#f5f5f2`, sidebar `#e6e8ee`).
- `src/theme.py` — injects Readex Pro font, chat-bubble colors, the amber confirm button, and HTML helpers for the header, step indicator, state panel, and office-hours box.
- `assets/mawidak-mark.png` / `.svg` — the Mawidak calendar-mark logo (256×256 PNG used as page icon and bot avatar; SVG committed for reference).

**UI features:**
- **Start screen:** one button per instructor (from `instructors.json`) + three example messages — click any to send it as your first message.
- **Step indicator:** three-step progress bar under the header (1 Collecting → 2 Confirm → 3 Booked).
- **Quick-reply buttons:** after a slot conflict, one button per suggested free time; after the confirmation summary, an amber **Confirm Booking** button and an **Edit** button.
- **Slot highlight + toast:** when a previously filled slot is corrected, that row is highlighted amber in the sidebar and a toast notification appears.
- **Office-hours box:** appears in the sidebar once an instructor is selected, showing their days and times from `instructors.json`.
- **Cancel confirmation:** the Cancel button opens a two-step confirmation box in the sidebar so no data is lost by accident.

Click **New booking** to clear the state and start over.

## Running the Tests

```bash
# Unit tests (no API calls, deterministic)
python tests/test_phase2a.py     # validators, state, policy, edge cases
python tests/test_app.py         # Streamlit UI smoke test

# Official T1–T5 (real Gemini calls — requires API key)
python tests/run_tests.py        # writes evaluation/test_results.csv

# Prompt comparison (real Gemini calls)
python evaluation/run_prompt_comparison.py   # writes evaluation/prompt_comparison.md
```

> **Reset demo bookings:** Delete `data/bookings_runtime.json` — it is recreated automatically from `data/bookings.json` on the next run.

## Project Structure

```
LMMproject/           ← local folder name after git clone (repo name typo, kept as-is)
├── check_setup.py    # One-time environment check (Python, packages, API key, live call)
├── .streamlit/
│   └── config.toml       # Streamlit theme: ink/amber/page colors
├── assets/
│   ├── mawidak-mark.svg  # Mawidak calendar-mark logo (SVG source)
│   └── mawidak-mark.png  # Same logo as 256×256 PNG (page icon + bot avatar)
├── src/
│   ├── app.py            # Streamlit UI: header, stepper, chat, quick-reply buttons, sidebar
│   ├── theme.py          # Visual identity: CSS, font, bubble colors, HTML helpers
│   ├── llm_client.py     # Gemini API wrapper: timeout, retry, fallback
│   ├── prompts.py        # System prompt builder: v1 (baseline) and v2 (improved)
│   ├── extractor.py      # Calls LLM and parses extractor JSON
│   ├── messages.py       # All user-facing reply strings (AR and EN)
│   ├── state.py          # Slot state struct + apply_updates (with cross-validation)
│   ├── validators.py     # Per-slot validation rules (instructor, date, time, etc.)
│   ├── bookings.py       # Availability check + save_booking → bookings_runtime.json
│   └── policy.py         # next_action: decides the next dialogue step and reply
├── data/
│   ├── instructors.json  # Three sample instructors with office-hour schedules
│   └── bookings.json     # Committed sample with pre-booked slots (read-only)
├── tests/
│   ├── run_tests.py      # Official T1–T5 runner (real Gemini)
│   ├── test_phase2a.py   # Unit tests: validators, state, policy, edge cases (run and check that all checks pass)
│   ├── test_phase2b.py   # LLM stack smoke test (real Gemini, run and check that all checks pass)
│   ├── test_app.py       # Streamlit smoke test (run and check that all checks pass)
│   └── test_plan.md      # T1–T5 test plan with expected behavior
├── evaluation/
│   ├── run_prompt_comparison.py  # v1 vs v2 comparison on real Gemini
│   ├── prompt_comparison.md      # Results of prompt comparison
│   ├── test_results.csv          # Official T1–T5 results
│   └── analysis.md               # Failure analysis + Responsible AI
├── report/
│   ├── technical_report.pdf      # Final report (PDF, submitted)
│   ├── technical_report.md       # Full technical report (source)
│   └── architecture.md           # Architecture diagram (Mermaid)
├── presentation/
│   ├── slides_outline.md         # 8–10 min slide deck + demo script
│   └── presentation.pdf          # Final slide deck (PDF)
├── requirements.txt
├── .env.example
└── README.md
```

## Models

| Variable | Model | Role |
|---|---|---|
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | First fallback (if primary is 429/503/timeout) |
| `GEMINI_FALLBACK_MODEL_2` | `gemini-3.1-flash-lite` | Second fallback |

`gemini-2.5-flash` is **not** used: it returns HTTP 404 for new API keys (Google restricts access to accounts with prior usage). This is noted in the report.

## Known Limitations

- **Local only:** No deployment; requires the user to have Python 3.11 and a Gemini API key.
- **Rate limits:** The free Gemini tier limits requests per minute. The app handles this with an automatic 10-minute block on 429 and fallback to alternative models.
- **Sample instructors only:** The three instructors and their office hours are fictional samples for demonstration purposes.
- **No authentication:** The chatbot takes the student's name as input; it cannot verify identity.
- **Same-day bookings not supported:** The validation requires a future date (today is rejected).
- **English office-hour format in errors:** Office-hour day names in error messages are translated to Arabic, but time ranges use the HH:MM format in both languages.

## Course

CS4509 – Special Topics I: LLM Applications  
Umm Al-Qura University, Jamoum University College  
Group 4 — Track C (Task-Oriented Chatbot)  
Members: Retaj Alsakhri · Lina Alsulami · Raghad Alsharif · Taleen Mandili

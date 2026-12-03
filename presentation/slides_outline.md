# Mawidak — Presentation Outline
## 8–10 Minutes | Week 15 Live Demo

---

## Slide 1: Title (20 s — Retaj)

**موعدك · Mawidak**  
Office-Hours Appointment Booking Chatbot

CS4509 – Special Topics I: LLM Applications  
Group 4 | Umm Al-Qura University

Members: Retaj · Lina · Raghad · Taleen

---

## Slide 2: Problem & Motivation (~40 s — Retaj)

**The problem:**
- Students must manually check schedules, call or email faculty, and confirm appointments.
- Fully in free-form Arabic or English — hard to automate with rule-based systems.
- Relative date expressions ("الأحد الجاي", "next Monday") require language understanding.

**Why an LLM?**
- Free-text understanding in both Arabic and English.
- Relative date and time resolution from natural language.
- One model handles both languages without switching.

**Target users:** UQU students booking office-hours appointments.

---

## Slide 3: Design and Architecture (~2 min — Lina)

**Core principle:** The model understands; the code decides.

**Slots collected:** instructor · date · time · topic · student name (+ optional course code)

**Architecture (Mermaid diagram):**

```
Student → Streamlit UI → Extractor (Gemini) → State + Validators → Policy → Bookings JSON
```

**Dialogue steps:** greeting → slot filling → validation → availability check → confirmation → save

**Key design decisions:**
- JSON extractor contract between LLM and code
- All validation and availability logic is in Python (testable without LLM)
- Bilingual: language detected per turn; replies match input language

---

## Slide 4: Live Demo (~3 min — Raghad)

> **Follow the demo script below exactly.**

### Demo Script

**Before starting:** Delete `data/bookings_runtime.json` (so the pre-booked slot is loaded fresh from `data/bookings.json`).

**Scenario:** Student omits her name (MISSING FIELD), provides it (triggers conflict — slot taken), picks a free time, then corrects her name before confirming (CORRECTION), and confirms (STRUCTURED RESULT).

Pre-booked slot used: Dr. Sara on Sunday 2026-12-27 at 10:00 (MWD-20261227-0001, in `data/bookings.json`).

---

**[Bot shows bilingual greeting — point to it, note the RTL Arabic block and LTR English block. Point to the step indicator under the header: step 1 "Collecting" is active (amber dot).]**

**[Point to the start screen: 3 instructor buttons (Dr. Sara, Dr. Khalid, Dr. Lama) and 3 example messages. Explain: students do not need to type exact names — Recognition over recall.]**

**Turn a — give instructor, date, time, topic but NOT student name (MISSING FIELD):**
```
Book Dr. Sara on Sunday December 27 at 10:00 about exam review
```
*Expected: bot detects the name slot is missing and asks for the student's name. Sidebar shows instructor, date, time, topic filled; Name shows "—".*

**[Point to sidebar: Name row is empty "—". This is the MISSING FIELD moment — the bot asks for exactly the missing piece.]**

**Turn b — provide name (triggers availability check → conflict):**
```
My name is Lina Nasser
```
*Expected: all slots now filled; bot detects 10:00 is taken (pre-booked); replies with conflict message. Time reset to "—". Two time buttons appear (09:30, 10:30).*

**[Point to sidebar: Time shows "—". Point to step indicator: still step 1.]**

**Turn c — click the "10:30" time button:**
```
10:30
```
*Expected: bot shows confirmation summary with all five fields. Step indicator moves to step 2 "Confirm". Amber "Confirm Booking" and "Edit" buttons appear.*

**[Point to the amber Confirm Booking button — the only amber element on screen. Explain: Error prevention via explicit confirmation.]**

**Turn d — make a name correction (CORRECTION):**
```
Actually, change my name to Lina Al-Nasser
```
*Expected: bot updates student_name only, re-shows confirmation summary. The Name row in the sidebar is highlighted amber with a "تم التحديث · updated" badge. A toast notification appears.*

**[Point to the amber highlight on the Name row. Explain: User control and freedom — only the changed slot is updated. Date, time, instructor unchanged.]**

**Turn e — click "Confirm Booking" (STRUCTURED RESULT):**
*Expected: bot shows "Booking confirmed!" with booking ID (MWD-20261227-0002 or similar) and JSON record. Step indicator moves to step 3 "Booked". Sidebar chip turns green "تم الحجز · Booked".*

**[Point to the booking ID in monospace font and the JSON structure. Point to the green chip in the sidebar.]**

---

### Backup Plan (if API fails during demo)

1. If Gemini returns a 429 during the demo, the app automatically falls back to `gemini-3.5-flash-lite` or `gemini-3.1-flash-lite` — the demo continues without interruption.
2. If all three models are unavailable: show the browser-recorded video (`presentation/demo_recording.mp4`).
3. Walk through `evaluation/test_results.csv` and explain the test flow verbally.

---

## Slide 5: Prompt Engineering (~1 min — Retaj)

**v1 (baseline):** one-line role + JSON shape + today's date only — no instructor list, no examples, no rules.

**v2 (improved):**
- Role + Task + Format structure (Wk4 slide 18)
- Instructor list with office hours in context
- Today's date + pre-computed relative dates
- Section delimiters (##) separating role / context / rules / examples (Wk4 slides 21–23)
- 5 few-shot examples (Wk3 slides 21–31), incl. "الساعة 7" → all null
- Rule 3 AMBIGUOUS HOUR: use 08-17 range to disambiguate; if neither reading fits, return null
- Rule 9 INSTRUCTOR NAMES: exact name from list; as-typed for unknown (app rejects with error); null for generic "الدكتور"
- Data marking in state context: slot values labelled as user-provided DATA, JSON-quoted (prompt-injection defence)
- `asking_for` hint (Rule 11): short answers after bot's question go to that slot, not off_topic

**Comparison run (2026-12-02): v1 = 3/6, v2 = 6/6.**  
*Model: gemini-3.5-flash-lite. Per-case criteria (v1 and v2 identical): C1/C2 — instructor=exact canonical name, date=expected date (next Sunday / next Monday from run's today), time as expected; C3 — topic≠null (3 runs); C4 — intent=correction, time=10:30, other slots null; C5 — time=null; C6 — date=next Sunday from run's today. Live Gemini calls; full raw outputs in `evaluation/prompt_comparison.md`.*

| Case | Description | v1 | v2 |
|---|---|---|---|
| C1 | Arabic all-slots | **FAIL** ("د.سارة" ≠ exact name) | PASS |
| C2 | English instructor+time | **FAIL** ("Dr. Khalid" ≠ exact name) | PASS |
| C3 | Short answer (topic) × 3 | 3/3 | 3/3 |
| C4 | Correction (time) | PASS | PASS |
| C5 | Ambiguous "الساعة 7" | **FAIL** (guessed 19:00) | PASS (null) |
| C6 | Relative day | PASS | PASS |

**Key improvement:** v2 uses Rule 9 (exact instructor names from the list in context) and Rule 3 (null on ambiguous time with 08-17 range reasoning). v1 lacks the instructor list and returns user shorthand or guesses — both fail the app's validator.

**[Show evaluation/prompt_comparison.md for full raw outputs]**

---

## Slide 6: Evaluation Results (~1 min — Taleen)

**Run date:** 2026-12-03 (official — Run 6). Models: `gemini-3.5-flash-lite` (most checks); `gemini-3.1-flash-lite` (T5a/T5c/T5d — 429 on fallback). **23/23 PASS. Total elapsed: 60.3 s.**

| Test | Scenario | Checks | Result |
|---|---|---|---|
| T1 | Normal multi-turn EN | 7 | PASS — booking ID MWD-20261207-0001 |
| T2 | Single message Arabic | 3 | PASS — AR reply, booking ID MWD-20261129-0001 |
| T3 | Booked slot + correction | 4 | PASS — conflict detected, correction without restart |
| T4 | Ambiguous/incomplete | 4 | PASS — "الساعة 7" → null; outside-hours rejected |
| T5 | Invalid/unsupported (5 sub-cases) | 5 | PASS — unknown instructor, past date, bad hours, off-topic, cancel |

**Key observations:** T3 ✓ — conflict detected, nearest free times offered, name correction after summary without restart. T4 ✓ — "الساعة 7" (no AM/PM) → time=null; bot asks for the next missing slot (the date), not "AM or PM?" — a future improvement (Wk9–11 slide 27). Previous run failure resolved by strengthening Rule 3 (AMBIGUOUS HOUR) in the code audit. Prior run (2026-12-01): 21/23 PASS; both failures fixed. Full discussion in `evaluation/analysis.md`.

---

## Slide 7: Responsible AI (~30 s — Taleen)

**Risks and mitigations:**

1. **Saving incorrect data** → Explicit confirmation before `save_booking()` (policy.py)
2. **Collecting unnecessary personal data** → No student ID or phone number; name only (validators.py)
3. **LLM producing invalid bookings** → All slot values re-validated in Python before saving (state.py)

---

## Slide 8: Limitations and Conclusion (~1 min — Taleen)

**Limitations:**
- Local deployment only — no hosting or authentication
- Free-tier rate limits (handled via fallback chain)
- Sample instructors only (not a real faculty directory)
- LLM non-determinism: occasional misclassification despite v2 improvements

**Conclusion:**
Mawidak shows that an LLM can be used as a natural-language front-end while keeping booking logic deterministic and testable in Python. The bilingual, multi-turn design handles Arabic and English in a single conversation with no language switching.

---

## Slide 9: Team Contributions (~30 s — Retaj)

| Member | Role | Key Files |
|---|---|---|
| **Retaj** | LLM Integration & Prompt Engineering | `llm_client.py`, `prompts.py`, `extractor.py` |
| **Lina** | Dialogue Core | `state.py`, `validators.py`, `bookings.py`, `policy.py` |
| **Raghad** | Interface, Integration & Documentation | `app.py`, `README.md`, architecture diagram, demo script |
| **Taleen** | Testing, Responsible AI & Report | `run_tests.py`, `test_plan.md`, `evaluation/`, report assembly |

---

## Slide 10: Q&A

**Thank you!**

Questions?

---

## Member Q&A Prep (brief)

Each member should be ready to explain her files, the relevant course slide, and how her code connects to the others.

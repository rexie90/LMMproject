# Technical Report — Mawid (موعد)
## Office-Hours Appointment Booking Chatbot

**Course:** CS4509 – Special Topics I: LLM Applications  
**Institution:** Umm Al-Qura University, Jamoum University College  
**Track:** C — Task-Oriented Chatbot  
**Group:** [GROUP NUMBER]  
**Submission date:** December 5, 2026  
**Members:** [Member 1 name] (ID: [XXXXXXXX]) · [Member 2 name] (ID: [XXXXXXXX]) · [Member 3 name] (ID: [XXXXXXXX]) · [Member 4 name] (ID: [XXXXXXXX])

---

## 1. Introduction

### 1.1 Problem

UQU students must manually look up each instructor's schedule, check availability by phone or email, and confirm a time — a process that is time-consuming, error-prone, and conducted in free-form Arabic or English.

### 1.2 Target Users

Undergraduate and graduate students at UQU who need to book office-hours appointments with faculty members. Faculty benefit indirectly through reduced scheduling overhead.

### 1.3 Objective

Build **Mawid** — a conversational chatbot that guides a student through a multi-turn dialogue to collect all required booking details, validates them against real office-hour schedules, checks availability, and produces a confirmed structured booking record.

### 1.4 Why an LLM?

A rule-based system would need a separate NLP pipeline per language plus a date parser. An LLM handles three needs in one:

1. **Free-text understanding** in Arabic and English without language switching.
2. **Relative date resolution** ("الأحد الجاي", "next Monday") using today's date injected into the prompt.
3. **Multi-language in one model** — a single Gemini model handles both languages in the same conversation.

### 1.5 Track C Requirements

Mawid is built for **Track C (Task-Oriented Chatbot)**: full booking flow, ≥3 required fields collected across turns, state shown in a side panel, missing information and corrections handled without restarting, structured result (confirmation summary + JSON booking record with ID).

---

## 2. Architecture

### 2.1 Diagram

```mermaid
flowchart LR
    Student([Student]) -->|types message| UI

    subgraph UI [Streamlit UI — app.py]
        A1[language detect]
        A2[input validation]
        A3[render reply RTL/LTR]
    end

    UI -->|message + state| EXT

    subgraph LLM_Layer [LLM Layer]
        EXT[extractor.py] --> PR[prompts.py]
        PR -->|system prompt| LC[llm_client.py\nprimary → fallback1 → fallback2]
        LC -->|raw JSON| EXT
    end

    EXT -->|intent + updates| UI

    subgraph Dialogue [Dialogue Core]
        ST[state.py + validators.py] --> POL[policy.py]
        POL --> BK[bookings.py]
    end

    UI --> Dialogue
    POL -->|step + reply| UI
    UI -->|reply| Student
```

### 2.2 Component Responsibilities

The system has three layers: UI (`app.py`), LLM layer (`llm_client.py`, `prompts.py`, `extractor.py`), and dialogue core (`state.py`, `validators.py`, `policy.py`, `bookings.py`, `messages.py`). See Appendix C for the full per-file responsibility table.

### 2.3 Key Design Decision

**The model understands; the code decides** (Wk9–11, slide 31). The LLM's only job is to extract *intent* and *slot values* from free text. All validation, availability checking, state management, and next-step logic are deterministic Python. This design:

- Makes the core logic testable without any LLM call (59 unit tests in `test_phase2a.py` cover the full dialogue core).
- Prevents the LLM from making invalid bookings or inventing availability.
- Keeps booking decisions deterministic and testable: validation rules and availability checks are Python code, independent of any LLM call.

---

## 3. Implementation

### 3.1 Dialogue Flow

Mawid follows the task-oriented dialogue model (Wk9–11 slides 24–32): greeting → slot collection (ask for next missing slot, slide 28) → slot filling across turns (slide 27) → validation and cross-validation (`apply_updates`, Wk4 slides 40–41) → availability check → confirmation summary (slide 30) → correction without restart (only the changed slot is re-validated, slide 29) → `save_booking` (returns a unique ID).

### 3.2 Extractor JSON Contract

The LLM returns a fixed schema with two fields: `intent` (one of six values: provide_info, correction, confirm, reject, cancel, off_topic) and `updates` (one entry per slot: instructor, date, time, topic, student_name, course_code — Wk4 slides 37–39). `null` means "not mentioned; do not change the existing value." Full schema in Appendix B. Ambiguous values (e.g., a bare "7" with no AM/PM) should be returned as `null` per Rule 3 of the v2 prompt; v1 lacks this rule and may guess.

### 3.3 Slot Validation

`validators.validate_slot()` enforces (Wk4 slides 40–41): instructor must exactly match a name in `instructors.json`; date must be a future YYYY-MM-DD on a valid office-hour day; time must be HH:MM on :00/:30 within the instructor's window; topic 5–200 chars; student_name 2–60 chars, no digits; course_code optional (`[A-Za-z]{2,4}\d{3,4}`). Cross-validation in `apply_updates` (Wk4 slides 40–41; the code decides, Wk9–11 slide 31) re-validates the existing date when the instructor changes, and re-validates the time when the date changes.

### 3.4 LLM Client and Reliability

`llm_client.call_llm()` enforces a 30-second timeout per request; retries up to three times on 503 (1 s / 2 s back-off); on 429 immediately blocks the primary model for 10 minutes and falls back to `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`. `gemini-2.5-flash` returns 404 for new API keys and falls back transparently.

### 3.5 Bilingual Support

Language is detected per turn (Arabic Unicode letters → AR, else EN; Wk2). All reply strings are in `messages.py` with AR/EN versions. AR replies are rendered in an RTL HTML div; LTR spans prevent date/time reversal.

### 3.6 Privacy and Responsible AI

- **No student ID or phone number** is collected — only name and course code (optional).
- **Confirmation before saving:** the bot shows a full summary and waits for explicit "yes" before writing to `bookings.json`. The confirmation flag is reset whenever errors occur or the user makes a correction, so a re-confirmation is always required after any change. Availability is re-checked immediately before `save_booking()` is called.
- **Input validation at the boundary:** all user-supplied values are validated before being stored or used in availability checks.

### 3.7 User Interface

The Streamlit UI applies four Nielsen UX principles to the booking context. **Recognition over recall** (Nielsen, 1994): on the start screen, one button per instructor is shown so students do not need to remember or type exact names; two example messages are provided in both Arabic and English. **Visibility of system status**: a three-step progress indicator (Collecting → Confirm → Booked) stays visible under the header on every screen, and the sidebar state panel shows each slot's fill status (✓ / —) updated after every turn. **Error prevention**: when all slots are filled, two explicit buttons appear — an amber *Confirm Booking* and a secondary *Edit* — so the student cannot save a booking by accident; the Cancel button also requires a two-step confirmation. **User control and freedom**: any slot can be corrected after the summary appears without restarting the conversation; the Cancel button is always visible in the sidebar. Theme colors (`#14213d` ink, `#e8a317` amber) and font (Readex Pro) are defined in `.streamlit/config.toml` and `src/theme.py`.

---

## 4. Prompts and Comparison

### 4.1 Prompt v1 (Baseline)

v1 is a minimal system prompt containing:
- Task description ("You are a booking assistant…")
- Output schema (JSON only, no markdown fences)
- Today's date
- Instruction to convert dates to YYYY-MM-DD and times to HH:MM
- Null for fields not mentioned

v1 has no role framing, no instructor list, no few-shot examples, and no `asking_for` hint.

### 4.2 Prompt v2 (Improved)

v2 applies four key techniques from the course (full prompt text in Appendix B):

- **Role + Task + Format** (Wk4 slide 18): `## ROLE`, `## TASK`, `## OUTPUT FORMAT`, `## RULES`, `## EXAMPLES` sections with `##` delimiters (Wk4 slides 21–23).
- **Context injection**: instructor list with office hours (Rule 9: use exact names → enables name normalization); today's date + pre-computed 7-day table for relative date resolution (Rules 1–2).
- **Null-on-ambiguity** (Rule 3): bare "7" with no AM/PM → `null`; v1 omits this rule and guesses.
- **asking_for hint** (Rule 11, Wk9–11 slide 28): if the state shows `[Bot just asked for: X]`, short answers are classified as the value for slot X, not `off_topic`. An earlier v2 (before Rule 11) misclassified a topic answer as `off_topic` in rehearsal; v2 was corrected iteratively (Wk4 slide 48, prompt versioning).

Four few-shot examples (Wk3 slides 21–31) cover Arabic multi-slot, English with topic, correction, and confirm.

### 4.3 Comparison Results

**Run date:** 2026-12-01. Model: `gemini-3.5-flash-lite`.  
**Pass criterion (same for v1 and v2):** extracted instructor name must exactly match `instructors.json`; time must be `null` for ambiguous input (no AM/PM). Applied post-hoc to saved raw outputs — no new API calls. Full outputs in `evaluation/prompt_comparison.md`.

| Input | Description | v1 | v2 |
|---|---|---|---|
| C1 | Arabic — all slots in one message | **FAIL** | PASS |
| C2 | English — instructor + date + time | **FAIL** | PASS |
| C3 | Short answer after asking for topic (3 runs) | 3/3 PASS | 3/3 PASS |
| C4 | Correction — change time to 10:30 | PASS | PASS |
| C5 | Ambiguous time — "الساعة 7" | **FAIL** | PASS |
| C6 | Relative day — "الأحد الجاي" | PASS | PASS |

**Overall: v1 3/6, v2 6/6.**

**C1/C2 — Instructor name normalization.** v1 returned `"د.سارة"` and `"Dr. Khalid"` — the user's shorthand forms — which fail `validate_slot("instructor")` in the app (exact match required). v2 returned `"Dr. Sara (sample)"` and `"Dr. Khalid (sample)"` due to Rule 9 (use names exactly as listed).

**C5 — Ambiguous time.** v1 guessed `19:00` for `"الساعة 7"` (no AM/PM). v2 returned `null` per Rule 3. Note: in T4 turn 3 of the official test run, v2 also guessed (`07:00`) — Rule 3 is not 100% reliable (LLM non-determinism).

**C3/C4/C6 — No measurable difference.** Both versions passed; v2's Rule 11 provides a safety net for C3 that is not captured in a single run.

---

## 5. Testing

### 5.1 Test Plan Summary

Five tests cover the main scenarios:

| ID | Name | Focus |
|---|---|---|
| T1 | Normal multi-turn EN | Full flow, one slot per message, English |
| T2 | Single message Arabic | All slots in one Arabic message + confirm |
| T3 | Booked slot + correction | Conflict detection, correction after summary |
| T4 | Ambiguous / incomplete | No instructor name, ambiguous time (no AM/PM) |
| T5 | Invalid / unsupported | Unknown instructor, past date, outside hours, off-topic, cancel |

### 5.2 Official Test Results

**Run date:** 2026-12-01 (first complete run on the fixed code).  
`state["_today"]="2026-11-25"` pinned for deterministic date validation.  
**Model:** `gemini-3.8-flash` (primary — 503 then 429); `gemini-3.5-flash-lite` (fallback, used for all 23 checks).  
**Result: 21 PASS / 2 FAIL out of 23 checks** (see Appendix A for the full per-check table)

| ID | Test Name | Checks | Result | Key Observation |
|---|---|---|---|---|
| T1 | Normal multi-turn EN | 7 | 6P / **1F** | Full flow passes; turn 5 check fails due to test criterion error (see §5.2 Discussion). Booking ID MWD-20261207-0001 saved. |
| T2 | Single message Arabic | 3 | PASS | All slots extracted from one Arabic message; AR reply confirmed; booking ID MWD-20261129-0001. |
| T3 | Booked slot + correction | 4 | PASS | Conflict detected; nearest free times suggested; name correction applied without restart. |
| T4 | Ambiguous / incomplete | 4 | 3P / **1F** | "الدكتور" → instructor=null ✓; "الساعة 7" → model returned 07:00 instead of null (LLM non-determinism, see §5.2 Discussion). |
| T5 | Invalid / unsupported (5 sub-cases) | 5 | PASS | Unknown instructor, past date, outside hours, off-topic, Arabic cancel all handled gracefully. |

**Discussion of failures:**

**T1 Turn 5 (test criterion error, not an app bug):** Turn 5 (input: "Sara Mohammed") fills the last required slot, so the app correctly transitioned to `step=confirm`. The test criterion expected `step=ask` for all intermediate turns — wrong for the last one. The fix is in `tests/run_tests.py` (turn 5 now expects `step=confirm`); a re-run would show 22/23 PASS.

**T4 Turn 3 (LLM non-determinism):** `gemini-3.5-flash-lite` returned `time="07:00"` for `"الساعة 7"` (no AM/PM), ignoring Rule 3 (null-on-ambiguity). T4 turn 4 still passed (07:00 rejected by the validator). **Improvement:** Add a `clarifying_time` step in `policy.py` that asks "Did you mean 7 AM (07:00) or 7 PM (19:00)?" when the time slot is ambiguous, rather than re-asking for the next missing slot. The course notes that ambiguous times like "around 7" may need a clarifying AM/PM follow-up (Wk9–11 slide 27).

A prior run (2026-11-25) returned 18/18 PASS on a smaller 18-check script before the B7-B10 fixes; a 2026-11-30 attempt halted by HTTP 504 after 3 checks. The 2026-12-01 run is the first complete run on the fixed code.

### 5.3 Manual Browser Testing

Two Streamlit browser sessions (2026-11-25) confirmed visual rendering, RTL layout, and sidebar state.

**Session A (Arabic):** Attempting Dr. Sara on Monday returned an Arabic office-hours error; correcting to Sunday produced a bilingual confirmation summary with RTL layout. Booking confirmed as MWD-20261129-0001. *[Figure A — placeholder]*

**Session B (English):** Attempting Dr. Khalid at 09:00 on Monday returned an English validation error (hours start at 10:00); correcting to 10:30 completed the flow. Booking confirmed as MWD-20261207-0001. *[Figure B — placeholder]*

---

## 6. Limitations, Mitigation, and Conclusion

### 6.1 Limitations

1. **Free-tier rate limits:** The Gemini free tier applies per-minute quotas (429). The fallback chain handles this automatically, but long sessions may still require spacing between runs.
2. **LLM non-determinism:** The model occasionally breaks explicit rules (e.g., Rule 3 null-on-ambiguity was violated in T4 turn 3). v2 improvements reduce but do not eliminate this.
3. **Ambiguous time not clarified:** When the user says "الساعة 7" with no AM/PM context, the current system asks for the next missing slot rather than asking "7 AM or 7 PM?" specifically. This is a known limitation; a future `clarifying_time` step in `policy.py` would address it. The course notes that ambiguous times like "around 7" may need a clarifying AM/PM follow-up (Wk9–11 slide 27).
4. **Local deployment only:** No hosting or authentication — requires a local Python 3.11 environment.
5. **Sample instructors only:** The three instructors and their schedules are fictional; a production system would integrate with a real faculty directory.
6. **No full conversation history in prompt:** The LLM sees only the current message plus the slot state summary, not prior turns. Intentional for cost and context reasons.

### 6.2 Responsible AI

| Risk | Mitigation | Code reference |
|---|---|---|
| Saving incorrect booking data | Explicit confirmation step; `confirmed` reset on any error or correction; availability re-checked before `save_booking()`. | `policy.py:next_action` |
| Collecting unnecessary personal data | No student ID or phone number; `validate_slot("student_name")` rejects values containing digits. | `validators.py` |
| LLM producing invalid records | All LLM-returned slot values pass `validate_slot` before being stored — LLM output never trusted directly. | `state.py:apply_updates` |
| Relative-date errors | v2 injects a pre-computed 7-day date table; LLM looks up dates rather than computing them. | `prompts.py:_week_dates_table` |
| Prompt injection | `intent` validated against six allowed values; all slot values pass `validate_slot` before use. | `extractor.py:_parse_response` |

### 6.3 Conclusion

Mawid demonstrates a practical Track C task-oriented chatbot that combines LLM-based free-text understanding with deterministic Python dialogue management. The design principle — *the model understands; the code decides* — provides a testable, reliable booking flow in both Arabic and English. The main challenge was handling the Gemini free tier's rate limits and model availability, resolved through a multi-fallback LLM client. Future work would integrate with a real faculty calendar system and add authentication.

---

## 7. Team Contributions

> **TO CONFIRM BY THE TEAM: the roles below reflect the agreed assignment plan. Each member should confirm that the description accurately reflects her actual contribution before submission.**

| Member | Role | Key Files |
|---|---|---|
| **Retaj (Member 1)** — Team Lead | LLM Integration & Prompt Engineering | `llm_client.py`, `prompts.py`, `extractor.py` |
| **Lina (Member 2)** | Dialogue Core | `state.py`, `validators.py`, `bookings.py`, `policy.py`, `data/instructors.json` |
| **Raghad (Member 3)** | Interface, Integration & Documentation | `app.py`, `README.md`, `requirements.txt`, `.env.example`, architecture diagram, demo script |
| **Taleen (Member 4)** | Testing, Responsible AI & Report Lead | `tests/test_plan.md`, `tests/run_tests.py`, `evaluation/`, report assembly |

All members contributed to the design discussions and the final presentation.

---

## 8. References

1. Google AI. (2026). *Gemini API documentation*. Google AI for Developers. https://ai.google.dev/api
2. Streamlit Inc. (2026). *Streamlit documentation*. https://docs.streamlit.io
3. CS4509 Lecture Slides, Weeks 1–11. Umm Al-Qura University, Jamoum University College. 2026.
4. Weizenbaum, J. (1966). ELIZA — A computer program for the study of natural language communication between man and machine. *Communications of the ACM*, 9(1), 36–45.

**AI Tools Disclosure:** This project used Claude Code (Anthropic) as a coding assistant for implementation, debugging, and test-script generation. All generated code was reviewed, tested against real Gemini API calls, and validated by the team before inclusion. The LLM API calls recorded in the evaluation section were executed live against the real Gemini API; no outputs were simulated.

---

## Appendix A — Full T1–T5 Test Results

**Run date:** 2026-12-01 (official run on fixed code). Model: `gemini-3.5-flash-lite` (see §5.2). Full CSV in `evaluation/test_results.csv`.

| ID | Check | Input (summary) | Expected | Actual | Pass |
|---|---|---|---|---|---|
| T1 | Turn 1 | "I want to book with Dr. Khalid" | step=ask | step=ask | PASS |
| T1 | Turn 2 | "Monday December 7" | step=ask | step=ask | PASS |
| T1 | Turn 3 | "10:30" | step=ask | step=ask | PASS |
| T1 | Turn 4 | "I need help with my final project" | step=ask | step=ask | PASS |
| T1 | Turn 5 | "Sara Mohammed" | step=ask *(criterion used in official run — wrong for this turn; see §5.2)* | step=confirm | **FAIL** |
| T1 | Final step | "Yes" | step=booked, booking_id | step=booked, ID=MWD-20261207-0001 | PASS |
| T1 | Slots | All turns | instructor=Dr. Khalid (sample), date=2026-12-07, time=10:30 | Dr. Khalid (sample), 2026-12-07, 10:30 | PASS |
| T2 | Arabic all-slots step | "أبغى أحجز مع د.سارة…" | step=confirm, all slots filled | step=confirm, Dr. Sara, 2026-11-29, 09:00 | PASS |
| T2 | Arabic reply language | Same message | language=AR | language=AR | PASS |
| T2 | Arabic confirm | "نعم" | step=booked, booking_id | step=booked, ID=MWD-20261129-0001 | PASS |
| T3 | Booked slot → suggest | Long booking message | step=suggest, nearest times listed | step=suggest, nearest: 09:30, 10:30 | PASS |
| T3 | Pick free time | "10:30" | step=confirm, time=10:30 | step=confirm, time=10:30 | PASS |
| T3 | Name correction | "Actually change my name…" | step=confirm, new name, time unchanged | step=confirm, Lina Al-Nasser, time=10:30 | PASS |
| T3 | Final confirm | "Yes confirm" | step=booked, booking_id | step=booked, ID=MWD-20261213-0002 | PASS |
| T4 | No instructor name | "أبغى أحجز مع الدكتور" | instructor=null, step=ask | instructor=None, step=ask | PASS |
| T4 | Instructor resolved | "د. سارة" | instructor=Dr. Sara (sample), step=ask | instructor=Dr. Sara (sample), step=ask | PASS |
| T4 | Ambiguous time | "الساعة 7" | time=null (no AM/PM) | time=07:00 (model guessed) | **FAIL** *(LLM non-determinism — see §5.2)* |
| T4 | Time outside hours | "الساعة 7 الصباح يوم الأحد" | step=reask (07:00 outside 09:00–12:00) | step=reask, AR error message | PASS |
| T5a | Unknown instructor | "Book with Dr. Mohammed" | instructor=null, step=ask or reask | instructor=None, step=ask | PASS |
| T5b | Past date | "Book Dr. Khalid on Dec 1 2020…" | step=reask (past date) | step=reask, error: past date | PASS |
| T5c | Outside office hours | "10:00 on Dr. Sara Tuesday" | step=reask (outside 13:00–15:00) | step=reask, error: outside hours | PASS |
| T5d | Off-topic | "What is the weather today?" | intent=off_topic, step=redirect | intent=off_topic, step=redirect | PASS |
| T5e | Arabic cancel | "إلغاء" | intent=cancel, step=cancelled, AR reply | intent=cancel, step=cancelled, lang=AR | PASS |

---

## Appendix B — Full Prompt Text

### B.1 Prompt v1 (Baseline)

```
You are a booking assistant for university office-hours appointments.
Extract the user's intent and booking details from their message.
Return ONLY valid JSON — no markdown fences, no explanation:
{"intent": "provide_info|correction|confirm|reject|cancel|off_topic",
 "updates": {"instructor": null, "date": null, "time": null,
             "topic": null, "student_name": null, "course_code": null}}

Today is {today}.
Convert dates to YYYY-MM-DD and times to HH:MM (24-hour).
Use null for any field not mentioned in the message.
```

*Note: `{today}` is replaced at runtime with the current date.*

---

### B.2 Prompt v2 (Improved)

The v2 prompt is generated by `src/prompts.py:_v2()` at runtime. The structure below shows the static sections; `{...}` placeholders are filled by the code.

```
## ROLE
You are an intent and slot extractor for Mawid, the office-hours booking
chatbot at Umm Al-Qura University. You handle both Arabic and English messages.

## TASK
Analyze the student's message and return a structured JSON object containing:
1. Their intent (what they are trying to do).
2. Any booking slot values they provided or changed.

## CONTEXT
Today's date: {today} ({weekday name})
Tomorrow: {tomorrow}

Coming week dates (use these for relative day references):
- Monday: {date}
- Tuesday: {date}
  ... (7 days, computed by _week_dates_table)

Available instructors and office hours:
- Dr. Sara (sample) (Computer Science): Sunday 09:00–12:00; Tuesday 13:00–15:00
- Dr. Khalid (sample) (Information Systems): Monday 10:00–12:00; Wednesday 09:00–11:00
- Dr. Lama (sample) (Software Engineering): Sunday 14:00–16:00; Thursday 10:00–12:00

Currently filled booking slots:
  {slot state summary — filled slots only, plus [Bot just asked for: X] if applicable}

## OUTPUT FORMAT
Return ONLY valid JSON — no markdown fences, no preamble, no explanation:
{
  "intent": "provide_info | correction | confirm | reject | cancel | off_topic",
  "updates": {
    "instructor": "exact name from list or null",
    "date":       "YYYY-MM-DD or null",
    "time":       "HH:MM (24-hour) or null",
    "topic":      "string or null",
    "student_name": "string or null",
    "course_code":  "string or null"
  }
}

## RULES
1. RELATIVE DATES  — Convert to YYYY-MM-DD using today ({today}).
   "بكرة / tomorrow" → {tomorrow}.  "الأحد الجاي / next Sunday" → {next_sunday}.
   "الاثنين الجاي / next Monday" → {next_monday}.
2. RELATIVE TIMES  — "العاشرة" → 10:00.  "العاشرة ونص / 10:30" → 10:30.
   "2 ونص (afternoon context)" → 14:30.
3. AMBIGUITY       — If a time has no AM/PM context (e.g. bare "7"), return null for time.
4. CORRECTIONS     — Intent = "correction". Include ONLY the changed field(s); set all others null.
5. CONFIRMATION    — "نعم / yes / أكد / confirm" → intent = "confirm", all updates null.
6. REJECTION       — "لا / no" after a booking summary → intent = "reject", all updates null.
7. CANCEL          — User explicitly abandons the booking → intent = "cancel", all updates null.
8. OFF-TOPIC       — Unrelated to booking office hours → intent = "off_topic", all updates null.
9. INSTRUCTOR NAMES — Only use names exactly as listed above. Unrecognised names → null.
10. OPTIONAL FIELD  — course_code is optional; extract only if the user explicitly mentions it.
11. SHORT ANSWER    — If the state shows "[Bot just asked for: X]", the user's reply is very
    likely a value for slot X. Treat a plain sentence or phrase as the value for that slot with
    intent "provide_info" unless it is clearly about something unrelated to booking (e.g. weather,
    restaurants). Do NOT classify a plain topic sentence as off_topic when asking_for = "topic".

## EXAMPLES
Input: "أبغى أحجز مع د.سارة يوم الأحد الجاي الساعة 10"
Output: {"intent":"provide_info","updates":{"instructor":"Dr. Sara (sample)",
         "date":"{next_sunday}","time":"10:00","topic":null,
         "student_name":null,"course_code":null}}

Input: "I want to book with Dr. Khalid on Monday at 10:30 about my project"
Output: {"intent":"provide_info","updates":{"instructor":"Dr. Khalid (sample)",
         "date":"{next_monday}","time":"10:30","topic":"my project",
         "student_name":null,"course_code":null}}

Input: "غير الوقت إلى 10:30"
Output: {"intent":"correction","updates":{"instructor":null,"date":null,
         "time":"10:30","topic":null,"student_name":null,"course_code":null}}

Input: "نعم"
Output: {"intent":"confirm","updates":{"instructor":null,"date":null,
         "time":null,"topic":null,"student_name":null,"course_code":null}}
```

*The full runtime-generated prompt (with real dates filled in) is printed to the terminal when `run_prompt_comparison.py` is executed.*

---

## Appendix C — Component Responsibility Table

| File | Layer | Responsibility |
|---|---|---|
| `app.py` | UI | Streamlit interface: header, step indicator, chat window, quick-reply buttons, sidebar state panel, office-hours box, cancel confirmation, technical-info expander |
| `theme.py` | UI | Visual identity: CSS (ink/amber palette, Readex Pro font, bubble colors, amber confirm button), HTML helpers for header, stepper, state panel, office-hours box |
| `llm_client.py` | LLM | Sends prompts to Gemini; enforces 30 s timeout; retries on 503 (3×); falls back primary → gemini-3.5-flash-lite → gemini-3.1-flash-lite on 429/404 |
| `prompts.py` | LLM | Builds v1 and v2 system prompts; injects today's date, 7-day week table, instructor list, slot state summary, and `asking_for` hint |
| `extractor.py` | LLM | Calls `llm_client`, strips JSON fences, parses extractor schema, retries once on invalid JSON, validates intent against allowed list |
| `state.py` | Dialogue | Holds the slot dict; calls `validate_slot` for each update; cross-validates date/time when instructor changes; normalises date to YYYY-MM-DD and time to HH:MM |
| `validators.py` | Dialogue | Per-slot validation rules: instructor exact match, future date, office-hour day, :00/:30 time within hours, topic/name length, no digits in name, optional course code format |
| `policy.py` | Dialogue | Determines next dialogue step (ask, reask, suggest, confirm, booked, cancelled, redirect); resets `confirmed` on errors/corrections; re-checks availability before saving |
| `bookings.py` | Dialogue | Reads/writes `data/bookings.json`; `check_availability` returns True/False + nearest free :00/:30 slots; `save_booking` generates booking ID and appends record |
| `messages.py` | Dialogue | All user-facing strings with AR and EN versions; reply builder selects by detected language |


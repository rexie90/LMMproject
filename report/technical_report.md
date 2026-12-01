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

University students at Umm Al-Qura University frequently need to book office-hours appointments with faculty members. The current process involves manually looking up each instructor's schedule, checking availability by phone or email, and confirming a time — a process that is time-consuming, error-prone, and entirely in free-form Arabic or English communication.

### 1.2 Target Users

Undergraduate and graduate students at UQU who wish to book office-hours appointments with faculty members. The system also targets faculty indirectly, by reducing the scheduling burden on instructors.

### 1.3 Objective

Build a conversational chatbot — **Mawid** — that guides a student through a multi-turn dialogue to collect all required booking details, validates them against real office-hour schedules, checks availability, and produces a confirmed structured booking record.

### 1.4 Why an LLM?

Three capabilities of the booking task require a language model:

1. **Free-text understanding:** Students express booking requests in natural language across both Arabic and English (e.g., "أبغى أحجز مع الدكتورة سارة", "I need to see Dr. Khalid about my project").
2. **Relative date resolution:** Students use relative expressions ("الأحد الجاي", "next Monday", "بكرة") that must be mapped to calendar dates. The LLM resolves these using today's date injected into the prompt.
3. **Multi-language in one model:** A single Gemini model handles Arabic and English input in the same conversation without language switching.

A rule-based system would require a separate NLP pipeline for each language plus a date parser, making maintenance complex and coverage incomplete.

### 1.5 Track C Requirements

Mawid is built for **Track C (Task-Oriented Chatbot)**. The required capabilities are: a full booking flow, at least three required fields collected across turns, state shown in a side panel, missing information and corrections handled without restarting, and a structured result (confirmation summary + JSON booking record with ID).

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

| File | Responsibility |
|---|---|
| `app.py` | Streamlit UI: chat window, RTL/LTR rendering, sidebar slot panel, session state |
| `llm_client.py` | Gemini API wrapper: 30 s timeout, 3 retries on 503, 10-min block + fallback on 429 |
| `prompts.py` | System prompt templates: v1 (baseline) and v2 (improved with role, context, few-shot) |
| `extractor.py` | Calls LLM, strips JSON fences, parses and validates the extractor schema |
| `state.py` | Slot state dict, `apply_updates` with cross-validation of dependent slots |
| `validators.py` | Per-slot rules: instructor exists, date is future and on correct day, time is on :00/:30 and within office hours, topic/name length, course code format |
| `policy.py` | `next_action`: decides ask / reask / suggest / confirm / booked / cancelled / redirect |
| `bookings.py` | `check_availability`: reads office hours + existing bookings; `save_booking`: writes to `bookings_runtime.json` |
| `messages.py` | All user-facing strings in AR and EN (ask_slot, validation_error, confirmation_summary, booking_confirmed, etc.) |

### 2.3 Key Design Decision

**The model understands; the code decides** (Wk9–11, slide 31). The LLM's only job is to extract *intent* and *slot values* from free text. All validation, availability checking, state management, and next-step logic are deterministic Python. This design:

- Makes the core logic testable without any LLM call (59 unit tests in `test_phase2a.py` cover the full dialogue core).
- Prevents the LLM from making invalid bookings or inventing availability.
- Keeps booking decisions deterministic and testable: validation rules and availability checks are Python code, independent of any LLM call.

---

## 3. Implementation

### 3.1 Dialogue Flow

Mawid follows the task-oriented dialogue model described in Wk9–11 slides 24–32:

1. **Greeting** — bilingual welcome asking for the instructor's name.
2. **Slot collection** — the bot asks for the next missing required slot (Wk9–11 slide 28: missing slots).
3. **Validation** — each user message is passed to `extract()`, the LLM returns intent + updates, `apply_updates` validates and cross-validates (Wk9–11 slide 27: slot validation).
4. **Availability check** — when all required slots are filled, `check_availability` is called.
5. **Confirmation** — a summary is shown; the user confirms or corrects (Wk9–11 slide 30).
6. **Correction** — if the user rejects, they specify what to change; only that field is re-validated and re-checked (Wk9–11 slide 29: corrections without restart).
7. **Booking** — `save_booking` writes the record and returns a unique ID.

### 3.2 Extractor JSON Contract

The LLM always returns exactly this schema (Wk4, slides 37–39: JSON schema):

```json
{
  "intent": "provide_info | correction | confirm | reject | cancel | off_topic",
  "updates": {
    "instructor": "exact name or null",
    "date":       "YYYY-MM-DD or null",
    "time":       "HH:MM or null",
    "topic":      "string or null",
    "student_name": "string or null",
    "course_code":  "string or null"
  }
}
```

`null` means "not mentioned in this message — do not change the existing value." Ambiguous values (e.g., a bare "7" with no AM/PM context) are expected to be returned as `null`; the code then asks a clarifying question. This behaviour is enforced by Rule 3 in the v2 prompt (see Appendix B); v1 does not have this rule and may guess a value.

### 3.3 Slot Validation

`validators.validate_slot()` enforces (Wk4, slide 40–41):

- **instructor:** must exactly match a name in `instructors.json`.
- **date:** must be a future date (YYYY-MM-DD), on one of the instructor's office-hour days.
- **time:** must be HH:MM, on the hour or half-hour (:00/:30), within the instructor's office-hour window on the given date.
- **topic:** 5–200 characters.
- **student_name:** 2–60 characters, no digits.
- **course_code:** optional; if provided, must match the pattern `[A-Za-z]{2,4}\d{3,4}`.

Cross-validation in `apply_updates` (Wk9–11 slide 27): if the instructor changes, the existing date is re-validated (the new instructor may not have office hours on that day); if the date changes, the existing time is re-validated.

### 3.4 LLM Client and Reliability

`llm_client.call_llm()` implements:

- **30-second timeout** per request (`HttpOptions(timeout=30000)` — milliseconds in the google-genai SDK).
- **503/transport errors:** up to 3 attempts with 1 s / 2 s back-off.
- **429 rate limit:** no retry on primary; immediately blocks primary for 10 minutes and falls back to `GEMINI_FALLBACK_MODEL` (gemini-3.5-flash-lite), then `GEMINI_FALLBACK_MODEL_2` (gemini-3.1-flash-lite).
- **404 (model unavailable):** logged and falls back. `gemini-2.5-flash` returns 404 for new API keys; this is handled transparently.

### 3.5 Bilingual Support

Language is detected on each turn: Arabic Unicode letters present → AR, else EN (Wk2: Arabic tokens and multilingual handling). The detected language is stored in `state["language"]` and passed to all message functions in `messages.py`, which return the correct version. The Streamlit UI renders AR replies in an RTL HTML div with dates and times wrapped in `<span dir="ltr">` to prevent character reversal; EN replies use standard markdown.

### 3.6 Privacy and Responsible AI

- **No student ID or phone number** is collected — only name and course code (optional).
- **Confirmation before saving:** the bot shows a full summary and waits for explicit "yes" before writing to `bookings.json`. The confirmation flag is reset whenever errors occur or the user makes a correction, so a re-confirmation is always required after any change. Availability is re-checked immediately before `save_booking()` is called.
- **Input validation at the boundary:** all user-supplied values are validated before being stored or used in availability checks.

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

v2 applies structured prompt engineering techniques from the course (Wk4 slides 18, 21–23, 25–30):

| Technique | Implementation |
|---|---|
| **Role + Task + Format** (Wk4 slide 18) | `## ROLE`, `## TASK`, `## OUTPUT FORMAT` sections |
| **Context / constraints** | Instructor list with office hours; today's date and next-day shortcuts |
| **Delimiters** (Wk4 slide 21–23) | `##` section headers separate role, task, context, format, rules, examples |
| **Structured output** (Wk4 slide 25–30) | Explicit JSON schema with field-level descriptions |
| **Few-shot examples** (Wk3 slides 21–31) | Four examples: Arabic multi-slot, English with topic, correction, confirm |
| **Null-on-ambiguity rule** | Rule 3: bare "7" with no AM/PM context → null for time |
| **Correction rule** | Rule 4: intent = "correction"; only changed fields in updates |
| **asking_for hint** (Wk9–11 slide 28) | Rule 11: if `[Bot just asked for: X]` is in state, treat short plain answers as slot X value, not off_topic |
| **Instructor names** | Rule 9: use exact names from the list; unrecognised names → null |
| **Relative date resolution** | Rule 1–2: today's date injected; "بكرة/tomorrow" and "الأحد الجاي/next Sunday" pre-computed |

The `asking_for` state field (Rule 11) was added during iterative development of v2. An earlier version of v2 (before Rule 11) classified "I need help with my final project" as `off_topic` in a rehearsal run, because the prompt contained no indication that the bot had just requested the topic. v2 was improved by adding the state hint and Rule 11; v1 was kept unchanged as the baseline. This illustrates that v2 was developed through prompt versioning (Wk4 slide 48), not in a single step.

### 4.3 Comparison Results

**Run date:** 2026-12-01. Model: `gemini-3.5-flash-lite` (primary 503 → 429).  
**Pass criteria:** v1 is tested on what it *can* extract (instructor not null, correct time); v2 on what it *should* extract (exact instructor name from the list, all slots, null on ambiguity). C5 uses the same criterion for both. Full raw outputs in `evaluation/prompt_comparison.md`.

| Input | Description | v1 | v2 |
|---|---|---|---|
| C1 | Arabic — all slots in one message | 1/1 PASS† | 1/1 PASS |
| C2 | English — instructor + date + time | 1/1 PASS† | 1/1 PASS |
| C3 | Short answer after bot asked for topic | 3/3 PASS | 3/3 PASS |
| C4 | Correction — change time to 10:30 | 1/1 PASS | 1/1 PASS |
| C5 | Ambiguous time — bare "الساعة 7" | 1/1 **FAIL** | 1/1 PASS |
| C6 | Relative day — "الأحد الجاي" | 1/1 PASS | 1/1 PASS |

*† v1 C1/C2 passes the loose criterion (instructor not null, time matches) but returns shorthand names that would fail the app's validator in production (see below).*

**Key observations:**

**C1/C2 — Instructor name normalization (practical failure in production).** v1 returned `instructor="د.سارة"` (C1) and `"Dr. Khalid"` (C2) — the user's shorthand forms. These pass the loose comparison criterion (not null) but would fail `validate_slot("instructor", ...)` in the app, since an exact match to `instructors.json` is required. v2 returned `"Dr. Sara (sample)"` and `"Dr. Khalid (sample)"` because the instructor list is in the prompt and Rule 9 instructs: *use names exactly as listed*.

**C5 — Ambiguous time (clearest v2 advantage).** v1 returned `time="19:00"` for `"الساعة 7"` (bare 7, no AM/PM context), making a PM guess. v2 returned `time=null` per Rule 3 (null-on-ambiguity), which is the correct behaviour: the code then asks the user to clarify. Note that in T4 turn 3 of the official test run, v2 returned `07:00` for the same input — this shows Rule 3 is not perfectly reliable and varies run to run (LLM non-determinism).

**C3/C4/C6 — No measurable difference.** Both versions handled these cases correctly. C3 (short-answer classification) passed 3/3 for both; without Rule 11, an earlier v2 version failed this scenario, so v2's Rule 11 provides a safety net even when not needed here.

**Overall:** v2 outperforms v1 in two ways: (1) exact instructor name normalization (critical for the validator) and (2) null-on-ambiguity for time (reduces incorrect guesses). The comparison was run on `gemini-3.5-flash-lite` due to primary model unavailability; results may differ on `gemini-3.8-flash`.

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

**T1 Turn 5 (test criterion error, not an app bug):** The updated test script records all five intermediate T1 turns. Turns 1–4 expect `step=ask`; turn 5 (input: "Sara Mohammed") was recorded with the same criterion, but all five required slots were now filled, so the app correctly transitioned to `step=confirm`. The app behaved correctly; the test criterion was wrong for this turn. The fix is applied to `tests/run_tests.py` (turn 5 now expects `step=confirm`). A re-run with the corrected script would show 22/23 PASS.

**T4 Turn 3 (LLM non-determinism):** `gemini-3.5-flash-lite` returned `time="07:00"` for `"الساعة 7"` (7 o'clock, no AM/PM context), ignoring Rule 3 of the v2 prompt (null-on-ambiguity). This is LLM non-determinism — the rule was present but not followed on this call. T4 turn 4 still passed (07:00 was correctly rejected by the validator as outside Dr. Sara's Sunday hours). **Improvement:** When `time=null` due to ambiguity (not simply missing), `policy.next_action` should ask a targeted clarifying question: "Did you mean 7 AM (07:00) or 7 PM (19:00)?" rather than re-asking for the next missing slot. This would also reduce LLM pressure to guess, since the user confirms the AM/PM directly.

**Run history:**

| Run | Date | Code state | Checks | Result |
|---|---|---|---|---|
| Run 1 (history) | 2026-11-25 | Before B7-B10 fixes | 18 | 18/18 PASS |
| Run 2 (incomplete) | 2026-11-30 | After fixes | Partial | 3 PASS, rest HTTP 504 |
| **Run 3 (official)** | **2026-12-01** | **After all fixes** | **23** | **21/23 PASS** |

### 5.3 Manual Browser Testing

In addition to the scripted tests, two manual sessions were run in the Streamlit browser UI on 2026-11-25 to verify the visual rendering, RTL layout, and sidebar state display.

**Session A — Arabic, office-hours error then success (booking MWD-20261129-0001):**  
The user asked to book Dr. Sara on Monday ("الدكتورة سارة يوم الاثنين"). The bot responded in Arabic with an office-hours error (Dr. Sara has no office hours on Monday). The user corrected to Sunday with a full message including all five required fields; the bot showed a bilingual confirmation summary with RTL layout and correct slot values in the sidebar. After the user confirmed ("نعم"), the booking was saved as MWD-20261129-0001 and the JSON record appeared in the chat.

> *[Figure A — placeholder: screenshot of Arabic confirmation summary with RTL layout]*

**Session B — English, time correction then confirm (booking MWD-20261207-0001):**  
The user asked to book Dr. Khalid on Monday December 7 at 09:00. The bot replied with a validation error (Dr. Khalid's Monday hours start at 10:00; 09:00 is outside the window). The user corrected to 10:30; the bot asked for the remaining slots (topic, name) over two more turns, then showed the confirmation summary. After confirming, the booking was saved as MWD-20261207-0001.

> *[Figure B — placeholder: screenshot of English slot validation error message]*

Both sessions confirmed correct bilingual rendering, RTL/LTR switching, slot state display in the sidebar, and graceful validation error handling.

---

## 6. Limitations, Mitigation, and Conclusion

### 6.1 Limitations

1. **Free-tier rate limits:** The Gemini free tier applies per-minute quotas (429). Long test sessions may exhaust the quota; the app falls back automatically but a full run may still require spacing.
2. **LLM non-determinism:** The model occasionally returns unexpected intent labels or null for a clearly stated slot. v2 prompt improvements (few-shot, explicit rules) reduce this but do not eliminate it.
3. **Local deployment only:** No hosting or authentication — requires a local Python environment.
4. **Sample instructors:** The three instructors and their schedules are fictional. A production system would integrate with a real faculty directory.
5. **No conversation history in prompt:** The LLM sees only the current message plus the current slot state summary — not the full conversation history. This is intentional (cost and context) but means the bot cannot reference what was said two turns ago.

### 6.2 Responsible AI

| Risk | Implemented Mitigation |
|---|---|
| **Saving incorrect booking data** | Explicit confirmation step before `save_booking()` is called. `state["confirmed"]` is reset to `False` on any error or correction, requiring a fresh confirmation after every change. Availability is re-checked in the confirm branch immediately before saving (`policy.py:next_action`). |
| **Collecting unnecessary personal data** | Input validation rejects student IDs and phone numbers; only name (required) and course code (optional) are stored (`validators.py:validate_slot` for `student_name` — no digits allowed, 2–60 chars). |
| **LLM producing invalid booking records** | All slot values are re-validated by `validators.validate_slot` before being saved — the LLM output is never trusted directly (`state.py:apply_updates`). |
| **LLM resolving relative dates incorrectly** | v2 injects a pre-computed 7-day date table into the prompt, removing date arithmetic from the LLM. The LLM looks up the date from the table rather than computing it (`prompts.py:_week_dates_table`). |
| **Prompt injection via user message** | Extractor output is validated before use: `intent` must be one of six allowed values; slot values must pass `validate_slot`. An injected fake instructor name fails the exact-match check; a fake date is rejected if past or on a wrong day (`extractor.py:_parse_response`, `state.py:apply_updates`). |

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
| T1 | Turn 5 | "Sara Mohammed" | step=confirm (all slots) | step=confirm | **FAIL** *(test criterion listed ask — see §5.2)* |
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

"""
Mawid T1–T5 test runner.
Runs all five tests against real Gemini and writes evaluation/test_results.csv.

Each test drives the dialogue by calling extract() + apply_updates() + next_action()
directly — the same path the UI uses, but without Streamlit.

Run from the project root with the venv activated:
    python tests/run_tests.py
"""
from __future__ import annotations

import csv
import os
import re
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv(dotenv_path=".env")

import shutil
from pathlib import Path

from datetime import date as _date_cls

import src.llm_client as _llm_mod
from src.extractor import extract
from src.policy import next_action, turn_language
from src.state import apply_updates, new_state
import src.bookings as _bk

TODAY = "2026-11-25"
RUN_DATE = str(_date_cls.today())
CSV_PATH = "evaluation/test_results.csv"
os.makedirs("evaluation", exist_ok=True)

# ── bookings file isolation ───────────────────────────────────────────────────
# Redirect src.bookings to a temporary copy so save_booking() does not write
# to the real data/bookings.json. The real file is restored in the finally block.

_SAMPLE_BOOKINGS = Path("data/bookings.json")    # committed sample; always has the pre-booked slot
_TMP_BOOKINGS    = Path("data/bookings_test_tmp.json")
_REAL_BOOKINGS   = _bk._BOOKINGS_FILE            # capture original (= bookings_runtime.json)


def _setup_tmp_bookings() -> None:
    shutil.copy(_SAMPLE_BOOKINGS, _TMP_BOOKINGS)  # start from sample, not runtime
    _bk._BOOKINGS_FILE = _TMP_BOOKINGS


def _teardown_tmp_bookings() -> None:
    _bk._BOOKINGS_FILE = _REAL_BOOKINGS           # restore to runtime file
    _TMP_BOOKINGS.unlink(missing_ok=True)


# ── helpers ───────────────────────────────────────────────────────────────────

def turn(state: dict, message: str) -> tuple[dict, dict, list[str], dict]:
    """
    Run one dialogue turn.
    - A8: uses turn_language for stable language detection.
    - A2: applies no updates on off_topic/cancel.
    - Sets state["_today"] = TODAY so validators use the fixed test date.
    Returns (updated_state, extraction, errors, action).
    Raises LLMError or ExtractionError on failure.
    """
    lang = turn_language(message, state)
    state["language"] = lang
    state["_today"] = TODAY          # pin today for validators
    extraction = extract(message, state, TODAY, prompt_version="v2")
    updates = extraction["updates"]
    # A2: off_topic / cancel must never carry values
    if extraction["intent"] in ("off_topic", "cancel"):
        updates = {}
    new_st, errors = apply_updates(state, updates)
    new_st["_today"] = TODAY         # carry forward in updated state
    action = next_action(new_st, extraction["intent"], errors)
    new_st["step"] = action["step"]  # keep step in state
    return new_st, extraction, errors, action


def print_turn(n: int | str, msg: str, action: dict, extraction: dict) -> None:
    print(f"  Turn {n}: {msg!r}")
    print(f"    intent={extraction['intent']}  step={action['step']}")
    upd = {k: v for k, v in extraction['updates'].items() if v is not None}
    if upd:
        print(f"    updates={upd}")
    print(f"    reply={action['reply'][:80]!r}")


# ── CSV writer ────────────────────────────────────────────────────────────────

FIELDNAMES = ["id", "name", "turn", "input", "expected", "actual", "pass", "reason",
              "run_date", "model_used"]
rows: list[dict] = []


def record(
    test_id: str,
    name: str,
    turn_n: int | str,
    user_input: str,
    expected: str,
    actual: str,
    passed: bool,
    reason: str,
) -> None:
    rows.append({
        "id":        test_id,
        "name":      name,
        "turn":      turn_n,
        "input":     user_input,
        "expected":  expected,
        "actual":    actual,
        "pass":      "PASS" if passed else "FAIL",
        "reason":    reason,
        "run_date":  RUN_DATE,
        "model_used": _llm_mod.last_model_used or "",
    })
    status = "PASS" if passed else "FAIL"
    print(f"    [{status}] {expected[:70]}")


def save_csv() -> None:
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nResults written to {CSV_PATH}")


# ── T1: Normal multi-turn, English ───────────────────────────────────────────

def test_t1() -> None:
    print("\n── T1: Normal multi-turn (English) ──")
    s = new_state()
    messages = [
        "I want to book with Dr. Khalid",
        "Monday December 7",
        "10:30",
        "I need help with my final project",
        "Sara Mohammed",
        "Yes",
    ]
    for i, msg in enumerate(messages, 1):
        s, ex, errs, act = turn(s, msg)
        print_turn(i, msg, act, ex)
        # Record each intermediate turn (all turns except the final "Yes")
        if i < len(messages):
            # Turns 1-4 should be step=ask; turn 5 (name → all slots filled) → step=confirm
            _t1_slot_labels = ["instructor", "date", "time", "topic", "student_name"]
            if i < len(messages) - 1:
                expected_step_str = "ask"
                passed_step = act["step"] == "ask"
                _next_slot = _t1_slot_labels[i] if i < len(_t1_slot_labels) else "—"
                reason = f"{_t1_slot_labels[i-1].capitalize()} stored; next missing slot = {_next_slot}"
            else:
                expected_step_str = "confirm (all slots filled)"
                passed_step = act["step"] == "confirm"
                reason = "All 5 required slots filled -> summary shown"
            record("T1", "Normal multi-turn EN", i, msg,
                   f"step={expected_step_str}",
                   f"step={act['step']}, errors={errs}",
                   passed_step, reason)
        time.sleep(1)  # space out Gemini calls

    record("T1", "Normal multi-turn EN", "final",
           "Yes",
           "step=booked, booking_id in reply",
           f"step={act['step']}, reply={act['reply'][:60]}",
           act["step"] == "booked" and s.get("booking_id") is not None,
           "booking_id present" if s.get("booking_id") else "booking_id missing")

    _t1_slots_ok = (
        s.get("instructor") == "Dr. Khalid (sample)"
        and s.get("date") == "2026-12-07"
        and s.get("time") == "10:30"
        and s.get("topic") is not None
        and s.get("student_name") == "Sara Mohammed"
    )
    record("T1", "Normal multi-turn EN", "slots",
           "(all turns)",
           "instructor=Dr. Khalid (sample), date=2026-12-07, time=10:30, topic filled, student_name=Sara Mohammed",
           f"instructor={s.get('instructor')}, date={s.get('date')}, time={s.get('time')}, "
           f"topic={s.get('topic')!r}, student_name={s.get('student_name')}",
           _t1_slots_ok,
           "All 5 required slots match expected values" if _t1_slots_ok
           else f"Mismatch: instr={s.get('instructor')}, date={s.get('date')}, "
                f"time={s.get('time')}, topic={s.get('topic')!r}, name={s.get('student_name')}")


# ── T2: Single message all fields, Arabic ────────────────────────────────────

def test_t2() -> None:
    print("\n── T2: Single message all fields (Arabic) ──")
    s = new_state()
    msg1 = "أبغى أحجز مع د.سارة يوم الأحد القادم الساعة 9 الموضوع مشروع التخرج واسمي ريم الشمري"
    s, ex, errs, act = turn(s, msg1)
    print_turn(1, msg1, act, ex)
    time.sleep(1)

    _slots_ok = (
        act["step"] == "confirm"
        and s.get("instructor") == "Dr. Sara (sample)"
        and s.get("date") == "2026-11-29"
        and s.get("time") == "09:00"
        and s.get("topic") is not None
        and s.get("student_name") == "ريم الشمري"
    )
    record("T2", "Single message Arabic", 1,
           msg1,
           "step=confirm, instructor=Dr. Sara (sample), date=2026-11-29, time=09:00, topic filled, student_name=ريم الشمري",
           f"step={act['step']}, instr={s.get('instructor')}, date={s.get('date')}, "
           f"time={s.get('time')}, topic={s.get('topic')!r}, name={s.get('student_name')}",
           _slots_ok,
           "All 5 slots extracted from one Arabic message" if _slots_ok else
           f"slot mismatch or wrong step: instr={s.get('instructor')}, date={s.get('date')}, "
           f"time={s.get('time')}, topic={s.get('topic')!r}, name={s.get('student_name')}")

    _reply_has_arabic = bool(re.search(r"[؀-ۿ]", act["reply"]))
    _lang_ok = s.get("language") == "AR" and _reply_has_arabic
    record("T2", "Single message Arabic", 1,
           msg1,
           "reply language = AR, reply text contains Arabic letters",
           f"language={s.get('language')}, arabic_in_reply={_reply_has_arabic}",
           _lang_ok,
           "Language=AR and Arabic letters in reply" if _lang_ok else
           f"language={s.get('language')}, arabic_in_reply={_reply_has_arabic}")

    if act["step"] == "confirm":
        s, ex, errs, act = turn(s, "نعم")
        print_turn(2, "نعم", act, ex)
        time.sleep(1)
        _booked = act["step"] == "booked" and s.get("booking_id") is not None
        record("T2", "Single message Arabic", 2,
               "نعم",
               "step=booked, booking_id in reply",
               f"step={act['step']}, booking_id={s.get('booking_id')}",
               _booked,
               "Booking saved with ID" if _booked else "booking_id missing or wrong step")


# ── T3: Challenging — booked slot + correction after summary ─────────────────

def test_t3() -> None:
    print("\n── T3: Booked slot + correction after summary (English) ──")
    s = new_state()

    # Turn 1 — the pre-booked slot
    msg1 = "Book Dr. Sara on Sunday December 13 at 10:00, topic is exam review, my name is Lina Nasser"
    s, ex, errs, act = turn(s, msg1)
    print_turn(1, msg1, act, ex)
    time.sleep(1)

    _nearest_t3 = act.get("nearest", [])
    _t3t1_nearest = _nearest_t3 == ["09:30", "10:30"]
    _t3t1 = act["step"] == "suggest" and _t3t1_nearest
    record("T3", "Booked slot", 1,
           msg1,
           "step=suggest, nearest=['09:30', '10:30']",
           f"step={act['step']}, nearest={_nearest_t3}",
           _t3t1,
           "Conflict detected; nearest=['09:30', '10:30']" if _t3t1 else
           f"step={act['step']}, nearest={_nearest_t3}")

    # Turn 2 — pick an alternative time
    msg2 = "10:30"
    s, ex, errs, act = turn(s, msg2)
    print_turn(2, msg2, act, ex)
    time.sleep(1)

    _t3t2 = act["step"] == "confirm" and s.get("time") == "10:30"
    record("T3", "Correction - pick free time", 2,
           msg2,
           "step=confirm, time=10:30",
           f"step={act['step']}, time={s.get('time')}",
           _t3t2,
           "Free slot confirmed with correct time" if _t3t2 else
           f"step={act['step']}, time={s.get('time')}")

    # Turn 3 — correction after summary
    msg3 = "Actually change my name to Lina Al-Nasser"
    s, ex, errs, act = turn(s, msg3)
    print_turn(3, msg3, act, ex)
    time.sleep(1)

    _name_ok = "Al-Nasser" in (s.get("student_name") or "")
    _t3t3 = act["step"] == "confirm" and _name_ok and s.get("time") == "10:30"
    record("T3", "Name correction after summary", 3,
           msg3,
           "step=confirm, student_name=Lina Al-Nasser, instructor/date/time unchanged",
           f"step={act['step']}, name={s.get('student_name')}, time={s.get('time')}",
           _t3t3,
           "Name updated, other slots unchanged" if _t3t3 else
           f"name={s.get('student_name')}, time={s.get('time')}, step={act['step']}")

    # Turn 4 — final confirm
    if act["step"] == "confirm":
        msg4 = "Yes confirm"
        s, ex, errs, act = turn(s, msg4)
        print_turn(4, msg4, act, ex)
        time.sleep(1)
        _t3t4 = act["step"] == "booked" and s.get("booking_id") is not None
        record("T3", "Final confirm", 4,
               msg4,
               "step=booked, booking_id present",
               f"step={act['step']}, booking_id={s.get('booking_id')}",
               _t3t4,
               "Booking saved with ID" if _t3t4 else "booking_id missing")


# ── T4: Ambiguous / incomplete, Arabic ───────────────────────────────────────

def test_t4() -> None:
    print("\n── T4: Ambiguous / incomplete (Arabic) ──")
    s = new_state()

    # Turn 1 — no instructor name
    msg1 = "أبغى أحجز مع الدكتور"
    s, ex, errs, act = turn(s, msg1)
    print_turn(1, msg1, act, ex)
    time.sleep(1)

    _t4t1 = ex["updates"].get("instructor") is None and act["step"] == "ask"
    record("T4", "Ambiguous - no instructor name", 1,
           msg1,
           "instructor=null, step=ask (asking which instructor)",
           f"instructor={ex['updates'].get('instructor')}, step={act['step']}",
           _t4t1,
           "No instructor extracted; bot asks for clarification" if _t4t1 else
           f"instructor={ex['updates'].get('instructor')}, step={act['step']}")

    # Turn 2 — give instructor
    msg2 = "د. سارة"
    s, ex, errs, act = turn(s, msg2)
    print_turn(2, msg2, act, ex)
    time.sleep(1)

    _t4t2 = s.get("instructor") == "Dr. Sara (sample)" and act["step"] == "ask"
    record("T4", "Instructor resolved", 2,
           msg2,
           "instructor=Dr. Sara (sample), step=ask (asking for date)",
           f"instructor={s.get('instructor')}, step={act['step']}",
           _t4t2,
           "Instructor resolved to exact name; asking for date" if _t4t2 else
           f"instructor={s.get('instructor')}, step={act['step']}")

    # Turn 3 — ambiguous time (no AM/PM)
    msg3 = "الساعة 7"
    s, ex, errs, act = turn(s, msg3)
    print_turn(3, msg3, act, ex)
    time.sleep(1)

    _t4t3 = ex["updates"].get("time") is None and act["step"] == "ask"
    record("T4", "Ambiguous time (no AM/PM)", 3,
           msg3,
           "time=null (ambiguous), step=ask",
           f"time={ex['updates'].get('time')}, step={act['step']}",
           _t4t3,
           "Ambiguous time correctly returned as null, step=ask" if _t4t3 else
           f"time was {ex['updates'].get('time')}, step={act['step']}")

    # Turn 4 — explicit 7 AM → outside Dr. Sara's hours
    msg4 = "الساعة 7 الصباح يوم الأحد"
    s, ex, errs, act = turn(s, msg4)
    print_turn(4, msg4, act, ex)
    time.sleep(1)

    _t4t4 = act["step"] == "reask"
    record("T4", "Time outside office hours", 4,
           msg4,
           "step=reask (07:00 outside Dr. Sara's 09:00-12:00 hours)",
           f"step={act['step']}, errors={errs[:1]}",
           _t4t4,
           "07:00 correctly rejected as outside office hours" if _t4t4 else
           f"Expected reask, got step={act['step']}")


# ── T5: Invalid / unsupported inputs ─────────────────────────────────────────

def test_t5() -> None:
    print("\n── T5: Invalid / unsupported inputs ──")

    # T5a — unknown instructor: G7 N11 makes extractor return as-typed name;
    # validator rejects it and returns step=reask with error mentioning the name.
    _t5a_msg = "Book with Dr. Mohammed"
    s = new_state(); s["language"] = "EN"
    s, ex, errs, act = turn(s, _t5a_msg)
    print_turn("5a", _t5a_msg, act, ex)
    _t5a_ok = act["step"] == "reask" and any("Mohammed" in e or "Dr. Mohammed" in e for e in errs)
    record("T5a", "Unknown instructor", 1,
           _t5a_msg,
           "step=reask, error mentions unknown instructor",
           f"step={act['step']}, errors={errs[:1]}",
           _t5a_ok,
           "Unknown instructor rejected with reask and error message" if _t5a_ok else
           f"step={act['step']}, errors={errs[:1]}")
    time.sleep(1)

    # T5b — past date
    s = new_state(); s["language"] = "EN"
    s["instructor"] = "Dr. Khalid (sample)"
    _t5b_msg = "Book Dr. Khalid on December 1 2020 at 10:00"
    s, ex, errs, act = turn(s, _t5b_msg)
    print_turn("5b", "Past date 2020-12-01", act, ex)
    _t5b = act["step"] == "reask"
    record("T5b", "Past date", 1,
           "[pre-set: instructor=Dr. Khalid (sample)] " + _t5b_msg,
           "step=reask (date 2020-12-01 is in the past)",
           f"step={act['step']}, errors={errs[:1]}",
           _t5b,
           "Past date rejected with reask" if _t5b else f"Expected reask, got step={act['step']}")
    time.sleep(1)

    # T5c — outside office hours (Tuesday 10:00, Dr. Sara's Tue hours are 13:00-15:00)
    _t5c_msg = "10:00 Tuesday"
    s = new_state(); s["language"] = "EN"
    s["instructor"] = "Dr. Sara (sample)"
    s["date"] = "2026-12-01"   # Tuesday (use directly — no validator on pre-set state)
    s, ex, errs, act = turn(s, _t5c_msg)
    print_turn("5c", _t5c_msg, act, ex)
    _t5c = act["step"] == "reask"
    record("T5c", "Outside office hours", 1,
           "[pre-set: instructor=Dr. Sara (sample), date=2026-12-01] " + _t5c_msg,
           "step=reask (10:00 outside Dr. Sara Tue 13:00-15:00)",
           f"step={act['step']}, errors={errs[:1]}",
           _t5c,
           "Time outside hours rejected with reask" if _t5c else f"Expected reask, got step={act['step']}")
    time.sleep(1)

    # T5d — off-topic
    s = new_state(); s["language"] = "EN"
    s, ex, errs, act = turn(s, "What is the weather today?")
    print_turn("5d", "Off-topic: weather", act, ex)
    _t5d = ex["intent"] == "off_topic" and act["step"] == "redirect"
    record("T5d", "Off-topic message", 1,
           "What is the weather today?",
           "intent=off_topic, step=redirect",
           f"intent={ex['intent']}, step={act['step']}",
           _t5d,
           "Off-topic correctly redirected" if _t5d else
           f"intent={ex['intent']}, step={act['step']}")
    time.sleep(1)

    # T5e — Arabic cancel
    s = new_state(); s["language"] = "AR"
    s, ex, errs, act = turn(s, "إلغاء")
    print_turn("5e", "Arabic cancel: إلغاء", act, ex)
    _t5e_arabic = bool(re.search(r"[؀-ۿ]", act["reply"]))
    _t5e = ex["intent"] == "cancel" and act["step"] == "cancelled" and _t5e_arabic
    record("T5e", "Arabic cancel", 1,
           "إلغاء",
           "intent=cancel, step=cancelled, reply in Arabic",
           f"intent={ex['intent']}, step={act['step']}, lang={s.get('language')}, arabic_in_reply={_t5e_arabic}",
           _t5e,
           "Cancel intent recognised; booking cancelled in Arabic" if _t5e else
           f"intent={ex['intent']}, step={act['step']}, arabic_in_reply={_t5e_arabic}")


# ── main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    total_start = time.monotonic()
    print("=== Mawid T1-T5 Test Run ===")
    print(f"Today (fixed): {TODAY}  |  Run date: {RUN_DATE}  |  CSV: {CSV_PATH}\n")

    _setup_tmp_bookings()
    try:
        for test_fn in [test_t1, test_t2, test_t3, test_t4, test_t5]:
            try:
                test_fn()
            except Exception as e:
                # A24: catch any exception, record ERROR row, continue
                print(f"  [ERROR] {test_fn.__name__}: {type(e).__name__}: {e}")
                rows.append({
                    "id": test_fn.__name__, "name": "ERROR", "turn": "?",
                    "input": "", "expected": "", "actual": str(e)[:200],
                    "pass": "ERROR", "reason": type(e).__name__,
                    "run_date": RUN_DATE, "model_used": _llm_mod.last_model_used or "",
                })
    finally:
        # A24: always write the CSV, even on exception
        save_csv()
        _teardown_tmp_bookings()

    passed = sum(1 for r in rows if r["pass"] == "PASS")
    failed = sum(1 for r in rows if r["pass"] in ("FAIL", "ERROR"))
    print(f"\n=== Summary: {passed} PASS / {failed} FAIL/ERROR out of {len(rows)} checks ===")
    print(f"Total elapsed: {time.monotonic() - total_start:.1f} s")

    # Verify data/bookings.json was not modified by the test run
    result = subprocess.run(
        ["git", "status", "--porcelain", "data/bookings.json"],
        capture_output=True, text=True
    )
    if result.stdout.strip():
        print(f"\n[WARNING] data/bookings.json was modified! git says: {result.stdout.strip()}")
    else:
        print("\n[OK] data/bookings.json is unchanged.")

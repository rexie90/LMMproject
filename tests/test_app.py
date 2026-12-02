"""
Streamlit UI smoke test using AppTest.
Verifies the app starts without exceptions and renders the bilingual greeting.

Run from the project root:
    python tests/test_app.py
"""
import atexit
import shutil
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(dotenv_path=".env")

import src.bookings as _bk_mod

# A17: redirect bookings I/O to a temp file for the whole test run
_TMP_BK_APP = Path(tempfile.mktemp(suffix="_test_app.json"))
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
shutil.copy(_PROJECT_ROOT / "data" / "bookings.json", _TMP_BK_APP)
_bk_mod._BOOKINGS_FILE = _TMP_BK_APP


@atexit.register
def _cleanup_app_tmp():
    _TMP_BK_APP.unlink(missing_ok=True)


from streamlit.testing.v1 import AppTest

PASS = "PASS"
FAIL = "FAIL"
results: list[tuple[str, str]] = []


def check(label: str, condition: bool) -> None:
    status = PASS if condition else FAIL
    results.append((label, status))
    print(f"  [{status}] {label}")


print("\n=== App Smoke Test ===\n")

_app_path = str(Path(__file__).resolve().parent.parent / "src" / "app.py")
at = AppTest.from_file(_app_path, default_timeout=30)
at.run(timeout=30)

check("App starts without exception", not at.exception)
if at.exception:
    print(f"    Exception: {at.exception}")

# Session state should have the initial assistant message
messages = None
try:
    messages = at.session_state["messages"]
except (KeyError, TypeError, AttributeError):
    pass

check("Session state has messages list", messages is not None and len(messages) > 0)

if messages:
    first = messages[0]
    check("First message role is assistant", first.get("role") == "assistant")
    content = first.get("content", "")
    check("Greeting contains English text ('Hello')", "Hello" in content)
    check("Greeting contains Arabic text ('هلا')", "هلا" in content)

# Header: rendered HTML contains the app name (render_header uses st.markdown unsafe_allow_html)
all_md_text = " ".join(getattr(elem, "value", str(elem)) for elem in at.markdown)
check("Header contains app name 'Mawidak'", "Mawidak" in all_md_text)

# 3 short instructor buttons on start screen (len < 25 filters out example messages)
all_btn_labels = [b.label for b in at.button]
dr_buttons = [lbl for lbl in all_btn_labels if "Dr." in lbl and len(lbl) < 25]
check("3 instructor buttons on start screen", len(dr_buttons) >= 3)

# 3 example buttons (longer labels)
example_buttons = [lbl for lbl in all_btn_labels if len(lbl) >= 25]
check("3 example buttons on start screen", len(example_buttons) >= 3)

# ── A17: bookings file isolation in AppTest ───────────────────────────────────
print("\n--- A17: bookings isolation in AppTest ---")
check("A17: _bk_mod._BOOKINGS_FILE is temp (not runtime) in AppTest",
      _bk_mod._BOOKINGS_FILE != _bk_mod._RUNTIME_FILE)

# ── A1: Edit button handled in Python (no LLM call) ──────────────────────────
print("\n--- A1: Edit button ---")
import src.state as _st_mod

_fake_user_msg = {"role": "user", "content": "Book Dr. Sara next Sunday at 9", "lang": "EN"}

at_edit = AppTest.from_file(_app_path, default_timeout=30)
at_edit.run(timeout=30)
if not at_edit.exception:
    _confirm_state = _st_mod.new_state()
    _confirm_state.update({
        "instructor": "Dr. Sara (sample)",
        "date": "2026-12-06", "time": "09:00",
        "topic": "Project feedback", "student_name": "Sara Ali",
        "confirmed": True, "step": "confirm", "language": "EN",
        "_today": "2026-11-25",
    })
    # Must inject a user message so the start screen is hidden
    _init_msgs = at_edit.session_state.get("messages", [])
    at_edit.session_state["messages"] = _init_msgs + [_fake_user_msg]
    at_edit.session_state["booking_state"] = _confirm_state
    at_edit.run(timeout=30)
    _edit_btns = [b for b in at_edit.button if b.label in ("Edit", "تعديل")]
    if _edit_btns:
        _edit_btns[0].click()
        at_edit.run(timeout=30)
        _msgs_edit = at_edit.session_state.get("messages", [])
        _last_bot = next((m for m in reversed(_msgs_edit) if m["role"] == "assistant"), None)
        _edit_ok = (
            _last_bot is not None
            and ("change" in _last_bot.get("content", "").lower()
                 or "تغيير" in _last_bot.get("content", ""))
        )
        check("A1: Edit button reply asks what to change", _edit_ok)
        _bs_after = at_edit.session_state.get("booking_state", {})
        check("A1: Edit button → step=ask", _bs_after.get("step") == "ask")
        check("A1: Edit button → confirmed=False", _bs_after.get("confirmed") is False)
    else:
        check("A1: Edit button found on confirm screen", False)
        print(f"    Buttons found: {[b.label for b in at_edit.button]}")
else:
    check("A1: AppTest for Edit starts without exception", False)
    print(f"    Exception: {at_edit.exception}")

# ── N5: Another day button handled in Python ──────────────────────────────────
print("\n--- N5: Another day button ---")
at_n5 = AppTest.from_file(_app_path, default_timeout=30)
at_n5.run(timeout=30)
if not at_n5.exception:
    _suggest_state = _st_mod.new_state()
    _suggest_state.update({
        "instructor": "Dr. Sara (sample)",
        "date": "2026-12-13", "time": None,
        "topic": "Exam review", "student_name": "Sara Ali",
        "confirmed": False, "step": "suggest", "language": "EN",
        "_today": "2026-11-25",
    })
    _init_msgs_n5 = at_n5.session_state.get("messages", [])
    at_n5.session_state["messages"] = _init_msgs_n5 + [_fake_user_msg]
    at_n5.session_state["booking_state"] = _suggest_state
    at_n5.session_state["suggested_times"] = ["10:30", "11:00"]
    at_n5.run(timeout=30)
    _anyday_btns = [b for b in at_n5.button if b.label in ("Another day", "يوم آخر")]
    if _anyday_btns:
        _anyday_btns[0].click()
        at_n5.run(timeout=30)
        _bs_n5 = at_n5.session_state.get("booking_state", {})
        check("N5: Another day → step=ask", _bs_n5.get("step") == "ask")
        check("N5: Another day → date=None", _bs_n5.get("date") is None)
        check("N5: Another day → time=None", _bs_n5.get("time") is None)
        check("N5: Another day → asking_for=date", _bs_n5.get("asking_for") == "date")
        _sug_times = at_n5.session_state.get("suggested_times", [])
        check("N5: Another day → suggested_times cleared", _sug_times == [])
    else:
        check("N5: Another day button found on suggest screen", False)
        print(f"    Buttons found: {[b.label for b in at_n5.button]}")
else:
    check("N5: AppTest for Another day starts without exception", False)
    print(f"    Exception: {at_n5.exception}")

# ── F-02: Full conversation with fake extractor ──────────────────────────────
# Scenario: instructor+date+time(booked)+topic → ask name → name → suggest
# (09:30, 10:30) → pending_input=10:30 → confirm → name correction → Confirm Booking → booked
print("\n--- F02: Full conversation with fake extractor ---")
import json as _json_f02
import src.extractor as _ext_f02
import src.bookings as _bk_f02
import src.state as _st_f02

# Ensure sample_merged_for does not block the temp file merge
_bk_f02._sample_merged_for = ""

_saved_llm_f02 = _ext_f02.call_llm

# 5 fake LLM responses in order:
#  1. turn1 message: instructor+date+time(booked)+topic; student_name=null
#  2. turn2 "Sara Ali": student_name provided; triggers conflict (10:00 booked on 2026-12-13)
#  3. pending_input "10:30" (time button click): provide_info, time=10:30
#  4. turn4 name correction: correction, student_name=Sara Mohammed
#  5. pending_input "yes" (Confirm Booking): confirm intent
_f02_responses = iter([
    _json_f02.dumps({"intent": "provide_info", "updates": {
        "instructor": "Dr. Sara (sample)", "date": "2026-12-13", "time": "10:00",
        "topic": "exam review", "student_name": None, "course_code": None,
    }}),
    _json_f02.dumps({"intent": "provide_info", "updates": {
        "instructor": None, "date": None, "time": None, "topic": None,
        "student_name": "Sara Ali", "course_code": None,
    }}),
    _json_f02.dumps({"intent": "provide_info", "updates": {
        "instructor": None, "date": None, "time": "10:30", "topic": None,
        "student_name": None, "course_code": None,
    }}),
    _json_f02.dumps({"intent": "correction", "updates": {
        "instructor": None, "date": None, "time": None, "topic": None,
        "student_name": "Sara Mohammed", "course_code": None,
    }}),
    _json_f02.dumps({"intent": "confirm", "updates": {
        "instructor": None, "date": None, "time": None, "topic": None,
        "student_name": None, "course_code": None,
    }}),
])

try:
    _ext_f02.call_llm = lambda *a, **k: next(_f02_responses)

    at_f02 = AppTest.from_file(_app_path, default_timeout=30)
    at_f02.run(timeout=30)
    check("F02: app starts without exception for conversation test", not at_f02.exception)
    if at_f02.exception:
        print(f"    Exception: {at_f02.exception}")

    # Turn 1: provide instructor, date=2026-12-13, time=10:00 (pre-booked), topic
    at_f02.session_state["pending_input"] = (
        "Book Dr. Sara on December 13 at 10, topic is exam review"
    )
    at_f02.run(timeout=30)
    _bs1 = at_f02.session_state.get("booking_state", {})
    check("F02-turn1: step=ask (student_name missing)", _bs1.get("step") == "ask")
    check("F02-turn1: asking_for=student_name", _bs1.get("asking_for") == "student_name")
    check("F02-turn1: instructor set", _bs1.get("instructor") == "Dr. Sara (sample)")
    check("F02-turn1: topic set", bool(_bs1.get("topic")))
    _msgs1 = at_f02.session_state.get("messages", [])
    _last_bot1 = next((m for m in reversed(_msgs1) if m["role"] == "assistant"), None)
    _reply1 = (_last_bot1 or {}).get("content", "")
    check("F02-turn1: reply asks for name",
          "name" in _reply1.lower() or "اسم" in _reply1)
    _btn_labels1 = [b.label for b in at_f02.button]
    check("F02-turn1: no Confirm Booking button",
          "Confirm Booking" not in _btn_labels1 and "تأكيد الحجز" not in _btn_labels1)

    # Turn 2: provide name Sara Ali → all slots filled → 10:00 booked → suggest
    at_f02.session_state["pending_input"] = "Sara Ali"
    at_f02.run(timeout=30)
    _bs2 = at_f02.session_state.get("booking_state", {})
    check("F02-turn2: step=suggest (10:00 booked on 2026-12-13)", _bs2.get("step") == "suggest")
    check("F02-turn2: time cleared after conflict", _bs2.get("time") is None)
    _sug2 = at_f02.session_state.get("suggested_times", [])
    check("F02-turn2: nearest=[09:30, 10:30]", set(_sug2) == {"09:30", "10:30"})
    _btn_labels2 = [b.label for b in at_f02.button]
    check("F02-turn2: time suggestion buttons visible",
          "09:30" in _btn_labels2 and "10:30" in _btn_labels2)
    _last_bot2 = next((m for m in reversed(at_f02.session_state.get("messages", []))
                       if m["role"] == "assistant"), None)
    _reply2 = (_last_bot2 or {}).get("content", "")
    check("F02-turn2: reply mentions booked/unavailable",
          "booked" in _reply2.lower() or "unavailable" in _reply2.lower())

    # Simulate clicking "10:30" button (sets pending_input="10:30" and reruns)
    at_f02.session_state["pending_input"] = "10:30"
    at_f02.run(timeout=30)
    _bs3 = at_f02.session_state.get("booking_state", {})
    check("F02-10:30 click: step=confirm", _bs3.get("step") == "confirm")
    check("F02-10:30 click: time=10:30", _bs3.get("time") == "10:30")
    check("F02-10:30 click: instructor unchanged", _bs3.get("instructor") == "Dr. Sara (sample)")
    _btn_labels3 = [b.label for b in at_f02.button]
    check("F02-10:30 click: Confirm Booking button visible",
          "Confirm Booking" in _btn_labels3 or "تأكيد الحجز" in _btn_labels3)
    check("F02-10:30 click: Edit button visible",
          "Edit" in _btn_labels3 or "تعديل" in _btn_labels3)

    # Turn 4: name correction
    at_f02.session_state["pending_input"] = "Actually my name is Sara Mohammed"
    at_f02.run(timeout=30)
    _bs4 = at_f02.session_state.get("booking_state", {})
    check("F02-correction: step=confirm", _bs4.get("step") == "confirm")
    check("F02-correction: student_name=Sara Mohammed",
          _bs4.get("student_name") == "Sara Mohammed")
    check("F02-correction: time still 10:30 (unchanged)", _bs4.get("time") == "10:30")
    check("F02-correction: instructor unchanged",
          _bs4.get("instructor") == "Dr. Sara (sample)")
    _btn_labels4 = [b.label for b in at_f02.button]
    check("F02-correction: Confirm Booking still visible",
          "Confirm Booking" in _btn_labels4 or "تأكيد الحجز" in _btn_labels4)

    # Turn 5: Confirm Booking (pending_input="yes")
    at_f02.session_state["pending_input"] = "yes"
    at_f02.run(timeout=30)
    _bs5 = at_f02.session_state.get("booking_state", {})
    check("F02-confirm: step=booked", _bs5.get("step") == "booked")
    _bid = _bs5.get("booking_id")
    check("F02-confirm: booking_id present", bool(_bid))

    # Check saved record in temp bookings file
    if _bid:
        _saved_bks = _json_f02.loads(_TMP_BK_APP.read_text(encoding="utf-8"))
        _new_recs = [r for r in _saved_bks
                     if r.get("date") == "2026-12-13"
                     and r.get("time") == "10:30"
                     and r.get("student_name") == "Sara Mohammed"]
        check("F02-confirm: saved record has correct date/time/name", len(_new_recs) == 1)
        if _new_recs:
            _r = _new_recs[0]
            check("F02-confirm: saved record instructor=Dr. Sara (sample)",
                  _r.get("instructor") == "Dr. Sara (sample)")
            check("F02-confirm: saved record topic=exam review",
                  _r.get("topic") == "exam review")

finally:
    _ext_f02.call_llm = _saved_llm_f02

# ── F-02: off_topic with stray time must leave time unchanged ─────────────────
print("\n--- F02: off_topic stray time → time unchanged ---")
_saved_llm_ot = _ext_f02.call_llm
_ext_f02.call_llm = lambda *a, **k: _json_f02.dumps({
    "intent": "off_topic",
    "updates": {
        "instructor": None, "date": None, "time": "11:00", "topic": None,
        "student_name": None, "course_code": None,
    },
})
try:
    at_ot = AppTest.from_file(_app_path, default_timeout=30)
    at_ot.run(timeout=30)
    # Inject pre-filled state with time=10:30 and a user message so the start screen hides
    _ot_state = _st_f02.new_state()
    _ot_state.update({
        "instructor": "Dr. Sara (sample)", "date": "2026-12-13",
        "time": "10:30", "topic": "exam review", "student_name": "Sara Ali",
        "language": "EN", "step": "confirm", "confirmed": True,
    })
    at_ot.session_state["booking_state"] = _ot_state
    at_ot.session_state["messages"] = at_ot.session_state.get("messages", []) + [
        {"role": "user", "content": "Sara Ali", "lang": "EN"},
    ]
    at_ot.session_state["pending_input"] = "What is the weather today?"
    at_ot.run(timeout=30)
    _bs_ot = at_ot.session_state.get("booking_state", {})
    check("F02-ot: off_topic stray time=11:00 not applied; time stays 10:30",
          _bs_ot.get("time") == "10:30")
    check("F02-ot: off_topic → step=redirect", _bs_ot.get("step") == "redirect")
finally:
    _ext_f02.call_llm = _saved_llm_ot

# Summary
print("\n=== Summary ===")
passed = sum(1 for _, r in results if r == PASS)
failed = sum(1 for _, r in results if r == FAIL)
print(f"  {passed} passed, {failed} failed out of {len(results)} checks\n")
if failed:
    print("FAILED checks:")
    for label, r in results:
        if r == FAIL:
            print(f"  - {label}")
    sys.exit(1)

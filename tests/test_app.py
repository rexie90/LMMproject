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
import src.messages as _msgs_mod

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

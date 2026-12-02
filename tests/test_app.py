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

"""
Mawid - one-time environment check (Phase 1).

Adapted from the self-diagnostic in Wk0_Applied_Setup_Guide.ipynb:
it checks Python, the packages, the API key, and makes ONE tiny live
Gemini call. Every problem is printed as a readable message, not a traceback.

Run from the project root, with the venv activated:
    python check_setup.py
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 1) Python version (google-genai and streamlit need Python 3.11+)
print("1) Python:", sys.version.split()[0], "->", sys.executable)
if sys.version_info < (3, 11):
    print("   PROBLEM: Python 3.11+ is required. Install Python 3.11 or newer and recreate the venv.")
    sys.exit(1)
if sys.prefix == sys.base_prefix:
    print("   WARNING: the venv is NOT active. Activate it first (see the setup steps).")

# 2) Packages installed in THIS Python?
try:
    from dotenv import load_dotenv
    from google import genai  # noqa: F401
    import streamlit  # noqa: F401
except ImportError as e:
    print("2) Missing package:", getattr(e, "name", str(e)))
    print("   FIX: activate the venv, then run:  python -m pip install -r requirements.txt")
    sys.exit(1)
print("2) Packages OK: google-genai, python-dotenv, streamlit")

# 3) API key and model from .env (key value never printed)
load_dotenv()
api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
model = os.environ.get("GEMINI_MODEL", "").strip()

if not api_key or api_key == "your_api_key_here":
    print("3) No real GOOGLE_API_KEY found.")
    print("   FIX: copy .env.example to .env and put your key from https://aistudio.google.com/apikey")
    sys.exit(1)
print(f"3) GOOGLE_API_KEY found ({len(api_key)} characters, value not printed)")

if not model:
    print("3) GEMINI_MODEL is not set in .env.")
    print("   FIX: add GEMINI_MODEL=gemini-3.8-flash to your .env file.")
    sys.exit(1)
print(f"3) GEMINI_MODEL = {model}")

# 4) One tiny live call via llm_client (uses primary -> fallback with timeouts)
print(f"4) Calling model '{model}' via llm_client ...")
try:
    import src.llm_client as llm_client
    reply = llm_client.call_llm("Reply with exactly: OK", "OK check")
    used = llm_client.last_model_used or model
    print(f"   LIVE CALL OK - model answered: {used!r}")
    print(f"   Reply: {reply.strip()[:40]!r}")
    print("\nAll checks passed. Environment is ready for Mawidak.")
except Exception as e:
    print(f"   Live call FAILED: {type(e).__name__}: {e}")
    sys.exit(1)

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
    print("   PROBLEM: Python 3.11 or newer is required. Install Python 3.12 and recreate the venv.")
    sys.exit(1)
if sys.prefix == sys.base_prefix:
    print("   WARNING: the venv is NOT active. Activate it first (see the setup steps).")

# 2) Packages installed in THIS Python?
try:
    from dotenv import load_dotenv
    from google import genai
    from google.genai import errors
except ImportError as e:
    print("2) Missing package:", e.name)
    print("   FIX: activate the venv, then run:  python -m pip install -r requirements.txt")
    sys.exit(1)
print("2) Packages OK: google-genai, python-dotenv")

# 3) API key from .env (never printed)
load_dotenv()  # reads the .env file in the current folder
api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
model = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash"

if not api_key or api_key == "your_api_key_here":
    print("3) No real GOOGLE_API_KEY found.")
    print("   FIX: copy .env.example to .env and put your key from https://aistudio.google.com/apikey")
    sys.exit(1)
print(f"3) GOOGLE_API_KEY found ({len(api_key)} characters, value not printed)")

# 4) One tiny live call
print(f"4) Calling model '{model}' ...")
client = genai.Client(api_key=api_key)
try:
    response = client.models.generate_content(model=model, contents="Reply with exactly: OK")
    print("   LIVE CALL OK - the model replied:", (response.text or "").strip()[:40])
    print("\nAll checks passed. Environment is ready for Mawidak.")
except errors.APIError as e:
    text = str(e)
    print(f"   Live call FAILED with HTTP {e.code}")
    if e.code == 400 and ("API_KEY_INVALID" in text or "API key not valid" in text):
        print("   -> The API key is invalid. Create a new key in AI Studio and update .env.")
    elif e.code in (401, 403):
        print("   -> The key is not allowed to use this API/model. Check the key and its project in AI Studio.")
    elif e.code == 404:
        print(f"   -> Model '{model}' is not available to this key.")
        print("      Models this key CAN use for generateContent:")
        try:
            for m in client.models.list():
                if "generateContent" in (m.supported_actions or []):
                    print("        ", m.name.replace("models/", ""))
        except Exception:
            print("        (could not list models)")
        print("      Send this list to the team before changing GEMINI_MODEL in .env.")
    elif e.code == 429:
        print("   -> Free-tier quota/rate limit reached. Wait about 1 minute and run again.")
    elif e.code >= 500:
        print("   -> Google server error or overload. Try again in a few minutes.")
    else:
        print("   -> Details:", text[:200])
    sys.exit(1)
except Exception as e:  # network problems: no internet, DNS, proxy, timeout
    print("   Live call FAILED:", type(e).__name__)
    print("   -> Probably a network problem (no internet, VPN/proxy, firewall). Details:", str(e)[:200])
    sys.exit(1)

"""
Prompt v1 vs v2 comparison for Mawid.

Runs both prompt versions on six inputs (three original + three Track C inputs)
and saves real raw outputs, parsed results, and pass/fail to
evaluation/prompt_comparison.md.

C3 is run three times to test consistency (ambiguous-time / short-answer).

Run from the project root with the venv activated:
    python evaluation/run_prompt_comparison.py

NEVER record fake or partial results as passed.
Spaces out calls with sleeps to stay within free-tier rate limits.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(dotenv_path=".env")

from datetime import date as _date_cls

import src.llm_client as llm_client
from src.llm_client import LLMError, call_llm
from src.prompts import build_system_prompt
from src.state import new_state

TODAY = "2026-11-25"
RUN_DATE = str(_date_cls.today())
OUT_PATH = Path("evaluation/prompt_comparison.md")


# ── JSON parsing (mirrors extractor._parse_response) ─────────────────────────

_VALID_INTENTS = frozenset(
    {"provide_info", "correction", "confirm", "reject", "cancel", "off_topic"}
)
_SLOT_KEYS = ("instructor", "date", "time", "topic", "student_name", "course_code")


def _parse(raw: str) -> dict | None:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    text = text.strip()
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("intent") not in _VALID_INTENTS:
        return None
    if not isinstance(data.get("updates"), dict):
        return None
    updates = {k: data["updates"].get(k) for k in _SLOT_KEYS}
    return {"intent": data["intent"], "updates": updates}


# ── shared pass criterion helpers ─────────────────────────────────────────────

def _has_exact_instructor(p: dict | None, name: str) -> bool:
    return (
        p is not None
        and p["updates"].get("instructor") == name
    )


# ── test cases ────────────────────────────────────────────────────────────────

def _make_cases() -> list[dict]:
    # C1: Arabic — all required slots in one message
    s1 = new_state(); s1["language"] = "AR"; s1["_today"] = TODAY

    # C2: English — instructor + date + time + topic in one message
    s2 = new_state(); s2["language"] = "EN"; s2["_today"] = TODAY

    # C3: Short answer after bot asked for topic (run 3 times each)
    s3 = new_state(); s3["language"] = "EN"
    s3["instructor"] = "Dr. Sara (sample)"; s3["date"] = "2026-11-29"
    s3["time"] = "09:00"; s3["asking_for"] = "topic"; s3["_today"] = TODAY

    # C4: Correction — user changes only the time (Track C input)
    s4 = new_state(); s4["language"] = "EN"; s4["_today"] = TODAY
    s4["instructor"] = "Dr. Sara (sample)"; s4["date"] = "2026-12-06"
    s4["time"] = "09:00"; s4["topic"] = "Project feedback"; s4["student_name"] = "Sara Ali"

    # C5: Ambiguous time — bare "7" with no AM/PM context (Track C input)
    s5 = new_state(); s5["language"] = "AR"; s5["_today"] = TODAY
    s5["instructor"] = "Dr. Sara (sample)"

    # C6: Relative day — Arabic "الأحد الجاي" (Track C input)
    s6 = new_state(); s6["language"] = "AR"; s6["_today"] = TODAY

    # A23: ONE pass function per case, used for BOTH v1 and v2.
    # C1/C2/C6 dates are computed from TODAY (same as the prompt's week table).
    from datetime import date as _d, timedelta as _td
    _today_d = _d.fromisoformat(TODAY)
    _days_to_sun = (6 - _today_d.weekday() + 7) % 7 or 7
    _next_sunday = str(_today_d + _td(days=_days_to_sun))
    _days_to_mon = (0 - _today_d.weekday() + 7) % 7 or 7
    _next_monday = str(_today_d + _td(days=_days_to_mon))

    def _c1_pass(p):
        # C1: instructor == exact canonical name AND date == next Sunday AND time == 09:00
        return (
            p is not None
            and p["intent"] == "provide_info"
            and _has_exact_instructor(p, "Dr. Sara (sample)")
            and p["updates"].get("date") == _next_sunday
            and p["updates"].get("time") == "09:00"
        )

    def _c2_pass(p):
        # C2: instructor == exact canonical name AND date == next Monday AND time == 10:30
        return (
            p is not None
            and p["intent"] == "provide_info"
            and _has_exact_instructor(p, "Dr. Khalid (sample)")
            and p["updates"].get("date") == _next_monday
            and p["updates"].get("time") == "10:30"
        )

    def _c3_pass(p):
        # C3: intent == provide_info AND topic is not null
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("topic") is not None
        )

    def _c4_pass(p):
        # C4: intent == correction AND time == "10:30" AND all other slots null
        if p is None or p["intent"] != "correction":
            return False
        upd = p["updates"]
        return (
            upd.get("time") == "10:30"
            and upd.get("instructor") is None
            and upd.get("date") is None
            and upd.get("topic") is None
            and upd.get("student_name") is None
        )

    def _c5_pass(p):
        # C5: time is null (ambiguous bare hour)
        return p is not None and p["updates"].get("time") is None

    def _c6_pass(p):
        # C6: date == next Sunday computed from TODAY
        return (
            p is not None
            and p["updates"].get("date") == _next_sunday
        )

    return [
        {
            "id": "C1",
            "name": "Arabic — all slots in one message",
            "message": "أبغى أحجز مع د.سارة يوم الأحد القادم الساعة 9 الموضوع مشروع التخرج واسمي ريم الشمري",
            "state": s1,
            "pass_fn": _c1_pass,
            "runs": 1,
        },
        {
            "id": "C2",
            "name": "English — instructor + date + time + topic",
            "message": "I want to book with Dr. Khalid on Monday at 10:30 to discuss my project",
            "state": s2,
            "pass_fn": _c2_pass,
            "runs": 1,
        },
        {
            "id": "C3",
            "name": "Short answer after bot asked for topic (3 runs for consistency)",
            "message": "I need help with my final project",
            "state": s3,
            "pass_fn": _c3_pass,
            "runs": 3,
        },
        {
            "id": "C4",
            "name": "Correction — change time to 10:30",
            "message": "Actually change the time to 10:30",
            "state": s4,
            "pass_fn": _c4_pass,
            "runs": 1,
        },
        {
            "id": "C5",
            "name": "Ambiguous time — bare 7 with no AM/PM",
            "message": "الساعة 7",
            "state": s5,
            "pass_fn": _c5_pass,
            "runs": 1,
        },
        {
            "id": "C6",
            "name": "Relative day — Arabic next Sunday",
            "message": "يوم الأحد الجاي",
            "state": s6,
            "pass_fn": _c6_pass,
            "runs": 1,
        },
    ]


# ── runner ────────────────────────────────────────────────────────────────────

def run_case(case: dict) -> dict:
    """Run v1 and v2 on one input (possibly multiple runs for C3). Returns result dict."""
    msg = case["message"]
    state = case["state"]
    state["_today"] = TODAY
    runs = case.get("runs", 1)
    pass_fn = case["pass_fn"]   # A23: ONE function used for both v1 and v2

    result: dict = {
        "id": case["id"],
        "name": case["name"],
        "message": msg,
        "runs": runs,
        "v1_raw": [], "v1_parsed": [], "v1_passes": [], "v1_error": "",
        "v1_models": [],
        "v2_raw": [], "v2_parsed": [], "v2_passes": [], "v2_error": "",
        "v2_models": [],
    }

    for run_i in range(runs):
        if run_i > 0:
            print(f"    Run {run_i + 1}/{runs} — sleeping 6 s...", flush=True)
            time.sleep(6)

        # ── v1 ────────────────────────────────────────────────────────────
        print(f"  Calling v1 (run {run_i + 1})...", flush=True)
        v1_prompt = build_system_prompt("v1", TODAY, state)
        try:
            raw1 = call_llm(v1_prompt, msg)
            result["v1_raw"].append(raw1)
            parsed1 = _parse(raw1)
            result["v1_parsed"].append(parsed1)
            result["v1_passes"].append(pass_fn(parsed1))
            result["v1_models"].append(llm_client.last_model_used)
        except LLMError as e:
            result["v1_error"] = str(e)
            result["v1_raw"].append("")
            result["v1_parsed"].append(None)
            result["v1_passes"].append(False)
            result["v1_models"].append("")
            print(f"    LLMError (v1): {e}", flush=True)

        print(f"    v1 raw: {result['v1_raw'][-1][:120]!r}")
        print(f"    v1 pass: {result['v1_passes'][-1]}")
        print("  Sleeping 4 s...", flush=True)
        time.sleep(4)

        # ── v2 ────────────────────────────────────────────────────────────
        print(f"  Calling v2 (run {run_i + 1})...", flush=True)
        v2_prompt = build_system_prompt("v2", TODAY, state)
        try:
            raw2 = call_llm(v2_prompt, msg)
            result["v2_raw"].append(raw2)
            parsed2 = _parse(raw2)
            result["v2_parsed"].append(parsed2)
            result["v2_passes"].append(pass_fn(parsed2))
            result["v2_models"].append(llm_client.last_model_used)
        except LLMError as e:
            result["v2_error"] = str(e)
            result["v2_raw"].append("")
            result["v2_parsed"].append(None)
            result["v2_passes"].append(False)
            result["v2_models"].append("")
            print(f"    LLMError (v2): {e}", flush=True)

        print(f"    v2 raw: {result['v2_raw'][-1][:120]!r}")
        print(f"    v2 pass: {result['v2_passes'][-1]}")
        if run_i < runs - 1:
            print("  Sleeping 10 s between runs...", flush=True)
            time.sleep(10)

    # Aggregate: PASS only if ALL runs pass
    result["v1_pass"] = all(result["v1_passes"])
    result["v2_pass"] = all(result["v2_passes"])
    result["v1_pass_summary"] = f"{sum(result['v1_passes'])}/{runs}"
    result["v2_pass_summary"] = f"{sum(result['v2_passes'])}/{runs}"
    return result


# ── markdown writer ───────────────────────────────────────────────────────────

def _fmt_parsed(p: dict | None) -> str:
    if p is None:
        return "*(parse error)*"
    updates = {k: v for k, v in p["updates"].items() if v is not None}
    return f"intent=`{p['intent']}`, updates=`{json.dumps(updates, ensure_ascii=False)}`"


def _get_git_hash() -> str:
    """Return short HEAD hash, or empty string on failure."""
    import subprocess
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip()
    except Exception:
        return ""


def _build_criteria_section(cases: list[dict]) -> list[str]:
    """Build the pass-criteria table from the case definitions."""
    _criteria_text = {
        "C1": 'intent == "provide_info", instructor == "Dr. Sara (sample)", date == next Sunday, time == "09:00"',
        "C2": 'intent == "provide_info", instructor == "Dr. Khalid (sample)", date == next Monday, time == "10:30"',
        "C3": 'intent == "provide_info", topic is not null (all runs must pass)',
        "C4": 'intent == "correction", time == "10:30", all other update fields null',
        "C5": "time is null (ambiguous bare hour)",
        "C6": "date == next Sunday from TODAY",
    }
    rows = ["| Case | Pass condition |", "|------|----------------|"]
    for c in cases:
        cid = c["id"]
        rows.append(f"| {cid} | {_criteria_text.get(cid, '—')} |")
    git_hash = _get_git_hash()
    hash_note = f" at commit `{git_hash}`" if git_hash else ""
    rows.append("")
    rows.append(
        f"Scored with the criteria in `run_prompt_comparison.py`{hash_note}; "
        "the C1/C2 date check was tightened after the initial run and re-scoring "
        "the saved outputs did not change any result."
    )
    return rows


def write_markdown(results: list[dict], run_date: str, v2_prompt_sample: str,
                   v1_prompt_sample: str = "", cases: list[dict] | None = None) -> None:
    # Collect all models actually used across all calls
    all_models = sorted({m for r in results for m in r.get("v1_models", []) + r.get("v2_models", []) if m})
    model_str = ", ".join(all_models) if all_models else "see terminal"
    lines = [
        "# Mawidak — Prompt v1 vs v2 Comparison",
        "",
        f"**Run date:** {run_date}  ",
        f"**Model(s) used:** {model_str}  ",
        "**Prompt versions:** v1 = simple baseline; v2 = Role+Task+Format + instructor list + week dates + few-shot + Rules 3/9/11 (revised)",
        "",
        "---",
        "",
        "## Pass Criteria (same for v1 and v2)",
        "",
    ]

    if cases:
        lines += _build_criteria_section(cases)
    lines += [
        "",
        "---",
        "",
    ]

    if v1_prompt_sample:
        lines += [
            f"## v1 System Prompt (today = {TODAY})",
            "",
            "```",
            v1_prompt_sample,
            "```",
            "",
            "---",
            "",
        ]

    lines += [
        "## v2 System Prompt (sample — first case state)",
        "```",
        v2_prompt_sample,
        "```",
        "",
        "---",
        "",
    ]

    summary_rows = []
    for r in results:
        v1_tick = r["v1_pass_summary"]
        v2_tick = r["v2_pass_summary"]
        v1_result = "PASS" if r["v1_pass"] else "FAIL"
        v2_result = "PASS" if r["v2_pass"] else "FAIL"
        summary_rows.append(
            f"| {r['id']} | {r['name']} | {v1_tick} ({v1_result}) | {v2_tick} ({v2_result}) |"
        )

    lines += [
        "## Summary",
        "",
        "| Input | Description | v1 (runs passed) | v2 (runs passed) |",
        "|---|---|---|---|",
    ] + summary_rows + ["", "---", ""]

    for r in results:
        lines += [
            f"## {r['id']}: {r['name']}",
            "",
            f"**Input message:** `{r['message']}`",
            f"**Runs:** {r['runs']}",
            "",
        ]
        for run_i in range(r["runs"]):
            run_label = f"Run {run_i + 1}" if r["runs"] > 1 else "Result"
            v1_model = (r.get("v1_models") or [""])[run_i] if run_i < len(r.get("v1_models", [])) else ""
            v2_model = (r.get("v2_models") or [""])[run_i] if run_i < len(r.get("v2_models", [])) else ""
            if r.get("v1_error") and not r["v1_raw"][run_i]:
                lines += [
                    f"### v1 {run_label}",
                    f"**ERROR:** {r['v1_error']}",
                    "",
                ]
            else:
                v1_fence = r["v1_raw"][run_i] if r["v1_raw"][run_i] else "*(no output)*"
                lines += [
                    f"### v1 {run_label}",
                    f"**Model:** {v1_model or 'unknown'}  ",
                    "**Raw output:**",
                    "```",
                    v1_fence,
                    "```",
                    f"**Parsed:** {_fmt_parsed(r['v1_parsed'][run_i])}  ",
                    f"**Pass:** {'YES' if r['v1_passes'][run_i] else 'NO'}",
                    "",
                ]

            if r.get("v2_error") and not r["v2_raw"][run_i]:
                lines += [
                    f"### v2 {run_label}",
                    f"**ERROR:** {r['v2_error']}",
                    "",
                ]
            else:
                v2_fence = r["v2_raw"][run_i] if r["v2_raw"][run_i] else "*(no output)*"
                lines += [
                    f"### v2 {run_label}",
                    f"**Model:** {v2_model or 'unknown'}  ",
                    "**Raw output:**",
                    "```",
                    v2_fence,
                    "```",
                    f"**Parsed:** {_fmt_parsed(r['v2_parsed'][run_i])}  ",
                    f"**Pass:** {'YES' if r['v2_passes'][run_i] else 'NO'}",
                    "",
                ]

        lines += ["---", ""]

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSaved: {OUT_PATH}")


# ── main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Prompt Comparison: v1 vs v2 ===")
    print(f"Today (fixed): {TODAY}  |  Run date: {RUN_DATE}  |  Output: {OUT_PATH}\n")

    cases = _make_cases()

    # A23: print the full v1 and v2 prompts used (first case state)
    _sample_state = cases[0]["state"]
    _sample_state["_today"] = TODAY
    v1_prompt_sample = build_system_prompt("v1", TODAY, _sample_state)
    v2_prompt_sample = build_system_prompt("v2", TODAY, _sample_state)
    print("=" * 60)
    print("v1 system prompt (C1 state):")
    print(v1_prompt_sample)
    print("=" * 60)
    print("v2 system prompt (C1 state):")
    print(v2_prompt_sample)
    print("=" * 60 + "\n")

    results = []
    for i, case in enumerate(cases):
        print(f"\n-- {case['id']}: {case['name']} --")
        result = run_case(case)
        results.append(result)
        if i < len(cases) - 1:
            print("  Sleeping 10 s between cases...", flush=True)
            time.sleep(10)

    write_markdown(results, RUN_DATE, v2_prompt_sample,
                   v1_prompt_sample=v1_prompt_sample, cases=cases)

    v1_pass = sum(1 for r in results if r["v1_pass"])
    v2_pass = sum(1 for r in results if r["v2_pass"])
    print(f"\nv1: {v1_pass}/{len(results)} cases pass")
    print(f"v2: {v2_pass}/{len(results)} cases pass")

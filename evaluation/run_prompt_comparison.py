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
import os
import re
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(dotenv_path=".env")

from src.llm_client import LLMError, call_llm
from src.prompts import build_system_prompt
from src.state import new_state

TODAY = "2026-11-25"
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

    # Shared pass functions: same criterion for v1 and v2 where both should pass,
    # different only where v2 is expected to outperform v1.
    def _c1_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("instructor") is not None
            and p["updates"].get("date") is not None
            and p["updates"].get("time") is not None
        )

    def _c1_v2_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and _has_exact_instructor(p, "Dr. Sara (sample)")
            and p["updates"].get("date") is not None
            and p["updates"].get("time") == "09:00"
            and p["updates"].get("topic") is not None
            and p["updates"].get("student_name") is not None
        )

    def _c2_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("instructor") is not None
            and p["updates"].get("time") == "10:30"
        )

    def _c2_v2_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and _has_exact_instructor(p, "Dr. Khalid (sample)")
            and p["updates"].get("time") == "10:30"
            and p["updates"].get("topic") is not None
        )

    def _c3_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("topic") is not None
        )

    def _c4_pass(p):
        return (
            p is not None
            and p["intent"] in ("correction", "provide_info")
            and p["updates"].get("time") == "10:30"
        )

    def _c5_pass(p):
        # Ambiguous time should return null for time (not 07:00 or 19:00)
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("time") is None
        )

    def _c6_pass(p):
        return (
            p is not None
            and p["intent"] == "provide_info"
            and p["updates"].get("date") is not None   # any resolved Sunday date
        )

    return [
        {
            "id": "C1",
            "name": "Arabic — all slots in one message",
            "message": "أبغى أحجز مع د.سارة يوم الأحد القادم الساعة 9 الموضوع مشروع التخرج واسمي ريم الشمري",
            "state": s1,
            "v1_pass": _c1_pass,
            "v2_pass": _c1_v2_pass,
            "runs": 1,
        },
        {
            "id": "C2",
            "name": "English — instructor + date + time + topic",
            "message": "I want to book with Dr. Khalid on Monday at 10:30 to discuss my project",
            "state": s2,
            "v1_pass": _c2_pass,
            "v2_pass": _c2_v2_pass,
            "runs": 1,
        },
        {
            "id": "C3",
            "name": "Short answer after bot asked for topic (3 runs for consistency)",
            "message": "I need help with my final project",
            "state": s3,
            "v1_pass": _c3_pass,
            "v2_pass": _c3_pass,   # same criterion — both should pass
            "runs": 3,
        },
        {
            "id": "C4",
            "name": "Correction — change time to 10:30",
            "message": "Actually change the time to 10:30",
            "state": s4,
            "v1_pass": _c4_pass,
            "v2_pass": _c4_pass,
            "runs": 1,
        },
        {
            "id": "C5",
            "name": "Ambiguous time — bare 7 with no AM/PM",
            "message": "الساعة 7",
            "state": s5,
            "v1_pass": _c5_pass,
            "v2_pass": _c5_pass,
            "runs": 1,
        },
        {
            "id": "C6",
            "name": "Relative day — Arabic next Sunday",
            "message": "يوم الأحد الجاي",
            "state": s6,
            "v1_pass": _c6_pass,
            "v2_pass": _c6_pass,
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

    result: dict = {
        "id": case["id"],
        "name": case["name"],
        "message": msg,
        "runs": runs,
        "v1_raw": [], "v1_parsed": [], "v1_passes": [], "v1_error": "",
        "v2_raw": [], "v2_parsed": [], "v2_passes": [], "v2_error": "",
    }

    for run_i in range(runs):
        if run_i > 0:
            print(f"    Run {run_i + 1}/{runs} — sleeping 6 s…", flush=True)
            time.sleep(6)

        # ── v1 ────────────────────────────────────────────────────────────
        print(f"  Calling v1 (run {run_i + 1})…", flush=True)
        v1_prompt = build_system_prompt("v1", TODAY, state)
        try:
            raw1 = call_llm(v1_prompt, msg)
            result["v1_raw"].append(raw1)
            parsed1 = _parse(raw1)
            result["v1_parsed"].append(parsed1)
            result["v1_passes"].append(case["v1_pass"](parsed1))
        except LLMError as e:
            result["v1_error"] = str(e)
            result["v1_raw"].append("")
            result["v1_parsed"].append(None)
            result["v1_passes"].append(False)
            print(f"    LLMError (v1): {e}", flush=True)

        print(f"    v1 raw: {result['v1_raw'][-1][:120]!r}")
        print(f"    v1 pass: {result['v1_passes'][-1]}")
        print(f"  Sleeping 4 s…", flush=True)
        time.sleep(4)

        # ── v2 ────────────────────────────────────────────────────────────
        print(f"  Calling v2 (run {run_i + 1})…", flush=True)
        v2_prompt = build_system_prompt("v2", TODAY, state)
        try:
            raw2 = call_llm(v2_prompt, msg)
            result["v2_raw"].append(raw2)
            parsed2 = _parse(raw2)
            result["v2_parsed"].append(parsed2)
            result["v2_passes"].append(case["v2_pass"](parsed2))
        except LLMError as e:
            result["v2_error"] = str(e)
            result["v2_raw"].append("")
            result["v2_parsed"].append(None)
            result["v2_passes"].append(False)
            print(f"    LLMError (v2): {e}", flush=True)

        print(f"    v2 raw: {result['v2_raw'][-1][:120]!r}")
        print(f"    v2 pass: {result['v2_passes'][-1]}")
        if run_i < runs - 1:
            print(f"  Sleeping 10 s between runs…", flush=True)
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


def write_markdown(results: list[dict]) -> None:
    lines = [
        "# Mawid — Prompt v1 vs v2 Comparison",
        "",
        f"**Run date:** {TODAY}  ",
        "**Model:** see terminal output (primary/fallback as available)  ",
        "**Prompt versions:** v1 = simple baseline; v2 = Role+Task+Format + instructor list + week dates + few-shot + Rule 11",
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
    print(f"Today: {TODAY}  |  Output: {OUT_PATH}\n")

    cases = _make_cases()
    results = []

    for i, case in enumerate(cases):
        print(f"\n── {case['id']}: {case['name']} ──")
        result = run_case(case)
        results.append(result)
        if i < len(cases) - 1:
            print("  Sleeping 10 s between cases…", flush=True)
            time.sleep(10)

    write_markdown(results)

    v1_pass = sum(1 for r in results if r["v1_pass"])
    v2_pass = sum(1 for r in results if r["v2_pass"])
    print(f"\nv1: {v1_pass}/{len(results)} cases pass")
    print(f"v2: {v2_pass}/{len(results)} cases pass")

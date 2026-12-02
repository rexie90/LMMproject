from __future__ import annotations

import json
import re
from pathlib import Path

_INSTRUCTORS_PATH = Path(__file__).parent.parent / "data" / "instructors.json"
_INSTRUCTORS_CACHE: list[dict] | None = None


def _load_instructors_cached() -> list[dict]:
    global _INSTRUCTORS_CACHE
    if _INSTRUCTORS_CACHE is None:
        with open(_INSTRUCTORS_PATH, encoding="utf-8") as f:
            _INSTRUCTORS_CACHE = json.load(f)
    return _INSTRUCTORS_CACHE


def new_state() -> dict:
    """Return a fresh empty booking state for a new conversation."""
    return {
        "instructor":    None,
        "date":          None,
        "time":          None,
        "topic":         None,
        "student_name":  None,
        "course_code":   None,
        "confirmed":     False,
        "booking_id":    None,
        "language":      "EN",
        "step":          "greeting",
        "asking_for":    None,
        "_changed_slots": [],
        "_failed_slots":  [],
    }


def _coerce(value) -> str | None:
    """Convert a model slot value to str, or None for invalid/blank/placeholder types."""
    if value is None:
        return None
    # A13: reject bool (is subclass of int — must check first), list, dict
    if isinstance(value, bool):
        return None
    if isinstance(value, (list, dict)):
        return None
    s = str(value).strip()
    if not s:
        return None
    # A14: treat common placeholder strings as None
    if s.lower() in {"null", "none", "n/a", "na", "-"}:
        return None
    return s


def _inst_norm_key(s: str) -> str:
    """Build a comparison key for instructor-name matching (N15)."""
    s = s.lower()
    s = re.sub(r'\(sample\)', '', s)
    s = re.sub(
        r'^(dr\.|dr|د\.|د|دكتور|الدكتور|الدكتورة)\s*',
        '', s.strip()
    )
    return re.sub(r'\s+', '', s.strip())


def _normalize(key: str, value: str) -> str:
    """Normalize date to YYYY-MM-DD, time to HH:MM, course_code to uppercase, instructor to canonical."""
    if key == "date":
        from datetime import date as _d, datetime as _dt
        try:
            return _d.fromisoformat(value).isoformat()
        except ValueError:
            pass
        try:
            return _dt.strptime(value, "%Y%m%d").date().isoformat()
        except ValueError:
            pass

    elif key == "time":
        if ":" in value:
            parts = value.split(":")
            try:
                h, m = int(parts[0]), int(parts[1])
                return f"{h:02d}:{m:02d}"
            except (ValueError, IndexError):
                pass

    elif key == "course_code":
        # A25: remove spaces/hyphens, upper-case
        return re.sub(r'[\s\-]', '', value).upper()

    elif key == "instructor":
        # N15: normalise to canonical name from instructors.json if unambiguous
        try:
            instructors = _load_instructors_cached()
            value_key = _inst_norm_key(value)
            matches = [inst["name"] for inst in instructors if _inst_norm_key(inst["name"]) == value_key]
            if len(matches) == 1:
                return matches[0]
        except (OSError, json.JSONDecodeError, KeyError):
            pass

    return value


def apply_updates(state: dict, updates: dict) -> tuple[dict, list[str]]:
    """
    Merge extractor updates into state.

    - Only overwrites a slot when the new value is not None.
    - Coerces all values to str (guards against numeric model output).
    - Normalizes date (YYYY-MM-DD), time (HH:MM), course_code (upper/no-hyphen),
      instructor (canonical name from instructors.json).
    - Calls validators.validate_slot on each normalized value.
    - A11: if instructor update is rejected, skip date and time from this message;
           if date update is rejected, skip time from this message.
    - Cross-validates dependent slots after individual updates:
        * If instructor changes, re-validates existing date; if that fails,
          clears date and time and adds an error.
        * If instructor or date changes, re-validates existing time; if that
          fails, clears time and adds an error.
    - Records _changed_slots (slots whose value actually changed) and
      _failed_slots (slots that failed validation in this call).
    - Returns (new_state, list_of_error_strings).
    """
    from src.validators import validate_slot

    new = dict(state)
    new["_changed_slots"] = []  # reset at every call (N10)
    new["_failed_slots"]  = []
    errors: list[str] = []

    slot_keys = ["instructor", "date", "time", "topic", "student_name", "course_code"]
    changed: set[str] = set()

    # A11 flags: if a "parent" slot is rejected, skip its dependents in this message
    instructor_rejected = False
    date_rejected = False

    # Phase 1: coerce, normalize, validate, and apply each individual update
    for key in slot_keys:
        raw = updates.get(key)
        value = _coerce(raw)
        if value is None:
            continue

        # A11: skip dependent slots when parent was rejected in this message
        if key == "date" and instructor_rejected:
            continue
        if key == "time" and (instructor_rejected or date_rejected):
            continue

        value = _normalize(key, value)
        error = validate_slot(key, value, new)
        if error:
            errors.append(error)
            new["_failed_slots"].append(key)
            if key == "instructor":
                instructor_rejected = True
            elif key == "date":
                date_rejected = True
        else:
            if new.get(key) != value:        # value is actually changing
                new["_changed_slots"].append(key)
            new[key] = value
            changed.add(key)

    # Phase 2: re-validate pre-existing date if instructor just changed
    if "instructor" in changed and new.get("date") and "date" not in changed:
        err = validate_slot("date", new["date"], new)
        if err:
            errors.append(err)
            new["date"] = None
            new["time"] = None   # time depends on date

    # Phase 3: re-validate pre-existing time if instructor or date just changed
    if (
        ("instructor" in changed or "date" in changed)
        and new.get("time")
        and "time" not in changed
        and new.get("date")
    ):
        err = validate_slot("time", new["time"], new)
        if err:
            errors.append(err)
            new["time"] = None

    return new, errors

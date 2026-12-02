from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent / "data"
_SAMPLE_FILE  = _DATA_DIR / "bookings.json"          # committed; never written by the app
_RUNTIME_FILE = _DATA_DIR / "bookings_runtime.json"  # created on first run; gitignored
_BOOKINGS_FILE = _RUNTIME_FILE                       # patched by test runner to a temp path

_REQUIRED_RECORD_KEYS = frozenset(
    {"booking_id", "instructor", "date", "time", "topic", "student_name"}
)

_SAVE_LOCK = threading.Lock()

_sample_merged_for: str = ""  # str(Path) of file already merged; merge runs once per path


class BookingError(Exception):
    """Raised when the bookings file cannot be read or written (OS/permission errors)."""


class BookingDataError(BookingError):
    """Raised when the bookings file contains invalid or malformed data (JSON errors)."""


def _ensure_runtime() -> None:
    """Create bookings_runtime.json from the committed sample on first run."""
    if not _RUNTIME_FILE.exists():
        shutil.copy(_SAMPLE_FILE, _RUNTIME_FILE)


def _ensure_sample_merged() -> None:
    """N-RT: merge missing sample records into the runtime file once per process per file path."""
    global _sample_merged_for
    file_key = str(_BOOKINGS_FILE)
    if _sample_merged_for == file_key:
        return
    _sample_merged_for = file_key  # mark done before writing to avoid retry loops

    try:
        with open(_SAMPLE_FILE, encoding="utf-8-sig") as f:
            sample = json.load(f)
        if not isinstance(sample, list):
            return
    except (json.JSONDecodeError, OSError):
        return

    try:
        with open(_BOOKINGS_FILE, encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return
    except (json.JSONDecodeError, OSError):
        return

    existing_ids   = {b.get("booking_id") for b in data}
    existing_slots = {
        (b.get("instructor", "").lower(), b.get("date"), b.get("time"))
        for b in data
    }
    added = False
    for record in sample:
        slot = (record.get("instructor", "").lower(), record.get("date"), record.get("time"))
        if record.get("booking_id") not in existing_ids and slot not in existing_slots:
            data.append(record)
            existing_ids.add(record.get("booking_id"))
            existing_slots.add(slot)
            added = True

    if added:
        try:
            _write_atomic(data)
        except BookingError:
            pass  # write failed; merge will not persist but we do not retry


def _load_bookings() -> list[dict]:
    if _BOOKINGS_FILE == _RUNTIME_FILE:
        _ensure_runtime()
    _ensure_sample_merged()
    try:
        with open(_BOOKINGS_FILE, encoding="utf-8-sig") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise BookingDataError(f"bookings file is not valid JSON: {exc}") from exc
    except OSError as exc:
        raise BookingError(f"cannot read bookings file: {exc}") from exc

    if not isinstance(data, list):
        raise BookingDataError("bookings file must contain a JSON array.")

    for rec in data:
        if not isinstance(rec, dict) or not _REQUIRED_RECORD_KEYS.issubset(rec):
            raise BookingDataError(f"bookings record is missing required keys: {rec}")

    return data


def _write_atomic(data: list[dict]) -> None:
    """Write data to _BOOKINGS_FILE atomically via a temp file in the same directory."""
    target = Path(_BOOKINGS_FILE)
    try:
        fd, tmp_path = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, target)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise BookingError(f"cannot write bookings file: {exc}") from exc


def _load_instructors() -> list[dict]:
    with open(_DATA_DIR / "instructors.json", encoding="utf-8") as f:
        return json.load(f)


def _time_to_minutes(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def _minutes_to_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _office_hour_slots(instructor_name: str, day_name: str) -> list[str]:
    """Return all valid :00/:30 slot start times for an instructor on a given day."""
    slots: list[str] = []
    for inst in _load_instructors():
        if inst["name"].lower() != instructor_name.lower():
            continue
        for window in inst["office_hours"]:
            if window["day"] != day_name:
                continue
            start = _time_to_minutes(window["start"])
            end   = _time_to_minutes(window["end"])
            current = start
            while current < end:
                slots.append(_minutes_to_time(current))
                current += 30
    return slots


def check_availability(instructor: str, date: str, time: str) -> dict:
    """
    Check if a slot is free and within office hours.

    Returns:
      {"available": True}
      {"available": False, "nearest": ["HH:MM", ...]}  # up to 2 nearest free slots
    """
    from datetime import date as date_cls

    try:
        d = date_cls.fromisoformat(date)
    except ValueError:
        return {"available": False, "nearest": []}

    day_name = d.strftime("%A")
    all_slots = _office_hour_slots(instructor, day_name)

    if not all_slots:
        # No office hours on this day — validator should have caught this upstream
        return {"available": False, "nearest": []}

    # Reject times outside the valid office-hour grid (wrong interval or out of hours)
    if time not in all_slots:
        bookings = _load_bookings()
        taken = {
            b["time"]
            for b in bookings
            if b["instructor"].lower() == instructor.lower() and b["date"] == date
        }
        free = [s for s in all_slots if s not in taken]
        req  = _time_to_minutes(time)
        free.sort(key=lambda s: abs(_time_to_minutes(s) - req))
        return {"available": False, "nearest": free[:2]}

    # Time is a valid office-hours slot: check for existing bookings
    bookings = _load_bookings()
    taken = {
        b["time"]
        for b in bookings
        if b["instructor"].lower() == instructor.lower() and b["date"] == date
    }

    if time not in taken:
        return {"available": True}

    free = [s for s in all_slots if s not in taken]
    req  = _time_to_minutes(time)
    free.sort(key=lambda s: abs(_time_to_minutes(s) - req))
    return {"available": False, "nearest": free[:2]}


def _next_booking_id(bookings: list[dict], booking_date: str) -> str:
    """A16: ID = max existing sequence for that date + 1 (default 1)."""
    date_compact = booking_date.replace("-", "")
    prefix = f"MWD-{date_compact}-"
    existing_seqs = []
    for b in bookings:
        bid = b.get("booking_id", "")
        if bid.startswith(prefix):
            tail = bid[len(prefix):]
            if tail.isdigit():
                existing_seqs.append(int(tail))
    seq = max(existing_seqs, default=0) + 1
    return f"{prefix}{seq:04d}"


def save_booking(state: dict) -> str:
    """
    Persist a confirmed booking to the runtime bookings file.
    Returns a booking ID string like "MWD-20261201-0002".
    """
    bookings = _load_bookings()

    booking_id = _next_booking_id(bookings, state["date"])

    record: dict = {
        "booking_id":   booking_id,
        "instructor":   state["instructor"],
        "date":         state["date"],
        "time":         state["time"],
        "topic":        state["topic"],
        "student_name": state["student_name"],
    }
    if state.get("course_code"):
        record["course_code"] = state["course_code"]

    bookings.append(record)
    _write_atomic(bookings)

    return booking_id


def book_if_available(state: dict) -> dict:
    """
    A15: Atomically check availability and save if free.

    Returns:
      {"booked": True,  "booking_id": "<id>"}
      {"booked": False, "nearest":    ["HH:MM", ...]}
    """
    with _SAVE_LOCK:
        avail = check_availability(state["instructor"], state["date"], state["time"])
        if not avail["available"]:
            return {"booked": False, "nearest": avail.get("nearest", [])}
        booking_id = save_booking(state)
        return {"booked": True, "booking_id": booking_id}

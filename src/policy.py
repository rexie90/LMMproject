from __future__ import annotations

import re

from src import messages
from src.messages import ask_what_to_change

_REQUIRED_SLOTS = ["instructor", "date", "time", "topic", "student_name"]
_COURSE_CODE_RE = re.compile(r'^[A-Za-z]{2,4}\d{3,4}$')
_SHORT_WORDS = {"yes", "no", "ok", "okay", "y", "n"}


def detect_language(text: str) -> str:
    """Return 'AR' if the text contains Arabic characters, else 'EN'."""
    return "AR" if re.search(r"[؀-ۿ]", text) else "EN"


def turn_language(text: str, state: dict) -> str:
    """
    Determine the language for this turn (A8).
    - Short yes/no/ok words -> keep current language (F-13).
    - No letters at all -> keep current language.
    - Asking for topic or student_name -> keep current (user is answering in same lang).
    - Text is only a course-code pattern -> keep current.
    - Otherwise detect from Arabic Unicode presence.
    """
    if text.strip().lower() in _SHORT_WORDS:
        return state.get("language", "EN")
    if not re.search(r'[A-Za-z؀-ۿ]', text):
        return state.get("language", "EN")
    asking = state.get("asking_for")
    if asking in ("topic", "student_name"):
        return state.get("language", "EN")
    if _COURSE_CODE_RE.match(text.strip()):
        return state.get("language", "EN")
    return detect_language(text)


def next_action(state: dict, intent: str, errors: list[str]) -> dict:
    """
    Decide the next dialogue step and build the reply text.
    Sets state["asking_for"] to the slot name when asking for a specific slot,
    so the extractor can use it as a hint on the next turn.

    Returns:
      {
        "step":  "ask | reask | suggest | confirm | booked | cancelled | redirect",
        "reply": "<string>"
      }
    """
    from src.bookings import book_if_available, check_availability
    lang = state.get("language", "EN")

    # N10: any slot that actually changed this turn invalidates a previous confirmation
    if state.get("_changed_slots"):
        state["confirmed"] = False

    # --- off-topic: keep asking_for, reset confirmed (A2 + A19) ---
    if intent == "off_topic":
        state["confirmed"] = False
        return {"step": "redirect", "reply": messages.off_topic(lang)}

    # --- cancel: clear all slots, keep language (A10) ---
    if intent == "cancel":
        _lang = state.get("language", "EN")
        for k in ["instructor", "date", "time", "topic", "student_name", "course_code"]:
            state[k] = None
        state["confirmed"] = False
        state["asking_for"] = None
        state["language"] = _lang
        return {"step": "cancelled", "reply": messages.booking_cancelled(lang)}

    # --- A1: empty correction while summary was showing → ask what to change ---
    # (must check BEFORE the general "correction resets confirmed" line below)
    if (intent == "correction"
            and not state.get("_changed_slots")
            and not errors
            and state.get("confirmed")):
        state["confirmed"] = False
        state["asking_for"] = None
        return {"step": "ask", "reply": ask_what_to_change(lang)}

    # --- any error or correction invalidates a previous confirmation ---
    if errors or intent == "correction":
        state["confirmed"] = False

    # --- validation errors: ask the user to fix the bad slot ---
    if errors:
        combined = "\n".join(errors)
        # A19: ask_for = first failed slot, else first missing
        failed_slots = state.get("_failed_slots", [])
        if failed_slots:
            state["asking_for"] = failed_slots[0]
        else:
            state["asking_for"] = _first_missing(state)
        return {"step": "reask", "reply": messages.validation_error(combined, lang)}

    # --- user is confirming the summary ---
    if intent == "confirm" and state.get("confirmed"):
        # Guard: ensure all slots are still filled before saving
        missing = _first_missing(state)
        if missing:
            state["confirmed"] = False
            state["asking_for"] = missing
            return {"step": "ask", "reply": messages.ask_slot(missing, lang)}
        # A15: atomically check + save under lock
        result = book_if_available(state)
        if not result["booked"]:
            state["confirmed"] = False
            nearest = result.get("nearest", [])
            # N6: clear the taken time so it doesn't stay in state
            state["time"] = None
            state["asking_for"] = "time"
            return {
                "step":    "suggest",
                "reply":   messages.slot_unavailable(nearest, lang),
                "nearest": nearest,
            }
        booking_id = result["booking_id"]
        state["booking_id"] = booking_id
        state["asking_for"] = None
        return {
            "step":  "booked",
            "reply": messages.booking_confirmed(booking_id, state, lang),
        }

    # --- user is rejecting after summary (wants to change something) ---
    if intent == "reject" and state.get("confirmed"):
        state["confirmed"] = False
        state["asking_for"] = None
        return {"step": "ask", "reply": ask_what_to_change(lang)}

    # --- check if any required slot is still missing ---
    missing = _first_missing(state)
    if missing:
        state["asking_for"] = missing
        return {"step": "ask", "reply": messages.ask_slot(missing, lang)}

    # --- all slots filled: check availability ---
    avail = check_availability(state["instructor"], state["date"], state["time"])
    if not avail["available"]:
        nearest = avail.get("nearest", [])
        state["confirmed"] = False
        # N6: clear the taken time so it doesn't stay in state
        state["time"] = None
        state["asking_for"] = "time"
        return {
            "step":    "suggest",
            "reply":   messages.slot_unavailable(nearest, lang),
            "nearest": nearest,
        }

    # --- slot is free: show summary and ask for confirmation ---
    state["confirmed"] = True
    state["asking_for"] = None
    return {
        "step":  "confirm",
        "reply": messages.confirmation_summary(state, lang),
    }


def _first_missing(state: dict) -> str | None:
    """Return the name of the first required slot that has no value yet."""
    for slot in _REQUIRED_SLOTS:
        if not state.get(slot):
            return slot
    return None

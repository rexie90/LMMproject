"""
Extracts intent and slot updates from a user message via the Gemini LLM.
"""
from __future__ import annotations

import json
import re
import time

from src.llm_client import LLMError, call_llm
from src.prompts import build_system_prompt

_VALID_INTENTS = frozenset(
    {"provide_info", "correction", "confirm", "reject", "cancel", "off_topic"}
)
_SLOT_KEYS = ("instructor", "date", "time", "topic", "student_name", "course_code")


class ExtractionError(Exception):
    """Raised when the LLM response cannot be parsed as valid extractor JSON."""


def extract(
    message: str,
    state: dict,
    today: str,
    prompt_version: str = "v2",
) -> dict:
    """
    Call the LLM and return the extractor JSON.

    Returns:
        {"intent": str, "updates": {slot: str | None, ...}}

    Raises:
        LLMError: if the model could not be reached.
        ExtractionError: if the response cannot be parsed after a retry.
    """
    system_prompt = build_system_prompt(prompt_version, today, state)

    # O11: one time budget for both attempts
    _deadline = time.monotonic() + 90.0

    raw = call_llm(system_prompt, message, deadline=_deadline)
    parsed = _parse_response(raw)

    if parsed is None:
        # Retry once: keep same system prompt, prepend a JSON reminder
        nudge = (
            "IMPORTANT: Respond with ONLY valid JSON exactly as specified — "
            "no markdown, no explanation.\n\n" + message
        )
        raw2 = call_llm(system_prompt, nudge, deadline=_deadline)
        parsed = _parse_response(raw2)

    if parsed is None:
        raise ExtractionError(
            "The model did not return valid JSON after two attempts."
        )

    return parsed


def _parse_response(raw: str) -> dict | None:
    """Strip ```json fences and parse. Return None on any failure."""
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
    # A13: intent must be a str in the allowed set (list/dict would raise TypeError)
    _intent = data.get("intent")
    if not isinstance(_intent, str) or _intent not in _VALID_INTENTS:
        return None
    if not isinstance(data.get("updates"), dict):
        return None

    # A13: accept str/int/float; reject bool (subclass of int), list, dict
    def _coerce(val):
        if val is None:
            return None
        if isinstance(val, bool):
            return None
        if isinstance(val, (list, dict)):
            return None
        if isinstance(val, str):
            s = val.strip()
            return s if s else None
        return str(val)   # int/float → "10", "09:00", etc.

    updates = {key: _coerce(data["updates"].get(key)) for key in _SLOT_KEYS}

    return {"intent": data["intent"], "updates": updates}

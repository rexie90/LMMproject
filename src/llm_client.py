"""
Gemini API wrapper for Mawidak.

Per-request timeout: min(30 s, time remaining before 90 s deadline).
  HttpOptions.timeout is in milliseconds; a new client is created per attempt
  so the timeout is always tight against the deadline.
Retry policy (primary model only):
  - Every 5xx / transport error: up to 3 attempts with 1 s / 2 s backoffs.
  - 5xx x 3: if all three attempts return 5xx, block the primary for 5 min.
  - 429: no retry on primary — immediately move to fallback and block the
    primary for 10 minutes (tracked in _primary_blocked_until).
Fallback: on 404, 429, rate-limit block, or after 5xx exhaustion, tries
  GEMINI_FALLBACK_MODEL then GEMINI_FALLBACK_MODEL_2 in order.
Logging: failure reason is printed to the terminal (no secrets logged).
"""
from __future__ import annotations

import os
import time

from google import genai
from google.genai import errors
from google.genai import types

# ── transport exception types ────────────────────────────────────────────────
_httpx2 = getattr(errors, "httpx2", None)
_httpx  = getattr(errors, "httpx",  None)

_transport_exc: list[type[Exception]] = []
for _mod in (_httpx2, _httpx):
    if _mod is not None:
        _cls = getattr(_mod, "TransportError", None)
        if _cls is not None:
            _transport_exc.append(_cls)

_TRANSPORT_ERRORS: tuple[type[Exception], ...] = tuple(_transport_exc)

# ── constants ────────────────────────────────────────────────────────────────
_TOTAL_DEADLINE_S    = 90.0
_MIN_REMAINING_S     = 5.0
_PRIMARY_BLOCK_S     = 600.0   # block primary for 10 min on 429
_PRIMARY_5XX_BLOCK_S = 300.0   # block primary for 5 min on 5xx x3

# module-level rate-limit state (survives across calls within one process)
_primary_blocked_until: float = 0.0
last_model_used: str = ""   # A21: set after each successful call


class LLMError(Exception):
    """Raised when all Gemini calls fail. The message is safe to show to the user."""


class LLMKeyError(LLMError):
    """Raised when the API key is missing, invalid, or unauthorised (400/401/403)."""


class LLMModelNotSetError(LLMKeyError):
    """Raised when GEMINI_MODEL is not set in .env (a configuration error, not an API error)."""


class LLMRateLimitError(LLMError):
    """Raised when every model returned 429 (free-tier limit reached)."""


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_client(timeout_s: int) -> genai.Client:
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key or api_key == "your_api_key_here":
        raise LLMKeyError("API key is missing. Add GOOGLE_API_KEY to your .env file.")
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_s * 1000),
    )


def _call_once(
    client: genai.Client,
    model: str,
    system_prompt: str,
    user_message: str,
) -> str:
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0,
        response_mime_type="application/json",
    )
    response = client.models.generate_content(
        model=model,
        contents=user_message,
        config=config,
    )
    return (response.text or "").strip()


def _remaining(deadline: float) -> float:
    return deadline - time.monotonic()


# ── public API ────────────────────────────────────────────────────────────────

def call_llm(
    system_prompt: str,
    user_message: str,
    timeout_s: int = 30,
    deadline: float | None = None,
) -> str:
    """
    Send a prompt to Gemini with retry and fallback.

    Strategy
    --------
    1. If primary is not rate-limited, try it up to 3 times on 5xx/transport.
       On 5xx x 3: block primary for 5 min and try fallbacks.
       On 429: skip to fallback immediately and block primary for 10 min.
       On 404: skip to fallback immediately.
    2. Per-request timeout = min(timeout_s, time left before deadline).
    3. Try GEMINI_FALLBACK_MODEL, then GEMINI_FALLBACK_MODEL_2 (same deadline check).
    4. Raise LLMRateLimitError if every failure was 429; else raise LLMError.
    """
    global _primary_blocked_until, last_model_used

    primary = os.environ.get("GEMINI_MODEL", "").strip()

    if not primary:
        raise LLMModelNotSetError("GEMINI_MODEL is not set in your .env file.")

    if deadline is None:
        deadline = time.monotonic() + _TOTAL_DEADLINE_S

    # O7: track whether every failure so far was a 429
    _saw_non_rate_limit = False
    _primary_5xx_count = 0  # F-01: count 5xx failures on primary this call

    # ── primary model ────────────────────────────────────────────────────────
    now = time.monotonic()
    if now < _primary_blocked_until:
        secs_left = _primary_blocked_until - now
        print(
            f"[Mawidak LLM] Primary '{primary}' still rate-limited "
            f"({secs_left:.0f} s remaining); using fallback directly."
        )
    else:
        for attempt in range(3):
            rem = _remaining(deadline)
            if rem < _MIN_REMAINING_S:
                print(
                    f"[Mawidak LLM] Deadline reached before attempt {attempt + 1} "
                    f"on '{primary}' - stopping."
                )
                break

            req_timeout = max(1, int(min(timeout_s, rem)))
            client = _get_client(req_timeout)

            try:
                result = _call_once(client, primary, system_prompt, user_message)
                last_model_used = primary
                return result

            except errors.APIError as e:
                # A3: key errors are fatal immediately
                if e.code in (401, 403):
                    raise LLMKeyError(
                        "API key is not authorized. Check your GOOGLE_API_KEY in .env."
                    )
                if e.code == 400:
                    msg_low = str(e).lower()
                    if "api key not valid" in msg_low or "api_key_invalid" in msg_low:
                        raise LLMKeyError(
                            "API key is invalid. Check your GOOGLE_API_KEY in .env."
                        )
                    raise LLMError(
                        "The AI model returned an error (HTTP 400). Please try again."
                    )
                if e.code == 404:
                    _saw_non_rate_limit = True
                    print(f"[Mawidak LLM] Primary '{primary}' -> 404; switching to fallback.")
                    break
                if e.code == 429:
                    _primary_blocked_until = time.monotonic() + _PRIMARY_BLOCK_S
                    print(
                        f"[Mawidak LLM] Primary '{primary}' rate-limited (429); "
                        f"skipping to fallback for 10 min."
                    )
                    break   # no retry; go straight to fallback
                # A4: treat every 5xx like 503: retry with backoff, then fallback
                if 500 <= e.code <= 599:
                    will_retry = attempt < 2
                    suffix = f"retrying in {2 ** attempt} s..." if will_retry else "trying fallback..."
                    print(
                        f"[Mawidak LLM] Attempt {attempt + 1}/3 on '{primary}' failed: "
                        f"server error ({e.code}) - {suffix}"
                    )
                    _saw_non_rate_limit = True
                    _primary_5xx_count += 1
                else:
                    _saw_non_rate_limit = True
                    raise LLMError(
                        f"The AI model returned an unexpected error (HTTP {e.code}). "
                        "Please try again."
                    )

            except _TRANSPORT_ERRORS as e:
                _saw_non_rate_limit = True
                will_retry = attempt < 2
                suffix = "retrying..." if will_retry else "trying fallback..."
                print(
                    f"[Mawidak LLM] Attempt {attempt + 1}/3 on '{primary}' failed: "
                    f"{type(e).__name__} - {suffix}"
                )

            if attempt < 2:
                rem = _remaining(deadline)
                if rem < _MIN_REMAINING_S:
                    break
                time.sleep(min(2 ** attempt, rem - _MIN_REMAINING_S))

    # F-01: block primary for 5 min if all 3 attempts failed with 5xx
    if _primary_5xx_count == 3:
        _primary_blocked_until = time.monotonic() + _PRIMARY_5XX_BLOCK_S
        print(f"[Mawidak LLM] Primary '{primary}' blocked for 5 min after 5xx x3.")

    # ── fallback models (tried in order until one succeeds) ──────────────────
    fallback_models = [
        m for m in [
            os.environ.get("GEMINI_FALLBACK_MODEL",   "").strip(),
            os.environ.get("GEMINI_FALLBACK_MODEL_2", "").strip(),
        ] if m
    ]

    for fb_model in fallback_models:
        rem = _remaining(deadline)
        if rem < _MIN_REMAINING_S:
            print(f"[Mawidak LLM] No time left for fallback model '{fb_model}'.")
            break
        req_timeout = max(1, int(min(timeout_s, rem)))
        print(
            f"[Mawidak LLM] Trying fallback '{fb_model}' "
            f"(timeout {req_timeout} s, {rem:.0f} s left on deadline)..."
        )
        client = _get_client(req_timeout)
        try:
            result = _call_once(client, fb_model, system_prompt, user_message)
            last_model_used = fb_model
            return result

        except errors.APIError as e:
            # A3: key errors are fatal
            if e.code in (401, 403):
                raise LLMKeyError(
                    "API key is not authorized. Check your GOOGLE_API_KEY in .env."
                )
            if e.code == 400:
                msg_low = str(e).lower()
                if "api key not valid" in msg_low or "api_key_invalid" in msg_low:
                    raise LLMKeyError(
                        "API key is invalid. Check your GOOGLE_API_KEY in .env."
                    )
            if e.code == 429:
                print(
                    f"[Mawidak LLM] Fallback '{fb_model}' rate-limited (429); "
                    "trying next fallback."
                )
                # leave _saw_non_rate_limit unchanged (still False → rate limit)
                continue
            _saw_non_rate_limit = True
            if e.code == 404:
                print(f"[Mawidak LLM] Fallback '{fb_model}' -> 404; trying next fallback.")
                continue
            print(
                f"[Mawidak LLM] Fallback '{fb_model}' failed: HTTP {e.code}; "
                "trying next fallback."
            )

        except _TRANSPORT_ERRORS as e:
            _saw_non_rate_limit = True
            print(
                f"[Mawidak LLM] Fallback '{fb_model}' failed: {type(e).__name__}; "
                "trying next fallback."
            )

    # O7: if every failure was a 429, tell the user the rate limit was hit
    if not _saw_non_rate_limit:
        raise LLMRateLimitError(
            "Free usage limit reached. Please wait about a minute and try again."
        )
    raise LLMError(
        "Could not reach the AI model after multiple attempts. "
        "Please wait a moment and try again."
    )

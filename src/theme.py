"""
Mawidak visual identity and UI helpers for the Streamlit app.

Colors and sizes come from the Mawid design system (night-ink, light theme).
config.toml sets the four base Streamlit colors; this module adds what
config.toml cannot: the Arabic font, chat-bubble colors, the amber confirm
button, and HTML helpers for the header, step indicator, and state panel.

Usage in app.py (call once per run, right after st.set_page_config):

    from src.theme import LOGO_PATH, apply_theme, render_header
    from src.theme import render_stepper, slot_row, render_state_panel
    from src.theme import render_office_hours

    apply_theme(rtl=True)
    render_header()
    render_stepper(step=1)

Every value that comes from the user is escaped with html.escape.
Asset paths are built from Path(__file__) so they work regardless of the
working directory when the app is launched.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

# ── Design tokens (light theme) ───────────────────────────────────────────────
INK        = "#14213d"
INK_HOVER  = "#2a3a5e"
INK_SOFT   = "#b9c1d3"
INK_TINT   = "#e6e8ee"
ON_INK     = "#ffffff"
AMBER      = "#e8a317"
AMBER_HOVER = "#cf8f0c"
AMBER_TINT = "#fbf0d6"
PAGE       = "#f5f5f2"
SURFACE    = "#ffffff"
BORDER     = "#d9dce3"
TEXT       = "#14213d"
TEXT_MUTED = "#5a6478"
SUCCESS       = "#1e7a4f"
SUCCESS_TINT  = "#e3f2ea"
DANGER        = "#b3261e"
DANGER_TINT   = "#fbe7e5"

FONT_STACK = "'Readex Pro', 'Segoe UI', Tahoma, Arial, sans-serif"
MONO_STACK = "'IBM Plex Mono', Consolas, 'Courier New', monospace"

# Absolute path so it works regardless of the launch working directory.
_ASSETS = Path(__file__).resolve().parent.parent / "assets"
LOGO_PATH = str(_ASSETS / "mawidak-mark.png")

STEPS = ["البيانات · Details", "التأكيد · Confirm", "تم الحجز · Booked"]


def _css(rtl: bool) -> str:
    direction = "rtl" if rtl else "ltr"
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Readex+Pro:wght@400;500&family=IBM+Plex+Mono&display=swap');

html, body, .stApp, .stMarkdown, input, textarea, button, label {{
    font-family: {FONT_STACK} !important;
}}

/* Chat input box direction follows conversation language */
[data-testid="stChatInput"] textarea {{
    direction: {direction};
    text-align: start;
}}

/* Assistant bubble: ink-tint background */
[data-testid="stChatMessage"] {{
    background: {INK_TINT};
    border-radius: 16px;
    padding: 12px 16px;
    margin-bottom: 8px;
}}

/* User bubble: ink with white text.
   We inject <span class="mw-user"> into every user message so this rule
   does not depend on Streamlit internal avatar test-ids. */
[data-testid="stChatMessage"]:has(.mw-user) {{
    background: {INK};
}}
[data-testid="stChatMessage"]:has(.mw-user) * {{
    color: {ON_INK} !important;
}}

/* Buttons: secondary default; type="primary" is the amber confirm button */
.stButton > button {{
    border-radius: 10px;
    border: 1px solid {BORDER};
    min-height: 44px;
}}
.stButton > button[kind="primary"] {{
    background: {AMBER};
    border-color: {AMBER};
    color: {INK};
    font-weight: 500;
}}
.stButton > button[kind="primary"]:hover {{
    background: {AMBER_HOVER};
    border-color: {AMBER_HOVER};
    color: {INK};
}}

/* Header */
.mw-header {{ direction: {direction}; }}
.mw-header .mw-name {{ font-size: 28px; font-weight: 500; color: {INK}; line-height: 1.2; }}
.mw-header .mw-tag  {{ font-size: 13px; color: {TEXT_MUTED}; }}

/* Step indicator */
.mw-steps {{ display: flex; align-items: center; gap: 10px; direction: {direction};
            list-style: none; margin: 4px 0 12px; padding: 0; }}
.mw-steps li {{ display: flex; align-items: center; gap: 8px; font-size: 13px; color: {TEXT_MUTED}; }}
.mw-steps li.on   {{ color: {INK}; font-weight: 500; }}
.mw-steps li.done {{ color: {INK}; }}
.mw-steps .dot {{ width: 24px; height: 24px; border-radius: 999px; display: inline-flex;
                 align-items: center; justify-content: center; font-size: 12px;
                 border: 1px solid {INK_SOFT}; color: {TEXT_MUTED}; }}
.mw-steps li.on   .dot {{ background: {AMBER}; border-color: {AMBER}; color: {INK}; }}
.mw-steps li.done .dot {{ background: {INK};   border-color: {INK};   color: {ON_INK}; }}
.mw-steps .bar {{ width: 40px; height: 1px; background: {INK_SOFT}; }}
.mw-steps .bar.done {{ background: {INK}; }}

/* State panel */
.mw-panel {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px;
            padding: 14px 16px; direction: {direction}; }}
.mw-panel-head  {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }}
.mw-panel-title {{ font-size: 16px; font-weight: 500; color: {TEXT}; }}
.mw-chip {{ font-size: 12px; font-weight: 500; border-radius: 999px; padding: 2px 10px; }}
.mw-chip.active {{ background: {AMBER};        color: {INK}; }}
.mw-chip.idle   {{ background: {INK_TINT};     color: {INK}; }}
.mw-chip.done   {{ background: {SUCCESS_TINT}; color: {SUCCESS}; }}
.mw-slot {{ display: flex; justify-content: space-between; align-items: center; gap: 8px;
           padding: 8px 0; border-bottom: 1px solid {BORDER}; font-size: 13px; }}
.mw-slot:last-child {{ border-bottom: 0; }}
.mw-slot .mw-label {{ color: {TEXT_MUTED}; font-size: 12px; font-weight: 500; }}
.mw-slot .mw-value {{ color: {TEXT}; }}
.mw-slot.ok      .mw-value::before {{ content: "✓ "; color: {SUCCESS}; }}
.mw-slot.missing .mw-value {{ color: {TEXT_MUTED}; }}
.mw-slot.invalid .mw-value {{ color: {DANGER}; }}
.mw-slot.changed {{ background: {AMBER_TINT}; border-radius: 6px; padding: 8px; margin: 0 -8px; }}
.mw-updated {{ font-size: 11px; font-weight: 500; background: {AMBER}; color: {INK};
              border-radius: 999px; padding: 1px 8px; margin-inline-start: 6px; }}

/* Office-hours box */
.mw-hours {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px;
            padding: 12px 16px; font-size: 13px; line-height: 21px;
            direction: {direction}; margin-top: 12px; }}
.mw-hours .mw-label {{ font-size: 12px; font-weight: 500; color: {TEXT_MUTED}; }}

/* Mono font for booking IDs */
.mw-id {{ display: inline-block; padding: 2px 12px; border-radius: 999px;
         background: {SURFACE}; color: {INK};
         font-family: {MONO_STACK}; font-size: 13px; direction: ltr; }}

/* Summary, saved, and error cards (inside a bot message) */
.mw-card {{ border-radius: 16px; padding: 16px; font-size: 14px; line-height: 24px;
           direction: {direction}; color: {TEXT}; }}
.mw-card.summary {{ background: {AMBER_TINT}; }}
.mw-card.saved   {{ background: {SUCCESS_TINT}; }}
.mw-card.error   {{ background: {DANGER_TINT}; }}
.mw-card .mw-card-title {{ font-size: 18px; font-weight: 500; margin-bottom: 6px; }}
.mw-card.saved .mw-card-title {{ color: {SUCCESS}; }}
.mw-card .k    {{ color: {TEXT_MUTED}; }}
.mw-card .bad  {{ color: {DANGER}; font-weight: 500; }}
.mw-card .hint {{ color: {TEXT_MUTED}; font-size: 13px; margin-top: 6px; }}
</style>
"""


def apply_theme(rtl: bool = True) -> None:
    """Inject fonts and component styles. Call once per run, after set_page_config."""
    st.markdown(_css(rtl), unsafe_allow_html=True)


def render_header(tagline_ar: str = "موعدك مع دكتورك، جاهز",
                  tagline_en: str = "Book your office-hours appointment") -> None:
    """Logo + app name + tagline. Requires Streamlit ≥1.36 (vertical_alignment)."""
    col_logo, col_text = st.columns([1, 12], vertical_alignment="center")
    with col_logo:
        st.image(LOGO_PATH, width=44)
    with col_text:
        st.markdown(
            f'<div class="mw-header">'
            f'<div class="mw-name">موعدك · Mawidak</div>'
            f'<div class="mw-tag">{escape(tagline_ar)} · {escape(tagline_en)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )


def render_stepper(step: int) -> None:
    """Step indicator: 1 = collecting, 2 = confirming, 3 = booked."""
    parts: list[str] = []
    for i, name in enumerate(STEPS, start=1):
        if i < step:
            cls, dot = "done", "✓"
        elif i == step:
            cls, dot = "on", str(i)
        else:
            cls, dot = "", str(i)
        aria = ' aria-current="step"' if i == step else ""
        parts.append(f'<li class="{cls}"{aria}><span class="dot">{dot}</span>{escape(name)}</li>')
        if i < len(STEPS):
            bar_cls = "bar done" if i < step else "bar"
            parts.append(f'<li aria-hidden="true" class="{bar_cls}"></li>')
    st.markdown(
        f'<ol class="mw-steps" aria-label="Booking steps">{"".join(parts)}</ol>',
        unsafe_allow_html=True,
    )


def slot_row(label: str, value: str | None,
             status: str = "ok", changed: bool = False) -> str:
    """HTML for one row in the state panel.

    status: 'ok' (filled and valid) | 'missing' | 'invalid'
    changed: True to highlight this row amber (slot was just updated).
    """
    shown = escape(value) if value else "—"
    if not value:
        status = "missing"
    cls = f"mw-slot {status}" + (" changed" if changed else "")
    badge = '<span class="mw-updated">تم التحديث · updated</span>' if changed else ""
    return (
        f'<div class="{cls}">'
        f'<span class="mw-label">{escape(label)}</span>'
        f'<span class="mw-value">{shown}{badge}</span>'
        f'</div>'
    )


def render_state_panel(rows: list[str], filled: int,
                       total: int = 5, booked: bool = False) -> None:
    """Render the booking-state card. rows = list of slot_row(...) strings."""
    if booked:
        chip = '<span class="mw-chip done">تم الحجز · Booked</span>'
    elif filled == 0:
        chip = f'<span class="mw-chip idle">{filled} / {total}</span>'
    else:
        chip = f'<span class="mw-chip active">{filled} / {total}</span>'
    st.markdown(
        f'<div class="mw-panel">'
        f'<div class="mw-panel-head">'
        f'<span class="mw-panel-title">حالة الحجز · Booking State</span>{chip}'
        f'</div>'
        f'{"".join(rows)}</div>',
        unsafe_allow_html=True,
    )


def render_office_hours(instructor: str, hours: list[str]) -> None:
    """Office-hours box for the selected instructor.

    hours = list of display strings, e.g. ['Sunday  09:00 – 12:00', ...]
    """
    lines = "".join(f"<div>{escape(h)}</div>" for h in hours)
    st.markdown(
        f'<div class="mw-hours">'
        f'<div class="mw-label">الساعات المكتبية · {escape(instructor)}</div>'
        f'{lines}</div>',
        unsafe_allow_html=True,
    )


def summary_card_html(fields: dict[str, str], lang: str = "AR") -> str:
    """Booking summary card shown before confirmation (A7: title/hint in conversation language)."""
    rows = "".join(
        f'<div><span class="k">{escape(k)}: </span>{escape(v)}</div>'
        for k, v in fields.items()
    )
    if lang == "AR":
        title = "ملخص الحجز"
        hint  = "كل شيء صحيح؟ اضغط «تأكيد الحجز»، أو «تعديل» واكتب ما تبغى تغيّر."
    else:
        title = "Booking Summary"
        hint  = "Everything correct? Click 'Confirm Booking', or 'Edit' to change something."
    return (
        f'<div class="mw-card summary"><div class="mw-card-title">{escape(title)}</div>'
        f'{rows}'
        f'<div class="hint">{escape(hint)}</div></div>'
    )


def saved_card_html(fields: dict[str, str], booking_id: str, lang: str = "AR") -> str:
    """Booking-saved card with the real booking ID (A7: title/labels in conversation language)."""
    rows = "".join(
        f'<div><span class="k">{escape(k)}: </span>{escape(v)}</div>'
        for k, v in fields.items()
    )
    if lang == "AR":
        title    = "✓ تم الحجز"
        id_label = "رقم الحجز"
        hint     = "احفظ رقم الحجز. لحجز آخر اضغط «حجز جديد»."
    else:
        title    = "✓ Booked"
        id_label = "Booking ID"
        hint     = "Save your booking ID. Click 'New booking' to book again."
    return (
        f'<div class="mw-card saved"><div class="mw-card-title">{escape(title)}</div>'
        f'{rows}'
        f'<div style="margin-top:8px"><span class="k">{escape(id_label)} </span>'
        f'<span class="mw-id">{escape(booking_id)}</span></div>'
        f'<div class="hint">{escape(hint)}</div></div>'
    )


def error_card_html(headline: str, detail: str = "") -> str:
    """Error / conflict card: what happened (headline), then what to do (detail)."""
    detail_html = f" {escape(detail)}" if detail else ""
    return (
        f'<div class="mw-card error">'
        f'<span class="bad">{escape(headline)}</span>{detail_html}'
        f'</div>'
    )

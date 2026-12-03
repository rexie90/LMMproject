"""
Mawidak — office-hours booking chatbot.
Streamlit UI: header, step indicator, chat window, quick-reply buttons,
sidebar state panel + office-hours box + actions + technical-info expander.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

# Ensure "from src..." works when started with "streamlit run src/app.py"
_project_root = str(Path(__file__).resolve().parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

import src.llm_client as _llm_client
from src.bookings import BookingDataError, BookingError
from src.extractor import ExtractionError, extract
from src.llm_client import LLMError, LLMKeyError, LLMModelNotSetError, LLMRateLimitError
from src.messages import (
    ask_what_to_change,
    greeting_bilingual,
    key_error,
    llm_error,
    model_not_set_error,
    rate_limited,
    storage_damaged,
    storage_error,
    unreadable_reply,
)
from src.policy import next_action, turn_language
from src.state import apply_updates, new_state
from src.theme import (
    LOGO_PATH,
    apply_theme,
    error_card_html,
    render_header,
    render_office_hours,
    render_state_panel,
    render_stepper,
    saved_card_html,
    slot_row,
    summary_card_html,
)

# ── page config (must be the first st call) ───────────────────────────────────
st.set_page_config(
    page_title="موعدك · Mawidak",
    page_icon=LOGO_PATH,
    layout="wide",
)

# ── constants ─────────────────────────────────────────────────────────────────
_MAX_INPUT_CHARS = 500

_SLOT_LABELS_EN = {
    "instructor":   "Instructor",
    "date":         "Date",
    "time":         "Time",
    "topic":        "Topic",
    "student_name": "Name",
    "course_code":  "Course (optional)",
}
_SLOT_LABELS_AR = {
    "instructor":   "الدكتور/ة",
    "date":         "التاريخ",
    "time":         "الوقت",
    "topic":        "الموضوع",
    "student_name": "الاسم",
    "course_code":  "رمز المادة (اختياري)",
}

_REQUIRED_SLOTS = ["instructor", "date", "time", "topic", "student_name"]

_WEEKDAY_AR = {
    "Monday": "الاثنين", "Tuesday": "الثلاثاء", "Wednesday": "الأربعاء",
    "Thursday": "الخميس", "Friday": "الجمعة", "Saturday": "السبت", "Sunday": "الأحد",
}

# ── data helpers ──────────────────────────────────────────────────────────────

@st.cache_data
def _load_instructors() -> list[dict]:
    """Load instructors from data/instructors.json (cached)."""
    _path = Path(__file__).resolve().parent.parent / "data" / "instructors.json"
    with open(_path, encoding="utf-8") as f:
        return json.load(f)


def _office_hours_lines(instructor_name: str, lang: str) -> list[str]:
    """Display strings for the given instructor's office hours."""
    for inst in _load_instructors():
        if inst["name"] == instructor_name:
            lines = []
            for oh in inst["office_hours"]:
                day = _WEEKDAY_AR.get(oh["day"], oh["day"]) if lang == "AR" else oh["day"]
                lines.append(f"{day}  {oh['start']} – {oh['end']}")
            return lines
    return []


def _date_with_weekday(date_str: str, lang: str) -> str:
    """Return 'YYYY-MM-DD (Weekday)' or the original string if parsing fails."""
    if not date_str:
        return ""
    try:
        d = date.fromisoformat(date_str)
        wd = d.strftime("%A")
        name = _WEEKDAY_AR.get(wd, wd) if lang == "AR" else wd
        return f"{date_str} ({name})"
    except ValueError:
        return date_str


def _step_number(step: str) -> int:
    """Map dialogue step name to stepper position (1 / 2 / 3)."""
    if step == "confirm":
        return 2
    if step == "booked":
        return 3
    return 1


def _count_filled(state: dict) -> int:
    return sum(1 for s in _REQUIRED_SLOTS if state.get(s))


def _has_user_messages() -> bool:
    return any(m["role"] == "user" for m in st.session_state.messages)


def _reset_booking() -> None:
    # A8: keep the previous conversation language across bookings
    _prev_lang = st.session_state.booking_state.get("language", "EN")
    st.session_state.booking_state   = new_state()
    st.session_state.booking_state["language"] = _prev_lang
    st.session_state.messages        = [{"role": "assistant", "content": greeting_bilingual(), "lang": "BI"}]
    st.session_state.done            = False
    st.session_state.last_changed    = None
    st.session_state.suggested_times = []
    st.session_state.confirm_cancel  = False
    st.session_state.pending_input   = None
    st.session_state.pending_button_action = None
    st.session_state.pending_button_text   = ""


# ── rendering helpers ─────────────────────────────────────────────────────────

def _wrap_ltr(text: str) -> str:
    """Wrap dates, times, and booking IDs in LTR spans inside RTL blocks."""
    return re.sub(
        r"(MWD-\d{8}-\d{4}|\d{4}-\d{2}-\d{2}|\b\d{2}:\d{2}\b)",
        r'<span dir="ltr">\1</span>',
        text,
    )


def _render_reply(content: str, lang: str) -> None:
    """Render a chat message with the correct text direction."""
    if lang == "BI":
        parts = content.split("___BI___", 1)
        ar_part = parts[0].strip() if parts else ""
        en_part = parts[1].strip() if len(parts) > 1 else ""
        if ar_part:
            safe = ar_part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            safe = safe.replace("\n", "<br>")
            st.markdown(
                f'<div dir="rtl" style="text-align:right; line-height:1.6;">{safe}</div>',
                unsafe_allow_html=True,
            )
        if en_part:
            st.markdown(en_part)
        return

    if lang != "AR":
        st.markdown(content)
        return

    code_block = ""
    text_part = content
    if "```json" in content:
        idx = content.index("```json")
        text_part = content[:idx]
        after = content[idx + 7:]
        code_block = after.rsplit("```", 1)[0].strip()

    safe = text_part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    safe = _wrap_ltr(safe)
    safe = safe.replace("\n", "<br>")
    st.markdown(
        f'<div dir="rtl" style="text-align:right; line-height:1.6;">{safe}</div>',
        unsafe_allow_html=True,
    )
    if code_block:
        st.code(code_block, language="json")


def _placeholder_for_step(state: dict, lang: str) -> str:
    """Return input placeholder text based on the current dialogue state."""
    step        = state.get("step", "greeting")
    asking_for  = state.get("asking_for")
    if step in ("booked", "cancelled"):
        return "ابدأ حجز جديد…" if lang == "AR" else "Start a new booking…"
    if not state.get("instructor"):
        # A5: use الأحد القادم instead of بكرة
        return ("اكتب طلبك… مثال: موعد مع د. سارة الأحد القادم الساعة 10"
                if lang == "AR"
                else "Type your request… e.g. Book Dr. Khalid next Monday at 10:30")
    # O1: check date before time
    if asking_for == "date" or not state.get("date"):
        return "مثال: الأحد القادم" if lang == "AR" else "e.g. next Sunday"
    if asking_for == "time" or not state.get("time"):
        return "مثال: الساعة 11" if lang == "AR" else "e.g. 10:30"
    if asking_for == "topic" or not state.get("topic"):
        return "مثال: مراجعة المشروع" if lang == "AR" else "e.g. project review"
    if asking_for == "student_name" or not state.get("student_name"):
        return ("اكتب اسمك… مثال: اسمي ريم" if lang == "AR"
                else "e.g. My name is Sara")
    if step == "confirm":
        return ("اكتب «نعم» للتأكيد، أو مثال: غيّر الوقت إلى 11:30"
                if lang == "AR"
                else "Type 'yes' to confirm, or e.g. change the time to 11:30")
    return "اكتب رسالتك هنا…" if lang == "AR" else "Type your message here…"


# ── card helpers ─────────────────────────────────────────────────────────────

def _build_summary_fields(state: dict, lang: str) -> dict[str, str]:
    """Build ordered {label: value} dict for summary and saved cards."""
    if lang == "AR":
        fields: dict[str, str] = {
            "الدكتور/ة":   state.get("instructor") or "",
            "التاريخ":     _date_with_weekday(state.get("date", ""), lang),
            "الوقت":       state.get("time") or "",
            "الموضوع":     state.get("topic") or "",
            "الاسم":       state.get("student_name") or "",
        }
        if state.get("course_code"):
            fields["رمز المادة"] = state["course_code"]
    else:
        fields = {
            "Instructor": state.get("instructor") or "",
            "Date":       _date_with_weekday(state.get("date", ""), lang),
            "Time":       state.get("time") or "",
            "Topic":      state.get("topic") or "",
            "Name":       state.get("student_name") or "",
        }
        if state.get("course_code"):
            fields["Course"] = state["course_code"]
    return fields


def _extract_json_str(reply: str) -> str:
    """Extract the raw JSON string from a booking_confirmed reply."""
    if "```json" in reply:
        idx = reply.index("```json")
        after = reply[idx + 7:]
        return after.rsplit("```", 1)[0].strip()
    return ""


# ── session state init ────────────────────────────────────────────────────────

if "booking_state" not in st.session_state:
    st.session_state.booking_state = new_state()
if "messages" not in st.session_state:
    st.session_state.messages = [{"role": "assistant", "content": greeting_bilingual(), "lang": "BI"}]
if "done" not in st.session_state:
    st.session_state.done = False
if "last_changed" not in st.session_state:
    st.session_state.last_changed = None
if "suggested_times" not in st.session_state:
    st.session_state.suggested_times = []
if "pending_input" not in st.session_state:
    st.session_state.pending_input = None
if "confirm_cancel" not in st.session_state:
    st.session_state.confirm_cancel = False
if "pending_button_action" not in st.session_state:
    st.session_state.pending_button_action = None
if "pending_button_text" not in st.session_state:
    st.session_state.pending_button_text = ""

_state   = st.session_state.booking_state
_ui_lang = _state.get("language", "EN")

# ── apply theme (injects CSS globally) ───────────────────────────────────────
apply_theme(rtl=(_ui_lang == "AR"))

# ── sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    # 1. State panel
    slot_labels  = _SLOT_LABELS_AR if _ui_lang == "AR" else _SLOT_LABELS_EN
    last_changed = st.session_state.last_changed
    # A6: last_changed is now a list; build a set for O(1) lookup
    _changed_set = set(last_changed) if isinstance(last_changed, list) else (
        {last_changed} if last_changed else set()
    )
    rows: list[str] = []
    for slot in _REQUIRED_SLOTS:
        label = slot_labels[slot]
        value = _state.get(slot)
        if value:
            display = _date_with_weekday(value, _ui_lang) if slot == "date" else value
            status  = "ok"
        else:
            display = None
            status  = "missing"
        rows.append(slot_row(label, display, status, changed=(slot in _changed_set)))
    # optional course_code row
    cc_val = _state.get("course_code")
    rows.append(slot_row(slot_labels["course_code"], cc_val, "ok" if cc_val else "missing"))

    is_booked = _state.get("step") == "booked"
    render_state_panel(rows, filled=_count_filled(_state), total=5, booked=is_booked)

    # 2. Office-hours box (only once instructor is selected)
    _instructor = _state.get("instructor")
    if _instructor:
        _hours = _office_hours_lines(_instructor, _ui_lang)
        if _hours:
            render_office_hours(_instructor, _hours)

    # 3. Action buttons / cancel-confirmation box
    st.divider()
    if st.session_state.confirm_cancel:
        cancel_q = ("إلغاء الحجز الحالي؟ ستُمسح كل البيانات المُدخَلة."
                    if _ui_lang == "AR"
                    else "Cancel the current booking? All entered data will be cleared.")
        st.warning(cancel_q)
        col_yes, col_no = st.columns(2)
        with col_yes:
            yes_lbl = "نعم، امسح" if _ui_lang == "AR" else "Yes, clear"
            if st.button(yes_lbl, key="cancel_yes", use_container_width=True):
                _reset_booking()
                st.rerun()
        with col_no:
            no_lbl = "لا، رجوع" if _ui_lang == "AR" else "No, go back"
            if st.button(no_lbl, key="cancel_no", use_container_width=True):
                st.session_state.confirm_cancel = False
                st.rerun()
    elif is_booked or _state.get("step") == "cancelled":
        # A10: show only New booking after booked or cancelled
        new_lbl = "حجز جديد" if _ui_lang == "AR" else "New booking"
        if st.button(new_lbl, key="sidebar_new", use_container_width=True):
            _reset_booking()
            st.rerun()
    else:
        col_new, col_cancel = st.columns(2)
        with col_new:
            new_lbl = "حجز جديد" if _ui_lang == "AR" else "New booking"
            if st.button(new_lbl, key="sidebar_new", use_container_width=True):
                _reset_booking()
                st.rerun()
        with col_cancel:
            cancel_lbl = "إلغاء" if _ui_lang == "AR" else "Cancel"
            if st.button(cancel_lbl, key="sidebar_cancel", use_container_width=True):
                st.session_state.confirm_cancel = True
                st.rerun()

    # 4. Technical-info expander (collapsed)
    expander_lbl = "معلومات تقنية" if _ui_lang == "AR" else "Technical Info"
    with st.expander(expander_lbl, expanded=False):
        _today_str  = str(date.today())
        _model_name = _llm_client.last_model_used or "—"
        if _ui_lang == "AR":
            st.caption(f"التاريخ المرجعي: {_today_str}\nالنموذج: {_model_name}\nنسخة الـ prompt: v2")
        else:
            st.caption(f"Reference date: {_today_str}\nModel: {_model_name}\nPrompt version: v2")

# ── main: header + stepper ────────────────────────────────────────────────────
render_header()
render_stepper(_step_number(_state.get("step", "greeting")))

# ── chat history ──────────────────────────────────────────────────────────────
_BOT_AVATAR = LOGO_PATH
for msg in st.session_state.messages:
    _avatar = _BOT_AVATAR if msg["role"] == "assistant" else None
    with st.chat_message(msg["role"], avatar=_avatar):
        if msg["role"] == "user":
            st.markdown('<span class="mw-user" style="display:none"></span>',
                        unsafe_allow_html=True)
            _render_reply(msg["content"], msg.get("lang", "EN"))
        elif "html" in msg:
            if "correction_text" in msg:
                _render_reply(msg["correction_text"], msg.get("lang", "EN"))
            st.markdown(msg["html"], unsafe_allow_html=True)
            if msg.get("json_code"):
                st.code(msg["json_code"], language="json")
        else:
            _render_reply(msg["content"], msg.get("lang", "EN"))

# ── start screen (before first user message) ──────────────────────────────────
if not _has_user_messages():
    _instructors = _load_instructors()
    _greet_lbl = "أو اختر الدكتور:" if _ui_lang == "AR" else "Or choose an instructor:"
    st.caption(_greet_lbl)
    _inst_cols = st.columns(len(_instructors))
    for _i, _inst in enumerate(_instructors):
        _short = _inst["name"].replace(" (sample)", "")
        with _inst_cols[_i]:
            if st.button(_short, key=f"inst_{_i}", use_container_width=True):
                st.session_state.pending_input = (
                    f"أبغى موعد مع {_short}" if _ui_lang == "AR"
                    else f"I want to book with {_short}"
                )
                st.rerun()
    st.caption("أو جرّب مثال:" if _ui_lang == "AR" else "Or try an example:")
    _examples = [
        # A5: replaced بكرة with الأحد القادم (Dr. Sara has Sunday 09:00-12:00)
        "موعد مع د. سارة الأحد القادم الساعة 10 عشان سؤال في الواجب",
        "Book Dr. Khalid next Monday at 10:30 about my project",
        "I need to meet Dr. Lama next Thursday at 11 about my code",
    ]
    _ex_cols = st.columns(3)
    for _i, _ex in enumerate(_examples):
        with _ex_cols[_i]:
            if st.button(_ex, key=f"ex_{_i}", use_container_width=True):
                st.session_state.pending_input = _ex
                st.rerun()

# ── quick replies after suggest: one button per nearest time ──────────────────
elif _state.get("step") == "suggest":
    _nearest = st.session_state.get("suggested_times", [])
    if _nearest:
        _pick_lbl = "اختر وقتاً متاحاً:" if _ui_lang == "AR" else "Choose an available time:"
        st.caption(_pick_lbl)
        _t_cols = st.columns(min(len(_nearest), 4))
        for _i, _t in enumerate(_nearest):
            with _t_cols[_i % len(_t_cols)]:
                if st.button(_t, key=f"time_{_i}", use_container_width=True):
                    st.session_state.pending_input = _t
                    st.rerun()
    _another_lbl = "يوم آخر" if _ui_lang == "AR" else "Another day"
    if st.button(_another_lbl, key="time_another"):
        # N5: handle Another day in Python — no LLM call
        st.session_state.pending_button_action = "another_day"
        st.session_state.pending_button_text   = _another_lbl
        st.rerun()

# ── quick replies after confirm: amber Confirm + Edit ─────────────────────────
elif _state.get("step") == "confirm":
    _cc1, _cc2 = st.columns(2)
    with _cc1:
        _confirm_lbl = "تأكيد الحجز" if _ui_lang == "AR" else "Confirm Booking"
        if st.button(_confirm_lbl, type="primary", key="btn_confirm", use_container_width=True):
            st.session_state.pending_input = "نعم" if _ui_lang == "AR" else "yes"
            st.rerun()
    with _cc2:
        _edit_lbl = "تعديل" if _ui_lang == "AR" else "Edit"
        if st.button(_edit_lbl, key="btn_edit", use_container_width=True):
            # A1: handle Edit in Python — no LLM call
            st.session_state.pending_button_action = "edit"
            st.session_state.pending_button_text   = _edit_lbl
            st.rerun()

# ── chat input + pending-input resolution ────────────────────────────────────
_is_done = st.session_state.done
if _is_done:
    _done_ph = "ابدأ حجز جديد…" if _ui_lang == "AR" else "Start a new booking…"
    st.chat_input(_done_ph, disabled=True)
else:
    _ph = _placeholder_for_step(_state, _ui_lang)
    _typed = st.chat_input(_ph)

    # --- handle button-only actions (no LLM call needed) ---
    _btn_action = st.session_state.pop("pending_button_action", None)
    _btn_text   = st.session_state.pop("pending_button_text", "")

    if _btn_action == "edit":
        # A1: Edit button — just show ask_what_to_change, no LLM
        lang = _ui_lang
        with st.chat_message("user"):
            st.markdown('<span class="mw-user" style="display:none"></span>',
                        unsafe_allow_html=True)
            _render_reply(_btn_text, lang)
        st.session_state.messages.append({"role": "user", "content": _btn_text, "lang": lang})
        st.session_state.booking_state["confirmed"]   = False
        st.session_state.booking_state["asking_for"]  = None
        st.session_state.booking_state["step"]        = "ask"
        st.session_state.last_changed = None
        _reply = ask_what_to_change(lang)
        with st.chat_message("assistant", avatar=_BOT_AVATAR):
            _render_reply(_reply, lang)
        st.session_state.messages.append({"role": "assistant", "content": _reply, "lang": lang})
        st.rerun()

    elif _btn_action == "another_day":
        # N5: Another day button — clear date/time, ask for date, no LLM
        lang = _ui_lang
        with st.chat_message("user"):
            st.markdown('<span class="mw-user" style="display:none"></span>',
                        unsafe_allow_html=True)
            _render_reply(_btn_text, lang)
        st.session_state.messages.append({"role": "user", "content": _btn_text, "lang": lang})
        st.session_state.booking_state["date"]        = None
        st.session_state.booking_state["time"]        = None
        st.session_state.booking_state["confirmed"]   = False
        st.session_state.booking_state["asking_for"]  = "date"
        st.session_state.booking_state["step"]        = "ask"
        st.session_state.suggested_times              = []
        st.session_state.last_changed                 = None
        import src.messages as _msgs
        _reply = _msgs.ask_slot("date", lang)
        with st.chat_message("assistant", avatar=_BOT_AVATAR):
            _render_reply(_reply, lang)
        st.session_state.messages.append({"role": "assistant", "content": _reply, "lang": lang})
        st.rerun()

    else:
        _pending    = st.session_state.pop("pending_input", None)
        user_input  = (_typed or _pending)

        if user_input is not None:
            user_input = user_input.strip()

            # --- input validation ---
            if not user_input:
                _warn = ("يرجى كتابة رسالة قبل الإرسال."
                         if _ui_lang == "AR"
                         else "Please type a message before sending.")
                st.warning(_warn)
                st.stop()

            if len(user_input) > _MAX_INPUT_CHARS:
                if _ui_lang == "AR":
                    _warn = f"رسالتك طويلة جداً ({len(user_input)} حرفاً). الحد الأقصى {_MAX_INPUT_CHARS} حرفاً."
                else:
                    _warn = f"Your message is too long ({len(user_input)} chars). Max {_MAX_INPUT_CHARS}."
                st.warning(_warn)
                st.stop()

            # A8: stable language detection
            lang = turn_language(user_input, st.session_state.booking_state)
            st.session_state.booking_state["language"] = lang

            # A9: close the cancel box when any message is processed
            st.session_state.confirm_cancel = False

            # Clear last_changed before processing the new message
            st.session_state.last_changed = None

            today = str(date.today())
            st.session_state.booking_state["_today"] = today

            # Snapshot of slots before this message (to detect corrections)
            _old_slots = {s: st.session_state.booking_state.get(s) for s in _REQUIRED_SLOTS}

            # --- show user message immediately ---
            with st.chat_message("user"):
                st.markdown('<span class="mw-user" style="display:none"></span>',
                            unsafe_allow_html=True)
                _render_reply(user_input, lang)
            st.session_state.messages.append({"role": "user", "content": user_input, "lang": lang})

            # --- call LLM + run dialogue logic ---
            _spinner_msg = ("جاري التحقق من المواعيد…"
                            if lang == "AR"
                            else "Checking availability…")
            step = "ask"
            _correction_text = ""
            _html_to_store: str | None = None
            _json_to_store: str | None = None

            with st.chat_message("assistant", avatar=_BOT_AVATAR):
                with st.spinner(_spinner_msg):
                    reply = llm_error(lang)
                    action: dict = {}
                    try:
                        extraction = extract(
                            user_input,
                            st.session_state.booking_state,
                            today,
                            prompt_version="v2",
                        )
                        intent  = extraction["intent"]
                        updates = extraction["updates"]

                        # A2: off_topic / cancel must never carry values
                        if intent in ("off_topic", "cancel"):
                            updates = {}

                        # A12: work on a local copy; assign to session state only after success
                        _working_state = dict(st.session_state.booking_state)
                        _working_state, errors = apply_updates(_working_state, updates)

                        action = next_action(_working_state, intent, errors)
                        reply  = action["reply"]
                        step   = action["step"]
                        _working_state["step"] = step

                        # Only assign after next_action succeeds (A12)
                        st.session_state.booking_state = _working_state

                        # Store nearest times so suggest buttons can render on rerun
                        if step == "suggest":
                            st.session_state.suggested_times = action.get("nearest", [])
                        else:
                            st.session_state.suggested_times = []

                        if step in ("booked", "cancelled"):
                            st.session_state.done = True
                            # A9: close cancel box
                            st.session_state.confirm_cancel = False

                        # A6: detect ALL changed slots (only those with a previous value)
                        _new_slots = {s: st.session_state.booking_state.get(s)
                                      for s in _REQUIRED_SLOTS}
                        _changed_in_turn = [
                            s for s in _REQUIRED_SLOTS
                            if (_old_slots[s] is not None
                                and _new_slots[s] is not None
                                and _new_slots[s] != _old_slots[s])
                        ]
                        st.session_state.last_changed = _changed_in_turn if _changed_in_turn else None
                        for _cs in _changed_in_turn:
                            _cv = _new_slots[_cs]
                            _cl = (_SLOT_LABELS_AR if lang == "AR" else _SLOT_LABELS_EN).get(_cs, _cs)
                            st.toast(
                                f"{'تم تغيير' if lang == 'AR' else 'Updated'} {_cl}"
                                f" -> {_cv}"
                            )

                    except LLMModelNotSetError as e:
                        reply = model_not_set_error(lang)
                        print(f"[Mawid] LLMModelNotSetError: {e}")

                    except LLMKeyError as e:
                        reply = key_error(lang)
                        print(f"[Mawid] LLMKeyError: {e}")

                    except LLMRateLimitError as e:
                        reply = rate_limited(lang)
                        print(f"[Mawid] LLMRateLimitError: {e}")

                    except LLMError as e:
                        reply = llm_error(lang)
                        print(f"[Mawid] LLMError: {e}")

                    except BookingDataError as e:
                        reply = storage_damaged(lang)
                        print(f"[Mawid] BookingDataError: {e}")

                    except BookingError as e:
                        reply = storage_error(lang)
                        print(f"[Mawid] BookingError: {e}")

                    except ExtractionError as e:
                        reply = unreadable_reply(lang)
                        print(f"[Mawid] ExtractionError: {e}")

                    except Exception as e:
                        reply = llm_error(lang)
                        print(f"[Mawid] Unexpected error: {type(e).__name__}: {e}")

                # A6: Correction prefix for ALL changed slots
                _last_chg = st.session_state.last_changed
                if _last_chg and step not in ("reask", "suggest"):
                    _changed_list = _last_chg if isinstance(_last_chg, list) else [_last_chg]
                    _cls_names = [(_SLOT_LABELS_AR if lang == "AR" else _SLOT_LABELS_EN).get(s, s)
                                  for s in _changed_list]
                    _cvs = [st.session_state.booking_state.get(s, "") for s in _changed_list]
                    if lang == "AR":
                        _parts = [f"{n} إلى {v}" for n, v in zip(_cls_names, _cvs)]
                        _correction_text = (
                            f"تمام، غيّرت {' و'.join(_parts)} وباقي البيانات كما هي."
                        )
                    else:
                        _parts = [f"{n} to {v}" for n, v in zip(_cls_names, _cvs)]
                        _correction_text = (
                            f"Done, I updated {' and '.join(_parts)} — everything else stays the same."
                        )
                    _render_reply(_correction_text, lang)

                # A7: Render reply as HTML card in conversation language
                if step == "confirm":
                    _fields = _build_summary_fields(st.session_state.booking_state, lang)
                    _html_to_store = summary_card_html(_fields, lang)
                    st.markdown(_html_to_store, unsafe_allow_html=True)
                elif step == "booked":
                    _bk_id = st.session_state.booking_state.get("booking_id", "")
                    _fields = _build_summary_fields(st.session_state.booking_state, lang)
                    _html_to_store = saved_card_html(_fields, _bk_id, lang)
                    st.markdown(_html_to_store, unsafe_allow_html=True)
                    _json_to_store = _extract_json_str(reply)
                    if _json_to_store:
                        st.code(_json_to_store, language="json")
                elif step in ("reask", "suggest"):
                    _err_parts = reply.split("\n", 1)
                    _err_headline = _err_parts[0]
                    _err_detail = _err_parts[1].replace("\n", " ") if len(_err_parts) > 1 else ""
                    _html_to_store = error_card_html(_err_headline, _err_detail)
                    st.markdown(_html_to_store, unsafe_allow_html=True)
                else:
                    _render_reply(reply, lang)

            _msg_dict: dict = {"role": "assistant", "content": reply, "lang": lang}
            if _html_to_store:
                _msg_dict["html"] = _html_to_store
            if _correction_text:
                _msg_dict["correction_text"] = _correction_text
            if _json_to_store:
                _msg_dict["json_code"] = _json_to_store
            st.session_state.messages.append(_msg_dict)
            st.rerun()

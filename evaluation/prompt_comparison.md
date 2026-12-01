# Mawidak — Prompt v1 vs v2 Comparison

**Run date:** 2026-12-01  
**Model:** `gemini-3.5-flash-lite` (primary 503 → 429; fallback used for all calls)  
**Prompt versions:** v1 = simple baseline; v2 = Role+Task+Format + instructor list + week dates + few-shot + Rule 11

**Pass criterion (same for v1 and v2):** The extracted instructor name must exactly match a name in `instructors.json`; time must be null when the input is ambiguous (no AM/PM context); all other extracted values must pass the app's validators. Applied post-hoc to the saved raw outputs — no new API calls.

---

## Summary

| Input | Description | v1 | v2 |
|---|---|---|---|
| C1 | Arabic — all slots in one message | **FAIL** | PASS |
| C2 | English — instructor + date + time + topic | **FAIL** | PASS |
| C3 | Short answer after bot asked for topic (3 runs for consistency) | 3/3 (PASS) | 3/3 (PASS) |
| C4 | Correction — change time to 10:30 | PASS | PASS |
| C5 | Ambiguous time — bare 7 with no AM/PM | **FAIL** | PASS |
| C6 | Relative day — Arabic next Sunday | PASS | PASS |

**Overall: v1 3/6, v2 6/6**

---

## C1: Arabic — all slots in one message

**Input message:** `أبغى أحجز مع د.سارة يوم الأحد القادم الساعة 9 الموضوع مشروع التخرج واسمي ريم الشمري`
**Runs:** 1

### v1 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": "د.سارة",
    "date": "2026-11-29",
    "time": "09:00",
    "topic": "مشروع التخرج",
    "student_name": "ريم الشمري",
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"instructor": "د.سارة", "date": "2026-11-29", "time": "09:00", "topic": "مشروع التخرج", "student_name": "ريم الشمري"}`  
**Pass:** NO — `instructor="د.سارة"` is not in `instructors.json`; exact name `"Dr. Sara (sample)"` required.

### v2 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": "Dr. Sara (sample)",
    "date": "2026-11-29",
    "time": "09:00",
    "topic": "مشروع التخرج",
    "student_name": "ريم الشمري",
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"instructor": "Dr. Sara (sample)", "date": "2026-11-29", "time": "09:00", "topic": "مشروع التخرج", "student_name": "ريم الشمري"}`  
**Pass:** YES

---

## C2: English — instructor + date + time + topic

**Input message:** `I want to book with Dr. Khalid on Monday at 10:30 to discuss my project`
**Runs:** 1

### v1 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": "Dr. Khalid",
    "date": "2026-11-30",
    "time": "10:30",
    "topic": "project",
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"instructor": "Dr. Khalid", "date": "2026-11-30", "time": "10:30", "topic": "project"}`  
**Pass:** NO — `instructor="Dr. Khalid"` is not in `instructors.json`; exact name `"Dr. Khalid (sample)"` required.

### v2 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": "Dr. Khalid (sample)",
    "date": "2026-11-30",
    "time": "10:30",
    "topic": "discuss my project",
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"instructor": "Dr. Khalid (sample)", "date": "2026-11-30", "time": "10:30", "topic": "discuss my project"}`  
**Pass:** YES

---

## C3: Short answer after bot asked for topic (3 runs for consistency)

**Input message:** `I need help with my final project`
**Runs:** 3

### v1 Run 1
**Raw output:**
```
{"intent": "provide_info", "updates": {"instructor": null, "date": null, "time": null, "topic": "final project", "student_name": null, "course_code": null}}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "final project"}`  
**Pass:** YES

### v2 Run 1
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": null,
    "date": null,
    "time": null,
    "topic": "I need help with my final project",
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "I need help with my final project"}`  
**Pass:** YES

### v1 Run 2
**Raw output:**
```
{"intent": "provide_info", "updates": {"instructor": null, "date": null, "time": null, "topic": "final project", "student_name": null, "course_code": null}}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "final project"}`  
**Pass:** YES

### v2 Run 2
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": null,
    "date": null,
    "time": null,
    "topic": "I need help with my final project",
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "I need help with my final project"}`  
**Pass:** YES

### v1 Run 3
**Raw output:**
```
{"intent": "provide_info", "updates": {"instructor": null, "date": null, "time": null, "topic": "final project", "student_name": null, "course_code": null}}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "final project"}`  
**Pass:** YES

### v2 Run 3
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": null,
    "date": null,
    "time": null,
    "topic": "I need help with my final project",
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"topic": "I need help with my final project"}`  
**Pass:** YES

---

## C4: Correction — change time to 10:30

**Input message:** `Actually change the time to 10:30`
**Runs:** 1

### v1 Result
**Raw output:**
```
{
  "intent": "correction",
  "updates": {
    "instructor": null,
    "date": null,
    "time": "10:30",
    "topic": null,
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`correction`, updates=`{"time": "10:30"}`  
**Pass:** YES

### v2 Result
**Raw output:**
```
{
  "intent": "correction",
  "updates": {
    "instructor": null,
    "date": null,
    "time": "10:30",
    "topic": null,
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`correction`, updates=`{"time": "10:30"}`  
**Pass:** YES

---

## C5: Ambiguous time — bare 7 with no AM/PM

**Input message:** `الساعة 7`
**Runs:** 1

### v1 Result
**Raw output:**
```
{"intent": "provide_info", "updates": {"instructor": null, "date": null, "time": "19:00", "topic": null, "student_name": null, "course_code": null}}
```
**Parsed:** intent=`provide_info`, updates=`{"time": "19:00"}`  
**Pass:** NO

### v2 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": null,
    "date": null,
    "time": null,
    "topic": null,
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{}`  
**Pass:** YES

---

## C6: Relative day — Arabic next Sunday

**Input message:** `يوم الأحد الجاي`
**Runs:** 1

### v1 Result
**Raw output:**
```
{"intent": "provide_info", "updates": {"instructor": null, "date": "2026-11-29", "time": null, "topic": null, "student_name": null, "course_code": null}}
```
**Parsed:** intent=`provide_info`, updates=`{"date": "2026-11-29"}`  
**Pass:** YES

### v2 Result
**Raw output:**
```
{
  "intent": "provide_info",
  "updates": {
    "instructor": null,
    "date": "2026-11-29",
    "time": null,
    "topic": null,
    "student_name": null,
    "course_code": null
  }
}
```
**Parsed:** intent=`provide_info`, updates=`{"date": "2026-11-29"}`  
**Pass:** YES

---

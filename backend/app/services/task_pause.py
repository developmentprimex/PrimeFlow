from datetime import date, timedelta

from fastapi import HTTPException

TASK_PAUSE_BACKGROUND = "#CBD2DA"
TASK_PAUSE_FOREGROUND = "#445161"
TASK_PAUSE_ACCENT = "#64748B"
TASK_PAUSE_LABEL = "[Pauzë]"
PAUSED_ROW_LABEL = "PAUZË"
_REPORT_TEXT_TRANSLATION = str.maketrans({"|": "¦", "[": "［", "]": "］"})


def is_paused_report_task(task: dict) -> bool:
    status = str(task.get("status") or "").upper()
    return not task.get("isDone") and status not in {"DONE", "COMPLETED"} and (
        bool(task.get("is_paused")) or status == "PAUSED"
    )


def pause_on_day(periods: list[dict[str, str]] | None, day: date) -> dict[str, str] | None:
    day_key = day.isoformat()
    return next(
        (period for period in periods or []
         if period["from"] <= day_key <= period["until"]),
        None,
    )


def pause_until_on_day(periods: list[dict[str, str]] | None, day: date) -> date | None:
    period = pause_on_day(periods, day)
    return date.fromisoformat(period["until"]) if period else None


def pause_label_on_day(periods: list[dict[str, str]] | None, day: date, *, include_comment: bool = True) -> str:
    period = pause_on_day(periods, day)
    if period is None:
        return ""
    first, last = (date.fromisoformat(period[key]) for key in ("from", "until"))
    details = [f"{first:%d.%m.%Y} – {last:%d.%m.%Y}"]
    details.extend(
        f"{label}: {' '.join(period[key].translate(_REPORT_TEXT_TRANSLATION).split())}"
        for key, label in (("reason", "Arsyeja"), ("comment", "Komenti"))
        if period.get(key) and (include_comment or key != "comment")
    )
    return f"{TASK_PAUSE_LABEL} {' · '.join(details)}"


def task_title_with_pause(title: str, periods: list[dict[str, str]] | None, day: date) -> str:
    pause_label = pause_label_on_day(periods, day)
    return f"{title} {pause_label}" if pause_label else title


def validate_pause_explanation(days: int | None, comment: str | None) -> None:
    if days is not None and not (comment or "").strip():
        raise HTTPException(422, detail="Plotëso komentin e pauzës.")


def pause_starts_today(days: int | None, start: date | None, today: date) -> bool:
    return days is not None and (start is None or start == today)


def update_pause_periods(
    periods: list[dict[str, str]] | None, day: date, days: int | None,
    *, start: date | None = None, reason: str | None = None, comment: str | None = None,
) -> list[dict[str, str]]:
    validate_pause_explanation(days, comment)
    if start is not None and (days is None or start < day):
        raise HTTPException(422, detail="Pauza mund të fillojë nga sot dhe duhet të ketë një datë mbarimi.")
    day_key = day.isoformat()
    previous_day = (day - timedelta(days=1)).isoformat()
    history = [
        {**period, "until": min(period["until"], previous_day)}
        for period in periods or [] if period["from"] < day_key
    ]
    if days is not None:
        start = start or day
        try:
            until = start + timedelta(days=days - 1)
        except OverflowError:
            raise HTTPException(422, detail="Data e mbarimit të pauzës është e pavlefshme.") from None
        reason = (reason or "").strip()
        history.append({
            "from": start.isoformat(), "until": until.isoformat(),
            "comment": (comment or "").strip(),
            **({"reason": reason} if reason else {}),
        })
    return history

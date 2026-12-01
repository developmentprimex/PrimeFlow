from datetime import date, timedelta

from fastapi import HTTPException

TASK_PAUSE_BACKGROUND = "#F1F3F5"
TASK_PAUSE_ACCENT = "#64748B"
TASK_PAUSE_LABEL = "[Pauzë]"
_REPORT_TEXT_TRANSLATION = str.maketrans({"|": "¦", "[": "［", "]": "］"})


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


def pause_label_on_day(periods: list[dict[str, str]] | None, day: date) -> str:
    period = pause_on_day(periods, day)
    if period is None:
        return ""
    details = [f"{label}: {' '.join(period[key].translate(_REPORT_TEXT_TRANSLATION).split())}"
               for key, label in (("reason", "Arsyeja"), ("comment", "Komenti")) if period.get(key)]
    return f"{TASK_PAUSE_LABEL} {' · '.join(details)}" if details else TASK_PAUSE_LABEL


def task_title_with_pause(title: str, periods: list[dict[str, str]] | None, day: date) -> str:
    pause_label = pause_label_on_day(periods, day)
    return f"{title} {pause_label}" if pause_label else title


def validate_pause_explanation(days: int | None, reason: str | None, comment: str | None) -> None:
    if days is not None and (not (reason or "").strip() or not (comment or "").strip()):
        raise HTTPException(422, detail="Plotëso arsyen dhe komentin e pauzës.")


def update_pause_periods(
    periods: list[dict[str, str]] | None, day: date, days: int | None,
    *, reason: str | None = None, comment: str | None = None,
) -> list[dict[str, str]]:
    validate_pause_explanation(days, reason, comment)
    day_key = day.isoformat()
    previous_day = (day - timedelta(days=1)).isoformat()
    history = [
        {**period, "until": min(period["until"], previous_day)}
        for period in periods or [] if period["from"] < day_key
    ]
    if days is not None:
        history.append({
            "from": day_key, "until": (day + timedelta(days=days - 1)).isoformat(),
            "reason": (reason or "").strip(), "comment": (comment or "").strip(),
        })
    return history

from __future__ import annotations

import re


EMAIL_TASK_TITLE_RE = re.compile(r"\bEM\b", re.IGNORECASE)
EIGHT_AM_TITLE_RE = re.compile(r"\b0?8:00\b")


def task_title_heading(title: str | None) -> str:
    return next((line.strip() for line in (title or "").splitlines() if line.strip()), "")


def title_has_eight_am_indicator(
    title: str | None, *, is_system_task: bool = False
) -> bool:
    """Recognize 08:00 and standalone EM on the first nonblank line."""
    value = task_title_heading(title)
    return bool(
        EIGHT_AM_TITLE_RE.search(value)
        or (not is_system_task and EMAIL_TASK_TITLE_RE.search(value))
    )


def normalize_email_task_title(
    title: str | None, *, is_system_task: bool = False
) -> str:
    """Add one visible 08:00 prefix to a non-system standalone-EM task title."""
    normalized = (title or "").strip()
    heading = task_title_heading(normalized)
    if (
        not is_system_task
        and EMAIL_TASK_TITLE_RE.search(heading)
        and not EIGHT_AM_TITLE_RE.search(heading)
    ):
        return f"08:00 {normalized}"
    return normalized

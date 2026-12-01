from __future__ import annotations

import re


EMAIL_TASK_TITLE_RE = re.compile(r"\bEM\b", re.IGNORECASE)
EIGHT_AM_TITLE_RE = re.compile(r"\b0?8:00\b")


def title_has_eight_am_indicator(
    title: str | None, *, is_system_task: bool = False, eight_am_override: bool | None = None
) -> bool:
    """Recognize explicit 08:00 markers and non-system standalone EM markers."""
    if eight_am_override is not None:
        return eight_am_override
    value = title or ""
    return bool(
        EIGHT_AM_TITLE_RE.search(value)
        or (not is_system_task and EMAIL_TASK_TITLE_RE.search(value))
    )


def normalize_email_task_title(
    title: str | None, *, is_system_task: bool = False, eight_am_override: bool | None = None
) -> str:
    """Render the 08:00 prefix according to the manual choice or the existing title rule."""
    normalized = (title or "").strip()
    if eight_am_override is False:
        return re.sub(r"^0?8:00[ \t]+(?=\S)", "", normalized, count=1)
    if eight_am_override is True:
        return normalized
    if (
        not is_system_task
        and EMAIL_TASK_TITLE_RE.search(normalized)
        and not EIGHT_AM_TITLE_RE.search(normalized)
    ):
        return f"08:00 {normalized}"
    return normalized

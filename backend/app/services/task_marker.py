"""Save symbols independently on notes and on each assignee's task copy."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.services.ga_identity import is_ga_email
from app.services.task_pause import pause_starts_today

ONE_H_MARKER_SYMBOLS = {
    "EXCLAMATION": "!",
    "DOUBLE_EXCLAM": "!!",
    "CLIENT_URGENT": "!!!",
    "SHARE": "SHARE",
    "QUESTION": "?",
    "KA": "KA",
    "GENT": "GENT",
    "F": "F",
    "BZ1N1": "BZ1N1",
    "M2": "M2",
    "M3": "M3",
    "M2_M3": "M2/3",
    "FLAG": "GA",
    "MONITOR": "👁",
    "CLOSE": "X",
}


def one_h_marker_label(marker: str | None, marker_by_ga: bool = False) -> str:
    symbol = " + ".join(ONE_H_MARKER_SYMBOLS.get(part, "") for part in (marker or "").strip().upper().split(",") if part in ONE_H_MARKER_SYMBOLS)
    return f"({symbol})" if symbol and marker_by_ga else symbol


def effective_marker_date(view_date: date, now: datetime | None = None) -> date:
    """Return the requested calendar date; task symbols no longer auto-refresh."""
    return view_date


def current_effective_marker_date(now: datetime | None = None) -> date:
    if now is None:
        now = datetime.now(ZoneInfo(settings.APP_TIMEZONE))
    return now.date()


def marker_is_by_ga(actor_email: str | None) -> bool:
    return is_ga_email(actor_email)


def normalize_marker_comment(marker: str | None, comment: str | None) -> str | None:
    normalized = (comment or "").strip()
    return normalized or None


def historical_marker_for_day(rows, target_date: date) -> tuple[str | None, bool, str | None] | None:
    """Resolve the last manual marker change effective on or before a day."""
    applicable = [row for row in rows if row.marker_date <= target_date]
    if not applicable:
        return None
    latest = max(applicable, key=lambda row: row.marker_date)
    marker = latest.one_h_marker
    return (
        marker,
        bool(marker and latest.one_h_marker_by_ga),
        latest.one_h_marker_comment,
    )


def active_one_h_marker(item, report_date=None, now=None) -> str | None:
    """Return the saved symbol until a user manually changes or removes it."""
    return getattr(item, "one_h_marker", None)


def active_one_h_marker_comment(item) -> str | None:
    return None if getattr(item, "marker_discussed_at", None) else getattr(item, "one_h_marker_comment", None)


def visible_one_h_marker_comment(task, comment: str | None) -> str | None:
    if getattr(task, "marker_discussed_at", None) and (comment or "").strip() == (task.one_h_marker_comment or "").strip():
        return None
    return comment


def marker_edit_comment(task: Task, marker_comment: str | None) -> str | None:
    # Editors outside My View submit an empty field when the existing comment
    # is discussed. Comment-only edits can still replace or remove it explicitly.
    if marker_comment is None and getattr(task, "marker_discussed_at", None):
        return task.one_h_marker_comment
    return marker_comment


def active_one_h_marker_by_ga(item, report_date=None, now=None) -> bool:
    return bool(active_one_h_marker(item, report_date, now) and getattr(item, "one_h_marker_by_ga", False))


async def sync_note_task_marker(
    db: AsyncSession, note: GaNote | PlanNote, marker: str | None, *, actor_email: str | None = None,
    marker_comment: str | None = None,
) -> None:
    marker_date = current_effective_marker_date()
    marker_by_ga = bool(marker and marker_is_by_ga(actor_email))
    marker_comment = normalize_marker_comment(marker, marker_comment)
    previous_comment = note.one_h_marker_comment
    changed = (note.one_h_marker, note.one_h_marker_comment) != (marker, marker_comment)
    note.one_h_marker = marker
    note.one_h_marker_date = marker_date
    note.one_h_marker_by_ga = marker_by_ga
    note.one_h_marker_comment = marker_comment
    if changed:
        from app.services.task_marker_comment_title import sync_comment_title

        await sync_comment_title(db, [], previous_comment, marker_comment, source_note=note)


async def sync_task_marker(
    db: AsyncSession, task: Task, marker: str | None, *, actor_email: str | None = None,
    marker_comment: str | None = None,
) -> None:
    marker_date = current_effective_marker_date()
    marker_by_ga = bool(marker and marker_is_by_ga(actor_email))
    marker_comment = normalize_marker_comment(marker, marker_comment)
    previous_comment = task.one_h_marker_comment
    marker_comment = marker_edit_comment(task, marker_comment)
    previous_symbol = (
        one_h_marker_label(task.one_h_marker, task.one_h_marker_by_ga)
        if task.one_h_marker != marker else None
    )
    changed = (task.one_h_marker, task.one_h_marker_comment) != (marker, marker_comment)
    task.one_h_marker = marker
    task.one_h_marker_date = marker_date
    task.one_h_marker_by_ga = marker_by_ga
    task.one_h_marker_comment = marker_comment
    if changed:
        await _record_task_marker_edit(db, task, previous_comment, actor_email, previous_symbol)


async def sync_task_marker_comment(db, task, comment, *, actor_email=None):
    previous_comment = task.one_h_marker_comment
    if previous_comment == comment:
        return
    task.one_h_marker_comment = comment
    await _record_task_marker_edit(db, task, previous_comment, actor_email)


async def _record_task_marker_edit(db, task, previous_comment, actor_email, previous_symbol=None):
    from app.services.marker_comments import record_marker_change
    from app.services.task_marker_comment_title import update_comment_in_title

    comment = task.one_h_marker_comment
    follows_discussion = previous_comment != comment and bool(task.marker_discussed_at)
    if previous_comment != comment:
        if follows_discussion:
            task.title = update_comment_in_title(task.title, None, previous_comment)
        task.title = update_comment_in_title(
            task.title, None if follows_discussion else previous_comment, comment, keep_history=True,
        )
        task.marker_discussed_at = None
        task.marker_discussed_by = None
        task.marker_discussed_title = None
    await record_marker_change(
        db, [task], marker=task.one_h_marker, comment=comment, actor_email=actor_email,
        previous_comment=previous_comment, previous_symbol=previous_symbol, starts_new_comment=follows_discussion,
    )


async def sync_note_assignee_markers(db, tasks, states, *, actor_email=None):
    """Apply only explicitly edited per-assignee markers, with normal side effects."""
    today = datetime.now(ZoneInfo(settings.REALIZATION_TIMEZONE)).date()
    by_assignee = {task.assigned_to: task for task in tasks if task.is_active}
    for state in states or []:
        task = by_assignee.get(state.assignee_id)
        if task is None:
            continue
        fields = state.model_fields_set
        marker = state.one_h_marker if "one_h_marker" in fields else task.one_h_marker
        pause_days = state.pause_days or (1 if state.status == "PAUSED" else None)
        if pause_starts_today(pause_days, state.pause_from, today):
            marker = None
        comment = state.one_h_marker_comment if "one_h_marker_comment" in fields else task.one_h_marker_comment
        if (marker, normalize_marker_comment(marker, comment)) != (task.one_h_marker, task.one_h_marker_comment):
            await sync_task_marker(db, task, marker, marker_comment=comment, actor_email=actor_email)


def note_bundle_marker_update(note, payload, tasks) -> tuple[bool, str | None]:
    """Top-level fields edit the note; assignee fields edit their own tasks."""
    if "one_h_marker" in payload.model_fields_set and payload.one_h_marker != active_one_h_marker(note):
        return True, payload.one_h_marker
    if "one_h_marker_comment" in payload.model_fields_set:
        shared_marker = payload.one_h_marker if "one_h_marker" in payload.model_fields_set else active_one_h_marker(note)
        if normalize_marker_comment(shared_marker, payload.one_h_marker_comment) != getattr(note, "one_h_marker_comment", None):
            return True, shared_marker
    return False, None

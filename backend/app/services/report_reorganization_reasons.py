from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from unicodedata import normalize
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.task import Task
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.models.user import User
from app.services.daily_realization_events import postponement_explanation_from_events
from app.services.daily_rlz_compliance import REASON_LABELS
from app.services.morning_task_follow_up import local_task_day, morning_task_groups
from app.services.note_markup import NOTE_MARK_TOKEN_RE
from app.services.task_title_rules import task_title_heading

REORGANIZATION_REASONS = "reorganization_reasons"
REMOVED_REORGANIZATION_REASONS = "removed_reorganization_reasons"
REASONS_TITLE = "ARSYET E DETYRAVE"
REASONS_SEPARATOR = f"\n\n{REASONS_TITLE}:\n"
REORGANIZATION_TITLE = "A KA RIORGANIZIM?"
ReorganizationReport = Literal["M1", "M2", "M3"]
_REASON_WINDOW_START = {"M1": time(16, 30), "M2": time(8), "M3": time(11, 45)}
_TASK_SCHEDULE = (
    Task.start_date, Task.due_date, Task.finish_period, Task.is_deadline_important,
    Task.system_template_origin_id, Task.system_task_slot_id,
)
REASON_COLUMNS = (
    ("day", "DATA", 10),
    ("person", "PERSONI", 22),
    ("title", "TITULLI", 40),
    ("reason", "ARSYEJA", 24),
    ("comment", "KOMENTI", 32),
)


def _qualifies_for_reorganization(
    day: date, report: ReorganizationReport, title: str,
    start_date, due_date, finish_period, deadline_important, template_id, slot_id,
) -> bool:
    period = str(finish_period or "").strip().upper()
    if report == "M2" and period != "AM":
        return False
    due_day = local_task_day(due_date)
    if due_day == day and (report == "M3" or period in {"AM", "AM/PM"}):
        return True
    return bool(morning_task_groups(
        day, start_date=start_date, due_date=due_date, title=title,
        is_system_task=bool(template_id or slot_id), deadline_important=deadline_important,
        finish_period="AM" if report == "M3" else period,
    ))


async def load_reorganization_reasons(
    db: AsyncSession, day: date, cutoff: datetime, *, report: ReorganizationReport,
    department_id: UUID | None = None,
) -> list[dict[str, str]]:
    from app.services.primeflow_report import report_timezone

    local_tz = report_timezone()
    first_day = day - timedelta(days=1) if report == "M1" else day
    start = datetime.combine(first_day, _REASON_WINDOW_START[report], local_tz)
    end = min(cutoff, datetime.combine(day, time.max, local_tz))
    if end < start:
        return []
    author_scope = (User.department_id == department_id,) if department_id is not None else ()
    state = TaskDailyRlzState
    rows = (await db.execute(
        select(cast(state.task_id, String), state.day_date, User.full_name, User.username, User.email,
               Task.title, state.reason_code, state.comment, *_TASK_SCHEDULE)
        .select_from(state)
        .join(Task, Task.id == state.task_id)
        .join(User, User.id == state.user_id)
        .where(
            User.work_staff_filter(), Task.work_staff_filter(),
            *author_scope,
            state.day_date.between(first_day, day),
            state.updated_at.between(start.astimezone(UTC), end.astimezone(UTC)),
            state.reason_code.in_(REASON_LABELS),
        )
    )).all()
    timeline = await _load_audited_postponements(db, start, end, report, author_scope)
    qualifying_moves = {(task_id, reason_day) for task_id, reason_day, *_ in timeline}
    evidence = [
        (task_id, reason_day, full_name or username or email, title, REASON_LABELS[code], (comment or "").strip())
        for task_id, reason_day, full_name, username, email, title, code, comment, *schedule in rows
        if (task_id, reason_day) in qualifying_moves or _qualifies_for_reorganization(reason_day, report, title, *schedule)
    ]
    # A postponement also writes to the daily row, which can be overwritten by a later explanation.
    # Preserve distinct audited reasons while combining the start/due events for the same explanation.
    daily_reasons = {(task_id, reason_day, reason, comment) for task_id, reason_day, _, _, reason, comment in evidence}
    evidence.extend(item for item in timeline if (item[0], item[1], item[4], item[5]) not in daily_reasons)
    evidence.sort(key=lambda item: (item[1], *item[2:], item[0]))
    return [{"day": reason_day.strftime("%d.%m.%Y"), "person": person, "title": title, "reason": reason, "comment": comment}
            for _, reason_day, person, title, reason, comment in evidence]


async def _load_audited_postponements(
    db: AsyncSession, start: datetime, end: datetime, report: ReorganizationReport, author_scope: tuple,
) -> set[tuple]:
    rows = (await db.execute(
        select(AuditLog.id, AuditLog.before, AuditLog.after, AuditLog.created_at, AuditLog.action,
               cast(AuditLog.entity_id, String).label("task_id"), Task.title, User.full_name, User.username, User.email,
               *_TASK_SCHEDULE)
        .select_from(AuditLog)
        .join(Task, Task.id == AuditLog.entity_id)
        .join(User, User.id == AuditLog.actor_user_id)
        .where(
            User.work_staff_filter(), Task.work_staff_filter(),
            *author_scope,
            AuditLog.entity_type == "task",
            AuditLog.action.in_(("task.start_date_changed", "task.due_date_changed")),
            AuditLog.created_at.between(start.astimezone(UTC), end.astimezone(UTC)),
            AuditLog.after["reason_code"].as_string().in_(REASON_LABELS),
        )
    )).all()
    movements = defaultdict(list)
    for event in rows:
        movements[event.task_id, event.created_at].append(event)
    evidence = set()
    for movement in movements.values():
        previous_dates = {event.action.removeprefix("task.").removesuffix("_changed"): event.before.get("value")
                          for event in movement if event.before}
        for event in movement:
            wrote_at = event.created_at
            if wrote_at.tzinfo is None:
                wrote_at = wrote_at.replace(tzinfo=UTC)
            reason_day = wrote_at.astimezone(start.tzinfo).date()
            if not postponement_explanation_from_events([event]) or not _qualifies_for_reorganization(
                reason_day, report, event.title,
                previous_dates.get("start_date", event.start_date), previous_dates.get("due_date", event.due_date),
                event.finish_period, event.is_deadline_important, event.system_template_origin_id, event.system_task_slot_id,
            ):
                continue
            evidence.add((
                event.task_id, reason_day, event.full_name or event.username or event.email,
                event.title, REASON_LABELS[event.after["reason_code"]], (event.after.get("comment") or "").strip(),
            ))
    return evidence


def is_reorganization_question(section: dict[str, str], *, closing: bool = False) -> bool:
    names = {"AKARIORGANIZIM"}
    if closing:
        names.update({"RIORGANIZIMNESER", "AKANEVOJEPERRIORGANIZIM"})
    return any(
        re.sub(r"^(?:MANUAL)?\d*", "", re.sub(r"[^A-Z0-9]+", "", normalize("NFD", (section.get(key) or "").upper()))) in names
        for key in ("section_key", "title")
    )


def _reason_task_title(title: str) -> str:
    return " ".join(task_title_heading(NOTE_MARK_TOKEN_RE.sub("", title)).split())


def _reason_cell(reason: dict[str, str], key: str) -> str:
    from app.services.meetings_report import TECHNICAL_TAG

    return (_reason_task_title(reason[key]) if key == "title" else TECHNICAL_TAG.sub("", reason[key])) or "-"


def _reason_summary(item: dict[str, str]) -> str:
    from app.services.meetings_report import _initials

    return f"{_initials(item['person'])}: {item['reason'].upper()}- {_reason_task_title(item['title']) or '-'}"


def reorganization_comment_lines(reasons: list[dict[str, str]] | None) -> list[str]:
    unique_lines = dict.fromkeys(_reason_summary(item) for item in reasons or [])
    return [f"{index}) {line}" for index, line in enumerate(unique_lines, 1)]


def append_reorganization_summary(body: str, reasons: list[dict[str, str]] | None) -> str:
    summary = reorganization_comment_lines(reasons)
    if not summary:
        return body
    fields = re.split(r"\n(?=\S)", body)
    comment_index = next((i for i, field in enumerate(fields) if field.startswith("KOMENT:")), None)
    if comment_index is None:
        fields.append("KOMENT:")
        comment_index = len(fields) - 1
    fields[comment_index] += "\n " + "\n ".join(summary)
    return "\n".join(fields)


def preserve_removed_reorganization_reasons(fresh: dict, previous: dict | None) -> dict:
    excluded = (previous or {}).get(REMOVED_REORGANIZATION_REASONS) or []
    if not excluded:
        return fresh
    excluded_keys = set(excluded)
    return {
        **fresh,
        REMOVED_REORGANIZATION_REASONS: excluded,
        REORGANIZATION_REASONS: [
            item for item in fresh.get(REORGANIZATION_REASONS) or []
            if _reason_summary(item) not in excluded_keys
        ],
    }


class ReorganizationReasonRemoval(BaseModel):
    person: str
    title: str
    reason: str


async def remove_report_reorganization_reason(
    db: AsyncSession, model, report_id: UUID, field: Literal["generated_snapshot", "data"],
    payload: ReorganizationReasonRemoval,
    *, lock_by_date: Callable[[AsyncSession, date], Awaitable] | None = None,
) -> dict:
    row = await db.get(model, report_id, with_for_update=lock_by_date is None)
    if row is not None and lock_by_date is not None:
        row = await lock_by_date(db, row.report_date)
        if row is not None and row.id == report_id:
            await db.refresh(row)
        else:
            row = None
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    snapshot = getattr(row, field) or {}
    key = _reason_summary(payload.model_dump())
    excluded = snapshot.get(REMOVED_REORGANIZATION_REASONS) or []
    removed = [item for item in snapshot.get(REORGANIZATION_REASONS) or [] if _reason_summary(item) == key]
    if key not in excluded:
        if not removed:
            raise HTTPException(status_code=404, detail="Reason not found in this report")
        excluded = [*excluded, key]
    setattr(row, field, preserve_removed_reorganization_reasons(
        snapshot, {REMOVED_REORGANIZATION_REASONS: excluded},
    ))
    await db.commit()
    return {"removed": removed}


def with_reorganization_reasons(
    sections: list[dict[str, str]], reasons: list[dict[str, str]] | None, *, kind: str,
) -> list[dict[str, str]]:
    from app.services.after_break_report import _ascii_table
    from app.services.meetings_report import with_meetings_reorganization

    if not reasons and kind != "M3":
        return sections
    if kind == "M3":
        sections = with_meetings_reorganization(sections)
    columns = [("NR", 3), *((label, width) for _, label, width in REASON_COLUMNS)]
    rows = [
        [str(index), *(_reason_cell(reason, key).replace("|", "｜") for key, _, _ in REASON_COLUMNS)]
        for index, reason in enumerate(reasons or [], 1)
    ]
    table = "\n".join(_ascii_table(REASONS_TITLE, columns, rows)) if rows else ""
    result = list(sections)
    for index, section in enumerate(result):
        if is_reorganization_question(section, closing=kind == "M3"):
            body = section.get("body", "").partition(REASONS_SEPARATOR)[0]
            body = append_reorganization_summary(body, reasons)
            if kind == "M3":
                body = body.replace("BZ M1:", "BZ M3:", 1)
            result[index] = {**section, "body": "\n\n".join(part for part in (body, table) if part)}
            return result
    return result


def reorganization_reason_blocks(reasons: list[dict[str, str]] | None) -> list[dict]:
    if not reasons:
        return []
    return [
        {"kind": "text", "text": REASONS_TITLE, "level": 3},
        {
            "kind": "table",
            "columns": [(key, label, 4 * width) for key, label, width in REASON_COLUMNS],
            "rows": [
                [
                    {"text": _reason_cell(reason, key), "fill": "#ffffff", "color": "#0f172a",
                     "bold": key == "title", "divider": False}
                    for key, _, _ in REASON_COLUMNS
                ]
                for reason in reasons
            ],
        },
    ]

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from unicodedata import normalize
from zoneinfo import ZoneInfo

from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.task import Task
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.models.user import User
from app.services.daily_realization_events import postponement_explanation_from_events, semantic_local_day
from app.services.daily_rlz_compliance import REASON_LABELS
from app.services.morning_task_follow_up import local_task_day, morning_task_groups

REORGANIZATION_REASONS = "reorganization_reasons"
REASONS_TITLE = "ARSYET E DETYRAVE"
REASONS_SEPARATOR = f"\n\n{REASONS_TITLE}:\n"
REORGANIZATION_TITLE = "A KA RIORGANIZIM?"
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
    day: date, report: Literal["M1", "M2", "M3"], title: str,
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
    db: AsyncSession, day: date, cutoff: datetime, *, report: Literal["M1", "M2", "M3"],
) -> list[dict[str, str]]:
    from app.services.primeflow_report import previous_working_day

    first_day = previous_working_day(day) if report == "M1" else day
    state = TaskDailyRlzState
    rows = (await db.execute(
        select(cast(state.task_id, String), state.day_date, User.full_name, User.username, User.email,
               Task.title, state.reason_code, state.comment, *_TASK_SCHEDULE)
        .select_from(state)
        .join(Task, Task.id == state.task_id)
        .join(User, User.id == state.user_id)
        .where(
            User.work_staff_filter(), Task.work_staff_filter(),
            state.day_date.between(first_day, day),
            state.created_at <= cutoff,
            state.reason_code.in_(REASON_LABELS),
        )
    )).all()
    timeline = await _load_audited_postponements(db, first_day, day, cutoff, report)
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
    db: AsyncSession, first_day: date, day: date, cutoff: datetime, report: Literal["M1", "M2", "M3"],
) -> set[tuple]:
    local_tz = ZoneInfo(settings.REALIZATION_TIMEZONE)
    start = datetime.combine(first_day, time.min, local_tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, local_tz).astimezone(timezone.utc)
    cutoff = cutoff.astimezone(timezone.utc)
    rows = (await db.execute(
        select(AuditLog.id, AuditLog.before, AuditLog.after, AuditLog.created_at, AuditLog.action,
               cast(AuditLog.entity_id, String).label("task_id"), Task.title, User.full_name, User.username, User.email,
               *_TASK_SCHEDULE)
        .select_from(AuditLog)
        .join(Task, Task.id == AuditLog.entity_id)
        .join(User, User.id == AuditLog.actor_user_id)
        .where(
            User.work_staff_filter(), Task.work_staff_filter(),
            AuditLog.entity_type == "task",
            AuditLog.action.in_(("task.start_date_changed", "task.due_date_changed")),
            AuditLog.created_at >= start, AuditLog.created_at < end, AuditLog.created_at <= cutoff,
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
            reason_day = semantic_local_day(event.created_at)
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


def reorganization_comment_lines(reasons: list[dict[str, str]] | None) -> list[str]:
    from app.services.meetings_report import TECHNICAL_TAG, _initials

    return list(dict.fromkeys(
        f"{_initials(item['person'])}: {item['reason'].upper()}- {' '.join(TECHNICAL_TAG.sub('', item['title']).split())}"
        for item in reasons or []
    ))


def with_reorganization_reasons(
    sections: list[dict[str, str]], reasons: list[dict[str, str]] | None, *, kind: str,
) -> list[dict[str, str]]:
    from app.services.after_break_report import _ascii_table
    from app.services.meetings_report import TECHNICAL_TAG, with_meetings_reorganization

    if not reasons and kind != "M3":
        return sections
    if kind == "M3":
        sections = with_meetings_reorganization(sections)
    columns = [("NR", 3), *((label, width) for _, label, width in REASON_COLUMNS)]
    rows = [
        [str(index), *((TECHNICAL_TAG.sub("", reason[key]) or "-").replace("|", "｜") for key, _, _ in REASON_COLUMNS)]
        for index, reason in enumerate(reasons or [], 1)
    ]
    table = "\n".join(_ascii_table(REASONS_TITLE, columns, rows)) if rows else ""
    result = list(sections)
    for index, section in enumerate(result):
        if is_reorganization_question(section, closing=kind == "M3"):
            body = section.get("body", "").partition(REASONS_SEPARATOR)[0]
            summary = reorganization_comment_lines(reasons)
            if summary:
                fields = re.split(r"\n(?=\S)", body)
                comment_index = next((i for i, field in enumerate(fields) if field.startswith("KOMENT:")), None)
                if comment_index is None:
                    fields.append("KOMENT:")
                    comment_index = len(fields) - 1
                fields[comment_index] += "\n " + "\n ".join(summary)
                body = "\n".join(fields)
            if kind == "M3":
                body = body.replace("BZ M1:", "BZ M3:", 1)
            result[index] = {**section, "body": "\n\n".join(part for part in (body, table) if part)}
            return result
    return result


def reorganization_reason_blocks(reasons: list[dict[str, str]] | None) -> list[dict]:
    from app.services.meetings_report import TECHNICAL_TAG

    if not reasons:
        return []
    return [
        {"kind": "text", "text": REASONS_TITLE, "level": 3},
        {
            "kind": "table",
            "columns": [(key, label, 4 * width) for key, label, width in REASON_COLUMNS],
            "rows": [
                [
                    {"text": TECHNICAL_TAG.sub("", reason[key]) or "-", "fill": "#ffffff", "color": "#0f172a",
                     "bold": key == "title", "divider": False}
                    for key, _, _ in REASON_COLUMNS
                ]
                for reason in reasons
            ],
        },
    ]

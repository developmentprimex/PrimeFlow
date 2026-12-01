from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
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

REORGANIZATION_REASONS = "reorganization_reasons"
REASONS_TITLE = "ARSYET E DETYRAVE"
REASONS_SEPARATOR = f"\n\n{REASONS_TITLE}:\n"
REORGANIZATION_TITLE = "A KA RIORGANIZIM?"
REASON_COLUMNS = (
    ("day", "DATA", 10),
    ("person", "PERSONI", 22),
    ("title", "TITULLI", 40),
    ("reason", "ARSYEJA", 24),
    ("comment", "KOMENTI", 32),
)


async def load_reorganization_reasons(
    db: AsyncSession, day: date, cutoff: datetime, *, morning: bool = False,
) -> list[dict[str, str]]:
    from app.services.primeflow_report import previous_working_day

    first_day = previous_working_day(day) if morning else day
    state = TaskDailyRlzState
    rows = (await db.execute(
        select(cast(state.task_id, String), state.day_date, User.full_name, User.username, User.email,
               Task.title, state.reason_code, state.comment)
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
    evidence = [
        (task_id, reason_day, full_name or username or email, title, REASON_LABELS[code], (comment or "").strip())
        for task_id, reason_day, full_name, username, email, title, code, comment in rows
    ]
    # A postponement also writes to the daily row, which can be overwritten by a later explanation.
    # Preserve distinct audited reasons while combining the start/due events for the same explanation.
    daily_reasons = {(task_id, reason_day, reason, comment) for task_id, reason_day, _, _, reason, comment in evidence}
    timeline = await _load_audited_postponements(db, first_day, day, cutoff)
    evidence.extend(item for item in timeline if (item[0], item[1], item[4], item[5]) not in daily_reasons)
    evidence.sort(key=lambda item: (item[1], *item[2:], item[0]))
    return [{"day": reason_day.strftime("%d.%m.%Y"), "person": person, "title": title, "reason": reason, "comment": comment}
            for _, reason_day, person, title, reason, comment in evidence]


async def _load_audited_postponements(db: AsyncSession, first_day: date, day: date, cutoff: datetime) -> set[tuple]:
    local_tz = ZoneInfo(settings.REALIZATION_TIMEZONE)
    start = datetime.combine(first_day, time.min, local_tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, local_tz).astimezone(timezone.utc)
    cutoff = cutoff.astimezone(timezone.utc)
    rows = (await db.execute(
        select(AuditLog.id, AuditLog.before, AuditLog.after, AuditLog.created_at, AuditLog.action,
               cast(AuditLog.entity_id, String).label("task_id"), Task.title, User.full_name, User.username, User.email)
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
    evidence = set()
    for event in rows:
        if postponement_explanation_from_events([event]):
            evidence.add((
                event.task_id, semantic_local_day(event.created_at), event.full_name or event.username or event.email,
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
    from app.services.meetings_report import _initials

    return list(dict.fromkeys(
        f"{_initials(item['person'])}: {item['reason'].upper()}- {' '.join(item['title'].split())}"
        for item in reasons or []
    ))


def with_reorganization_reasons(
    sections: list[dict[str, str]], reasons: list[dict[str, str]] | None, *, kind: str,
) -> list[dict[str, str]]:
    from app.services.after_break_report import _ascii_table

    if not reasons:
        return sections
    columns = [("NR", 3), *((label, width) for _, label, width in REASON_COLUMNS)]
    rows = [
        [str(index), *((reason[key] or "-").replace("|", "｜") for key, _, _ in REASON_COLUMNS)]
        for index, reason in enumerate(reasons, 1)
    ]
    table = "\n".join(_ascii_table(REASONS_TITLE, columns, rows))
    result = list(sections)
    for index, section in enumerate(result):
        if is_reorganization_question(section, closing=kind == "M3"):
            body = section.get("body", "").partition(REASONS_SEPARATOR)[0]
            summary = reorganization_comment_lines(reasons)
            if kind == "M3":
                body = "\n".join(part for part in (body.strip(), *summary) if part)
            else:
                fields = re.split(r"\n(?=\S)", body)
                comment_index = next((i for i, field in enumerate(fields) if field.startswith("KOMENT:")), None)
                if comment_index is None:
                    fields.append("KOMENT:")
                    comment_index = len(fields) - 1
                fields[comment_index] += "\n " + "\n ".join(summary)
                body = "\n".join(fields)
            result[index] = {**section, "body": f"{body}\n\n{table}"}
            return result
    if kind == "M3":
        summary = "\n".join(reorganization_comment_lines(reasons))
        result.append({"title": REORGANIZATION_TITLE, "body": f"{summary}\n\n{table}"})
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
                    {"text": reason[key] or "-", "fill": "#ffffff", "color": "#0f172a",
                     "bold": key == "title", "divider": False}
                    for key, _, _ in REASON_COLUMNS
                ]
                for reason in reasons
            ],
        },
    ]

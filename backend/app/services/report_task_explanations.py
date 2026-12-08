import re
from typing import Literal

from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.discord_m2_question import DiscordM2Question
from app.models.user import User
from app.services import m2_reporting_points as m2, m3_reporting_points as m3
from app.services.daily_m2_continuation import format_pm_explanation
from app.services.m1_reporting_points import reorganization_form_values
from app.services.meetings_report import _initials


def reorganization_question(title: str, body: str | None, *, structured: bool = False) -> dict:
    raw = (body or "").strip()
    if raw == "(Ploteso manualisht)":
        raw = ""
    choices = {"PO": "YES", "JO": "NO"}
    question = {"title": title, "group": None, "answer": None, "comment": None}
    if structured:
        values = reorganization_form_values(raw)
        question.update({key: choices.get(value) if key in {"discussion", "underload", "overload"} else value or None
                         for key, value in values.items()})
        if not raw:
            question.update(discussion=None, underload=None, overload=None)
        return question
    match = re.fullmatch(r"(PO|JO)(?:\s*[:;,–—-]\s*|[ \t]*\n)(.*)", raw, re.IGNORECASE | re.DOTALL)
    if match:
        question.update(answer=choices[match[1].upper()], comment=match[2].strip() or None)
    elif raw.upper() in choices:
        question["answer"] = choices[raw.upper()]
    else:
        question["comment"] = raw or None
    return question


def unsaved_report_explanations(day, title: str, *, structured: bool) -> dict:
    """Keep the report's own reorganization question visible before task sections are saved."""
    return {"date": day.isoformat(), "report_saved": False, "sections": [],
            "questions": [reorganization_question(title, None, structured=structured)]}


async def add_pm_answer_provenance(db, draft, result: dict) -> None:
    rows = next((section["rows"] for section in result["sections"] if section["section"] == "pm_continuation"), [])
    answered = {row["task_id"]: row for row in rows if row["task_id"] and (row["answer"] or row["comment"])}
    if not answered:
        return
    logs = (await db.execute(select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.entity_type == "m2_reporting_points", AuditLog.entity_id == draft.id,
               AuditLog.action == "SAVE_ANSWERS").order_by(AuditLog.created_at.desc(), AuditLog.id.desc()))).all()
    for log, name in logs:
        before, after = log.before or {}, log.after or {}
        for task_id, row in answered.items():
            if row["at"]:
                continue
            task = {"task_id": task_id}
            previous, current = [
                tuple(m2.table_value({"manual_answers": values}, task, column, 0, None, "pm_continuation")
                      for column in ("choice", "answer"))
                for values in (before, after)
            ]
            if previous != current and current == (row["answer"] or "-", row["comment"] or "-"):
                row.update(by=_initials(name) if name else None, at=log.created_at.isoformat())
    unresolved = {key: row for key, row in answered.items() if row["at"] is None}
    if not unresolved:
        return
    replies = (await db.execute(select(DiscordM2Question, User.full_name).join(DiscordLink,
        DiscordLink.id == DiscordM2Question.link_id).join(User, User.id == DiscordLink.user_id)
        .where(DiscordM2Question.day == draft.report_date, DiscordM2Question.kind == "continuation",
               DiscordM2Question.task_id.in_(unresolved), DiscordM2Question.answered_at.is_not(None)))).all()
    matches = {}
    for reply, name in replies:
        task_id = str(reply.task_id)
        row = unresolved[task_id]
        detail = reply.comment or "Dorëzuar"
        formatted = format_pm_explanation(getattr(reply, "reason_code", None), detail)
        if reply.choice == row["answer"] and row["comment"] in {reply.comment, f"{name}: {detail}", f"{name}: {formatted}"}:
            matches.setdefault(task_id, []).append((reply.answered_at, name))
    for task_id, evidence in matches.items():
        if len(evidence) == 1:
            at, name = evidence[0]
            unresolved[task_id].update(by=_initials(name) if name else None, at=at.isoformat())


def points_task_explanations(report: dict, meeting: Literal["M2", "M3"], department: str | None) -> dict:
    dept = (department or "").strip().casefold()
    sections = []
    if meeting == "M2":
        titles = m2.AUTO_TITLES
        keys = ("unfinished_priority", "postponed", "postponed_am", "ga_progress", "pm_continuation")
    else:
        titles = m3.AUTO_TITLES
        keys = ("postponed", "postponed_today", "untouched", "same_day")
    for key in keys:
        if key not in report["data"]:
            continue
        groups = (m2.table_groups(report, key) if meeting == "M2"
                  else m3.task_table_groups(report["data"][key], key))
        rows = []
        for caption, movement, group in groups:
            columns = (m2.table_columns(key, movement) if meeting == "M2"
                       else m3.report_table_columns(key, movement))
            for index, row in enumerate(group, 1):
                if dept and (row.get("department") or "").casefold() != dept:
                    continue
                cells = {}
                for field, _, _ in columns:
                    value = (m2.table_value(report, row, field, index, movement, key) if meeting == "M2"
                             else m3.report_table_value(row, field, index, movement, report, key))
                    cells[field] = None if value in ("", "-", "—") else value
                if key == "pm_continuation":
                    choice = cells.pop("choice")
                    comment = cells.pop("answer")
                    cells["continues"] = {"PO": True, "JO": False}.get(choice)
                    cells.update(answer=choice, by=None, at=None,
                                 comment=None if comment == "Pa pergjigje" else comment)
                rows.append({"task_id": row.get("task_id"), "status": row.get("status"),
                             "table": caption or None, **cells})
        sections.append({"section": key, "title": titles[key], "rows": rows})
    reorganization = reorganization_question(
        (m2.MANUAL_POINTS if meeting == "M2" else m3.MANUAL_POINTS)["reorganization"],
        report.get("manual_answers", {}).get("reorganization"), structured=meeting == "M2",
    )
    return {"date": report["report_date"], "sections": sections, "questions": [reorganization]}

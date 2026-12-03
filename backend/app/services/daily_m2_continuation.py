"""Per-assignee PM choices from Daily Report and Discord."""
from __future__ import annotations
import uuid

from sqlalchemy import or_, select

from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.discord_m2_question import DiscordM2Question
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.services.daily_rlz_compliance import REASON_DEFINITIONS, REASON_LABELS
from app.services.discord_task_status import is_wfe

DAILY_PM_ANSWER = "task.daily_m2_pm_answer"
PM_REASON_CODES = {code for code, _ in REASON_DEFINITIONS}


def validate_pm_explanation(choice: str | None, reason: str | None, comment: str) -> tuple[str | None, str]:
    if choice != "JO":
        return None, ""
    reason = (reason or "").strip()
    if reason not in PM_REASON_CODES:
        raise ValueError("Zgjidh arsyen pse nuk vazhdon në PM.")
    comment = comment.strip()
    if not comment:
        raise ValueError("Shkruaj komentin pse nuk vazhdon në PM.")
    return reason, comment


def format_pm_explanation(reason: str | None, comment: str) -> str:
    return " · ".join(filter(None, (REASON_LABELS.get(reason), comment)))


async def eligible_tasks(db, day, user_id, task_id=None):
    from app.services.m2_reporting_points import select_task_sections
    from app.services.report_attendance import load_report_attendance

    if (await load_report_attendance(db, day)).excludes(user_id):
        return set()
    query = select(Task).where(
        Task.is_active.is_(True), Task.due_date.is_not(None),
        Task.system_template_origin_id.is_(None), Task.system_task_slot_id.is_(None),
        or_(Task.assigned_to == user_id, Task.id.in_(select(TaskAssignee.task_id).where(
            TaskAssignee.user_id == user_id))),
    )
    if task_id is not None:
        query = query.where(Task.id == task_id)
    tasks = (await db.scalars(query.execution_options(populate_existing=True))).all()
    eligible = select_task_sections([task for task in tasks if not is_wfe(task.status)], [], day)
    return {row["task_id"] for row in eligible["pm_continuation"]}


async def discord_questions(db, day, task_ids, user_id=None):
    query = select(DiscordM2Question, DiscordLink.user_id).join(
        DiscordLink, DiscordLink.id == DiscordM2Question.link_id,
    ).where(DiscordM2Question.day == day, DiscordM2Question.task_id.in_(task_ids),
            DiscordM2Question.kind == "continuation")
    if user_id is not None:
        query = query.where(DiscordLink.user_id == user_id)
    return (await db.execute(query.execution_options(populate_existing=True))).all()


async def daily_answers(db, day, task_ids, user_id=None):
    query = select(AuditLog).where(
        AuditLog.entity_type == "task", AuditLog.entity_id.in_(task_ids),
        AuditLog.action == DAILY_PM_ANSWER, AuditLog.after["day"].astext == day.isoformat(),
    ).order_by(AuditLog.created_at, AuditLog.id)
    result = {}
    for log in (await db.scalars(query)).all():
        owner = uuid.UUID(log.after["user_id"]) if log.after.get("user_id") else log.actor_user_id
        if owner is not None and (user_id is None or owner == user_id):
            result.setdefault(log.entity_id, {})[owner] = (log.created_at, log.after["choice"])
    return result


def discord_answer(question):
    stamp = question.answered_at
    if question.platform_answered_at and (not stamp or question.platform_answered_at > stamp):
        return question.platform_answered_at, (question.platform_answer or {}).get("choice")
    return stamp, question.choice


def combine_answers(daily, discord):
    choices = dict(daily)
    for question, owner_id in discord:
        stamp, choice = discord_answer(question)
        previous = choices.get(owner_id)
        if stamp and (not previous or stamp > previous[0]):
            choices[owner_id] = (stamp, choice)
    return choices


def report_choice(answers):
    values = {choice for _, choice in answers.values()}
    return "JO" if "JO" in values else "PO" if "PO" in values else ""


def sync_question(question, stamp, choice, *, reason=None, comment=""):
    last = max((value for value in (question.answered_at, question.platform_answered_at) if value), default=None)
    if last is None or last < stamp:
        current = (question.platform_answer or {}) if last == question.platform_answered_at else {"comment": question.comment}
        question.platform_answer = {**current, "choice": choice}
        if reason is not None:
            question.platform_answer.update(reason_code=reason, comment=comment)
        elif choice == "PO":
            question.platform_answer.pop("reason_code", None)
        question.platform_answered_at = stamp

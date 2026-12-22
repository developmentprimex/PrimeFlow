from __future__ import annotations

import re
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.ga_note import GaNote
from app.services.audit import add_audit_log
from app.services.px_note_email import EMAIL_NOTE_ORIGINS
from app.services.task_title_rules import EMAIL_TASK_TITLE_RE, task_title_heading

ACTION = "email_task_completed"
PROMPT = "Shkruaj çfarë përmbante emaili dhe pse po mbyllet detyra."
_GENERIC_COMMENTS = {
    "nuk ka diçka", "nuk ka dicka", "nuk ka diqka", "nuk ka asgjë", "nuk ka asgje",
    "s'ka gjë", "ska gje", "s'ka diçka", "ska dicka", "nuk ka", "asgjë", "asgje",
    "kryer", "u krye", "e kryer", "e përfundova", "e perfundova", "done", "ok",
    "reklamë", "reklame", "reklam", "eshte reklam", "është reklamë", "spam",
    "nuk është për ne", "nuk eshte per ne", "nuk eshte per neve", "pa veprim",
}


class EmailCompletionInput(BaseModel):
    email_completion_comment: str | None = Field(default=None, max_length=2000)


def has_email_heading(title: str | None) -> bool:
    return bool(EMAIL_TASK_TITLE_RE.search(task_title_heading(title)))


async def is_email_task(db: AsyncSession, task, *, previous_title: str | None = None) -> bool:
    if task.ga_note_origin_id is not None:
        origin = await db.scalar(select(GaNote.knowledge_type).where(GaNote.id == task.ga_note_origin_id))
        if origin in EMAIL_NOTE_ORIGINS:
            return True
    return not (task.system_template_origin_id or task.system_task_slot_id) and (
        has_email_heading(task.title) or has_email_heading(previous_title)
    )


def require_email_completion_comment(value: str | None) -> str:
    comment = (value or "").strip()
    normalized = re.sub(r"[^\w'’]+", " ", comment.casefold()).strip().replace("’", "'")
    if len(comment) > 2000:
        message = "Komenti i mbylljes mund të ketë deri në 2000 karaktere."
    elif not any(char.isalpha() for char in normalized) or normalized in _GENERIC_COMMENTS:
        message = PROMPT if not comment else f"{PROMPT} Jep një shpjegim konkret."
    else:
        return comment
    raise HTTPException(
        409,
        detail={"code": "EMAIL_TASK_COMPLETION_COMMENT_REQUIRED", "message": message},
    )


def record_email_completion(db, task, user, comment: str) -> None:
    add_audit_log(
        db=db, actor_user_id=user.id, entity_type="task", entity_id=task.id,
        action=ACTION, after={"comment": comment},
    )


async def record_email_completion_if_required(db, task, user, comment, *, previous_title=None) -> bool:
    if not await is_email_task(db, task, previous_title=previous_title):
        return False
    record_email_completion(db, task, user, require_email_completion_comment(comment))
    return True


async def email_completion_entries(db: AsyncSession, task_ids) -> dict:
    if not task_ids:
        return {}
    rows = (await db.execute(
        select(AuditLog.entity_id, AuditLog.after, AuditLog.actor_user_id, AuditLog.created_at)
        .where(AuditLog.entity_type == "task", AuditLog.action == ACTION, AuditLog.entity_id.in_(task_ids))
        .order_by(AuditLog.entity_id, AuditLog.created_at.desc(), AuditLog.id.desc())
        .distinct(AuditLog.entity_id)
    )).all()
    return {
        task_id: {"comment": after["comment"], "actor_id": actor_id, "created_at": created_at}
        for task_id, after, actor_id, created_at in rows
    }


async def email_completion_report_comments(db: AsyncSession, task_ids) -> dict:
    ids = set()
    for value in task_ids:
        try:
            ids.add(UUID(str(value)))
        except ValueError:
            continue
    return {
        task_id: " ".join(entry["comment"].split()).replace("|", "¦")
        for task_id, entry in (await email_completion_entries(db, ids)).items()
    }

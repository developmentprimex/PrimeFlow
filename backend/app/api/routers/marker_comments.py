from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, and_, case, cast, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import get_current_user
from app.db import get_db
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.notification import Notification
from app.models.task_marker_comment_inbox import TaskMarkerCommentInbox as Inbox
from app.models.task_symbol_comment_event import TaskSymbolCommentEvent
from app.models.user import User
from app.services.ga_identity import is_ga_email, is_ga_username
from app.services.meetings_report import weekly_planner_user_sort_keys
from app.services.task_marker import one_h_marker_label
from app.services.task_marker_comment_title import task_comment_history, update_comment_in_title
from app.services.task_marker_visibility import marker_alert_task

router = APIRouter()


def source_key(task):
    return "task:" + cast(task.id, String)


def inbox_task(task, *, include_done=False):
    visible = or_(marker_alert_task(task), task.marker_discussed_at.is_not(None))
    if include_done:
        visible = or_(visible, and_(
            task.is_active.is_(True), task.status == "DONE", func.btrim(task.one_h_marker_comment) != "",
        ))
    return visible


def task_membership(user_id, *, include_done=False):
    # Responsibility belongs to this task, including legacy shared receipts.
    # Being its creator or having an old observer receipt does not qualify.
    related = aliased(Task)
    return exists().where(
        inbox_task(related, include_done=include_done), related.id == Inbox.task_id,
        or_(related.assigned_to == user_id, exists().where(
            TaskAssignee.task_id == related.id, TaskAssignee.user_id == user_id,
        )),
    )


def current_comments(*, include_done=False):
    return select(Inbox).join(Task, Task.id == Inbox.task_id).where(
        inbox_task(Task, include_done=include_done), Inbox.marker == func.coalesce(Task.one_h_marker, ""),
        Inbox.comment == func.btrim(func.coalesce(Task.one_h_marker_comment, "")),
    )


def visible_comments(user_id, *, include_done=False):
    return current_comments(include_done=include_done).where(
        Inbox.user_id == user_id, task_membership(user_id, include_done=include_done),
    )


async def recipient_progress(db, items, *, include_done=False):
    if not items:
        return {}
    current = {item.task_id: item for item in items}
    key = Task.id
    rows = (await db.execute(
        select(key, User.id, User.full_name, User.username, Inbox.marker, Inbox.comment, Inbox.read_at)
        .select_from(Task).outerjoin(TaskAssignee, TaskAssignee.task_id == Task.id)
        .join(User, or_(User.id == Task.assigned_to, User.id == TaskAssignee.user_id))
        .outerjoin(Inbox, and_(Inbox.task_id == key, Inbox.user_id == User.id))
        .where(inbox_task(Task, include_done=include_done), User.is_active.is_(True), key.in_(current))
    )).all()
    recipients = {key: {} for key in current}
    for key, user_id, full_name, username, marker, comment, read_at in rows:
        item = current[key]
        name = full_name or username or "Përdorues"
        recipients[key][user_id] = {
            "user_id": str(user_id), "name": name,
            "initials": "".join(part[0] for part in name.split())[:3].upper(),
            "read_at": read_at if (marker, comment) == (item.marker, item.comment) else None,
        }
    progress = {}
    for key, by_user in recipients.items():
        people = sorted(by_user.values(), key=lambda person: (person["name"], person["user_id"]))
        read_count = sum(person["read_at"] is not None for person in people)
        progress[key] = {
            "recipients": people, "recipient_count": len(people), "read_count": read_count,
            "all_read": bool(people) and read_count == len(people),
        }
    return progress


@router.get("")
async def list_marker_comments(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
    scope: Literal["mine", "all"] = "mine",
    table_order: bool = False,
    include_done: bool = False,
    include_history: bool = False,
):
    # Task details and PX Notes are already readable by authenticated users.
    # Team browsing shows acknowledgement by current responsible recipients.
    mine = and_(Inbox.user_id == user.id, task_membership(user.id, include_done=include_done))
    stmt = (visible_comments(user.id, include_done=include_done) if scope == "mine"
            else current_comments(include_done=include_done))
    discussed_by = aliased(User)
    stmt = stmt.add_columns(
        Task.title, User.full_name, Task.one_h_marker_by_ga, mine.label("is_mine"),
        Task.marker_discussed_at, discussed_by.full_name, User.username, User.email, Task.status,
    )
    stmt = stmt.outerjoin(User, User.id == Inbox.author_id).outerjoin(discussed_by, discussed_by.id == Task.marker_discussed_by)
    if scope == "all":
        # Prefer the current viewer's receipt, otherwise pick one representation.
        stmt = stmt.distinct(Inbox.task_id).order_by(Inbox.task_id, case((mine, 0), else_=1), Inbox.updated_at.desc(), Inbox.id)
    else:
        stmt = stmt.order_by(Inbox.updated_at.desc(), Inbox.id)
    rows = (await db.execute(stmt)).all()
    rows = sorted(rows, key=lambda row: row[0].updated_at, reverse=True)
    progress = await recipient_progress(db, [row[0] for row in rows], include_done=include_done)
    if scope == "all" and table_order:
        people = {
            uuid.UUID(person["user_id"]): person["name"]
            for entry in progress.values() for person in entry["recipients"]
        }
        keys = await weekly_planner_user_sort_keys(db, set(people))
        ordered_users = sorted(people, key=lambda person: (
            keys.get(person, (float("inf"), "", 1, 0, people[person].casefold())), person,
        ))
        ranks = {person: rank for rank, person in enumerate(ordered_users)}
        for entry in progress.values():
            entry["recipient_order"] = min(
                (ranks[uuid.UUID(person["user_id"])] for person in entry["recipients"]), default=len(ranks),
            )
    return {"items": [{
        "id": str(item.id), "source_key": item.source_key, "task_id": str(item.task_id), "task_ids": [str(item.task_id)],
        "revision": str(item.revision), "title": title, "task_status": task_status,
        "marker": item.marker, "marker_by_ga": bool(marker_by_ga), "symbol": one_h_marker_label(item.marker, bool(marker_by_ga)),
        "previous_symbol": item.previous_symbol,
        "comment": item.comment, "author_name": author_name,
        **({"comment_history": task_comment_history(title, item.comment)} if include_history else {}),
        "author_id": str(item.author_id) if item.author_id else None,
        "author_is_ga": is_ga_username(author_username) or is_ga_email(author_email),
        "comment_created_at": item.comment_created_at,
        "updated_at": item.updated_at, "read_at": item.read_at if is_mine else None,
        "is_mine": bool(is_mine), "can_mark_read": bool(is_mine),
        "discussed_at": discussed_at, "discussed_by": discussed_name,
        "can_discuss": bool(item.comment or discussed_at),
        **progress[item.task_id],
    } for item, title, author_name, marker_by_ga, is_mine, discussed_at, discussed_name, author_username, author_email, task_status in rows]}


class DiscussComment(BaseModel):
    revision: uuid.UUID
    discussed: bool


@router.patch("/{comment_id}/discussion")
async def set_marker_discussion(
    comment_id: uuid.UUID, payload: DiscussComment,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    # Match the lock order used by marker writers, then validate the requested revision.
    task = (await db.execute(select(Task).where(
        Task.id == select(Inbox.task_id).where(Inbox.id == comment_id).scalar_subquery(),
    ).with_for_update())).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    item = await db.scalar(current_comments(include_done=True).where(Inbox.id == comment_id))
    if item is None or item.revision != payload.revision:
        raise HTTPException(status_code=409, detail="Comment changed; open the latest version")
    if payload.discussed and not item.comment:
        raise HTTPException(status_code=422, detail="Only comments can be marked as discussed")
    if bool(task.marker_discussed_at) == payload.discussed:
        return {"discussed_at": task.marker_discussed_at}

    previous_discussion = task.marker_discussed_at
    discussed_at = datetime.now(timezone.utc) if payload.discussed else None
    if payload.discussed or task.marker_discussed_title:
        task.title = update_comment_in_title(task.title, None, item.comment)
    task.marker_discussed_title = None
    task.marker_discussed_at = discussed_at
    task.marker_discussed_by = user.id if payload.discussed else None

    if item.comment:
        await db.execute(update(TaskSymbolCommentEvent).where(
            TaskSymbolCommentEvent.task_id == task.id,
            TaskSymbolCommentEvent.comment == item.comment,
            TaskSymbolCommentEvent.discussed_at == previous_discussion,
        ).values(discussed_at=discussed_at).execution_options(synchronize_session=False))

    notification_data = Notification.data
    discussion_key = "marker_comment_discussed_at"
    notifications = update(Notification).where(
        notification_data["kind"].astext == "task_marker_comment",
        notification_data["task_id"].astext == str(task.id),
    )
    if payload.discussed:
        notifications = notifications.where(~notification_data.has_key(discussion_key)).values(
            data=notification_data.op("||", return_type=JSONB)(func.jsonb_build_object(discussion_key, discussed_at.isoformat())),
        )
    else:
        notifications = notifications.where(notification_data[discussion_key].astext == previous_discussion.isoformat()).values(
            data=notification_data.op("-", return_type=JSONB)(discussion_key),
        )
    await db.execute(notifications.execution_options(synchronize_session=False))
    await db.commit()
    return {"discussed_at": discussed_at}


class ReadComment(BaseModel):
    revision: uuid.UUID
    scope: Literal["mine", "all"] = "mine"


@router.post("/{comment_id}/read")
async def read_marker_comment(
    comment_id: uuid.UUID, payload: ReadComment,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    # Scope never grants permission to acknowledge somebody else's comment.
    stmt = visible_comments(user.id, include_done=True)
    item = (await db.execute(stmt.where(Inbox.id == comment_id).with_for_update(of=Inbox))).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    if item.revision != payload.revision:
        raise HTTPException(status_code=409, detail="Comment changed; open the latest version")
    read_at = datetime.now(timezone.utc)
    source_key = item.source_key
    # Conditional update protects an edit arriving while the user reads the old revision.
    result = await db.execute(update(Inbox).where(
        Inbox.id == comment_id, Inbox.user_id == user.id, Inbox.revision == payload.revision,
    ).values(read_at=read_at).returning(Inbox.id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=409, detail="Comment changed; open the latest version")
    await db.commit()
    return {"status": "ok", "source_key": source_key, "revision": str(payload.revision), "read_at": read_at}

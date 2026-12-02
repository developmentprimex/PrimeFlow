"""Selections point to live tasks or their existing logical groups."""
from collections import defaultdict
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import case, exists, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.models.project import Project
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortSelection as Selection
from app.services.task_pause import pause_until_on_day

SelectionKind = Literal["px_jav", "task"]


class Assignment(BaseModel):
    user_id: UUID | None
    name: str | None
    task_id: UUID
    due_date: datetime | None
    status: str


class ShortTask(BaseModel):
    kind: SelectionKind
    reference_id: UUID
    task_id: UUID
    title: str
    project_id: UUID | None
    project_title: str | None
    assignments: list[Assignment]
    is_bllok: bool
    is_r1: bool
    is_1h_report: bool
    is_deadline_important: bool


def task_reference(task: Task) -> tuple[SelectionKind, UUID]:
    if task.plan_note_origin_id is not None:
        return "px_jav", task.plan_note_origin_id
    return "task", task.fast_task_group_id or task.id


async def add_selection(db, week_start, kind, reference_id):
    query = insert(Selection).values(week_start=week_start, kind=kind, reference_id=reference_id)
    await db.execute(query.on_conflict_do_nothing())


async def read_selections(db, week_start):
    return [(row.kind, row.reference_id) for row in await db.scalars(
        select(Selection).where(Selection.week_start == week_start))]


async def candidates(db, query, selected):
    pattern = query.strip()
    kind = case((Task.plan_note_origin_id.is_not(None), "px_jav"), else_="task")
    key = func.coalesce(Task.plan_note_origin_id, Task.fast_task_group_id, Task.id)
    stmt = select(kind.label("kind"), key.label("key"), func.max(Task.updated_at).label("latest")).where(
        Task.is_active.is_(True), Task.work_staff_filter())
    if pattern:
        matching_users = select(User.id).where(User.full_name.icontains(pattern, autoescape=True))
        stmt = stmt.where(or_(Task.title.icontains(pattern, autoescape=True),
            Task.project_id.in_(select(Project.id).where(Project.title.icontains(pattern, autoescape=True))),
            Task.assigned_to.in_(matching_users),
            exists(select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id,
                                                      TaskAssignee.user_id.in_(matching_users)))))
    if selected:
        stmt = stmt.where(tuple_(kind, key).not_in(selected))
    rows = await db.execute(stmt.group_by(kind, key).order_by(func.max(Task.updated_at).desc(), key).limit(24))
    return await load_cards(db, [(row.kind, row.key) for row in rows])


async def load_cards(db, references):
    if not references:
        return []
    ids = defaultdict(list)
    for kind, reference_id in references:
        ids[kind].append(reference_id)
    groups = defaultdict(list)
    task_rows = (await db.execute(select(Task, Project.title).outerjoin(Project, Project.id == Task.project_id)
        .where(Task.is_active.is_(True), Task.work_staff_filter(),
               or_(Task.plan_note_origin_id.in_(ids["px_jav"]),
                   Task.fast_task_group_id.in_(ids["task"]), Task.id.in_(ids["task"])))
        .order_by(Task.created_at, Task.id))).all()
    today = datetime.now(ZoneInfo(settings.APP_TIMEZONE)).date()
    owners = defaultdict(list)
    task_ids = [task.id for task, _ in task_rows]
    if task_ids:
        fallback = select(Task.id.label("task_id"), Task.assigned_to.label("user_id")).where(
            Task.id.in_(task_ids), Task.assigned_to.is_not(None),
            ~exists(select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id)))
        explicit = select(TaskAssignee.task_id, TaskAssignee.user_id).where(TaskAssignee.task_id.in_(task_ids))
        links = explicit.union_all(fallback).subquery()
        for task_id, user_id, name in await db.execute(select(links.c.task_id, User.id, User.full_name)
                .join(User, User.id == links.c.user_id).where(User.work_staff_filter()).order_by(User.full_name, User.id)):
            owners[task_id].append((user_id, name))
    for task, project_title in task_rows:
        groups[task_reference(task)].append((task, project_title))
    cards = []
    for kind, reference_id in references:
        members = groups.get((kind, reference_id))
        if not members:
            continue
        first, project_title = members[0]
        assignments = []
        for task, _ in members:
            status = "PAUSED" if task.status != "DONE" and pause_until_on_day(task.pause_periods, today) else task.status
            assignments += [Assignment(user_id=user_id, name=name, task_id=task.id, due_date=task.due_date, status=status)
                            for user_id, name in owners[task.id] or [(None, None)]]
        cards.append(ShortTask(kind=kind, reference_id=reference_id, task_id=first.id, title=first.title,
            project_id=first.project_id, project_title=project_title, assignments=assignments,
            is_bllok=first.is_bllok, is_r1=first.is_r1, is_1h_report=first.is_1h_report,
            is_deadline_important=first.is_deadline_important))
    return cards

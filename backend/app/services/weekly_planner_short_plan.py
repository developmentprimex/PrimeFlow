"""Selections point to live tasks or their existing logical groups."""
from collections import defaultdict
from datetime import date, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import case, exists, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import JSONB, insert

from app.config import settings
from app.models.plan_note import PlanNote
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


class CurrentTask(BaseModel):
    id: UUID
    title: str


def manual_task_filters():
    return Task.system_template_origin_id.is_(None), Task.system_task_slot_id.is_(None)


def active_tasks_for(user_id: UUID):
    assignees = select(TaskAssignee.task_id).where(TaskAssignee.task_id == Task.id)
    return select(Task.id, Task.title).where(
        Task.is_active.is_(True), Task.work_staff_filter(), Task.status != "DONE", *manual_task_filters(),
        or_(assignees.where(TaskAssignee.user_id == user_id).exists(),
            (Task.assigned_to == user_id) & ~assignees.exists()),
    )


class Slot(BaseModel):
    day: date
    period: Literal["am", "pm"]


class SlotRange(Slot):
    through: Slot | None = None


class Placement(BaseModel):
    default_monday: bool = False
    overrides: dict[str, SlotRange] = Field(default_factory=dict)
    note_assignee_ids: list[UUID] | None = None
    assignment_keys: list[str] | None = None


class MoveAssignment(SlotRange):
    task_id: UUID
    user_id: UUID | None = None


class ShortTask(BaseModel):
    kind: SelectionKind
    reference_id: UUID
    task_id: UUID
    title: str
    project_id: UUID | None
    project_title: str | None
    department_id: UUID | None
    assignments: list[Assignment]
    is_bllok: bool
    is_r1: bool
    is_1h_report: bool
    is_deadline_important: bool
    placement: Placement | None = None
    is_note: bool = False


def task_reference(task: Task) -> tuple[SelectionKind, UUID]:
    if task.plan_note_origin_id is not None:
        return "px_jav", task.plan_note_origin_id
    return "task", task.fast_task_group_id or task.id


async def add_selection(db, week_start, kind, reference_id, *, default_monday=False):
    values = dict(week_start=week_start, kind=kind, reference_id=reference_id)
    if default_monday:
        values["placement"] = Placement(default_monday=True).model_dump(mode="json")
    query = insert(Selection).values(**values)
    await db.execute(query.on_conflict_do_nothing())


async def read_selections(db, week_start):
    rows = await db.execute(select(Selection.kind, Selection.reference_id).where(Selection.week_start == week_start))
    return [(row.kind, row.reference_id) for row in rows]


async def cards_for_week(db, week_start):
    # Read older schemas during the transition before the placement migration.
    placement = func.to_jsonb(Selection.__table__.table_valued()).op("->", return_type=JSONB)("placement")
    rows = await db.execute(select(Selection.kind, Selection.reference_id, placement.label("placement"))
        .where(Selection.week_start == week_start))
    placements = {(row.kind, row.reference_id): Placement.model_validate(row.placement) if row.placement else None for row in rows}
    cards = await load_cards(db, list(placements), placements)
    for card in cards:
        card.placement = placements[card.kind, card.reference_id]
        if card.placement and card.placement.assignment_keys is not None:
            allowed = set(card.placement.assignment_keys)
            card.assignments = [entry for entry in card.assignments
                                if assignment_key(entry.task_id, entry.user_id) in allowed]
    cards = [card for card in cards if card.assignments]
    return cards


def assignment_key(task_id: UUID, user_id: UUID | None) -> str:
    return f"{task_id}:{user_id or ''}"


async def candidates(db, query, selected):
    pattern = query.strip()
    kind = case((Task.plan_note_origin_id.is_not(None), "px_jav"), else_="task")
    key = func.coalesce(Task.plan_note_origin_id, Task.fast_task_group_id, Task.id)
    stmt = select(kind.label("kind"), key.label("key"), func.max(Task.updated_at).label("latest")).where(
        Task.is_active.is_(True), Task.work_staff_filter(), *manual_task_filters())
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


async def load_cards(db, references, placements=None):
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
        reference = task_reference(task)
        groups[reference].append((task, project_title))
        if reference != ("task", task.id) and task.id in ids["task"]:
            groups["task", task.id].append((task, project_title))
    planned_owners = {
        ref: value.note_assignee_ids for (kind, ref), value in (placements or {}).items()
        if kind == "px_jav" and value and value.note_assignee_ids is not None
    }
    notes = {}
    note_owners = {}
    if planned_owners:
        notes = {
            note.id: (note, project_title)
            for note, project_title in (await db.execute(
                select(PlanNote, Project.title).outerjoin(Project, Project.id == PlanNote.project_id)
                .where(PlanNote.id.in_(planned_owners))
            )).all()
        }
        user_ids = {user_id for selected_ids in planned_owners.values() for user_id in selected_ids}
        if user_ids:
            note_owners = dict((await db.execute(
                select(User.id, User.full_name).where(
                    User.id.in_(user_ids), User.work_staff_filter(), User.is_active.is_(True),
                    User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
                )
            )).all())
    cards = []
    for kind, reference_id in references:
        members = groups.get((kind, reference_id))
        if not members or reference_id in planned_owners:
            if kind == "px_jav" and reference_id in notes:
                note, project_title = notes[reference_id]
                assignments = [
                    Assignment(user_id=user_id, name=note_owners[user_id], task_id=note.id,
                               due_date=note.due_date, status="TODO")
                    for user_id in planned_owners[note.id] if user_id in note_owners
                ]
                cards.append(ShortTask(
                    kind=kind, reference_id=note.id, task_id=note.id, title=note.content,
                    project_id=note.project_id, project_title=project_title, department_id=note.department_id,
                    assignments=assignments or [Assignment(user_id=None, name=None, task_id=note.id, due_date=note.due_date, status="TODO")],
                    is_bllok=False, is_r1=False, is_1h_report=False, is_deadline_important=False, is_note=True,
                ))
            continue
        first, project_title = members[0]
        assignments = []
        for task, _ in members:
            status = "PAUSED" if task.status != "DONE" and pause_until_on_day(task.pause_periods, today) else task.status
            assignments += [Assignment(user_id=user_id, name=name, task_id=task.id, due_date=task.due_date, status=status)
                            for user_id, name in owners[task.id] or [(None, None)]]
        cards.append(ShortTask(kind=kind, reference_id=reference_id, task_id=first.id, title=first.title,
            project_id=first.project_id, project_title=project_title, department_id=first.department_id, assignments=assignments,
            is_bllok=first.is_bllok, is_r1=first.is_r1, is_1h_report=first.is_1h_report,
            is_deadline_important=first.is_deadline_important))
    return cards

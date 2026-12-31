from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import ensure_department_access
from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.db import get_db
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
from app.models.enums import GaNoteStatus, NotificationType
from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.models.weekly_planner_short import (
    WeeklyPlannerShortComment, WeeklyPlannerShortPoint, WeeklyPlannerShortSelection, WeeklyPlannerShortWeek,
)
from app.schemas.ga_note import GaNoteCreate
from app.services.ga_note_creation import build_ga_note
from app.services import weekly_planner_short_plan as plan
from app.services.weekly_planner_short_confirmation import apply_confirmed_week, save_ranges
from app.services.ga_note_task_instances import reconcile_ga_note_task_assignees, reconcile_plan_note_task_assignees
from app.services.claude_note_read import refresh_note_summary
from app.services.notifications import add_notification, notification_task_preview, publish_notification
from app.services.weekly_planner_short_agenda import QUESTIONS, RESULT_KEY, recording_window_for_plan_week
from app.services.weekly_planner_short_xlsx import ShortPlanWorkbook, build_short_plan_xlsx

router = APIRouter()
PointNumber = Annotated[int, Path(ge=1, le=len(QUESTIONS))]


class PointInput(BaseModel):
    decision: Literal["check", "o", "x"] | None = None
    owner: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    due_date: date | None = None
    task_id: uuid.UUID | None = None


class PointOut(PointInput):
    model_config = ConfigDict(from_attributes=True)
    point: int
    task_title: str | None = None


class CommentInput(BaseModel):
    id: uuid.UUID
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class NoteSelectionInput(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    slot: plan.Slot | None = None


class CardOptionsInput(BaseModel):
    task_id: uuid.UUID
    user_id: uuid.UUID | None = None
    add_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    note_task_type: Literal["1H", "P", "BLLOK", "R1"] | None = None


class PlaceTaskInput(plan.Slot):
    user_id: uuid.UUID
    append: bool = False


class CreateCellNoteInput(plan.Slot):
    id: uuid.UUID
    user_id: uuid.UUID
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    due: plan.Slot | None = None
    all_day: bool = False


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    point: int
    author_name: str
    body: str
    created_at: datetime


class WeekConfirmation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    confirmed_at: datetime | None = None
    confirmed_by_name: str | None = None


class WeekOut(BaseModel):
    questions: list[str]
    points: list[PointOut]
    comments: list[CommentOut]
    confirmation: WeekConfirmation
    department_confirmations: dict[uuid.UUID, WeekConfirmation]


class TranscriptDiscussion(BaseModel):
    point: int
    summary: str
    segment_id: uuid.UUID


class RecordedDiscussion(BaseModel):
    meeting_id: uuid.UUID
    started_at: datetime
    partial: bool
    status: Literal['processing', 'available', 'unavailable']
    items: list[TranscriptDiscussion]


def monday(week_start: date) -> date:
    if week_start.weekday() != 0:
        raise HTTPException(422, "Zgjidh një datë që bie të hënën.")
    return week_start


@router.get("/{week_start}/plan", response_model=list[plan.ShortTask])
async def get_plan(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    from app.api.routers.planners import attach_short_products

    cards = await plan.cards_for_week(db, week_start)
    if cards:
        await attach_short_products(db, week_start, cards)
    return cards


@router.post("/{week_start}/plan.xlsx")
def export_plan(
    week_start: Annotated[date, Depends(monday)],
    payload: ShortPlanWorkbook,
    user: Annotated[User, Depends(get_current_user)],
):
    filename = f"weekly-planner-short-{week_start.isoformat()}.xlsx"
    return Response(
        content=build_short_plan_xlsx(week_start, payload),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{week_start}/task-candidates", response_model=list[plan.ShortTask])
async def task_candidates(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    q: Annotated[str, Query(max_length=160)] = "",
    include_selected: bool = False,
):
    selected = [] if include_selected else await plan.read_selections(db, week_start)
    return await plan.candidates(db, q, selected, week_start)


@router.get("/{week_start}/current-tasks/{user_id}", response_model=list[plan.CurrentTask])
async def current_tasks(
    week_start: Annotated[date, Depends(monday)],
    user_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows = await db.execute(plan.active_tasks_for(user_id, week_start).order_by(Task.updated_at.desc(), Task.id).offset(offset).limit(limit))
    return [plan.CurrentTask(id=row.id, title=row.title) for row in rows]


@router.put("/{week_start}/plan/tasks/{task_id}", status_code=204)
async def include_task(
    week_start: Annotated[date, Depends(monday)],
    task_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    default_monday: bool = False,
):
    task = await db.scalar(select(Task).where(
        Task.id == task_id, Task.is_active.is_(True), Task.work_staff_filter(), plan.task_starts_by_week_end(week_start),
    ))
    if task is None:
        raise HTTPException(404, "Detyra nuk u gjet.")
    reference = await plan.task_reference_for_week(db, week_start, task)
    await plan.add_selection(db, week_start, *reference, default_monday=default_monday)
    await db.commit()
    return Response(status_code=204)


@router.put("/{week_start}/plan/tasks/{task_id}/slot", status_code=204)
async def place_task(
    week_start: Annotated[date, Depends(monday)],
    task_id: uuid.UUID,
    payload: PlaceTaskInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    if not 0 <= (payload.day - week_start).days <= 4:
        raise HTTPException(422, "Zgjidh një ditë pune brenda javës.")
    await plan.require_draft(db, week_start, user_ids=[payload.user_id])
    task = await db.scalar(select(Task).where(
        Task.id.in_(plan.active_tasks_for(payload.user_id, week_start).with_only_columns(Task.id).where(Task.id == task_id)),
    ))
    if task is None:
        raise HTTPException(404, "Detyra aktive nuk u gjet.")
    # A PX JAV forecast note can coexist with the real task created from it.
    kind, reference_id = await plan.task_reference_for_week(db, week_start, task)
    assignee_department = await db.scalar(select(User.department_id).where(
        User.id == payload.user_id, User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))
    if assignee_department is None:
        raise HTTPException(422, "Detyra nuk i përket këtij përgjegjësi në Short.")
    key = plan.assignment_key(task_id, payload.user_id)
    slot = plan.SlotRange(day=payload.day, period=payload.period)
    dated_departments = await plan.dated_plan_departments(db, week_start)
    uses_dated_plan = dated_departments is None or assignee_department in dated_departments
    dated = plan.dated_task_slot(task, week_start) if uses_dated_plan else None
    initial_range = plan.update_slot_range(week_start, dated, slot) if payload.append and dated else slot
    initial = plan.Placement(assignment_keys=[key], overrides={key: initial_range})
    await db.execute(insert(WeeklyPlannerShortSelection).values(
        week_start=week_start, kind=kind, reference_id=reference_id, placement=initial.model_dump(mode="json"),
    ).on_conflict_do_nothing())
    row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
    if row is None:
        raise HTTPException(409, "Plani u ndryshua ndërkohë. Provo përsëri.")
    placement = plan.Placement.model_validate(row.placement or {})
    if placement.automatic_only:
        placement.automatic_only = False
        placement.assignment_keys = []
    if placement.assignment_keys is not None and key not in placement.assignment_keys:
        placement.assignment_keys.append(key)
    current = placement.overrides.get(key) or dated or plan.start_slot(task, week_start) or plan.deadline_slot(task, week_start)
    placement.overrides[key] = plan.update_slot_range(week_start, current, slot) if payload.append and current else slot
    row.placement = placement.model_dump(mode="json")
    await db.commit()
    return Response(status_code=204)


@router.post("/{week_start}/plan/px-notes", status_code=201)
async def create_cell_note(
    week_start: Annotated[date, Depends(monday)],
    payload: CreateCellNoteInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    if not 0 <= (payload.day - week_start).days <= 4:
        raise HTTPException(422, "Zgjidh një ditë pune brenda javës.")
    first = plan.Slot(day=payload.day, period="am" if payload.all_day else payload.period)
    last = plan.Slot(day=payload.day, period="pm") if payload.all_day else first
    start = plan.note_slot_date(first)
    due = plan.note_slot_date(payload.due or last, end=True)
    if due < plan.note_slot_date(last):
        raise HTTPException(422, "Afati duhet të jetë pas intervalit të zgjedhur.")
    await plan.require_draft(db, week_start, user_ids=[payload.user_id])
    selection_id = (week_start, "px_note", payload.id)
    existing = await db.get(GaNote, payload.id)
    if existing:
        if existing.created_by == user.id and await db.get(WeeklyPlannerShortSelection, selection_id):
            await db.commit()
            return {"id": payload.id}
        raise HTTPException(409, "Identifikuesi i shënimit është përdorur.")
    assignee = await db.scalar(select(User).where(
        User.id == payload.user_id, User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))
    if assignee is None:
        raise HTTPException(422, "Zgjidh një përgjegjës që shfaqet në Short.")
    note = await build_ga_note(db, user, GaNoteCreate(
        content=plan.append_note_schedule(payload.content, start, due),
        department_id=assignee.department_id, start_date=start, due_date=due,
    ))
    note.id = payload.id
    key = plan.assignment_key(note.id, assignee.id)
    placement = plan.Placement(note_assignee_ids=[assignee.id], note_has_explicit_due=payload.due is not None, overrides={
        key: plan.SlotRange(day=first.day, period=first.period, through=last if payload.all_day else None),
    })
    db.add(WeeklyPlannerShortSelection(
        week_start=week_start, kind="px_note", reference_id=note.id, placement=placement.model_dump(mode="json"),
    ))
    await db.commit()
    return {"id": payload.id}


@router.put("/{week_start}/plan/px-jav-notes/{note_id}", status_code=204)
async def include_note(
    week_start: Annotated[date, Depends(monday)],
    note_id: uuid.UUID,
    payload: NoteSelectionInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    await plan.require_draft(db, week_start)
    note = await db.get(PlanNote, note_id, with_for_update=True)
    if note is None:
        raise HTTPException(404, "Shënimi PX JAV nuk u gjet.")
    ids = list(dict.fromkeys(payload.user_ids))
    existing = await db.get(WeeklyPlannerShortSelection, (week_start, "px_jav", note_id))
    previous_owners = plan.Placement.model_validate(existing.placement or {}).note_assignee_ids if existing else None
    if previous_owners is None:
        previous_owners = (await plan.automatic_px_jav_owners(db, week_start)).get(note_id, [])
    affected = set(ids) if payload.slot else set(ids).symmetric_difference(previous_owners)
    await plan.require_draft(db, week_start, user_ids=affected)
    if payload.slot:
        from app.api.routers.plan_notes import _ensure_note_access

        await _ensure_note_access(note, user, db)
        if not 0 <= (payload.slot.day - week_start).days <= 4 or len(ids) != 1:
            raise HTTPException(422, "Zgjidh një person dhe një ditë pune brenda javës.")
        if note.status != GaNoteStatus.OPEN or note.is_converted_to_task or await db.scalar(
            select(Task.id).where(Task.plan_note_origin_id == note.id, Task.is_active.is_(True)).limit(1)
        ):
            raise HTTPException(409, "Shënimi është mbyllur ose ka tashmë një detyrë.")
    users = (await db.scalars(select(User).where(
        User.id.in_(ids), User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))).all()
    names = {entry.id: entry.full_name or entry.username or entry.email for entry in users}
    if len(names) != len(ids):
        raise HTTPException(422, "Zgjidh përgjegjës që shfaqen në planin Short.")
    await plan.add_selection(db, week_start, "px_jav", note_id, check_departments=False)
    selection = await db.get(WeeklyPlannerShortSelection, (week_start, "px_jav", note_id),
                             with_for_update=True, populate_existing=True)
    placement = plan.Placement.model_validate(selection.placement or {})
    if payload.slot:
        owner = ids[0]
        previous_ids = placement.note_assignee_ids
        if previous_ids is None:
            previous_ids = (await plan.automatic_px_jav_owners(db, week_start)).get(note_id, [])
        existing_users = (await db.scalars(select(User).where(User.id.in_(previous_ids)))).all()
        existing_names = {entry.id: entry.full_name or entry.username or entry.email for entry in existing_users}
        names = {**existing_names, **names}
        ids = list(dict.fromkeys([*(entry for entry in previous_ids if entry in names), owner]))
        key = plan.assignment_key(note.id, owner)
        target = plan.SlotRange(**payload.slot.model_dump())
        current = placement.overrides.get(key)
        placement.overrides[key] = plan.update_slot_range(week_start, current, target) if current else target
        placement.hidden_from_plan = False
    selected_names = ", ".join(names[user_id] for user_id in ids)
    if len(selected_names) > 4000:
        raise HTTPException(422, "Lista e përgjegjësve është shumë e gjatë.")
    placement.note_assignee_ids = ids
    placement.assignment_keys = None
    selection.placement = placement.model_dump(mode="json")
    note.planning_brief = {**(note.planning_brief or {}), "kush": selected_names, "kush_user_ids": [str(value) for value in ids]}
    await db.commit()
    return Response(status_code=204)


@router.patch("/{week_start}/plan/{kind}/{reference_id}/card-options", status_code=204)
async def update_card_options(
    week_start: Annotated[date, Depends(monday)],
    kind: plan.SelectionKind,
    reference_id: uuid.UUID,
    payload: CardOptionsInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    from app.api.routers.ga_notes import _ensure_note_access as check_ga_note
    from app.api.routers.plan_notes import _ensure_note_access as check_plan_note
    from app.api.routers.tasks import ensure_task_editor, update_task_in_session
    from app.schemas.task import TaskUpdate

    await plan.require_draft(db, week_start)
    cards = await plan.cards_for_week(db, week_start)
    card = next((entry for entry in cards if (entry.kind, entry.reference_id) == (kind, reference_id)), None)
    source = next((entry for entry in card.assignments if entry.task_id == payload.task_id
                   and entry.user_id == payload.user_id), None) if card else None
    if card is None or source is None:
        raise HTTPException(404, "Karta nuk u gjet në plan.")
    await plan.require_draft(db, week_start,
        department_ids={entry.department_id for entry in card.assignments}
        if "note_task_type" in payload.model_fields_set else {source.department_id},
        user_ids=payload.add_user_ids)
    interval = plan.entry_range(card, source, week_start)
    requested_ids = set(payload.add_user_ids)
    people = (await db.scalars(select(User).where(
        User.id.in_(requested_ids), User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))).all() if requested_ids else []
    if len(people) != len(requested_ids):
        raise HTTPException(422, "Zgjidh përgjegjës që shfaqen në planin Short.")

    if card.is_note:
        is_plan_note = kind == "px_jav"
        note = await db.get(PlanNote if is_plan_note else GaNote, reference_id, with_for_update=True)
        if note is None or note.status == GaNoteStatus.CLOSED:
            raise HTTPException(409, "Shënimi nuk është më i hapur.")
        await (check_plan_note if is_plan_note else check_ga_note)(note, user, db)
        await plan.add_selection(db, week_start, kind, reference_id, check_departments=False)
        row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
        placement = plan.Placement.model_validate(row.placement or {})
        current_ids = [entry.user_id for entry in card.assignments if entry.user_id is not None]
        owners = list(dict.fromkeys([*current_ids, *payload.add_user_ids]))
        placement.note_assignee_ids = owners
        placement.assignment_keys = None
        placement.hidden_from_plan = False
        for owner in requested_ids - set(current_ids):
            placement.overrides[plan.assignment_key(note.id, owner)] = interval
        if "note_task_type" in payload.model_fields_set:
            placement.note_task_type = payload.note_task_type
        if is_plan_note:
            brief = dict(note.planning_brief or {})
            if requested_ids:
                directory = (await db.scalars(select(User).where(User.id.in_(owners)))).all()
                names = {entry.id: entry.full_name or entry.username or entry.email for entry in directory}
                brief.update(kush=", ".join(names[owner] for owner in owners), kush_user_ids=[str(owner) for owner in owners])
            if "note_task_type" in payload.model_fields_set:
                brief["lloji_det"] = payload.note_task_type
            note.planning_brief = brief
        row.placement = placement.model_dump(mode="json")
        if not is_plan_note:
            await refresh_note_summary(db, reference_id)
        await db.commit()
        return Response(status_code=204)

    task = await db.get(Task, payload.task_id)
    if task is None or task.status == "DONE":
        raise HTTPException(409, "Detyra nuk është më aktive.")
    ensure_task_editor(user, task)
    source_note_id = task.plan_note_origin_id or task.ga_note_origin_id
    async def owner_tasks():
        if task.plan_note_origin_id:
            group = Task.plan_note_origin_id == source_note_id
        elif task.ga_note_origin_id:
            group = Task.ga_note_origin_id == source_note_id
        elif task.fast_task_group_id:
            group = Task.fast_task_group_id == task.fast_task_group_id
        else:
            group = Task.id == task.id
        members = list((await db.scalars(select(Task).where(group, Task.is_active.is_(True))
                       .order_by(Task.id))).all())
        owners = {entry.assigned_to: entry for entry in members if entry.assigned_to is not None}
        by_id = {entry.id: entry for entry in members}
        for task_id, owner in await db.execute(select(TaskAssignee.task_id, TaskAssignee.user_id)
                .where(TaskAssignee.task_id.in_(by_id))):
            owners[owner] = by_id[task_id]
        return owners

    async def place_new_owners(_task):
        await db.flush()
        owners = await owner_tasks()
        ranges = {}
        for owner in requested_ids:
            entry = owners.get(owner)
            if entry is None:
                raise HTTPException(409, "Përgjegjësi nuk u ruajt te detyra.")
            if any(assignment.user_id == owner and assignment.task_id == entry.id for assignment in card.assignments):
                continue
            ref = await plan.task_reference_for_week(db, week_start, entry)
            ranges.setdefault(ref, {})[plan.assignment_key(entry.id, owner)] = interval
        for (entry_kind, entry_ref), overrides in ranges.items():
            await save_ranges(db, week_start, entry_kind, entry_ref, overrides)

    current = await owner_tasks()
    desired = list(dict.fromkeys([*current, *payload.add_user_ids]))
    if source_note_id:
        is_plan_note = task.plan_note_origin_id is not None
        note = await db.get(PlanNote if is_plan_note else GaNote, source_note_id, with_for_update=True)
        if note is None:
            raise HTTPException(404, "Shënimi burimor nuk u gjet.")
        await (check_plan_note if is_plan_note else check_ga_note)(note, user, db)
        current = await owner_tasks()
        desired = list(dict.fromkeys([*current, *payload.add_user_ids]))
        notifications = []
        if requested_ids - set(current):
            reconcile = reconcile_plan_note_task_assignees if is_plan_note else reconcile_ga_note_task_assignees
            result = await reconcile(db, note=note, desired_assignee_ids=desired, actor_user_id=user.id)
            notifications = [
                add_notification(db=db, user_id=entry.assigned_to, type=NotificationType.assignment,
                                 title="Task assigned", body=notification_task_preview(entry.title),
                                 data={"task_id": str(entry.id)})
                for entry in result.created_tasks
            ]
        await place_new_owners(task)
        if not is_plan_note:
            await refresh_note_summary(db, source_note_id)
        await db.commit()
        for notification in notifications:
            try:
                await publish_notification(user_id=notification.user_id, notification=notification)
            except Exception:
                pass
    elif requested_ids - set(current):
        await update_task_in_session(task.id, TaskUpdate(assignees=desired), db, user, before_commit=place_new_owners)
    else:
        await place_new_owners(task)
        await db.commit()
    return Response(status_code=204)


@router.patch("/{week_start}/plan/{kind}/{reference_id}/placement", response_model=plan.Placement)
async def move_assignment(
    week_start: Annotated[date, Depends(monday)],
    kind: plan.SelectionKind,
    reference_id: uuid.UUID,
    payload: plan.MoveAssignment,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    end = payload.through or payload
    if not (0 <= (payload.day - week_start).days <= 4 and 0 <= (end.day - week_start).days <= 4):
        raise HTTPException(422, "Zgjidh një ditë pune brenda javës.")
    if (end.day, end.period) < (payload.day, payload.period):
        raise HTTPException(422, "Fundi duhet të jetë pas fillimit.")
    if any(not (payload.day, payload.period) < (slot.day, slot.period) < (end.day, end.period)
           for slot in payload.excluded):
        raise HTTPException(422, "Qelizat e përjashtuara duhet të jenë brenda intervalit.")
    await plan.require_draft(db, week_start)
    try:
        row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
    except ProgrammingError as exc:
        if getattr(exc.orig, "sqlstate", None) != "42703" or "placement" not in str(exc.orig):
            raise
        raise HTTPException(503, "Ruajtja e zhvendosjeve kërkon migrimin 0229 të bazës së të dhënave.") from exc
    placement = plan.Placement.model_validate(row.placement or {}) if row else plan.Placement(automatic_only=True)
    key = plan.assignment_key(payload.task_id, payload.user_id)
    if placement.automatic_only or (placement.assignment_keys is not None and key not in placement.assignment_keys):
        cards = await plan.cards_for_week(db, week_start)
    else:
        cards = await plan.load_cards(db, [(kind, reference_id)], {(kind, reference_id): placement},
                                      week_start=week_start)
    assignment = next((entry for card in cards if (card.kind, card.reference_id) == (kind, reference_id)
                       for entry in card.assignments
                       if entry.task_id == payload.task_id and entry.user_id == payload.user_id), None)
    if assignment is None:
        raise HTTPException(404, "Përgjegjësi i detyrës nuk u gjet.")
    await plan.require_draft(db, week_start, department_ids=[assignment.department_id])
    if row is None:
        await db.execute(insert(WeeklyPlannerShortSelection).values(
            week_start=week_start, kind=kind, reference_id=reference_id, placement=placement.model_dump(mode="json"),
        ).on_conflict_do_nothing())
        row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
        if row is None:
            raise HTTPException(409, "Plani u ndryshua ndërkohë. Provo përsëri.")
        placement = plan.Placement.model_validate(row.placement or {})
    saved = placement.overrides.get(key)
    current = saved or plan.initial_entry_range(assignment, week_start)
    if payload.remove_slot:
        slot = plan.Slot(day=payload.day, period=payload.period)
        if not current.includes(slot) and payload.user_id and (saved or assignment.dated_slot is None):
            leave = await plan.leave_slots_for_week(db, week_start)
            current = plan.entry_range_without_leave(assignment, saved, leave.get(payload.user_id, set()), week_start) or current
        if current.includes(slot):
            current.excluded.append(slot)
            placement.overrides[key] = current
    else:
        target = plan.SlotRange(day=payload.day, period=payload.period, through=payload.through, excluded=payload.excluded)
        source = payload.source
        if source and payload.user_id and any(
            source.includes(slot) and not current.includes(slot) for slot in plan.workweek_slots(week_start)
        ):
            # A fully blocked interval appears in the nearest free half-day in Short.
            # Match that displayed source before treating the edit as stale.
            leave = await plan.leave_slots_for_week(db, week_start)
            current = plan.entry_range_without_leave(assignment, saved, leave.get(payload.user_id, set()), week_start) or current
        placement.overrides[key] = (
            plan.update_slot_range(week_start, current, target, source)
            if payload.append or source else target
        )
    if assignment.date_only and key in placement.overrides:
        if placement.automatic_only:
            placement.automatic_only = False
            placement.assignment_keys = []
        if placement.assignment_keys is not None and key not in placement.assignment_keys:
            placement.assignment_keys.append(key)
    if kind == "px_note" and key in placement.overrides:
        ranges = ([interval for owner in placement.note_assignee_ids or []
                   if (interval := placement.overrides.get(plan.assignment_key(reference_id, owner))) is not None]
                  if placement.note_has_explicit_due else [placement.overrides[key]])
        await plan.sync_px_note_dates(db, week_start, reference_id, ranges, preserve_due=placement.note_has_explicit_due)
    row.placement = placement.model_dump(mode="json")
    await db.commit()
    return placement


@router.delete("/{week_start}/plan/{kind}/{reference_id}", status_code=204)
async def exclude_task(
    week_start: Annotated[date, Depends(monday)],
    kind: plan.SelectionKind,
    reference_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    await plan.require_draft(db, week_start)
    cards = await plan.cards_for_week(db, week_start)
    await plan.require_draft(db, week_start, department_ids={
        entry.department_id for card in cards if (card.kind, card.reference_id) == (kind, reference_id)
        for entry in card.assignments
    })
    if kind == "px_note":
        row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id))
        if row:
            placement = plan.Placement.model_validate(row.placement or {})
            placement.hidden_from_plan = True
            row.placement = placement.model_dump(mode="json")
        await db.commit()
        return Response(status_code=204)
    await db.execute(delete(WeeklyPlannerShortSelection).where(
        WeeklyPlannerShortSelection.week_start == week_start,
        WeeklyPlannerShortSelection.kind == kind,
        WeeklyPlannerShortSelection.reference_id == reference_id,
    ))
    await db.commit()
    return Response(status_code=204)


@router.get("/{week_start}", response_model=WeekOut)
async def get_week(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> WeekOut:
    points = await db.scalars(select(WeeklyPlannerShortPoint).where(WeeklyPlannerShortPoint.week_start == week_start))
    points = points.all()
    task_ids = {point.task_id for point in points if point.task_id is not None}
    titles = dict((await db.execute(select(Task.id, Task.title).where(
        Task.id.in_(task_ids), plan.task_starts_by_week_end(week_start),
    ))).all()) if task_ids else {}
    week = await db.get(WeeklyPlannerShortWeek, week_start)
    comments = await db.scalars(
        select(WeeklyPlannerShortComment)
        .where(WeeklyPlannerShortComment.week_start == week_start)
        .order_by(WeeklyPlannerShortComment.created_at, WeeklyPlannerShortComment.id)
    )
    return WeekOut(
        questions=list(QUESTIONS),
        points=[PointOut.model_validate(row).model_copy(update={"task_title": titles.get(row.task_id)}) for row in points],
        comments=[CommentOut.model_validate(row) for row in comments],
        confirmation=WeekConfirmation.model_validate(week) if week else WeekConfirmation(),
        department_confirmations=(week.department_confirmations or {}) if week else {},
    )


@router.put("/{week_start}/confirmation", response_model=WeekConfirmation)
async def confirm_week(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    department_id: Annotated[uuid.UUID | None, Query()] = None,
):
    department_id = department_id or user.department_id
    if department_id is None:
        raise HTTPException(422, "Zgjidh departamentin për konfirmim.")
    ensure_department_access(user, department_id)
    week = await plan.lock_week(db, week_start)
    notifications = []
    confirmations = dict(week.department_confirmations or {})
    key = str(department_id)
    if key not in confirmations:
        cards = await plan.cards_for_week(db, week_start)
        if problem := await plan.confirmation_problem(db, week_start, department_id, cards):
            raise HTTPException(409, problem)
        notifications = await apply_confirmed_week(db, week_start, user, department_id, cards, set(confirmations) | {key})
        confirmations[key] = {
            "confirmed_at": datetime.now(timezone.utc).isoformat(), "confirmed_by": str(user.id),
            "confirmed_by_name": user.full_name,
        }
        week.department_confirmations = confirmations
    result = WeekConfirmation.model_validate(confirmations[key])
    await db.commit()
    for notification in notifications:
        try:
            await publish_notification(user_id=notification.user_id, notification=notification)
        except Exception:
            pass
    return result


@router.delete("/{week_start}/confirmation", response_model=WeekConfirmation)
async def reopen_week(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(require_manager_or_admin)],
    department_id: Annotated[uuid.UUID | None, Query()] = None,
):
    department_id = department_id or user.department_id
    if department_id is None:
        raise HTTPException(422, "Zgjidh departamentin për rihapje.")
    ensure_department_access(user, department_id)
    week = await plan.lock_week(db, week_start)
    week.department_confirmations = {key: value for key, value in (week.department_confirmations or {}).items()
                                     if key != str(department_id)}
    await db.commit()
    return WeekConfirmation()


@router.get('/{week_start}/discussions', response_model=list[RecordedDiscussion])
async def get_discussions(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[RecordedDiscussion]:
    meeting = DiscordVoiceMeeting
    recorded_at = func.coalesce(meeting.started_at, meeting.created_at)
    start, end = recording_window_for_plan_week(week_start)
    rows = (await db.execute(select(meeting.id, recorded_at, meeting.status, meeting.partial,
        meeting.summary_progress[RESULT_KEY]).where(meeting.recorder == 'px_jav_short',
        meeting.guild_id == settings.DISCORD_GUILD_ID, recorded_at >= start, recorded_at < end)
        .order_by(recorded_at.desc(), meeting.id))).all()
    segment = DiscordVoiceSegment
    keys = {(meeting_id, item['segment']) for meeting_id, _, _, _, items in rows for item in items or []}
    ids = {}
    if keys:
        ids = {(mid, sequence): sid for mid, sequence, sid in (await db.execute(
            select(segment.session_id, segment.sequence, segment.id)
            .where(tuple_(segment.session_id, segment.sequence).in_(keys)))).all()}
    return [RecordedDiscussion(meeting_id=meeting_id, started_at=at, partial=partial,
        status=('available' if isinstance(items, list) else
                'processing' if status in ('STARTING', 'LISTENING', 'FINALIZING', 'INTERRUPTED') else 'unavailable'),
        items=[TranscriptDiscussion(point=item['point'], summary=item['summary'], segment_id=ids[key])
               for item in items or [] if (key := (meeting_id, item['segment'])) in ids])
        for meeting_id, at, status, partial, items in rows]


@router.put("/{week_start}/points/{point}", response_model=PointOut)
async def save_point(
    week_start: Annotated[date, Depends(monday)],
    point: PointNumber,
    payload: PointInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(require_manager_or_admin)],
) -> PointOut:
    await plan.require_draft(db, week_start)
    previous = await db.get(WeeklyPlannerShortPoint, (week_start, point))
    values = {**payload.model_dump(exclude_unset=True), "owner": payload.owner or None,
              "decision": payload.decision, "due_date": payload.due_date}
    task_id = values.get("task_id", previous.task_id if previous else None)
    task = await db.get(Task, task_id) if task_id else None
    if task_id and task_id != (previous.task_id if previous else None):
        task = await db.scalar(select(Task).where(
            Task.id == task_id, Task.is_active.is_(True), Task.work_staff_filter(), *plan.manual_task_filters(),
            plan.task_starts_by_week_end(week_start),
        ))
        if task is None:
            raise HTTPException(404, "Detyra nuk u gjet.")
        kind, reference_id = await plan.task_reference_for_week(db, week_start, task)
        await plan.add_selection(db, week_start, kind, reference_id)
    query = insert(WeeklyPlannerShortPoint).values(week_start=week_start, point=point, **values)
    await db.execute(query.on_conflict_do_update(index_elements=["week_start", "point"], set_=values))
    await db.commit()
    cutoff = plan.start_date_cutoff(week_start)
    visible = task and (cutoff is None or task.start_date is None or task.start_date < cutoff)
    return PointOut(point=point, decision=payload.decision, owner=payload.owner or None, due_date=payload.due_date,
                    task_id=task_id, task_title=task.title if visible else None)


@router.post("/{week_start}/points/{point}/comments", response_model=CommentOut, status_code=201)
async def add_comment(
    week_start: Annotated[date, Depends(monday)],
    point: PointNumber,
    payload: CommentInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> CommentOut:
    query = insert(WeeklyPlannerShortComment).values(
        id=payload.id, week_start=week_start, point=point,
        author_id=user.id, author_name=user.full_name, body=payload.body,
    )
    await db.execute(query.on_conflict_do_nothing(index_elements=["id"]))
    comment = await db.get(WeeklyPlannerShortComment, payload.id)
    if comment is None or (
        comment.week_start, comment.point, comment.author_id, comment.body
    ) != (week_start, point, user.id, payload.body):
        raise HTTPException(409, "Ky identifikues komenti është përdorur tashmë.")
    result = CommentOut.model_validate(comment)
    await db.commit()
    return result

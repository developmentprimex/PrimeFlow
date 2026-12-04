from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.db import get_db
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
from app.models.plan_note import PlanNote
from app.models.task import Task
from app.models.user import User
from app.models.weekly_planner_short import WeeklyPlannerShortComment, WeeklyPlannerShortPoint, WeeklyPlannerShortSelection
from app.services import weekly_planner_short_plan as plan
from app.services.weekly_planner_short_agenda import QUESTIONS, RESULT_KEY

router = APIRouter()
PointNumber = Annotated[int, Path(ge=1, le=len(QUESTIONS))]


class PointInput(BaseModel):
    decision: Literal["check", "o", "x"] | None = None
    owner: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    due_date: date | None = None


class PointOut(PointInput):
    model_config = ConfigDict(from_attributes=True)
    point: int


class CommentInput(BaseModel):
    id: uuid.UUID
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class NoteSelectionInput(BaseModel):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class PlaceTaskInput(plan.Slot):
    user_id: uuid.UUID


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    point: int
    author_name: str
    body: str
    created_at: datetime


class WeekOut(BaseModel):
    questions: list[str]
    points: list[PointOut]
    comments: list[CommentOut]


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
    return await plan.cards_for_week(db, week_start)


@router.get("/{week_start}/task-candidates", response_model=list[plan.ShortTask])
async def task_candidates(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    q: Annotated[str, Query(max_length=160)] = "",
):
    return await plan.candidates(db, q, await plan.read_selections(db, week_start))


@router.get("/{week_start}/current-tasks/{user_id}", response_model=list[plan.CurrentTask])
async def current_tasks(
    week_start: Annotated[date, Depends(monday)],
    user_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows = await db.execute(plan.active_tasks_for(user_id).order_by(Task.updated_at.desc(), Task.id).offset(offset).limit(limit))
    return [plan.CurrentTask(id=row.id, title=row.title) for row in rows]


@router.put("/{week_start}/plan/tasks/{task_id}", status_code=204)
async def include_task(
    week_start: Annotated[date, Depends(monday)],
    task_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    default_monday: bool = False,
):
    task = await db.scalar(select(Task).where(Task.id == task_id, Task.is_active.is_(True), Task.work_staff_filter()))
    if task is None:
        raise HTTPException(404, "Detyra nuk u gjet.")
    await plan.add_selection(db, week_start, *plan.task_reference(task), default_monday=default_monday)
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
    task = await db.scalar(select(Task).where(
        Task.id.in_(plan.active_tasks_for(payload.user_id).with_only_columns(Task.id).where(Task.id == task_id)),
    ))
    if task is None:
        raise HTTPException(404, "Detyra aktive nuk u gjet.")
    kind, reference_id = plan.task_reference(task)
    # A PX JAV forecast note can coexist with the real task created from it.
    if kind == "px_jav":
        existing = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
        if existing and (existing.placement or {}).get("note_assignee_ids") is not None:
            kind, reference_id = "task", task_id
    assignee = await db.scalar(select(User.id).where(
        User.id == payload.user_id, User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))
    if assignee is None:
        raise HTTPException(422, "Detyra nuk i përket këtij përgjegjësi në Short.")
    key = plan.assignment_key(task_id, payload.user_id)
    slot = plan.SlotRange(day=payload.day, period=payload.period)
    initial = plan.Placement(assignment_keys=[key], overrides={key: slot})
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
    placement.overrides[key] = slot
    row.placement = placement.model_dump(mode="json")
    await db.commit()
    return Response(status_code=204)


@router.put("/{week_start}/plan/px-jav-notes/{note_id}", status_code=204)
async def include_note(
    week_start: Annotated[date, Depends(monday)],
    note_id: uuid.UUID,
    payload: NoteSelectionInput,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    note = await db.get(PlanNote, note_id, with_for_update=True)
    if note is None:
        raise HTTPException(404, "Shënimi PX JAV nuk u gjet.")
    ids = list(dict.fromkeys(payload.user_ids))
    users = (await db.scalars(select(User).where(
        User.id.in_(ids), User.work_staff_filter(), User.is_active.is_(True),
        User.weekly_planner_hidden.is_(False), User.department_id.is_not(None),
    ))).all()
    names = {entry.id: entry.full_name or entry.username or entry.email for entry in users}
    if len(names) != len(ids):
        raise HTTPException(422, "Zgjidh përgjegjës që shfaqen në planin Short.")
    selected_names = ", ".join(names[user_id] for user_id in ids)
    if len(selected_names) > 4000:
        raise HTTPException(422, "Lista e përgjegjësve është shumë e gjatë.")
    await plan.add_selection(db, week_start, "px_jav", note_id)
    selection = await db.get(WeeklyPlannerShortSelection, (week_start, "px_jav", note_id), with_for_update=True)
    placement = plan.Placement.model_validate(selection.placement or {})
    placement.note_assignee_ids = ids
    placement.assignment_keys = None
    selection.placement = placement.model_dump(mode="json")
    note.planning_brief = {**(note.planning_brief or {}), "kush": selected_names, "kush_user_ids": [str(value) for value in ids]}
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
        cards = await plan.load_cards(db, [(kind, reference_id)], {(kind, reference_id): placement})
    if not any(entry.task_id == payload.task_id and entry.user_id == payload.user_id
               for card in cards if (card.kind, card.reference_id) == (kind, reference_id)
               for entry in card.assignments):
        raise HTTPException(404, "Përgjegjësi i detyrës nuk u gjet.")
    if row is None:
        await db.execute(insert(WeeklyPlannerShortSelection).values(
            week_start=week_start, kind=kind, reference_id=reference_id, placement=placement.model_dump(mode="json"),
        ).on_conflict_do_nothing())
        row = await db.get(WeeklyPlannerShortSelection, (week_start, kind, reference_id), with_for_update=True)
        if row is None:
            raise HTTPException(409, "Plani u ndryshua ndërkohë. Provo përsëri.")
        placement = plan.Placement.model_validate(row.placement or {})
    if payload.remove_slot:
        current = placement.overrides.get(key) or plan.SlotRange(day=week_start, period="am")
        slot = plan.Slot(day=payload.day, period=payload.period)
        last = current.through or current
        position = (slot.day, slot.period)
        if (current.day, current.period) <= position <= (last.day, last.period) and slot not in current.excluded:
            current.excluded.append(slot)
            placement.overrides[key] = current
    else:
        placement.overrides[key] = plan.SlotRange(day=payload.day, period=payload.period, through=payload.through)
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
    comments = await db.scalars(
        select(WeeklyPlannerShortComment)
        .where(WeeklyPlannerShortComment.week_start == week_start)
        .order_by(WeeklyPlannerShortComment.created_at, WeeklyPlannerShortComment.id)
    )
    return WeekOut(
        questions=list(QUESTIONS),
        points=[PointOut.model_validate(row) for row in points],
        comments=[CommentOut.model_validate(row) for row in comments],
    )


@router.get('/{week_start}/discussions', response_model=list[RecordedDiscussion])
async def get_discussions(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[RecordedDiscussion]:
    meeting = DiscordVoiceMeeting
    recorded_at = func.coalesce(meeting.started_at, meeting.created_at)
    tz = ZoneInfo(settings.APP_TIMEZONE)
    start = datetime.combine(week_start, time.min, tz)
    end = datetime.combine(week_start + timedelta(days=7), time.min, tz)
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
    values = {**payload.model_dump(), "owner": payload.owner or None}
    query = insert(WeeklyPlannerShortPoint).values(week_start=week_start, point=point, **values)
    await db.execute(query.on_conflict_do_update(index_elements=["week_start", "point"], set_=values))
    await db.commit()
    return PointOut(point=point, **values)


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

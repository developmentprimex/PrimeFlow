from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.db import get_db
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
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
    return await plan.load_cards(db, await plan.read_selections(db, week_start))


@router.get("/{week_start}/task-candidates", response_model=list[plan.ShortTask])
async def task_candidates(
    week_start: Annotated[date, Depends(monday)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    q: Annotated[str, Query(max_length=160)] = "",
):
    return await plan.candidates(db, q, await plan.read_selections(db, week_start))


@router.put("/{week_start}/plan/tasks/{task_id}", status_code=204)
async def include_task(
    week_start: Annotated[date, Depends(monday)],
    task_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    task = await db.scalar(select(Task).where(Task.id == task_id, Task.is_active.is_(True), Task.work_staff_filter()))
    if task is None:
        raise HTTPException(404, "Detyra nuk u gjet.")
    await plan.add_selection(db, week_start, *plan.task_reference(task))
    await db.commit()
    return Response(status_code=204)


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

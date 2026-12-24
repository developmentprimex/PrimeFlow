"""Takimet: notes, questions and decisions per meeting session.

Notes stay with their meeting until a user sends them to PX Notes (alone or
merged). Tasks are then created from that PX note with the existing workflow,
while meeting-note statuses are maintained manually and independently.
"""
from __future__ import annotations

import logging
import shutil
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, cast, Date, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.access import ensure_task_editor
from app.api.routers.meeting_recordings import load_recording
from app.api.routers.recording_analysis import AnalysisStart, queue_recording_analysis
from app.config import settings
from app.db import get_db
from app.models.ga_note_attachment import GaNoteAttachment
from app.models.enums import UserRole
from app.models.meeting import Meeting, MeetingParticipant
from app.models.meeting_bz_review import MeetingBzReview
from app.models.meeting_client import MeetingClient
from app.models.meeting_note import MeetingNote, MeetingNoteAttachment, MeetingNoteChange, MeetingNotePage
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.meeting_recording import MeetingRecording
from app.models.meeting_session_summary import MeetingSessionSummary
from app.models.project import Project
from app.models.primeflow_report_delivery_run import GA_MEETING_REPORT_TYPES, PrimeFlowReportDeliveryRun
from app.models.primeflow_report_snapshot import PrimeFlowReportSnapshot
from app.models.recording_analysis import RecordingAction, RecordingAnalysis
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.user import User
from app.schemas.ga_note import GaNoteCreate
from app.schemas.task import TaskCreate
from app.schemas.meeting import MeetingClientIdentification, MeetingClientCreate, MeetingClientOut
from app.services.meeting_clients import resolve_meeting_client
from app.services.ga_note_creation import build_ga_note
from app.services.meeting_occurrence import meeting_occurs_on_date
from app.services.meeting_session_summary import (
    WAIT_TRANSCRIPT, SummaryTranslationUnavailable, fingerprint, localized_summary, ready_recordings,
    summary_inputs, summary_is_current, summary_with_findings,
)
from app.services.recording_session import recording_session_date, recording_session_date_sql
from app.services.meeting_participants import manual_participant_ids, meeting_to_out
from app.services.ga_identity import is_ga_user
from app.services import meeting_bz_review as bz, tak_int_recordings
from app.services.microsoft_calendar_sync import is_common_view_visible_meeting

router = APIRouter()
logger = logging.getLogger(__name__)

NOTE_KINDS = ("NOTE", "QUESTION")


# ---------------------------------------------------------------- schemas

class MeetingNoteAttachmentOut(BaseModel):
    id: uuid.UUID
    original_filename: str
    content_type: str | None = None
    size_bytes: int
    created_at: datetime


class MeetingNoteOut(BaseModel):
    id: uuid.UUID
    meeting_id: uuid.UUID
    occurrence_date: date
    kind: str
    reference: str | None = None
    content: str
    answer: str | None = None
    source: str
    recording_id: uuid.UUID | None = None
    recording_mime_type: str | None = None
    recording_capture_source_type: str | None = None
    recording_action_id: uuid.UUID | None = None
    recording_seconds: float | None = None
    assignee_user_id: uuid.UUID | None = None
    due_date: date | None = None
    ga_note_id: uuid.UUID | None = None
    is_closed: bool = False
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    attachments: list[MeetingNoteAttachmentOut] = []
    # Read from the tasks created in PX Notes from the linked PX note.
    task_status: str | None = None
    manual_status: str = "TODO"
    task_ids: list[uuid.UUID] = []


class MeetingNoteCreate(BaseModel):
    occurrence_date: date
    content: str = Field(min_length=1, max_length=10000)
    kind: Literal["NOTE", "QUESTION"] = "NOTE"
    reference: str | None = Field(default=None, max_length=200)
    answer: str | None = Field(default=None, max_length=10000)
    assignee_user_id: uuid.UUID | None = None
    due_date: date | None = None


class NoteSessionContext(BaseModel):
    page_id: uuid.UUID
    meeting_id: uuid.UUID
    occurrence_date: date


class MeetingNoteUpdate(BaseModel):
    manual_status: Literal["TODO", "IN_PROGRESS", "WAITING_CLIENT", "WAITING_CONFIRMATION", "DONE"] = "TODO"
    content: str | None = Field(default=None, min_length=1, max_length=10000)
    kind: Literal["NOTE", "QUESTION"] | None = None
    reference: str | None = Field(default=None, max_length=200)
    answer: str | None = Field(default=None, max_length=10000)
    assignee_user_id: uuid.UUID | None = None
    due_date: date | None = None
    is_closed: bool | None = None
    session_context: NoteSessionContext | None = None
    expected_updated_at: datetime | None = None


class NotePageSelection(BaseModel):
    page_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)


class NotePageCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    client_id: uuid.UUID | None = None


class NotePageMeetingSelection(BaseModel):
    meeting_id: uuid.UUID
    expected_page_id: uuid.UUID | None
    assign_page_client: bool = False


class NotePageMeetingsSelection(BaseModel):
    meetings: list[NotePageMeetingSelection] = Field(min_length=1)
    automatic: bool = False


class SendToPxIn(BaseModel):
    note_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    merge: bool = False


class MeetingPointSelection(BaseModel):
    note_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class MeetingTaskSearch(MeetingPointSelection):
    query: str = Field(default="", max_length=200)


class MeetingTaskLink(MeetingPointSelection):
    task_id: uuid.UUID
    expected_title: str
    note_versions: dict[uuid.UUID, datetime]


class TrainingIn(BaseModel):
    is_training: bool


class DismissIn(BaseModel):
    dismissed: bool = True


BzQuestion = Literal["distributed", "clarified", "discussed", "problems"]


class BzAnswerIn(BaseModel):
    action: Literal["answer"]
    question: BzQuestion
    value: Literal["yes", "no", "partial"]
    expected_answer_version: int | None


class BzCommentIn(BaseModel):
    action: Literal["comment"]
    question: BzQuestion
    value: str = Field(min_length=1, max_length=2000)


class BzConfirmIn(BaseModel):
    action: Literal["confirm", "send"]
    expected_version: int = Field(ge=0)


class BzPointDecisionIn(BaseModel):
    action: Literal["point_skip", "point_reset"]
    point_id: uuid.UUID


class BzPointTaskIn(BaseModel):
    action: Literal["point_task"]
    point_id: uuid.UUID
    title: Annotated[str, Field(min_length=2, max_length=500)]
    assigned_to: uuid.UUID | None = None
    due_date: date | None = None


BzAction = Annotated[BzAnswerIn | BzCommentIn | BzConfirmIn | BzPointDecisionIn | BzPointTaskIn,
                     Field(discriminator="action")]


# ---------------------------------------------------------------- helpers

def _tz() -> ZoneInfo:
    return ZoneInfo(settings.APP_TIMEZONE)


def _today() -> date:
    return datetime.now(_tz()).date()


def _local_date(value: datetime | None) -> date | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_tz()).date()


def _upload_dir() -> Path:
    base = Path(settings.MEETING_NOTES_UPLOAD_DIR)
    if not base.is_absolute():
        base = Path(__file__).resolve().parents[3] / base
    return base


def _ga_upload_dir() -> Path:
    base = Path(settings.GA_NOTES_UPLOAD_DIR)
    if not base.is_absolute():
        base = Path(__file__).resolve().parents[3] / base
    return base


def aggregate_task_status(statuses: list[str]) -> str | None:
    """Mirror PX Notes' aggregateTaskStatus so both views show the same colour."""
    values = [str(getattr(s, "value", s) or "TODO").upper() for s in statuses]
    values = [v if v in ("TODO", "IN_PROGRESS", "WAITING_CLIENT", "WAITING_CONFIRMATION", "DONE") else "TODO" for v in values]
    if not values:
        return None
    if all(v == "DONE" for v in values):
        return "DONE"
    if all(v == "WAITING_CONFIRMATION" for v in values):
        return "WAITING_CONFIRMATION"
    if all(v == "WAITING_CLIENT" for v in values):
        return "WAITING_CLIENT"
    if any(v == "IN_PROGRESS" for v in values):
        return "IN_PROGRESS"
    any_waiting = any(v in ("WAITING_CONFIRMATION", "WAITING_CLIENT") for v in values)
    any_todo = any(v == "TODO" for v in values)
    if any_waiting and any_todo:
        return "IN_PROGRESS"
    if any_waiting:
        return "WAITING_CONFIRMATION"
    if any(v == "DONE" for v in values):
        return "IN_PROGRESS"
    return "TODO"


async def _task_map(db: AsyncSession, ga_note_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str | None, list[uuid.UUID]]]:
    ids = [i for i in set(ga_note_ids) if i is not None]
    if not ids:
        return {}
    rows = (await db.execute(
        select(Task.id, Task.ga_note_origin_id, Task.status).where(
            Task.ga_note_origin_id.in_(ids), Task.is_active.is_(True)
        )
    )).all()
    grouped: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for task_id, note_id, task_status in rows:
        grouped[note_id].append((task_id, task_status))
    return {
        note_id: (aggregate_task_status([s for _, s in items]), [t for t, _ in items])
        for note_id, items in grouped.items()
    }


def _note_out(note: MeetingNote, tasks: dict, recording_mime_type: str | None = None,
              recording_capture_source_type: str | None = None) -> MeetingNoteOut:
    task_status, task_ids = tasks.get(note.ga_note_id, (None, [])) if note.ga_note_id else (None, [])
    return MeetingNoteOut(
        id=note.id,
        meeting_id=note.meeting_id,
        occurrence_date=note.occurrence_date,
        kind=note.kind,
        reference=note.reference,
        content=note.content,
        answer=note.answer,
        source=note.source,
        recording_id=note.recording_id,
        recording_mime_type=recording_mime_type,
        recording_capture_source_type=recording_capture_source_type,
        recording_action_id=note.recording_action_id,
        recording_seconds=note.recording_seconds,
        assignee_user_id=note.assignee_user_id,
        due_date=note.due_date,
        ga_note_id=note.ga_note_id,
        is_closed=bool(note.is_closed),
        created_by=note.created_by,
        created_at=note.created_at,
        updated_at=note.updated_at,
        attachments=[
            MeetingNoteAttachmentOut(
                id=a.id, original_filename=a.original_filename, content_type=a.content_type,
                size_bytes=a.size_bytes, created_at=a.created_at,
            )
            for a in (note.attachments or [])
        ],
        task_status=task_status,
        manual_status=note.manual_status,
        task_ids=task_ids,
    )


async def _notes_out(db: AsyncSession, notes: list[MeetingNote], tasks: dict | None = None) -> list[MeetingNoteOut]:
    if tasks is None:
        tasks = await _task_map(db, [n.ga_note_id for n in notes if n.ga_note_id])
    ids = {note.recording_id for note in notes if note.recording_id}
    recording_formats = {}
    if ids:
        rows = await db.execute(select(MeetingRecording.id, MeetingRecording.mime_type, MeetingRecording.capture_source_type).where(
            MeetingRecording.id.in_(ids), MeetingRecording.deleted_at.is_(None),
        ))
        recording_formats = {id: (mime, source) for id, mime, source in rows}
    return [_note_out(note, tasks, *recording_formats.get(note.recording_id, ())) for note in notes]


def _is_open(note: MeetingNote, tasks: dict) -> bool:
    return not note.is_closed and note.manual_status != "DONE"


async def _get_meeting(db: AsyncSession, meeting_id: uuid.UUID) -> Meeting:
    meeting = await db.get(Meeting, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Takimi nuk u gjet.")
    return meeting


async def _get_note(db: AsyncSession, note_id: uuid.UUID) -> MeetingNote:
    note = await db.get(MeetingNote, note_id)
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shënimi nuk u gjet.")
    return note


def _occurrences(meeting: Meeting, start: date, end: date) -> list[date]:
    tz = _tz()
    days = []
    current = start
    while current <= end:
        if meeting_occurs_on_date(meeting, current, local_timezone=tz):
            days.append(current)
        current += timedelta(days=1)
    return days


def _is_recurring(meeting: Meeting) -> bool:
    return str(meeting.recurrence_type or "").lower() in ("weekly", "monthly", "yearly")


def _listed_occurrences(meeting: Meeting, today: date) -> set[date]:
    if not _is_recurring(meeting):
        day = _local_date(meeting.starts_at) or _local_date(meeting.created_at)
        return {day} if day else set()
    window = 120 if str(meeting.recurrence_type).lower() == "weekly" else 400
    past = _occurrences(meeting, today - timedelta(days=window), today)[-10:]
    future = _occurrences(meeting, today + timedelta(days=1), today + timedelta(days=62))[:1]
    return set(past + future)


def _meeting_kind(meeting: Meeting) -> str:
    if getattr(meeting, "is_training", False):
        return "TRAINING"
    return "INTERNAL" if meeting.meeting_type == "internal" else "EXTERNAL"


def _visible_meeting_filter():
    return or_(
        Meeting.calendar_sync_status.is_(None),
        Meeting.calendar_sync_status.notin_(("excluded", "out_of_window")),
    )


def _page_out(page: MeetingNotePage, client_name: str | None = None) -> dict:
    return {"id": page.id, "title": page.title, "client_id": page.client_id, "client_name": client_name}


async def _has_session_evidence(db: AsyncSession, meeting: Meeting, day: date) -> bool:
    if not _is_recurring(meeting) and day == (_local_date(meeting.starts_at) or _local_date(meeting.created_at)):
        return True
    note_id = await db.scalar(select(MeetingNote.id).where(
        MeetingNote.meeting_id == meeting.id, MeetingNote.occurrence_date == day,
    ).limit(1))
    change_id = await db.scalar(select(MeetingNoteChange.id).where(
        MeetingNoteChange.page_id == meeting.note_page_id, MeetingNoteChange.meeting_id == meeting.id,
        MeetingNoteChange.occurrence_date == day,
    ).limit(1))
    if note_id or change_id:
        return True
    if await db.scalar(select(MeetingRecording.id).where(
        MeetingRecording.meeting_id == meeting.id, MeetingRecording.deleted_at.is_(None),
        recording_session_date_sql() == day,
    ).limit(1)):
        return True
    return meeting.meeting_type == "internal" and (meeting.id, day) in await tak_int_recordings.transcript_statuses(db, [meeting.id])


async def _save_attachments(db: AsyncSession, note: MeetingNote, files: list[UploadFile], user) -> list[MeetingNoteAttachment]:
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nuk u ngarkua asnjë skedar.")
    if len(files) > settings.GA_NOTES_MAX_FILES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Maksimumi {settings.GA_NOTES_MAX_FILES} skedarë.")
    max_bytes = settings.GA_NOTES_MAX_FILE_MB * 1024 * 1024
    note_dir = _upload_dir() / str(note.id)
    note_dir.mkdir(parents=True, exist_ok=True)
    created: list[MeetingNoteAttachment] = []
    stored: list[Path] = []
    try:
        for upload in files:
            attachment_id = uuid.uuid4()
            original = (upload.filename or "screenshot.png").strip() or "screenshot.png"
            stored_name = f"{attachment_id}{Path(original).suffix}"
            path = note_dir / stored_name
            size = 0
            with path.open("wb") as buffer:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > max_bytes:
                        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Skedari është më i madh se {settings.GA_NOTES_MAX_FILE_MB}MB.")
                    buffer.write(chunk)
            stored.append(path)
            attachment = MeetingNoteAttachment(
                id=attachment_id, note_id=note.id, original_filename=original, stored_filename=stored_name,
                content_type=upload.content_type, size_bytes=size, created_by=user.id,
            )
            db.add(attachment)
            created.append(attachment)
            await upload.close()
        await db.flush()
    except Exception:
        for path in stored:
            path.unlink(missing_ok=True)
        raise
    return created


async def _reload(db: AsyncSession, note_id: uuid.UUID) -> MeetingNote:
    db.expire_all()
    return (await db.execute(select(MeetingNote).where(MeetingNote.id == note_id))).scalar_one()


# ---------------------------------------------------------------- meetings

@router.get("/clients", response_model=list[MeetingClientOut])
async def list_clients(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return (await db.execute(select(MeetingClient).order_by(MeetingClient.name_key))).scalars().all()


@router.post("/clients", response_model=MeetingClientOut)
async def create_client(payload: MeetingClientCreate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    client = await resolve_meeting_client(db, client_name=payload.name, actor_id=user.id)
    await db.commit()
    return client

@router.get("/overview")
async def meetings_overview(db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                            include_recordings: bool = False, recording_date: date | None = None,
                            include_linked: bool = False):
    """Meetings for the Takimet list with next session and task counts."""
    today = _today()
    recent = datetime.now(timezone.utc) - timedelta(days=45)
    with_notes = select(MeetingNote.meeting_id).distinct()
    criteria = [
        Meeting.recurrence_type.in_(("weekly", "monthly", "yearly")),
        Meeting.starts_at >= recent,
        Meeting.id.in_(with_notes),
    ]
    if include_linked:
        criteria.append(Meeting.note_page_id.is_not(None))
    if recording_date:
        start = datetime.combine(recording_date, datetime.min.time(), tzinfo=_tz())
        end = start + timedelta(days=1)
        criteria.append(and_(Meeting.starts_at < end, or_(Meeting.starts_at >= start, Meeting.ends_at > start)))
    stmt = select(Meeting).where(_visible_meeting_filter(), or_(*criteria))
    meetings = [m for m in (await db.execute(stmt)).scalars().all() if is_common_view_visible_meeting(m)]
    ids = [m.id for m in meetings]
    notes = (await db.execute(
        select(MeetingNote).where(MeetingNote.meeting_id.in_(ids))
    )).scalars().all() if ids else []
    tasks = await _task_map(db, [n.ga_note_id for n in notes if n.ga_note_id])
    counts: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: {"open_notes": 0, "TODO": 0, "IN_PROGRESS": 0, "WAITING": 0, "DONE": 0})
    for note in notes:
        c = counts[note.meeting_id]
        task_status = note.manual_status
        if _is_open(note, tasks):
            c["open_notes"] += 1
        if task_status in ("WAITING_CLIENT", "WAITING_CONFIRMATION"):
            c["WAITING"] += 1
        else:
            c[task_status] += 1
    participants = await manual_participant_ids(db, ids)
    recording_day_meetings = set()
    recording_day_status = {}
    if recording_date:
        recording_day_meetings = {m.id for m in meetings
                                  if (not _is_recurring(m) or (_local_date(m.starts_at) or date.min) <= recording_date)
                                  and meeting_occurs_on_date(m, recording_date, local_timezone=_tz())}
        if recording_day_meetings:
            recording_day_status = dict((await db.execute(
                select(MeetingOccurrenceStatus.meeting_id, MeetingOccurrenceStatus.status)
                .where(MeetingOccurrenceStatus.meeting_id.in_(recording_day_meetings),
                       MeetingOccurrenceStatus.occurrence_date == recording_date)
            )).all())
    recordings_by_meeting = defaultdict(list)
    if include_recordings and ids:
        session_date = recording_session_date_sql()
        recordings = await db.execute(
            select(MeetingRecording.meeting_id, MeetingRecording.id, MeetingRecording.title,
                   MeetingRecording.mime_type, MeetingRecording.status, session_date,
                   MeetingRecording.recording_started_at, MeetingRecording.capture_source_type)
            .where(MeetingRecording.meeting_id.in_(ids), MeetingRecording.deleted_at.is_(None))
            .order_by(session_date.desc(), MeetingRecording.recording_started_at.desc(), MeetingRecording.id)
        )
        for meeting_id, recording_id, title, mime_type, status, day, started_at, source in recordings:
            recordings_by_meeting[meeting_id].append({
                "id": recording_id, "title": title, "mime_type": mime_type, "status": status,
                "occurrence_date": day, "recording_started_at": started_at, "capture_source_type": source,
            })
    out = []
    for meeting in meetings:
        if _is_recurring(meeting):
            past = _occurrences(meeting, today - timedelta(days=62), today)
            future = _occurrences(meeting, today, today + timedelta(days=62))
            last = past[-1] if past else None
            nxt = future[0] if future else None
        else:
            day = _local_date(meeting.starts_at) or _local_date(meeting.created_at)
            last = day if day and day <= today else None
            nxt = day if day and day >= today else None
        out.append({
            "meeting": meeting_to_out(meeting, participant_ids=participants.get(meeting.id, [])).model_dump(mode="json"),
            "kind": _meeting_kind(meeting),
            "note_page_id": meeting.note_page_id,
            "note_page_manually_set": meeting.note_page_manually_set,
            "last_session": last,
            "next_session": nxt,
            "counts": counts[meeting.id],
            **({"recording_day": {
                "date": recording_date,
                "status": recording_day_status.get(meeting.id) or ("planned" if recording_date > today else None),
            }} if recording_date and meeting.id in recording_day_meetings else {}),
            **({"recordings": recordings_by_meeting[meeting.id]} if include_recordings else {}),
        })
    out.sort(key=lambda row: (row["next_session"] is None, row["next_session"] or date.max, row["meeting"]["title"].lower()))
    return out


@router.get("/pages")
async def list_note_pages(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    rows = await db.execute(
        select(MeetingNotePage, MeetingClient.name).outerjoin(MeetingClient, MeetingNotePage.client_id == MeetingClient.id)
        .order_by(MeetingClient.name, MeetingNotePage.title, MeetingNotePage.id)
    )
    return [_page_out(page, client_name) for page, client_name in rows]


@router.post("/pages", status_code=status.HTTP_201_CREATED)
async def create_note_page(payload: NotePageCreate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    title = payload.title.strip()
    if not title:
        raise HTTPException(422, "Jep një emër për faqen e re.")
    client = await db.get(MeetingClient, payload.client_id) if payload.client_id else None
    if payload.client_id and client is None:
        raise HTTPException(404, "Klienti nuk u gjet.")
    page = MeetingNotePage(title=title, client_id=payload.client_id)
    db.add(page)
    await db.flush()
    result = _page_out(page, client.name if client else None)
    await db.commit()
    return result


@router.get("/pages/{page_id}")
async def note_page_detail(page_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                           meeting_id: uuid.UUID | None = None, session: date | None = None):
    page = await db.get(MeetingNotePage, page_id)
    if page is None:
        raise HTTPException(404, "Faqja e shënimeve nuk u gjet.")
    client = await db.get(MeetingClient, page.client_id) if page.client_id else None
    meetings = (await db.scalars(select(Meeting).where(
        Meeting.note_page_id == page.id, Meeting.client_id == page.client_id,
    ).order_by(Meeting.title, Meeting.id))).all()
    registered = (await db.execute(select(Meeting, MeetingSessionSummary.occurrence_date)
        .join(MeetingSessionSummary, MeetingSessionSummary.meeting_id == Meeting.id)
        .where(MeetingSessionSummary.note_page_id == page.id, MeetingSessionSummary.inherits_page.is_(False),
               Meeting.client_id == page.client_id))).all()
    by_id = {meeting.id: meeting for meeting in meetings}
    registered_days = defaultdict(set)
    for meeting, day in registered:
        registered_days[meeting.id].add(day)
    if meeting_id and session and meeting_id not in by_id and session not in registered_days.get(meeting_id, ()):
        raise HTTPException(409, "The session is no longer linked to this notes page.")
    note_scope = [MeetingNote.meeting_id.in_(list(by_id))]
    for registered_id, days in registered_days.items():
        if registered_id not in by_id:
            note_scope.append(and_(MeetingNote.meeting_id == registered_id, MeetingNote.occurrence_date.in_(days)))
    by_id.update((meeting.id, meeting) for meeting, _ in registered)
    meetings = sorted(by_id.values(), key=lambda meeting: (meeting.title, meeting.id))
    notes = (await db.scalars(select(MeetingNote).where(
        or_(*note_scope),
    ).order_by(MeetingNote.occurrence_date.desc(), MeetingNote.position, MeetingNote.created_at, MeetingNote.id))).all()
    history = defaultdict(list)
    if notes:
        changes = (await db.scalars(select(MeetingNoteChange).where(
            MeetingNoteChange.page_id == page.id, MeetingNoteChange.note_id.in_([note.id for note in notes]),
        ).order_by(MeetingNoteChange.created_at.desc(), MeetingNoteChange.id))).all()
        for change in changes:
            history[change.note_id].append({
                "id": change.id, "meeting_id": change.meeting_id, "meeting_title": change.meeting_title,
                "occurrence_date": change.occurrence_date, "author_id": change.author_id,
                "changed_fields": change.changed_fields, "created_at": change.created_at,
            })
    data = {
        **_page_out(page, client.name if client else None),
        "meetings": [{"id": m.id, "title": m.title, "kind": _meeting_kind(m)} for m in meetings],
        "notes": await _notes_out(db, notes),
        "history": history,
    }
    data["linked_sessions"] = await _linked_page_sessions(db, page, meetings, notes, history)
    return data


async def _linked_page_sessions(db, page, meetings, notes, history):
    today = _today()
    if not meetings:
        return []
    days_by_meeting = {meeting.id: _listed_occurrences(meeting, today) for meeting in meetings}
    for note in notes:
        days_by_meeting[note.meeting_id].add(note.occurrence_date)
    for changes in history.values():
        for change in changes:
            if change["meeting_id"] in days_by_meeting:
                days_by_meeting[change["meeting_id"]].add(change["occurrence_date"])

    ids = list(days_by_meeting)
    recording_days = (await db.execute(select(MeetingRecording.meeting_id, recording_session_date_sql())
        .where(MeetingRecording.meeting_id.in_(ids), MeetingRecording.deleted_at.is_(None)).distinct())).all()
    for meeting_id, day in recording_days:
        if day is not None:
            days_by_meeting[meeting_id].add(day)
    overrides = {}
    rows = (await db.execute(select(
        MeetingSessionSummary.meeting_id, MeetingSessionSummary.occurrence_date, MeetingSessionSummary.note_page_id,
    ).where(MeetingSessionSummary.meeting_id.in_(ids), MeetingSessionSummary.inherits_page.is_(False)))).all()
    for meeting_id, day, registered_page in rows:
        overrides[meeting_id, day] = registered_page
        if registered_page == page.id:
            days_by_meeting[meeting_id].add(day)

    return sorted((
        {"meeting_id": meeting.id, "title": meeting.title, "date": day}
        for meeting in meetings for day in days_by_meeting[meeting.id]
        if overrides.get((meeting.id, day), meeting.note_page_id) == page.id
    ), key=lambda entry: (entry["date"], entry["title"], entry["meeting_id"]))


@router.patch("/meetings/{meeting_id}/page")
async def set_note_page(meeting_id: uuid.UUID, payload: NotePageSelection, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    meeting = await db.get(Meeting, meeting_id, with_for_update=True)
    if meeting is None:
        raise HTTPException(404, "Takimi nuk u gjet.")
    page = None
    if payload.title is not None:
        title = payload.title.strip()
        if not title or payload.page_id:
            raise HTTPException(422, "Jep një emër për faqen e re.")
        page = MeetingNotePage(title=title, client_id=meeting.client_id)
        db.add(page)
        await db.flush()
    elif payload.page_id:
        page = await db.get(MeetingNotePage, payload.page_id)
        if page is None:
            raise HTTPException(404, "Faqja e shënimeve nuk u gjet.")
        if page.client_id != meeting.client_id:
            raise HTTPException(409, "Faqja duhet t’i përkasë të njëjtit klient si takimi.")
    meeting.note_page_id = page.id if page else None
    await db.commit()
    return _page_out(page) if page else None


@router.patch("/pages/{page_id}/meetings")
async def link_note_page_meetings(page_id: uuid.UUID, payload: NotePageMeetingsSelection,
                                  db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    page = await db.get(MeetingNotePage, page_id)
    if page is None:
        raise HTTPException(404, "Faqja e shënimeve nuk u gjet.")
    expected_pages = {item.meeting_id: item.expected_page_id for item in payload.meetings}
    assign_client = {item.meeting_id for item in payload.meetings if item.assign_page_client}
    if len(expected_pages) != len(payload.meetings):
        raise HTTPException(422, "Çdo takim mund të zgjidhet vetëm një herë.")
    meetings = (await db.scalars(select(Meeting).where(Meeting.id.in_(expected_pages))
                                .order_by(Meeting.id).with_for_update())).all()
    if len(meetings) != len(expected_pages):
        raise HTTPException(404, "Një nga takimet nuk u gjet.")
    if payload.automatic and any(
        meeting.note_page_id != page_id and (meeting.note_page_id is not None or meeting.note_page_manually_set)
        for meeting in meetings
    ):
        raise HTTPException(409, "Ky takim ka një zgjedhje të ruajtur për faqen e shënimeve.")
    if any(meeting.note_page_id not in (page_id, expected_pages[meeting.id]) for meeting in meetings):
        raise HTTPException(409, "Faqja e një takimi ka ndryshuar. Rifresko listën dhe zgjidhi përsëri takimet.")
    without_client = [meeting for meeting in meetings if meeting.client_id != page.client_id]
    if any(page.client_id is None or meeting.id not in assign_client or meeting.client_id is not None
           or meeting.client_name or meeting.note_page_id is not None or meeting.note_page_manually_set
           for meeting in without_client):
        raise HTTPException(409, "Takimet duhet t’i përkasin të njëjtit klient si faqja.")
    if without_client:
        registered_page = await db.scalar(select(MeetingSessionSummary.meeting_id).where(
            MeetingSessionSummary.meeting_id.in_([meeting.id for meeting in without_client]),
            MeetingSessionSummary.inherits_page.is_(False),
            MeetingSessionSummary.note_page_id.is_not(None),
        ).limit(1))
        if registered_page is not None:
            raise HTTPException(409, "Një nga takimet ka një faqe të caktuar te seanca.")
        client = await db.get(MeetingClient, page.client_id)
        if client is None:
            raise HTTPException(409, "Klienti i faqes nuk u gjet.")
        for meeting in without_client:
            meeting.client_id = client.id
            meeting.client_name = client.name
    for meeting in meetings:
        if meeting.note_page_id != page_id:
            meeting.note_page_id = page_id
            meeting.note_page_manually_set = True
    await db.commit()
    return {"meeting_ids": list(expected_pages)}


@router.get("/meetings/{meeting_id}")
async def meeting_detail(meeting_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Meeting with its sessions (recent + next), session statuses and recordings."""
    meeting = await _get_meeting(db, meeting_id)
    participants = await manual_participant_ids(db, [meeting.id])
    can_review_bz = _meeting_kind(meeting) == "EXTERNAL" and await bz.can_review(
        db, meeting, user, participants.get(meeting.id, []),
    )
    today = _today()
    days = _listed_occurrences(meeting, today)
    note_days = (await db.execute(
        select(MeetingNote.occurrence_date).where(MeetingNote.meeting_id == meeting.id).distinct()
    )).scalars().all()
    days.update(note_days)
    if can_review_bz and await bz.storage_available(db):
        days.update((await db.scalars(select(MeetingBzReview.occurrence_date).where(
            MeetingBzReview.meeting_id == meeting.id,
        ))).all())
    if meeting.note_page_id:
        days.update((await db.scalars(select(MeetingNoteChange.occurrence_date).where(
            MeetingNoteChange.page_id == meeting.note_page_id, MeetingNoteChange.meeting_id == meeting.id,
        ).distinct())).all())
    if meeting.meeting_type == "internal":
        days.update(day for _, day in await tak_int_recordings.transcript_statuses(db, [meeting.id]))
    statuses = {
        row.occurrence_date: row.status
        for row in (await db.execute(
            select(MeetingOccurrenceStatus).where(MeetingOccurrenceStatus.meeting_id == meeting.id)
        )).scalars().all()
    }
    recordings = (await db.execute(
        select(MeetingRecording).where(
            MeetingRecording.meeting_id == meeting.id, MeetingRecording.deleted_at.is_(None)
        ).order_by(MeetingRecording.recording_started_at.desc())
    )).scalars().all()
    rec_by_day: dict[date, list[dict]] = defaultdict(list)
    for rec in recordings:
        day = recording_session_date(rec)
        if day is None:
            continue
        days.add(day)
        rec_by_day[day].append({"id": rec.id, "title": rec.title, "status": rec.status, "duration_seconds": rec.duration_seconds,
                                "mime_type": rec.mime_type, "capture_source_type": rec.capture_source_type})
    session_pages = {}
    if _meeting_kind(meeting) == "EXTERNAL":
        session_pages = dict((await db.execute(select(MeetingSessionSummary.occurrence_date, MeetingSessionSummary.note_page_id)
            .outerjoin(MeetingNotePage, MeetingNotePage.id == MeetingSessionSummary.note_page_id)
            .where(MeetingSessionSummary.meeting_id == meeting.id, MeetingSessionSummary.inherits_page.is_(False),
                   or_(MeetingSessionSummary.note_page_id.is_(None), MeetingNotePage.client_id == meeting.client_id)))).all())
        days.update(session_pages)
    sessions = [
        {"date": day, "status": statuses.get(day) or ("planned" if day > today else None),
         "is_today": day == today, "recordings": rec_by_day.get(day, []),
         **({"note_page_id": session_pages[day]} if day in session_pages else {})}
        for day in sorted(d for d in days if d)
    ]
    project = await db.get(Project, meeting.project_id) if meeting.project_id else None
    external = await db.get(Meeting, meeting.external_meeting_id) if meeting.external_meeting_id else None
    can_edit = user.role in (UserRole.ADMIN, UserRole.MANAGER) or meeting.created_by == user.id
    can_control = user.role == UserRole.ADMIN or is_ga_user(user)
    note_pages = (await db.scalars(select(MeetingNotePage).where(
        MeetingNotePage.client_id == meeting.client_id,
    ).order_by(MeetingNotePage.title, MeetingNotePage.id))).all()
    return {
        "meeting": meeting_to_out(meeting, participant_ids=participants.get(meeting.id, [])).model_dump(mode="json"),
        "kind": _meeting_kind(meeting),
        "project": {"id": project.id, "title": getattr(project, "title", None) or getattr(project, "name", None)} if project else None,
        "sessions": sessions,
        "today": today,
        "note_pages": [_page_out(page) for page in note_pages],
        "note_page_id": next((page.id for page in note_pages if page.id == meeting.note_page_id), None),
        "related_external_meeting": (
            {"id": external.id, "title": external.title, "calendar_categories": external.calendar_categories or []}
            if external else None
        ),
        "can_edit_meeting": can_edit,
        "can_control_tak_int": can_control and tak_int_recordings.configured(),
        "can_review_bz": can_review_bz,
    }


def _summary_output(job, source):
    ready = ready_recordings(source)
    legacy = bool(job and (job.source or {}).get("version") == 1
                  and job.fingerprint == fingerprint({**source, "version": 1}))
    current = summary_is_current(job, source)
    result = job.result if current and job.status == "READY" else None
    return {
        "status": (job.status if current or job.status in (WAIT_TRANSCRIPT, "QUEUED", "GENERATING") else "STALE")
        if job and job.status else "NONE",
        "transcript_failed": bool(job and job.status == "FAILED" and (job.source or {}).get("wait_for_recording")),
        "result": summary_with_findings(result),
        "result_sq": summary_with_findings(result.get("albanian_result")) if result else None,
        "result_version": job.fingerprint if result else None,
        "can_shorten": legacy and job.status == "READY",
        "note_page_id": source["page_id"],
        "recordings": source["recordings"],
        "configured": bool(settings.RECORDING_ANALYSIS_ENABLED and settings.OPENAI_API_KEY),
        "has_transcript": bool(ready),
        "partial": len(ready) != len(source["recordings"]) or any(rec["partial"] for rec in ready),
    }


@router.get("/meetings/{meeting_id}/session-summary")
async def get_session_summary(meeting_id: uuid.UUID, session: date, db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    meeting = await _get_meeting(db, meeting_id)
    if _meeting_kind(meeting) != "EXTERNAL":
        raise HTTPException(404, "Session Summary is available for external meetings.")
    job = await db.get(MeetingSessionSummary, (meeting_id, session))
    return _summary_output(job, await summary_inputs(db, meeting, session, job))


class SessionSummaryWithTranscript(AnalysisStart):
    recording_id: uuid.UUID


@router.post("/meetings/{meeting_id}/session-summary", status_code=202)
async def start_session_summary(meeting_id: uuid.UUID, session: date, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user), payload: SessionSummaryWithTranscript | None = None):
    recording = None
    if payload is not None:
        recording = await load_recording(db, payload.recording_id, user, lock=True)
        if recording.meeting_id != meeting_id or recording_session_date(recording) != session:
            raise HTTPException(409, "Choose a recording linked to this session.")
    # The meeting lock serializes the first insert and edits to the session sheet.
    meeting = await db.get(Meeting, meeting_id, with_for_update=True)
    if meeting is None or _meeting_kind(meeting) != "EXTERNAL":
        raise HTTPException(404, "Session Summary is available for external meetings.")
    job = await db.get(MeetingSessionSummary, (meeting_id, session), with_for_update=True)
    source = await summary_inputs(db, meeting, session, job)
    output = _summary_output(job, source)
    if (job and job.status in (WAIT_TRANSCRIPT, "QUEUED", "GENERATING")
            or output["status"] == "READY" and not output["can_shorten"]):
        return output
    if recording is None and not output["has_transcript"]:
        raise HTTPException(409, "Transcribe a recording from this session first.")
    if not output["configured"]:
        raise HTTPException(503, "The recording analysis service is unavailable.")
    analysis = await queue_recording_analysis(db, user, recording, payload) if recording is not None else None
    if analysis is not None:
        await db.flush()
        source = await summary_inputs(db, meeting, session, job)
    if job is None:
        job = MeetingSessionSummary(meeting_id=meeting_id, occurrence_date=session,
                                    note_page_id=uuid.UUID(source["page_id"]) if source["page_id"] else None,
                                    inherits_page=not bool(source["page_id"]))
        db.add(job)
    elif job.inherits_page and source["page_id"]:
        job.note_page_id, job.inherits_page = uuid.UUID(source["page_id"]), False
    job.status, job.fingerprint, job.source = "QUEUED", fingerprint(source), source
    if analysis is not None and analysis.status != "READY":
        job.status = WAIT_TRANSCRIPT
        job.source = {**source, "wait_for_recording": str(recording.id)}
    job.result = job.lease_id = job.lease_until = None
    await db.commit()
    return _summary_output(job, source)


@router.post("/meetings/{meeting_id}/session-summary/translate")
async def translate_session_summary(meeting_id: uuid.UUID, session: date, db: AsyncSession = Depends(get_db),
                                    user=Depends(get_current_user)):
    meeting = await _get_meeting(db, meeting_id)
    if _meeting_kind(meeting) != "EXTERNAL":
        raise HTTPException(404, "Përmbledhja është e disponueshme për takimet externe.")
    job = await bz.current_summary(db, meeting, session, lock=True)
    if job is None:
        raise HTTPException(409, "Përmbledhja e seancës duhet të jetë gati para përkthimit.")
    try:
        result = await localized_summary(job)
    except SummaryTranslationUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except Exception:
        logger.exception("meeting_summary_translation_failed meeting=%s session=%s", meeting_id, session)
        raise HTTPException(502, "Përmbledhja në shqip nuk u përgatit. Provo përsëri.") from None
    await db.commit()
    return {"result": result, "version": job.fingerprint}


async def _bz_session(db, meeting_id, day, user, *, lock=False):
    meeting = await db.get(Meeting, meeting_id, with_for_update=lock)
    if meeting is None or _meeting_kind(meeting) != "EXTERNAL":
        raise HTTPException(404, "BZ ME është i disponueshëm për TAK EXT.")
    participants = await manual_participant_ids(db, [meeting_id])
    if not await bz.can_review(db, meeting, user, participants.get(meeting_id, [])):
        raise HTTPException(403, "BZ ME është i brendshëm për pjesëmarrësit e takimit.")
    if not await bz.storage_available(db):
        raise HTTPException(503, "BZ ME bëhet i disponueshëm pasi të aplikohet migrimi i databazës.")
    review = await db.get(MeetingBzReview, (meeting_id, day), with_for_update=lock)
    if review is None and not meeting_occurs_on_date(meeting, day, local_timezone=_tz()):
        session_evidence = (
            select(MeetingNote.id).where(MeetingNote.meeting_id == meeting_id, MeetingNote.occurrence_date == day).exists(),
            select(MeetingNoteChange.id).where(
                MeetingNoteChange.meeting_id == meeting_id, MeetingNoteChange.occurrence_date == day,
            ).exists(),
            select(MeetingRecording.id).where(
                MeetingRecording.meeting_id == meeting_id, MeetingRecording.deleted_at.is_(None),
                recording_session_date_sql() == day,
            ).exists(),
        )
        if not await db.scalar(select(or_(*session_evidence))):
            raise HTTPException(404, "Seanca nuk u gjet.")
    return meeting, review


async def _bz_manual_delivery_available(db, report_at, now):
    if report_at is None or now >= report_at + timedelta(minutes=35):
        return True
    from app.services.primeflow_report import report_timezone

    report_at = report_at.astimezone(report_timezone())
    return bool(await db.scalar(
        select(PrimeFlowReportSnapshot.id)
        .join(PrimeFlowReportDeliveryRun, PrimeFlowReportDeliveryRun.id == PrimeFlowReportSnapshot.delivery_run_id)
        .where(PrimeFlowReportDeliveryRun.report_type == GA_MEETING_REPORT_TYPES["1H"],
               PrimeFlowReportDeliveryRun.report_date == report_at.date(),
               PrimeFlowReportDeliveryRun.report_slot == report_at.strftime("%H:%M"),
               PrimeFlowReportDeliveryRun.recipient_group == "ga")
    ))


async def _bz_output(db, meeting, day, review):
    events = review.events if review else []
    follow_up, report_at = await bz.schedule(db, meeting, day)
    if review and review.confirmed_at:
        report_at = review.report_at
    canceled = (
        meeting.calendar_sync_status in ("cancelled", "excluded")
        or await db.scalar(select(MeetingOccurrenceStatus.id).where(
            MeetingOccurrenceStatus.meeting_id == meeting.id,
            MeetingOccurrenceStatus.occurrence_date == day, MeetingOccurrenceStatus.status == "canceled",
        )) is not None
    )
    locked = bool(review and (review.sent_at or review.delivery_run_id))
    points, tasks, distribution = await bz.review_distribution(db, meeting.id, day, events)
    return {
        "questions": bz.QUESTIONS, "events": events,
        "confirmed_at": review.confirmed_at if review else None,
        "scheduled_for": follow_up, "report_at": report_at,
        "sent_at": review.sent_at if review else None,
        "queued_for_delivery": bool(review and review.delivery_run_id and not review.sent_at),
        "can_edit": not (locked or canceled),
        "can_send": bool(review and review.confirmed_at and not locked and not canceled
                         and await _bz_manual_delivery_available(db, report_at, datetime.now(_tz()))),
        "canceled": canceled,
        "tasks": tasks, "points": points, "distribution": distribution,
    }


async def _save_bz_point(db, meeting, day, user, review, points, body, now):
    point_id = str(body.point_id)
    point = next((point for point in points if point["id"] == point_id), None)
    if point is None:
        raise HTTPException(409, "Kjo pikë nuk është më te shënimet e seancës. Rifresko faqen.")
    if point["status"] == "task":
        if body.action == "point_task":
            return
        raise HTTPException(409, "Kjo pikë e ka tashmë një detyrë.")

    def save_decision(value, task_id=None):
        review.events = [*review.events, {
            "version": len(review.events) + 1,
            "kind": "point", "point": point_id, "value": value, "task_id": task_id,
            "author_id": str(user.id), "author": user.full_name, "at": now.isoformat(),
        }]
        review.confirmed_at = review.report_at = None

    if body.action != "point_task":
        value = "skipped" if body.action == "point_skip" else "pending"
        if value != point["status"]:
            save_decision(value)
            await db.commit()
        return

    from app.api.routers.tasks import create_task_in_session

    title = body.title.strip()
    if len(title) < 2:
        raise HTTPException(422, "Shkruaj titullin e detyrës.")
    if body.assigned_to is not None:
        from app.models.user import User

        if not await db.scalar(select(User.id).where(User.id == body.assigned_to, User.is_active.is_(True),
                                                     User.work_staff_filter())):
            raise HTTPException(422, "Zgjidh një përgjegjës aktiv.")

    def link_task(task):
        task.meeting_origin_id = meeting.id
        task.meeting_occurrence_date = day
        save_decision("task", str(task.id))

    project = await db.get(Project, meeting.project_id) if meeting.project_id else None
    note = await _get_note(db, body.point_id)
    await create_task_in_session(TaskCreate(
        title=title,
        description="\n\n".join(value for value in (note.content, note.answer) if value),
        assigned_to=body.assigned_to,
        project_id=project.id if project else None,
        department_id=project.department_id if project and project.department_id else meeting.department_id,
        due_date=datetime.combine(body.due_date, datetime.max.time(), _tz()) if body.due_date else None,
    ), db, user, before_commit=link_task)


@router.get("/meetings/{meeting_id}/bz-review")
async def get_bz_review(meeting_id: uuid.UUID, session: date, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    meeting, review = await _bz_session(db, meeting_id, session, user)
    return await _bz_output(db, meeting, session, review)


async def _selected_session_notes(db, meeting_id, day, note_ids, *, lock=False):
    ids = list(dict.fromkeys(note_ids))
    session_ids = {note.id for note in await bz.session_notes(db, meeting_id, day)}
    if not session_ids.issuperset(ids):
        raise HTTPException(409, "Disa pika nuk janë më pjesë e kësaj seance. Rifresko faqen.")
    stmt = select(MeetingNote).where(MeetingNote.id.in_(ids)).order_by(MeetingNote.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    rows = {note.id: note for note in await db.scalars(stmt)}
    if len(rows) != len(ids):
        raise HTTPException(409, "Disa pika nuk janë më të disponueshme. Rifresko faqen.")
    return [rows[note_id] for note_id in ids]


def _active_meeting_task():
    return and_(Task.is_active.is_(True), Task.work_staff_filter(), Task.meeting_system_task_kind.is_(None))


@router.post("/meetings/{meeting_id}/task-candidates")
async def meeting_task_candidates(meeting_id: uuid.UUID, session: date, payload: MeetingTaskSearch,
                                  db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    meeting, _ = await _bz_session(db, meeting_id, session, user)
    notes = await _selected_session_notes(db, meeting_id, session, payload.note_ids)
    owners = {note.assignee_user_id for note in notes if note.assignee_user_id}
    primary = User.__table__.alias("primary_owner")
    task_day = cast(func.timezone(settings.APP_TIMEZONE, func.coalesce(Task.due_date, Task.start_date)), Date)
    scope = Task.project_id == meeting.project_id if meeting.project_id else Task.department_id == meeting.department_id
    proximity = func.coalesce(func.abs(task_day - session), 99999)
    project_rank = case((scope, 0), else_=1)
    stmt = (select(Task.id, Task.title, Task.status, primary.c.full_name.label("owner"), Project.title.label("project"),
                   task_day.label("day"), project_rank.label("project_rank"), proximity.label("proximity"))
            .outerjoin(primary, primary.c.id == Task.assigned_to).outerjoin(Project, Project.id == Task.project_id)
            .where(_active_meeting_task()))
    order = (project_rank, proximity, Task.title, Task.id)
    query = payload.query.strip()
    if query:
        try:
            task_id = uuid.UUID(query)
        except ValueError:
            task_id = None
        if task_id:
            rows = (await db.execute(stmt.where(Task.id == task_id))).all()
        else:
            matches = [Task.title.icontains(word, autoescape=True) for word in query.split()]
            exact = case((func.lower(func.split_part(Task.title, "\n", 1)) == query.lower(), 0), else_=1)
            rows = (await db.execute(stmt.where(*matches).order_by(exact, *order).limit(8))).all()
    else:
        stmt = stmt.where(Task.status != "DONE").order_by(*order).limit(5)
        if owners:
            suggested = {}
            for owner in sorted(owners):
                assigned = select(TaskAssignee.task_id).where(TaskAssignee.user_id == owner)
                for row in await db.execute(stmt.where(or_(Task.assigned_to == owner, Task.id.in_(assigned)))):
                    suggested[row.id] = row
            rows = sorted(suggested.values(), key=lambda row: (row.project_rank, row.proximity, row.title, row.id))
        else:
            rows = (await db.execute(stmt.where(scope))).all()
    assignees = defaultdict(list)
    if rows:
        for task_id, name in await db.execute(select(TaskAssignee.task_id, User.full_name).join(
            User, User.id == TaskAssignee.user_id,
        ).where(TaskAssignee.task_id.in_([row.id for row in rows])).order_by(User.full_name)):
            if name:
                assignees[task_id].append(name)
    return [{"id": row.id, "title": row.title, "status": row.status, "project": row.project, "day": row.day,
             "owners": list(dict.fromkeys(([row.owner] if row.owner else []) + assignees[row.id]))} for row in rows]


@router.post("/meetings/{meeting_id}/link-task")
async def link_meeting_points(meeting_id: uuid.UUID, session: date, payload: MeetingTaskLink,
                              db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    from app.api.routers.tasks import update_task_in_session
    from app.models.ga_note import GaNote
    from app.models.plan_note import PlanNote
    from app.schemas.task import TaskUpdate
    from app.services.task_reporting_choices import lock_task_group
    from app.services.task_marker_comment_title import insert_below_title_comments

    meeting, review = await _bz_session(db, meeting_id, session, user, lock=True)
    notes = await _selected_session_notes(db, meeting_id, session, payload.note_ids, lock=True)
    events = review.events if review else []
    decisions = await bz.session_decisions(db, meeting_id, session, events)

    def already_attached(note):
        decision = decisions.get(str(note.id), {})
        return decision.get("task_id") == str(payload.task_id) and decision.get("attached") is True

    pending = [note for note in notes if not already_attached(note)]
    output = await _bz_output(db, meeting, session, review)
    if not pending:
        return output
    if not output["can_edit"]:
        raise HTTPException(409, "Kontrolli është mbyllur për redaktim.")
    points = {point["id"]: point for point in output["points"]}
    for note in pending:
        linked_id = points.get(str(note.id), {}).get("task_id")
        if linked_id and linked_id != str(payload.task_id):
            raise HTTPException(409, "Një pikë është lidhur tashmë me një detyrë tjetër.")
        if payload.note_versions.get(note.id) != note.updated_at:
            raise HTTPException(409, "Pikat kanë ndryshuar. Rifresko faqen para lidhjes.")

    task = await db.scalar(select(Task).where(Task.id == payload.task_id, _active_meeting_task()))
    if task is None:
        raise HTTPException(404, "Detyra nuk është më e disponueshme.")
    ensure_task_editor(user, task)
    source = None
    if task.ga_note_origin_id or task.plan_note_origin_id:
        model, source_id = (GaNote, task.ga_note_origin_id) if task.ga_note_origin_id else (PlanNote, task.plan_note_origin_id)
        source = await db.get(model, source_id, with_for_update=True, populate_existing=True)
        if source is None or (isinstance(source, GaNote) and source.knowledge_type in ("PROMPT", "DEFINITION", "REGULATION")):
            raise HTTPException(409, "Shënimi burimor i kësaj detyre nuk mbështet shtimin e pikave.")
        task = await db.get(Task, task.id, with_for_update=True, populate_existing=True)
        if task is None or source_id not in (task.ga_note_origin_id, task.plan_note_origin_id):
            raise HTTPException(409, "Detyra ka ndryshuar. Zgjidhe përsëri.")
    else:
        task, _ = await lock_task_group(db, task.id)
        if task.ga_note_origin_id or task.plan_note_origin_id:
            raise HTTPException(409, "Burimi i detyrës ka ndryshuar. Zgjidhe përsëri.")
    if not task.is_active or task.title != payload.expected_title:
        raise HTTPException(409, "Titulli i detyrës ka ndryshuar. Zgjidhe përsëri.")

    label = " ".join(meeting.title.split()).replace("[[", "").replace("]]", "")
    lines = []
    for note in pending:
        content = " ".join(note.content.split()).replace("[[", "").replace("]]", "")
        lines.append(f"[[added]]Nga Takimet · {label} · {session:%d.%m.%Y} · {content}[[/added]]")
    addition = "\n".join(lines)
    if review is None:
        review = MeetingBzReview(meeting_id=meeting_id, occurrence_date=session, events=[])
        db.add(review)
    now = datetime.now(_tz()).isoformat()
    review.events = [*events, *(
        {"version": version, "kind": "point", "point": str(note.id), "value": "task", "task_id": str(task.id),
         "attached": True, "author_id": str(user.id), "author": user.full_name, "at": now}
        for version, note in enumerate(pending, start=len(events) + 1)
    )]
    review.confirmed_at = review.report_at = None

    if isinstance(source, GaNote):
        from app.api.routers.ga_notes import update_ga_note_in_session
        from app.schemas.ga_note import GaNoteUpdate

        await update_ga_note_in_session(source.id, GaNoteUpdate(content=insert_below_title_comments(source.content, addition)),
                                        db, user, preserve_task_comments=True)
    elif isinstance(source, PlanNote):
        from app.api.routers.plan_notes import update_plan_note_in_session
        from app.schemas.plan_note import PlanNoteUpdate

        await update_plan_note_in_session(source.id, PlanNoteUpdate(content=insert_below_title_comments(source.content, addition)),
                                          db, user, preserve_task_comments=True)
    else:
        await update_task_in_session(task.id, TaskUpdate(
            title=insert_below_title_comments(task.title, addition), expected_title=task.title,
        ), db, user, return_dto=False)
    return await _bz_output(db, meeting, session, review)


@router.post("/meetings/{meeting_id}/bz-review")
async def update_bz_review(meeting_id: uuid.UUID, session: date, body: BzAction, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    meeting, review = await _bz_session(db, meeting_id, session, user, lock=True)
    output = await _bz_output(db, meeting, session, review)
    if not output["can_edit"]:
        raise HTTPException(409, "Kontrolli është mbyllur për redaktim.")
    if review is None:
        review = MeetingBzReview(meeting_id=meeting_id, occurrence_date=session, events=[])
        db.add(review)
    events = review.events
    answers = bz.current_answers(events)
    now = datetime.now(_tz())
    if isinstance(body, (BzPointDecisionIn, BzPointTaskIn)):
        await _save_bz_point(db, meeting, session, user, review, output["points"], body, now)
        return await _bz_output(db, meeting, session, review)
    if isinstance(body, (BzAnswerIn, BzCommentIn)):
        value = body.value.strip()
        if not value or (body.action == "answer" and body.question == "problems" and value == "partial"):
            raise HTTPException(422, "Shkruaj një koment ose zgjidh një përgjigje të vlefshme.")
        if body.action == "answer":
            if body.question == "distributed" and output["distribution"]:
                raise HTTPException(409, "Përgjigjja për shpërndarjen llogaritet nga pikat dhe detyrat e seancës.")
            previous = answers.get(body.question, {})
            if body.expected_answer_version != previous.get("version"):
                raise HTTPException(409, "Përgjigjja sapo u ndryshua. Kontrollo versionin e fundit.")
            if value == previous.get("value"):
                return output
        review.events = [*events, {
            "version": len(events) + 1, "kind": body.action, "question": body.question, "value": value,
            "author_id": str(user.id), "author": user.full_name, "at": now.isoformat(),
        }]
        review.confirmed_at = review.report_at = None
    elif body.expected_version != len(events):
        raise HTTPException(409, "Kontrolli sapo u ndryshua. Lexo përgjigjet dhe komentet e fundit.")
    elif body.action == "confirm":
        answered = set(answers) | ({"distributed"} if output["distribution"] else set())
        if not bz.QUESTIONS.keys() <= answered:
            raise HTTPException(422, "Përgjigju të katër pyetjeve para konfirmimit.")
        if not review.confirmed_at:
            if summary := await bz.current_summary(db, meeting, session, lock=True):
                try:
                    await bz.albanian_summary(summary)
                except SummaryTranslationUnavailable as exc:
                    raise HTTPException(503, str(exc)) from None
                except Exception:
                    logger.exception("meeting_bz_translation_failed meeting=%s session=%s", meeting_id, session)
                    raise HTTPException(502, "Përmbledhja në shqip nuk u përgatit. Provo përsëri.") from None
            review.confirmed_at, review.report_at = now, output["report_at"]
    else:
        if not output["can_send"]:
            raise HTTPException(409, "Konfirmo përgjigjet dhe prit dërgesën e planifikuar të 1H.")
        from app.services.primeflow_report import GmailService
        from app.services.primeflow_report_delivery import GA_ATTACHMENT_RECIPIENTS

        try:
            plain, html = await bz.email_content(db, meeting, review)
            result = await GmailService().send_verified(
                f"BZ ME (Takim) · {meeting.title} · {session:%d.%m.%Y}", list(GA_ATTACHMENT_RECIPIENTS), plain, html,
                message_id=f"bz-me-{meeting.id}-{session.isoformat()}@primexeu.com",
            )
            if not result.get("id"):
                raise RuntimeError("Missing report delivery confirmation")
        except SummaryTranslationUnavailable as exc:
            raise HTTPException(503, str(exc)) from None
        except Exception:
            logger.exception("meeting_bz_manual_delivery_failed meeting=%s session=%s", meeting.id, session)
            raise HTTPException(502, "Emaili nuk u dërgua. Provo përsëri.") from None
        review.sent_at = now
    await db.commit()
    return await _bz_output(db, meeting, session, review)


@router.get("/meetings/{meeting_id}/tak-int-transcript")
async def meeting_tak_int_transcript(meeting_id: uuid.UUID, session: date, db: AsyncSession = Depends(get_db),
                                     user=Depends(get_current_user)):
    meeting = await tak_int_recordings.get_occurrence(db, meeting_id, session)
    allowed = (user.role in (UserRole.ADMIN, UserRole.MANAGER) or is_ga_user(user)
               or user.id == meeting.created_by or user.department_id == meeting.department_id)
    if not allowed:
        allowed = bool(await db.scalar(select(MeetingParticipant.id).where(
            MeetingParticipant.meeting_id == meeting_id, MeetingParticipant.user_id == user.id,
            MeetingParticipant.assignment_source == "manual",
        ).limit(1)))
    if not allowed:
        raise HTTPException(403, "Nuk ke qasje te transkripti i këtij takimi.")
    return await tak_int_recordings.transcript(db, meeting, session)


@router.patch("/meetings/{meeting_id}/training")
async def set_training(meeting_id: uuid.UUID, payload: TrainingIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    meeting = await _get_meeting(db, meeting_id)
    meeting.is_training = payload.is_training
    await db.commit()
    return {"id": meeting.id, "is_training": meeting.is_training}


@router.patch("/meetings/{meeting_id}/client")
async def set_client_identification(
    meeting_id: uuid.UUID,
    payload: MeetingClientIdentification,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Any authenticated user can edit this local identification, like meeting notes."""
    meeting = await db.get(Meeting, meeting_id, with_for_update=True)
    if meeting is None:
        raise HTTPException(404, "Takimi nuk u gjet.")
    client = await resolve_meeting_client(db, client_id=payload.client_id, client_name=payload.client_name, actor_id=user.id)
    new_client_id = client.id if client else None
    if getattr(meeting, "note_page_id", None) and meeting.client_id != new_client_id:
        raise HTTPException(409, "Shkëpute takimin nga faqja e shënimeve para se të ndryshosh klientin.")
    meeting.client_id = new_client_id
    meeting.client_name = client.name if client else None
    await db.commit()
    return {"id": meeting.id, "client_id": meeting.client_id, "client_name": meeting.client_name}


# ---------------------------------------------------------------- notes

@router.get("/meetings/{meeting_id}/notes", response_model=list[MeetingNoteOut])
async def list_notes(
    meeting_id: uuid.UUID,
    session: date | None = None,
    scope: Literal["session", "all"] = "session",
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Session scope: that session's notes plus earlier ones still open
    (a cancelled session's open notes therefore continue in the next one)."""
    await _get_meeting(db, meeting_id)
    stmt = select(MeetingNote).where(MeetingNote.meeting_id == meeting_id)
    if scope == "session" and session is not None:
        stmt = stmt.where(MeetingNote.occurrence_date <= session)
    notes = (await db.execute(stmt.order_by(MeetingNote.occurrence_date.desc(), MeetingNote.position, MeetingNote.created_at))).scalars().all()
    tasks = await _task_map(db, [n.ga_note_id for n in notes if n.ga_note_id])
    if scope == "session" and session is not None:
        notes = [n for n in notes if n.occurrence_date == session or _is_open(n, tasks)]
    return await _notes_out(db, notes, tasks)


@router.post("/meetings/{meeting_id}/notes", response_model=MeetingNoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(meeting_id: uuid.UUID, payload: MeetingNoteCreate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _get_meeting(db, meeting_id)
    note = MeetingNote(
        meeting_id=meeting_id, occurrence_date=payload.occurrence_date, kind=payload.kind,
        reference=(payload.reference or "").strip() or None, content=payload.content.strip(),
        answer=(payload.answer or "").strip() or None, source="MANUAL",
        assignee_user_id=payload.assignee_user_id, due_date=payload.due_date, created_by=user.id,
    )
    db.add(note)
    await db.commit()
    note = await _reload(db, note.id)
    return (await _notes_out(db, [note]))[0]


@router.patch("/{note_id}", response_model=MeetingNoteOut)
async def update_note(note_id: uuid.UUID, payload: MeetingNoteUpdate, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    context = payload.session_context
    if context:
        note = await db.get(MeetingNote, note_id, with_for_update=True)
        if note is None:
            raise HTTPException(404, "Shënimi nuk u gjet.")
        page = await db.get(MeetingNotePage, context.page_id)
        meetings = (await db.scalars(select(Meeting).where(
            Meeting.id.in_({note.meeting_id, context.meeting_id}),
        ).order_by(Meeting.id).with_for_update())).all()
        by_id = {meeting.id: meeting for meeting in meetings if page and meeting.client_id == page.client_id}
        active_meeting = by_id.get(context.meeting_id)
        origin = by_id.get(note.meeting_id)
        if active_meeting is None or origin is None:
            raise HTTPException(409, "Lidhja e takimit me faqen ka ndryshuar. Rifresko faqen.")
        if active_meeting.note_page_id != context.page_id:
            registered = await db.get(MeetingSessionSummary, (context.meeting_id, context.occurrence_date))
            if registered is None or registered.note_page_id != context.page_id:
                raise HTTPException(409, "Lidhja e seancës me faqen ka ndryshuar. Rifresko faqen.")
        if origin.id != active_meeting.id and origin.note_page_id != context.page_id:
            registered_origin = await db.get(MeetingSessionSummary, (origin.id, note.occurrence_date))
            if registered_origin is None or registered_origin.inherits_page or registered_origin.note_page_id != context.page_id:
                raise HTTPException(409, "Lidhja e shënimit me faqen ka ndryshuar. Rifresko faqen.")
        day = context.occurrence_date
        if not _occurrences(active_meeting, day, day) and not await _has_session_evidence(db, active_meeting, day):
            raise HTTPException(422, "Data nuk i përket një seance të takimit.")
    elif payload.expected_updated_at is not None:
        note = await db.get(MeetingNote, note_id, with_for_update=True)
        if note is None:
            raise HTTPException(404, "Shënimi nuk u gjet.")
    else:
        note = await _get_note(db, note_id)
    if payload.expected_updated_at is not None and note.updated_at != payload.expected_updated_at:
        raise HTTPException(409, "The note changed. Review the current answer before saving.")
    fields = payload.model_dump(exclude_unset=True, exclude={"session_context", "expected_updated_at"})
    before = {key: getattr(note, key) for key in fields} if context else {}
    for key in ("content", "kind", "assignee_user_id", "due_date", "manual_status"):
        if key in fields:
            setattr(note, key, fields[key].strip() if isinstance(fields[key], str) else fields[key])
    for key in ("reference", "answer"):
        if key in fields:
            setattr(note, key, (fields[key] or "").strip() or None)
    if "is_closed" in fields and fields["is_closed"] is not None and fields["is_closed"] != note.is_closed:
        note.is_closed = bool(fields["is_closed"])
        note.closed_at = datetime.now(timezone.utc) if note.is_closed else None
    changed_fields = [key for key, value in before.items() if value != getattr(note, key)]
    if context and changed_fields:
        db.add(MeetingNoteChange(
            note_id=note.id, page_id=context.page_id, meeting_id=active_meeting.id, meeting_title=active_meeting.title,
            occurrence_date=context.occurrence_date, changed_fields=changed_fields, author_id=user.id,
        ))
    await db.commit()
    note = await _reload(db, note.id)
    return (await _notes_out(db, [note]))[0]


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_note(note_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    note = await _get_note(db, note_id)
    note_dir = _upload_dir() / str(note.id)
    await db.delete(note)
    await db.commit()
    shutil.rmtree(note_dir, ignore_errors=True)


@router.post("/{note_id}/attachments", response_model=MeetingNoteOut, status_code=status.HTTP_201_CREATED)
async def upload_attachments(note_id: uuid.UUID, files: list[UploadFile] = File(...), db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    note = await _get_note(db, note_id)
    await _save_attachments(db, note, files, user)
    await db.commit()
    note = await _reload(db, note.id)
    return (await _notes_out(db, [note]))[0]


@router.get("/attachments/{attachment_id}")
async def download_attachment(attachment_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    attachment = await db.get(MeetingNoteAttachment, attachment_id)
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skedari nuk u gjet.")
    path = _upload_dir() / str(attachment.note_id) / attachment.stored_filename
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skedari nuk gjendet në server.")
    return FileResponse(path, media_type=attachment.content_type or "application/octet-stream", filename=attachment.original_filename)


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_attachment(attachment_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    attachment = await db.get(MeetingNoteAttachment, attachment_id)
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skedari nuk u gjet.")
    path = _upload_dir() / str(attachment.note_id) / attachment.stored_filename
    await db.delete(attachment)
    await db.commit()
    path.unlink(missing_ok=True)


# ---------------------------------------------------------------- PX Notes

def _px_line(note: MeetingNote) -> str:
    text = note.content.strip()
    if note.reference:
        text = f"{note.reference}: {text}"
    if note.kind == "QUESTION" and not text.startswith("?"):
        text = f"? {text}"
    if note.answer:
        text = f"{text}\nVendimi: {note.answer.strip()}"
    return text


async def _copy_attachments_to_px(db: AsyncSession, notes: list[MeetingNote], ga_note_id: uuid.UUID, user) -> list[Path]:
    copied: list[Path] = []
    target_dir = _ga_upload_dir() / str(ga_note_id)
    for note in notes:
        for attachment in note.attachments or []:
            source = _upload_dir() / str(note.id) / attachment.stored_filename
            if not source.exists():
                continue
            target_dir.mkdir(parents=True, exist_ok=True)
            new_id = uuid.uuid4()
            stored_name = f"{new_id}{Path(attachment.original_filename).suffix}"
            target = target_dir / stored_name
            shutil.copyfile(source, target)
            copied.append(target)
            db.add(GaNoteAttachment(
                id=new_id, note_id=ga_note_id, original_filename=attachment.original_filename,
                stored_filename=stored_name, content_type=attachment.content_type,
                size_bytes=attachment.size_bytes, created_by=user.id,
            ))
    return copied


@router.post("/send-to-px", response_model=list[MeetingNoteOut])
async def send_to_px(payload: SendToPxIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Create PX notes from meeting notes: one per note, or one merged note."""
    ids = list(dict.fromkeys(payload.note_ids))
    notes = (await db.execute(select(MeetingNote).where(MeetingNote.id.in_(ids)))).scalars().all()
    if len(notes) != len(ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Një ose më shumë shënime nuk u gjetën.")
    if any(n.ga_note_id for n in notes):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Disa shënime janë dërguar tashmë në PX Notes.")
    meeting_ids = {n.meeting_id for n in notes}
    if payload.merge and len(meeting_ids) != 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Bashkohen vetëm shënimet e të njëjtit takim.")
    order = {note_id: index for index, note_id in enumerate(ids)}
    notes = sorted(notes, key=lambda n: order[n.id])
    meetings = {m_id: await _get_meeting(db, m_id) for m_id in meeting_ids}
    groups = [notes] if payload.merge else [[n] for n in notes]
    copied: list[Path] = []
    try:
        for group in groups:
            meeting = meetings[group[0].meeting_id]
            if len(group) == 1:
                content = _px_line(group[0])
            else:
                header = f"{meeting.title} · {group[0].occurrence_date.strftime('%d.%m.%Y')}"
                content = header + "\n" + "\n".join(f"{index}. {_px_line(n)}" for index, n in enumerate(group, start=1))
            ga_note = await build_ga_note(db, user, GaNoteCreate(
                content=content,
                project_id=meeting.project_id,
                department_id=None if meeting.project_id else meeting.department_id,
                is_discussed=True,
            ))
            await db.flush()
            copied += await _copy_attachments_to_px(db, group, ga_note.id, user)
            for note in group:
                note.ga_note_id = ga_note.id
        await db.commit()
    except Exception:
        for path in copied:
            path.unlink(missing_ok=True)
        await db.rollback()
        raise
    db.expire_all()
    refreshed = (await db.execute(select(MeetingNote).where(MeetingNote.id.in_(ids)))).scalars().all()
    return await _notes_out(db, sorted(refreshed, key=lambda n: order[n.id]))


# ---------------------------------------------------------------- client history

@router.get("/client-history")
async def client_history(
    project_id: uuid.UUID,
    date_from: date,
    date_to: date,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """All sessions of a client's (project's) meetings in a period, with notes."""
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projekti nuk u gjet.")
    meetings = (await db.execute(select(Meeting).where(Meeting.project_id == project_id).where(_visible_meeting_filter()))).scalars().all()
    by_id = {m.id: m for m in meetings}
    ids = list(by_id)
    sessions: dict[tuple[uuid.UUID, date], dict] = {}

    def session(meeting_id: uuid.UUID, day: date) -> dict:
        key = (meeting_id, day)
        if key not in sessions:
            meeting = by_id[meeting_id]
            sessions[key] = {
                "meeting": {"id": meeting.id, "title": meeting.title, "meeting_type": meeting.meeting_type,
                            "kind": _meeting_kind(meeting)},
                "date": day, "status": None, "recordings": [], "notes": [],
            }
        return sessions[key]

    if ids:
        notes = (await db.execute(
            select(MeetingNote).where(
                MeetingNote.meeting_id.in_(ids),
                MeetingNote.occurrence_date >= date_from,
                MeetingNote.occurrence_date <= date_to,
            ).order_by(MeetingNote.position, MeetingNote.created_at)
        )).scalars().all()
        for note_out in await _notes_out(db, list(notes)):
            session(note_out.meeting_id, note_out.occurrence_date)["notes"].append(note_out.model_dump(mode="json"))
        for row in (await db.execute(
            select(MeetingOccurrenceStatus).where(
                MeetingOccurrenceStatus.meeting_id.in_(ids),
                MeetingOccurrenceStatus.occurrence_date >= date_from,
                MeetingOccurrenceStatus.occurrence_date <= date_to,
            )
        )).scalars().all():
            session(row.meeting_id, row.occurrence_date)["status"] = row.status
        for rec in (await db.execute(
            select(MeetingRecording).where(
                MeetingRecording.meeting_id.in_(ids), MeetingRecording.deleted_at.is_(None),
                recording_session_date_sql().between(date_from, date_to),
            )
        )).scalars().all():
            day = recording_session_date(rec)
            session(rec.meeting_id, day)["recordings"].append({"id": rec.id, "duration_seconds": rec.duration_seconds,
                                                               "mime_type": rec.mime_type, "capture_source_type": rec.capture_source_type})
    rows = sorted(sessions.values(), key=lambda s: (s["date"], s["meeting"]["title"]), reverse=True)
    return {
        "project": {"id": project.id, "title": getattr(project, "title", None) or getattr(project, "name", None)},
        "meetings": [{"id": m.id, "title": m.title, "kind": _meeting_kind(m)} for m in meetings],
        "sessions": rows,
    }


# ---------------------------------------------------------------- recordings

def _action_seconds(job: RecordingAnalysis | None, action_id: uuid.UUID) -> float | None:
    results = ((job.timing or {}).get("results") or {}) if job else {}
    value = results.get(str(action_id)) or {}
    start = value.get("start") if isinstance(value, dict) else None
    return float(start) if isinstance(start, (int, float)) else None


async def _recording_meeting(db: AsyncSession, recording: MeetingRecording) -> Meeting:
    if recording.meeting_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lidhe regjistrimin me një takim para se të ruash shënime.")
    return await _get_meeting(db, recording.meeting_id)


@router.post("/recordings/{recording_id}/actions/{action_id}/note", response_model=MeetingNoteOut)
async def action_as_note(recording_id: uuid.UUID, action_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Keep an AI proposal as a meeting note (no task)."""
    recording = await load_recording(db, recording_id, user)
    meeting = await _recording_meeting(db, recording)
    action = (await db.execute(select(RecordingAction).where(RecordingAction.id == action_id, RecordingAction.recording_id == recording.id))).scalar_one_or_none()
    if action is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Propozimi nuk u gjet.")
    existing = (await db.execute(select(MeetingNote).where(MeetingNote.recording_action_id == action.id))).scalars().first()
    if existing:
        return (await _notes_out(db, [existing]))[0]
    job = await db.get(RecordingAnalysis, recording.id)
    content = "\n".join(part for part in (action.title.strip(), (action.description or "").strip()) if part)
    note = MeetingNote(
        meeting_id=meeting.id, occurrence_date=recording_session_date(recording),
        kind="QUESTION" if content.rstrip().endswith("?") else "NOTE", content=content, source="RECORDING",
        recording_id=recording.id, recording_action_id=action.id, recording_seconds=_action_seconds(job, action.id),
        assignee_user_id=action.suggested_assignee_id, due_date=action.suggested_due_date, created_by=user.id,
    )
    action.dismissed_at = None
    db.add(note)
    await db.commit()
    note = await _reload(db, note.id)
    return (await _notes_out(db, [note]))[0]


@router.post("/recordings/{recording_id}/actions/{action_id}/dismiss")
async def dismiss_action(recording_id: uuid.UUID, action_id: uuid.UUID, payload: DismissIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    recording = await load_recording(db, recording_id, user)
    action = (await db.execute(select(RecordingAction).where(RecordingAction.id == action_id, RecordingAction.recording_id == recording.id))).scalar_one_or_none()
    if action is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Propozimi nuk u gjet.")
    if payload.dismissed:
        action.dismissed_at = datetime.now(timezone.utc)
    else:
        action.dismissed_at = None
        # "Zhbëj" on a kept note removes that meeting note again.
        for note in (await db.execute(select(MeetingNote).where(MeetingNote.recording_action_id == action.id, MeetingNote.ga_note_id.is_(None)))).scalars().all():
            await db.delete(note)
    await db.commit()
    return {"id": action.id, "dismissed_at": action.dismissed_at}


@router.post("/recordings/{recording_id}/screenshot", response_model=MeetingNoteOut, status_code=status.HTTP_201_CREATED)
async def recording_screenshot(
    recording_id: uuid.UUID,
    seconds: float = Form(0),
    content: str | None = Form(None),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Save the current video frame as a meeting note with the screenshot attached."""
    recording = await load_recording(db, recording_id, user)
    if recording.mime_type.startswith("audio/"):
        raise HTTPException(422, "Screenshots require a screen recording")
    meeting = await _recording_meeting(db, recording)
    total = int(max(seconds, 0))
    stamp = f"{total // 3600:02d}:{total // 60 % 60:02d}:{total % 60:02d}"
    note = MeetingNote(
        meeting_id=meeting.id, occurrence_date=recording_session_date(recording),
        kind="NOTE", content=(content or "").strip() or f"Screenshot nga videoja · {stamp}", source="RECORDING",
        recording_id=recording.id, recording_seconds=max(seconds, 0), created_by=user.id,
    )
    db.add(note)
    await db.flush()
    await _save_attachments(db, note, [file], user)
    await db.commit()
    note = await _reload(db, note.id)
    return (await _notes_out(db, [note]))[0]

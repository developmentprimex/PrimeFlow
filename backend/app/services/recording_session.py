from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import Date, cast, func, select

from app.config import settings
from app.models.meeting_note import MeetingNote, MeetingNotePage
from app.models.meeting_recording import MeetingRecording
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.meeting_session_summary import MeetingSessionSummary
from app.services.meeting_occurrence import meeting_occurs_on_date


def recording_session_date(recording):
    day = getattr(recording, "occurrence_date", None)
    if day is not None:
        return day
    started = recording.recording_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return started.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()


def recording_session_date_sql():
    return func.coalesce(MeetingRecording.occurrence_date,
                         cast(func.timezone(settings.APP_TIMEZONE, MeetingRecording.recording_started_at), Date))


async def set_recording_session_page(db, meeting, day, page_id, *, explicit_page):
    if day is None:
        if explicit_page:
            raise HTTPException(422, "Choose a meeting session before selecting a notes page.")
        return
    zone = ZoneInfo(settings.APP_TIMEZONE)
    now = datetime.now(zone)
    if day > now.date():
        raise HTTPException(422, "Nuk mund të lidhësh regjistrimin me një seancë të ardhshme.")
    status = await db.scalar(select(MeetingOccurrenceStatus.status).where(
        MeetingOccurrenceStatus.meeting_id == meeting.id,
        MeetingOccurrenceStatus.occurrence_date == day,
    ).with_for_update())
    if status == "canceled":
        raise HTTPException(422, "Seanca është anuluar.")
    start = getattr(meeting, "starts_at", None)
    if day == now.date() and start and status != "held":
        local_start = start.astimezone(zone)
        if local_start.date() == day or meeting.recurrence_type in ("weekly", "monthly", "yearly"):
            scheduled = datetime.combine(day, local_start.time(), tzinfo=zone)
            if scheduled > now + timedelta(minutes=15):
                raise HTTPException(422, "Seanca mund të lidhet 15 minuta para fillimit.")
    session = await db.get(MeetingSessionSummary, (meeting.id, day), with_for_update=True)
    if session is None and not meeting_occurs_on_date(meeting, day, local_timezone=ZoneInfo(settings.APP_TIMEZONE)):
        has_recording = await db.scalar(select(MeetingRecording.id).where(MeetingRecording.meeting_id == meeting.id,
            MeetingRecording.deleted_at.is_(None), recording_session_date_sql() == day).limit(1))
        has_note = has_recording or await db.scalar(select(MeetingNote.id).where(
            MeetingNote.meeting_id == meeting.id, MeetingNote.occurrence_date == day).limit(1))
        if not has_note:
            raise HTTPException(422, "The date does not belong to this meeting.")
    if not explicit_page and (session is not None or meeting.meeting_type != "external" or meeting.is_training):
        return
    if not explicit_page:
        page_id = meeting.note_page_id
        if page_id is None:
            return
    if page_id is not None:
        page = await db.get(MeetingNotePage, page_id)
        if page is None or page.client_id != meeting.client_id:
            raise HTTPException(422, "The notes page must belong to the meeting's client.")
    if session is None:
        db.add(MeetingSessionSummary(meeting_id=meeting.id, occurrence_date=day, note_page_id=page_id))
    else:
        session.note_page_id = page_id
        session.inherits_page = False

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.models.discord_voice_meeting import DiscordVoiceMeeting, DiscordVoiceSegment
from app.models.meeting import Meeting
from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
from app.models.tak_int_recording import TakIntRecording
from app.services.meeting_scheduler import meeting_occurrence_window

RECORDER = "tak_int"
JOIN_WINDOW = timedelta(minutes=3)
ACTIVE = ("STARTING", "LISTENING")
CONTROL_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('primeflow:tak-int:manual'))")


def configured() -> bool:
    return bool(settings.DISCORD_TAK_INT_ENABLED and settings.DISCORD_MEETING_NOTES_ENABLED and settings.MIRA_NOTES_OPENAI_API_KEY
                and settings.DISCORD_TAK_INT_VOICE_CHANNEL_ID and settings.DISCORD_TAK_INT_OWNER_DISCORD_ID
                and settings.DISCORD_MEETING_CONTROL_CHANNEL_ID and settings.DISCORD_GUILD_ID)


def local_day(moment: datetime) -> date:
    return moment.astimezone(ZoneInfo(settings.APP_TIMEZONE)).date()


def window(meeting: Meeting, day: date):
    probe = datetime.combine(day, time(12), tzinfo=ZoneInfo(settings.APP_TIMEZONE))
    if meeting.meeting_type != "internal" or meeting.is_training:
        return None
    result = meeting_occurrence_window(meeting, probe)
    if result and meeting.starts_at and day >= local_day(meeting.starts_at):
        return result
    return None


def occurrence_info(meeting, day, occurrence):
    start, end = occurrence
    return {"meeting_id": str(meeting.id), "title": meeting.title, "day": day.isoformat(),
            "start": start.isoformat(), "end": end.isoformat()}


async def overlapping_occurrences(db, day, interval):
    start, end = interval
    midnight = datetime.combine(day, time.min, tzinfo=ZoneInfo(settings.APP_TIMEZONE))
    rows = (await db.scalars(select(Meeting).where(
        Meeting.meeting_type == "internal", Meeting.is_training.is_(False),
        Meeting.starts_at < end,
        or_(Meeting.starts_at >= midnight, Meeting.recurrence_type.in_(("weekly", "monthly", "yearly"))),
    ))).all()
    matches = []
    for meeting in rows:
        occurrence = window(meeting, day)
        if (occurrence and occurrence[0] < end and occurrence[1] > start
                and await occurrence_status(db, meeting.id, day) not in ("held", "canceled")):
            matches.append(occurrence_info(meeting, day, occurrence))
    return sorted(matches, key=lambda item: (item["start"], item["meeting_id"]))


def conflict(meetings, active=None):
    return {"status": "conflict", "message": "Takimet mbivendosen. Zgjidh takimin manualisht.",
            "meetings": meetings, "active": active}


async def occurrence_status(db, meeting_id, day):
    return await db.scalar(select(MeetingOccurrenceStatus.status).where(
        MeetingOccurrenceStatus.meeting_id == meeting_id, MeetingOccurrenceStatus.occurrence_date == day,
    ))


async def get_occurrence(db, meeting_id, day):
    meeting = await db.get(Meeting, meeting_id)
    if meeting is None or meeting.meeting_type != "internal":
        raise HTTPException(404, "Takimi intern nuk u gjet për këtë datë.")
    if not window(meeting, day) and not await occurrence_row(db, meeting_id, day):
        raise HTTPException(404, "Takimi intern nuk u gjet për këtë datë.")
    return meeting


async def occurrence_row(db, meeting_id, day, *, lock=False):
    query = select(TakIntRecording).where(
        TakIntRecording.meeting_id == meeting_id, TakIntRecording.occurrence_date == day,
    )
    return await db.scalar(query.with_for_update() if lock else query)


async def reserve(db, meeting_id, day):
    await db.execute(insert(TakIntRecording).values(id=uuid.uuid4(), meeting_id=meeting_id, occurrence_date=day)
                     .on_conflict_do_nothing(constraint="uq_tak_int_recording_occurrence"))
    return await occurrence_row(db, meeting_id, day, lock=True)


async def status(db):
    now = datetime.now(timezone.utc)
    results = (await db.execute(
        select(TakIntRecording, DiscordVoiceMeeting).outerjoin(
            DiscordVoiceMeeting, DiscordVoiceMeeting.id == TakIntRecording.voice_session_id,
        ).where(or_(
            DiscordVoiceMeeting.status.in_(ACTIVE) & DiscordVoiceMeeting.stopped_at.is_(None),
            (TakIntRecording.stop_requested.is_(False)
             & TakIntRecording.voice_session_id.is_(None)
             & (TakIntRecording.occurrence_date == local_day(now))),
        )).order_by(DiscordVoiceMeeting.created_at.desc().nulls_last())
    )).all()
    for request, session in results:
        if session is None:
            meeting = await db.get(Meeting, request.meeting_id)
            if not meeting or not await can_start(db, request, meeting, now):
                continue
        return {"status": "Joined" if session and session.status == "LISTENING" else "Joining",
                "meeting_id": str(request.meeting_id), "date": request.occurrence_date.isoformat(),
                "stop_requested": request.stop_requested}
    return {"status": "Idle", "meeting_id": None, "date": None}


async def manual_start(db, meeting_id, day, now, *, confirm_overlap=False):
    if not configured():
        raise HTTPException(503, "Regjistruesi TAK INT nuk është konfiguruar.")
    meeting = await get_occurrence(db, meeting_id, day)
    occurrence = window(meeting, day)
    if (not occurrence or day != local_day(now) or now >= occurrence[1]
            or await occurrence_status(db, meeting_id, day) in ("held", "canceled")):
        raise HTTPException(409, "Ky takim nuk mund të regjistrohet tani.")
    await db.execute(CONTROL_LOCK)
    state = await status(db)
    if state["meeting_id"] and (state["meeting_id"], state["date"]) != (str(meeting_id), day.isoformat()):
        choices = await overlapping_occurrences(db, day, occurrence)
        active_day = date.fromisoformat(state["date"])
        active_meeting = await db.get(Meeting, uuid.UUID(state["meeting_id"]))
        active_window = window(active_meeting, active_day) if active_meeting else None
        if active_window and not any(item["meeting_id"] == state["meeting_id"] and item["day"] == state["date"]
                                     for item in choices):
            choices.append(occurrence_info(active_meeting, active_day, active_window))
        return {**conflict(choices, state), "message": "Mira është e rezervuar për një takim tjetër."}
    if not state["meeting_id"] and not confirm_overlap:
        choices = await overlapping_occurrences(db, day, occurrence)
        if len(choices) > 1:
            return conflict(choices)
    row = await reserve(db, meeting_id, day)
    if row.voice_session_id:
        session = await db.get(DiscordVoiceMeeting, row.voice_session_id)
        if session and session.status not in ACTIVE:
            if session.status != "FAILED" or session.started_at is not None:
                raise HTTPException(409, "Ky takim ka tashmë një regjistrim. Hap transkriptin e takimit.")
            row.voice_session_id = None
            row.manual_requested = True
    elif not row.stop_requested:
        row.manual_requested = True
    if row.stop_requested:
        raise HTTPException(409, "Regjistrimi për këtë takim është ndalur.")
    await db.flush()
    return await status(db)


async def manual_stop(db, meeting_id=None, day=None, *, now=None):
    now = now or datetime.now(timezone.utc)
    await db.execute(CONTROL_LOCK)
    state = await status(db)
    if meeting_id is None:
        if state["meeting_id"] is None:
            today = local_day(now)
            choices = await overlapping_occurrences(db, today, (now, now + timedelta(microseconds=1)))
            if len(choices) > 1:
                return conflict(choices)
            return state
        meeting_id, day = uuid.UUID(state["meeting_id"]), date.fromisoformat(state["date"])
    meeting = await get_occurrence(db, meeting_id, day)
    if state["meeting_id"] and (state["meeting_id"], state["date"]) != (str(meeting_id), day.isoformat()):
        occurrence = window(meeting, day)
        choices = await overlapping_occurrences(db, day, occurrence) if occurrence else []
        return {**conflict(choices, state), "message": "Mira po regjistron një takim tjetër. Zgjidh takimin aktiv për ta ndalur."}
    row = await reserve(db, meeting_id, day)
    row.stop_requested = True
    if row.voice_session_id:
        session = await db.get(DiscordVoiceMeeting, row.voice_session_id, with_for_update=True)
        if session and session.status in ACTIVE:
            session.stop_authorized = True
    await db.flush()
    return await status(db)


async def worker_plan(db, now):
    if not configured():
        return None
    if await db.scalar(select(DiscordVoiceMeeting.id).where(
        DiscordVoiceMeeting.recorder == RECORDER, DiscordVoiceMeeting.guild_id == settings.DISCORD_GUILD_ID,
        DiscordVoiceMeeting.status.in_(ACTIVE),
    ).limit(1)):
        return None
    day = local_day(now)
    pending = (await db.scalars(select(TakIntRecording).where(
        TakIntRecording.occurrence_date == day, TakIntRecording.manual_requested.is_(True),
        TakIntRecording.stop_requested.is_(False), TakIntRecording.voice_session_id.is_(None),
    ).order_by(TakIntRecording.id))).all()
    for row in pending:
        meeting = await db.get(Meeting, row.meeting_id)
        if meeting and await can_start(db, row, meeting, now):
            return plan(row, meeting)
    meetings = (await db.scalars(select(Meeting).where(
        Meeting.meeting_type == "internal", Meeting.is_training.is_(False), Meeting.starts_at.is_not(None),
        Meeting.starts_at <= now,
        or_(Meeting.recurrence_type.in_(("weekly", "monthly", "yearly")), Meeting.starts_at > now - JOIN_WINDOW),
    ).order_by(Meeting.starts_at, Meeting.id))).all()
    candidates = []
    for meeting in meetings:
        occurrence = window(meeting, day)
        if not occurrence or not occurrence[0] <= now < min(occurrence[1], occurrence[0] + JOIN_WINDOW):
            continue
        if await occurrence_status(db, meeting.id, day) not in ("held", "canceled"):
            candidates.append(meeting)
    # With a shared room, simultaneous occurrences require a manual choice.
    if len(candidates) != 1:
        return None
    meeting = candidates[0]
    if len(await overlapping_occurrences(db, day, window(meeting, day))) > 1:
        return None
    row = await reserve(db, meeting.id, day)
    return plan(row, meeting) if await can_start(db, row, meeting, now) else None


def plan(row, meeting):
    return {"recording_id": str(row.id), "request_id": uuid.uuid4().hex, "title": meeting.title,
            "department_id": str(meeting.department_id)}


async def can_start(db, row, meeting, now):
    if row.stop_requested or row.voice_session_id or row.occurrence_date != local_day(now):
        return False
    occurrence = window(meeting, row.occurrence_date)
    if not occurrence or now >= occurrence[1]:
        return False
    start, _ = occurrence
    return ((row.manual_requested or start <= now < start + JOIN_WINDOW)
            and await occurrence_status(db, meeting.id, row.occurrence_date) not in ("held", "canceled"))


async def claim(db, actor, now):
    if not configured() or actor.discord_user_id != settings.DISCORD_TAK_INT_OWNER_DISCORD_ID:
        raise HTTPException(403, "Regjistruesi TAK INT nuk është autorizuar.")
    row = await db.get(TakIntRecording, actor.tak_int_recording_id, with_for_update=True)
    meeting = await db.get(Meeting, row.meeting_id) if row else None
    if not meeting or not await can_start(db, row, meeting, now):
        raise HTTPException(409, "Rezervimi i TAK INT nuk është më aktiv.")
    if not row.manual_requested and len(await overlapping_occurrences(db, row.occurrence_date, window(meeting, row.occurrence_date))) > 1:
        raise HTTPException(409, "Takimet mbivendosen. Zgjidh takimin manualisht.")
    return row, meeting


async def should_stop(db, session, now):
    row = await db.scalar(select(TakIntRecording).where(TakIntRecording.voice_session_id == session.id))
    if not row or row.stop_requested or not configured():
        return True
    meeting = await db.get(Meeting, row.meeting_id)
    occurrence = window(meeting, row.occurrence_date) if meeting else None
    return (not occurrence or now >= occurrence[1]
            or (not row.manual_requested and now < occurrence[0])
            or await occurrence_status(db, row.meeting_id, row.occurrence_date) in ("held", "canceled"))


def transcript_status(session_status, stopped_at=None):
    if session_status in ACTIVE:
        return "processing" if stopped_at else "recording"
    if session_status in ("FINALIZING", "INTERRUPTED"):
        return "processing"
    if session_status in ("READY", "SAVED"):
        return "ready"
    if session_status == "FAILED":
        return "failed"
    return "none"


async def transcript_statuses(db, meeting_ids, day_from=None, day_to=None):
    query = select(TakIntRecording.meeting_id, TakIntRecording.occurrence_date,
                   DiscordVoiceMeeting.status, DiscordVoiceMeeting.stopped_at).join(
        DiscordVoiceMeeting, DiscordVoiceMeeting.id == TakIntRecording.voice_session_id,
    ).where(TakIntRecording.meeting_id.in_(meeting_ids))
    if day_from is not None:
        query = query.where(TakIntRecording.occurrence_date >= day_from, TakIntRecording.occurrence_date <= day_to)
    return {(meeting_id, day): transcript_status(state, stopped)
            for meeting_id, day, state, stopped in (await db.execute(query)).all()}


async def transcript(db, meeting, day):
    row = await occurrence_row(db, meeting.id, day)
    session = await db.get(DiscordVoiceMeeting, row.voice_session_id) if row and row.voice_session_id else None
    state = transcript_status(session.status, session.stopped_at) if session else "none"
    summary = (session.quick_summary or {}) if state == "ready" else {}
    segments = []
    if session:
        for segment in (await db.scalars(select(DiscordVoiceSegment).where(
            DiscordVoiceSegment.session_id == session.id, DiscordVoiceSegment.status == "DONE",
            DiscordVoiceSegment.transcript.is_not(None),
        ).order_by(DiscordVoiceSegment.start_ms, DiscordVoiceSegment.sequence))).all():
            started = session.started_at or session.created_at
            at = (started + timedelta(milliseconds=segment.start_ms)).isoformat()
            segments.append({"speaker": segment.speaker_name, "speaker_id": segment.speaker_id,
                             "at": at, "time": at,
                             "start_ms": segment.start_ms, "end_ms": segment.end_ms, "text": segment.transcript})
    return {"meeting_id": str(meeting.id), "date": day.isoformat(), "status": state,
            "related_meeting_id": str(meeting.external_meeting_id) if meeting.external_meeting_id else None,
            "client_id": str(meeting.client_id) if meeting.client_id else None, "client_name": meeting.client_name,
            "project_id": str(meeting.project_id) if meeting.project_id else None, "lines": segments,
            "summary": summary.get("discussion", []), "decisions": summary.get("decisions", []),
            "actions": [item if isinstance(item, dict) else {"text": item, "owner": None, "due": None}
                        for item in summary.get("actions", [])],
            "open_points": summary.get("open_points", []),
            "recording_notice_at": session.recording_notice_at.isoformat() if session and session.recording_notice_at else None,
            "partial": state in ("recording", "processing") or bool(session and session.partial),
            "can_retry": bool(state == "failed" and session.started_at is None and not row.stop_requested),
            "error": session.error if session else None}

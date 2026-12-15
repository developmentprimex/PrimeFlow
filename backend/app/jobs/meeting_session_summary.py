import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import Uuid, and_, cast, or_, select

from app.config import settings
from app.db import SessionLocal
from app.models.meeting import Meeting
from app.models.meeting_recording import MeetingRecording
from app.models.meeting_session_summary import MeetingSessionSummary
from app.models.recording_analysis import RecordingAnalysis, RecordingTranscript
from app.services.meeting_session_summary import (
    ACTIVE_TRANSCRIPT_STATUSES, WAIT_TRANSCRIPT, fingerprint, generate_summary, ready_recordings, summary_inputs,
)
from app.services.recording_session import recording_session_date_sql

logger = logging.getLogger(__name__)


async def process_meeting_session_summary():
    if not settings.RECORDING_ANALYSIS_ENABLED or not settings.OPENAI_API_KEY:
        return 0
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        waiting_recording = cast(MeetingSessionSummary.source["wait_for_recording"].as_string(), Uuid())
        transcript_processing = (select(RecordingAnalysis.recording_id)
            .join(MeetingRecording, MeetingRecording.id == RecordingAnalysis.recording_id)
            .where(RecordingAnalysis.recording_id == waiting_recording,
                   RecordingAnalysis.status.in_(ACTIVE_TRANSCRIPT_STATUSES),
                   MeetingRecording.meeting_id == MeetingSessionSummary.meeting_id,
                   recording_session_date_sql() == MeetingSessionSummary.occurrence_date,
                   MeetingRecording.deleted_at.is_(None), MeetingRecording.status == "READY").exists())
        job = await db.scalar(select(MeetingSessionSummary)
            .where(or_(MeetingSessionSummary.status.in_(("QUEUED", "GENERATING")),
                       and_(MeetingSessionSummary.status == WAIT_TRANSCRIPT, ~transcript_processing)),
                   or_(MeetingSessionSummary.lease_until.is_(None), MeetingSessionSummary.lease_until < now))
            .order_by(MeetingSessionSummary.occurrence_date, MeetingSessionSummary.meeting_id)
            .with_for_update(skip_locked=True).limit(1))
        if job is None:
            return 0
        if job.status == WAIT_TRANSCRIPT:
            recording_id = job.source["wait_for_recording"]
            meeting = await db.get(Meeting, job.meeting_id)
            source = await summary_inputs(db, meeting, job.occurrence_date, job)
            selected = next((rec for rec in source["recordings"] if rec["id"] == recording_id), None)
            if selected and selected["media_status"] == "READY" and selected["analysis_status"] in ACTIVE_TRANSCRIPT_STATUSES:
                return 0
            job.fingerprint = fingerprint(source)
            if not any(rec["id"] == recording_id for rec in ready_recordings(source)):
                job.status = "FAILED"
                job.source = {**source, "wait_for_recording": recording_id}
                await db.commit()
                return 1
            job.source = source
        key, source, token = (job.meeting_id, job.occurrence_date), job.source, uuid4()
        job.status, job.lease_id, job.lease_until = "GENERATING", token, now + timedelta(minutes=20)
        await db.commit()

    async def heartbeat():
        async with SessionLocal() as db:
            job = await db.get(MeetingSessionSummary, key, with_for_update=True)
            if job is None or job.lease_id != token:
                raise ValueError("session_summary_lease_changed")
            job.lease_until = datetime.now(timezone.utc) + timedelta(minutes=20)
            await db.commit()

    try:
        recording_ids = [UUID(rec["id"]) for rec in ready_recordings(source)]
        async with SessionLocal() as db:
            transcripts = (await db.execute(select(RecordingTranscript.recording_id, RecordingTranscript.index,
                RecordingTranscript.start_seconds, RecordingTranscript.text)
                .join(MeetingRecording, MeetingRecording.id == RecordingTranscript.recording_id)
                .where(RecordingTranscript.recording_id.in_(recording_ids),
                       MeetingRecording.meeting_id == key[0], recording_session_date_sql() == key[1],
                       MeetingRecording.deleted_at.is_(None), MeetingRecording.status == "READY")
                .order_by(RecordingTranscript.index))).all()
        order = {recording_id: index for index, recording_id in enumerate(recording_ids)}
        if set(order) != {row.recording_id for row in transcripts}:
            raise ValueError("missing_session_transcript")
        transcripts.sort(key=lambda row: (order[row.recording_id], row.index))
        result = await generate_summary(source, transcripts, heartbeat)
        status = "READY"
    except Exception as exc:
        logger.warning("Meeting session summary failed: meeting=%s date=%s type=%s", *key, type(exc).__name__)
        result, status = None, "FAILED"
    async with SessionLocal() as db:
        job = await db.get(MeetingSessionSummary, key, with_for_update=True)
        if job is not None and job.lease_id == token:
            job.status, job.result = status, result
            job.lease_id = job.lease_until = None
            await db.commit()
    return 1
